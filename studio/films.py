"""Films: a whole film from one prompt. The studio writes an Outline, draws the cast, the places and a Storyboard (the
first frame of every Shot, and a last frame where the ending must be exact), waits for the Creator to approve the
Storyboard, then renders each Shot's video and joins them.

A Film record: {"id", "name", "prompt", "created", "updated",
  "status": planning | drawing | review | rendering | done | stopped | failed, "error",
  "settings": {"seconds", "size", "res", "fps", "quality", "video_model", "image_model", "redraw", "auto"},  auto: no pause at
      the Storyboard; image_model draws the cast and place pictures (a Film from before it: FLUX Klein) and, with redraw
      above 0, redraws each Shot frame over FLUX Klein's layout by that much (redraw_strength);
      seconds and size are None while the Creator left them to Backlot, and are filled in when the Outline is written
  "brief": what the planner read in the prompt (outline.py), None until the Outline is written
  "approved": the Creator approved the Storyboard, "outline": see outline.py (None until written),
  "given": {name: image path} for the cast the Creator named with @ (saved characters and props),
  "given_places": {name: image path} for the saved locations they named,
  "steps": {step key: {"job": the Job making it, "file": its result once done, "tries": n}}, "video": the joined film}
Every step is an ordinary Job (image, video, assemble; an extend when a Shot is made longer) carrying
params["film"] = {"id", "key"}, and all of a Film's Jobs form one Workflow. While a Shot is being made longer its step
keeps "was": {"job", "file"}, the take it had, which it gets back if the longer one does not finish. A Film is driven from its record alone: advance() queues whatever is unblocked, so a failed step, a
restart or a redraw picks up where it stopped. Only a few Jobs are queued at a time, so a long Film never floods the queue.
"""
import json
import re
import threading
import time
import urllib.parse
import uuid
from pathlib import Path

from . import library, media, models, places, sound
from .elements import mentioned, plain_names
from .errors import Refused
from .extend import extend_params, unavailable
from . import jobs as queue_
from .jobs import cancel, drop_waiting, enqueue, jobs, on_ended
from .outline import CHAIN_ACTIONS, MAX_SECONDS, MIN_SECONDS, SHOT_MAX, SHOT_MIN, actions, asked_for, chains, given_plan, shot_faults
from .presets import check_video_settings, pictured
from .settings import IMAGE_DIR, STATE_FILE, VIDEO_DIR
from .storage import write_json

FILMS_FILE = STATE_FILE.with_name("films.json")
ACTIVE = ("planning", "drawing", "rendering")
MAX_LIVE = 3  # videos of one Film queued or running at a time
# Pictures are offered to the queue all at once (up to this many): the queue runs the shortest Job first and counts a
# change of model as time, so with every ready picture waiting it draws all that one Model can before loading another.
# Fed three at a time, a Film whose Shots are redrawn by its own Model swapped models every few pictures.
MAX_DRAWING = 24
# How much a Film's own image Model redraws a character's reference picture over FLUX Klein's. A Model that draws from
# text alone does not keep to "one figure, plain background, nothing else" (it added scenery and a second view), and
# every Shot is drawn from this picture, so FLUX Klein poses it and the other Model gives it its own look.
CAST_REDRAW = 0.55
MAX_TRIES = 2  # a step that fails this often stops the Film
PLAN_LIMIT = 150  # a Workflow lists its steps up to this many; a longer Film shows counts only
# camera words each video model's own guide documents
CAMERA_WORDS = {"static frame": "The camera is fixed.", "slow push in": "The camera slowly pushes in.", "pull back": "The camera pulls back.",
                "pan left": "The camera pans left.", "pan right": "The camera pans right.", "tilt up": "The camera tilts up.",
                "tilt down": "The camera tilts down.", "tracking alongside": "Tracking shot: the camera moves alongside the subject.",
                "orbit left": "The camera orbits slowly to the left.", "orbit right": "The camera orbits slowly to the right.",
                "crane up": "The camera rises.", "handheld follow": "Handheld camera follows the subject."}

films: dict[str, dict] = {}
flock = threading.RLock()


def save_films():
    with flock:
        data = json.dumps(list(films.values()), indent=1)
    write_json(FILMS_FILE, data)


def load_films():
    if FILMS_FILE.exists():
        for f in json.loads(FILMS_FILE.read_text()):
            films[f["id"]] = f


def film_or_404(film_id):
    f = films.get(film_id)
    if not f:
        raise Refused(404, "Film not found.")
    return f


# ---------------------------------------------------------------- what each step is made from

def cast_of(film, names):
    by = {c["name"]: c for c in film["outline"]["cast"]}
    return [by[n] for n in names if n in by]


def specs(cast):
    """Each drawn character's fixed description, pasted word for word into every picture's prompt."""
    def named(c):  # a character that is not a person is named with its kind, so a frame draws it as that
        kind = c.get("kind", "person")
        return c["name"] if kind == "person" else f"{c['name']} (the {kind})"
    return " ".join(f"{named(c)}: {c['spec']}." for c in cast if c["spec"])


def counted(cast):
    if not cast:
        return "There are no people or other characters in the picture."
    return (f"Exactly {len(cast)} {'character is' if len(cast) == 1 else 'characters are'} in the picture: "
            f"{', '.join(c['name'] for c in cast)}. Each appears exactly once.")


def point_at(caption, cast, offset):
    """Name each character's reference image where the caption first mentions them."""
    for k, c in enumerate(cast):
        what = "character" if c.get("kind", "person") == "person" else c["kind"]
        tag = pictured(c["name"], what, k + offset)
        pat = re.compile(rf"\b{re.escape(c['name'])}\b")
        caption = pat.sub(tag, caption, count=1) if pat.search(caption) else caption.rstrip(" .") + f". Featuring {tag}."
    return caption


# How each kind of character is posed for its reference picture. A person is an adult; anything else keeps its own body.
CAST_POSE = {
    "person": ("one adult", "Full body, standing, facing the camera, arms relaxed, neutral expression"),
    "animal": ("one animal", "Its whole body in its natural stance, on the ground as that animal stands, seen from the side and "
                             "slightly from the front. It has an animal's body and stance, never upright like a human"),
    "creature": ("one creature", "Its whole body in its natural stance, seen from the side and slightly from the front. If it "
                                 "is shaped like a human, it is an adult"),
    "machine": ("one machine", "The whole machine, upright and at rest, seen from a three-quarter view. If it is shaped like a "
                               "human, it has an adult's proportions"),
    "object": ("one object", "The whole object, upright and at rest, seen from a three-quarter view"),
}


def bare_look(film):
    """The Film's look for a picture of one character or one empty place: without what the planner put in brackets,
    which is where it names things from the story ("deep blue (jacket), forest green (hoodie)"). Left in, every
    character wears the jacket and the hoodie, and the empty place gets someone to wear them."""
    return re.sub(r"\s*\([^)]*\)", "", film["outline"]["look"])


def cast_prompt(film, c):
    what, pose = CAST_POSE.get(c.get("kind"), CAST_POSE["person"])  # a Film from before kinds: every character is a person
    return (f"Character reference picture of {what}: {c['spec']} {pose}, plain light grey background, even soft light, "
            f"nothing else in the picture. {bare_look(film)}")


def place_prompt(film, place, light):
    # a Model that reads tags is told in its own words: to it, the sentence's "people" is a request for some
    tags = "no humans, scenery, background, " if (models.MODELS.get(picture_model(film), {}).get("can") or {}).get("tags") else ""
    return (f"{tags}An empty location with nobody in it: {place['spec']} {light}. Wide establishing view at eye level. "
            f"{bare_look(film)}")


def start_prompt(film, sc, shot):
    """A Shot's first frame, drawn from the original cast and place pictures (never from another Shot's frame)."""
    o = film["outline"]
    cast = cast_of(film, shot["cast"])
    place = o["places"][sc["place"]]
    words = "" if given_place(film, sc["place"]) else place["spec"]  # the Creator's own place is shown by its picture alone
    return (f"{shot['size'].capitalize()} shot. {point_at(shot['start'], cast, 0)} {specs(cast)} {counted(cast)} "
            f"The place is {place['name']}, the one shown in <ref_image_{len(cast)}>, seen from the position this shot describes: "
            f"{words} {sc['light']}. {o['look']}")


def end_prompt(film, sc, shot):
    """A Shot's last frame, drawn from its first frame so the framing holds, with the one change the ending needs."""
    cast = cast_of(film, shot["cast"])
    return ("This is the same shot as <ref_image_0> a few seconds later: the same framing, camera position, place, light and "
            f"visual style. Only this has changed: {point_at(shot['end'], cast, 1)} {specs(cast)} {counted(cast)} "
            f"{film['outline']['look']}")


def video_prompt(film, shot, action=None):
    """Motion and camera only: the first frame already carries who, where and the look. action: one of the Shot's
    further actions, in place of its first."""
    return f"{(action or shot['action']).rstrip(' .')}. {CAMERA_WORDS[shot['camera']]} One continuous, seamless shot."


def shot_parts(film, shot):
    """How a Shot's video is made: (seconds of each part, the further parts as a video request's beats). A Shot of one
    action, or on a Model that does not chain, is one part and no beats. The Shot's exact ending, when it has one, is
    where its last part arrives, not its first."""
    then = (shot.get("then") or []) if chains(film["settings"]["video_model"]) else []
    if not then:
        return shot["seconds"], []
    each = round(shot["seconds"] / (1 + len(then)) * 4) / 4   # Wan's frames come in quarter seconds
    return each, [{"prompt": video_prompt(film, shot, a), "end_image": None} for a in then]


# ---------------------------------------------------------------- a Film with speech
# A Shot with a line ("says") is filmed by a Model that makes the voice and moves the lips with it (MiniMax H3), not by
# the Film's own video Model. That Model does not start on a picture: it is shown the Shot's first frame as the look
# of who and what is in the clip, and told the whole clip in words. Every voice in the Film is described the same
# way, in words, since the Model makes the voice anew for each clip.
TALK_MODEL = "h3"
TALK_VOICE = "warm, low and soft, unhurried"
TALK_SECONDS = (4, 10)  # a line's clip: long enough to say it, and no longer than the Model makes
TALK_PACE = 2.3  # words a second, unhurried


def speaks(film):
    """Whether this Film was asked for with speech."""
    return bool(film["settings"].get("speech"))


def spoken(film, shot):
    """The line a Shot's clip speaks, or "": only in a Film with speech, and only where the planner wrote one."""
    return (shot.get("says") or "") if speaks(film) else ""


def talk_seconds(shot):
    """How long the clip of a Shot with a line runs: its planned length, or as long as the line needs if that is more."""
    need = round(len(shot["says"].split()) / TALK_PACE) + 1
    return min(TALK_SECONDS[1], max(TALK_SECONDS[0], shot.get("seconds") or 0, need))


def talk_prompt(film, shot):
    """The whole clip in words, for a Model that is shown the first frame as a look and not as a start: what the frame
    shows, what moves, who speaks, in what voice, and the words."""
    who = shot.get("speaker") or (shot["cast"][0] if shot["cast"] else "The person")
    voice = (film["settings"].get("voice") or TALK_VOICE).strip().rstrip(".")
    return (f"{shot['start'].rstrip(' .')}. {shot['action'].rstrip(' .')}. {CAMERA_WORDS[shot['camera']]} "
            f"{who} speaks in a voice that is {voice}. {who}'s lips move in time with the words: \"{shot['says']}\" "
            f"Only {who}'s voice is heard, clearly, with no music.")


def takes_end(film):
    """Whether the Film's video Model can end a Shot on an exact picture. Where it cannot, no last frame is drawn."""
    return bool(models.can("video", film["settings"]["video_model"])["end"])


def sounds(film):
    """Whether a Film is given sound made for it (MMAudio), in layers mixed under its picture: its video Model makes
    silent clips, the Creator did not turn sound off, MMAudio is on this Mac, and it has not already failed to make it
    (then the Film is finished silent, with a note). The layers: effects, a clip for each Shot made from that Shot's
    picture and told what is heard in it, and ambience, a bed for each part of the Film (sound_parts), made from that
    part's picture and told what the place sounds like, so the room does not change at each cut. The join mixes them
    (mix.py) and keeps each as a stem."""
    # a Film with speech keeps each clip's own sound: effects made for a Shot would be laid over its words
    return bool(film["settings"].get("sound", True) and not models.can("video", film["settings"]["video_model"])["sound"]
                and models.here("mmaudio") and not film.get("sound_failed") and not speaks(film))


def heard(shot):
    """What MMAudio is told about a Shot: the planner's own line on what is heard, else what happens in it."""
    return (shot.get("sound") or shot.get("action") or "")[:300]


def ambience(film, sc):
    """What MMAudio is told about a part of the Film: the sound of its place at that time of day, with nothing happening."""
    place = film["outline"]["places"][sc["place"]]
    return f"ambience, room tone, the background sound of {place['name']}: {place['spec']} {sc.get('light') or ''}"[:300]


def sound_parts(film):
    """The Shots of a Film in the parts that are each given one ambience bed: [["0.0", "0.1"], ["1.0"], ...]. A part is
    a scene, since the sound of a place should not change in the middle of it; a scene longer than MMAudio can hear
    (sound.SOUND_MAX) is cut where the next Shot would go over."""
    parts = []
    for s, sc in enumerate(film["outline"]["scenes"]):
        part, seconds = [], 0
        for n, shot in enumerate(sc["shots"]):
            if part and seconds + shot.get("seconds", 0) > sound.SOUND_MAX:
                parts.append(part)
                part, seconds = [], 0
            part.append(f"{s}.{n}")
            seconds += shot.get("seconds", 0)
        if part:
            parts.append(part)
    return parts


def part_name(part):
    """What names a part in its steps' keys: its first and last Shot ("0.0-0.3"). A Film whose Shots change length is
    cut into other parts, whose keys are then new ones, so a step made for an old part is never taken for a new one."""
    return f"{part[0]}-{part[-1]}"


def in_part(key, at):
    """Whether a part's step ("part:0.0-0.3", "amb:0.0-0.3") covers the Shot at ("0.2")."""
    first, _, last = key.split(":", 1)[1].partition("-")
    place = lambda x: tuple(int(v) for v in x.split("."))
    return bool(last) and place(first) <= place(at) <= place(last)


def last_step(film):
    """The step whose result is the Film itself: the join, which also mixes the sound of a Film that is given it."""
    return "join"


def step_list(film):
    """Every step of the Film in order: {"key", "kind", "phase": draw | video | join, "deps", "group", "label", ...}."""
    o, ends, over, direct = film["outline"], takes_end(film), redraw_strength(film) > 0, reads(film)
    steps = []
    for i, c in enumerate(o["cast"]):
        if c["name"] not in film["given"]:
            cdeps = []
            if picture_model(film) != "flux":  # FLUX Klein poses the reference picture, the Film's own Model redraws it
                steps.append({"key": f"castlayout:{i}", "kind": "castlayout", "phase": "draw", "deps": [], "group": "Cast and places",
                              "label": f"{c['name']}, layout by FLUX Klein", "i": i})
                cdeps = [f"castlayout:{i}"]
            steps.append({"key": f"cast:{i}", "kind": "cast", "phase": "draw", "deps": cdeps, "group": "Cast and places", "label": c["name"], "i": i})
    for i, pl in enumerate(o["places"]):
        if not given_place(film, i):
            steps.append({"key": f"place:{i}", "kind": "place", "phase": "draw", "deps": [], "group": "Cast and places", "label": pl["name"], "i": i})
    for k, lk in enumerate(o.get("looks") or []):  # a picture of each look a character passes through (outline.given_plan)
        steps.append({"key": f"look:{k}", "kind": "look", "phase": "draw", "deps": [], "group": "Cast and places",
                      "label": f"{lk['cast']}, {lk['name']}", "i": k})
    names = [c["name"] for c in o["cast"]]
    videos = []
    for s, sc in enumerate(o["scenes"]):
        for n, shot in enumerate(sc["shots"]):
            at, group = f"{s}.{n}", f"Scene {s + 1}: {sc['title']}"
            deps = ([] if given_place(film, sc["place"]) else [f"place:{sc['place']}"]) + [
                f"look:{look_at(film, shot, x)}" if look_at(film, shot, x) is not None else f"cast:{names.index(x)}"
                for x in shot["cast"] if x not in film["given"] or look_at(film, shot, x) is not None]
            if over:  # FLUX Klein lays the frame out from the cast and place pictures, then the Film's own Model redraws it
                steps.append({"key": f"layout:{at}", "kind": "layout", "phase": "draw", "deps": deps, "group": group,
                              "label": f"Shot {n + 1} first frame, layout by FLUX Klein", "s": s, "n": n})
                deps = [f"layout:{at}"]
            elif direct and anchor(sc, n) is not None:  # drawn from the first frame of the scene's first Shot with these people
                deps = [f"start:{s}.{anchor(sc, n)}"]
            elif direct and len(shot["cast"]) > 1:  # a Model that reads pictures takes one person at a time (reads_step)
                steps.append({"key": f"layout:{at}", "kind": "layout", "phase": "draw", "deps": deps, "group": group,
                              "label": f"Shot {n + 1} first frame, {shot['cast'][0]}", "s": s, "n": n})
                deps = [f"layout:{at}"] + [d for d in deps if d.startswith("cast:")]
            if continues(sc, n):  # it starts on the picture the Shot before ends on: nothing is drawn (advance_steps)
                steps = [x for x in steps if not x["key"].startswith(f"layout:{at}")]
                steps.append({"key": f"start:{at}", "kind": "same", "phase": "draw", "deps": [f"end:{s}.{n - 1}"], "group": group,
                              "label": f"Shot {n + 1} first frame", "s": s, "n": n})
            else:
                steps.append({"key": f"start:{at}", "kind": "start", "phase": "draw", "deps": deps, "group": group,
                              "label": f"Shot {n + 1} first frame", "s": s, "n": n})
            vdeps = [f"start:{at}"]
            if shot["end"] and ends:
                edeps = [f"start:{at}"]
                if over:
                    steps.append({"key": f"endlayout:{at}", "kind": "endlayout", "phase": "draw", "deps": edeps, "group": group,
                                  "label": f"Shot {n + 1} last frame, layout by FLUX Klein", "s": s, "n": n})
                    edeps = [f"endlayout:{at}"]
                steps.append({"key": f"end:{at}", "kind": "end", "phase": "draw", "deps": edeps, "group": group,
                              "label": f"Shot {n + 1} last frame", "s": s, "n": n})
                vdeps.append(f"end:{at}")
            steps.append({"key": f"video:{at}", "kind": "video", "phase": "video", "deps": vdeps, "group": group,
                          "label": f"Shot {n + 1} video", "s": s, "n": n})
            videos.append(f"video:{at}")
    join = list(videos)
    if sounds(film):  # effects for each Shot and a bed for each part, all mixed under the picture when it is joined
        for at in [v.split(":")[1] for v in videos]:
            steps.append({"key": f"fx:{at}", "kind": "fx", "phase": "join", "deps": [f"video:{at}"], "group": "Sound",
                          "label": f"Effects, Shot {int(at.split('.')[1]) + 1} of scene {int(at.split('.')[0]) + 1}", "at": at})
            join.append(f"fx:{at}")
        for i, part in enumerate(sound_parts(film)):
            name = part_name(part)
            steps.append({"key": f"part:{name}", "kind": "part", "phase": "join", "deps": [f"video:{at}" for at in part], "group": "Sound",
                          "label": f"Join part {i + 1}"})
            steps.append({"key": f"amb:{name}", "kind": "amb", "phase": "join", "deps": [f"part:{name}"], "group": "Sound",
                          "label": f"Ambience, part {i + 1}", "at": part[0]})
            join.append(f"amb:{name}")
    steps.append({"key": "join", "kind": "join", "phase": "join", "deps": join, "group": "Film",
                  "label": "Join the Shots and mix the sound" if len(join) > len(videos) else "Join the Shots"})
    return steps


def image_of(film, key):
    """The picture a finished draw step made, as a path; a given character's picture is its Element's."""
    return str(IMAGE_DIR / film["steps"][key]["file"])


def local_url(path):
    """The page's URL for an Element's picture (served by /api/local-file)."""
    return "/api/local-file?path=" + urllib.parse.quote(str(path))


def holds(path):
    """Whether a Film uses this picture of one of the Creator's Elements. Its frames are drawn from it for as long as
    the Film exists, so the file must outlive the Element."""
    f = Path(path).resolve()
    with flock:
        used = [p for film in films.values() for p in [*film["given"].values(), *film.get("given_places", {}).values()]]
    return any(Path(p).resolve() == f for p in used)


def given_place(film, i):
    """The picture of the Creator's own saved location for place i, or None when the studio draws that place."""
    return film.get("given_places", {}).get(film["outline"]["places"][i]["name"])


def place_image(film, i):
    return given_place(film, i) or image_of(film, f"place:{i}")


def look_at(film, shot, name):
    """Which of the Film's looks this Shot shows this character in (its number), or None: the character's own picture."""
    want = ((shot or {}).get("wears") or {}).get(name)
    return next((k for k, lk in enumerate(film["outline"].get("looks") or []) if (lk["cast"], lk["name"]) == (name, want)), None)


def cast_images(film, names, shot=None):
    """The picture each character is drawn from: in a Shot that says what they wear, the picture of that look."""
    index = [c["name"] for c in film["outline"]["cast"]]
    pick = lambda n: look_at(film, shot, n)
    return [image_of(film, f"look:{pick(n)}") if pick(n) is not None else film["given"].get(n) or image_of(film, f"cast:{index.index(n)}")
            for n in names]


CLOSE = ("close-up", "extreme close-up")


def frame_quality(film):
    """How the Film's own Model draws each Shot's frames: "draft" (two thirds the size, the quick storyboard) unless
    the Film asks for "fast", the full size. A face far from the camera is a few dozen pixels at draft size, too few
    to hold who it is: in the second long Film the likeness fell off with distance."""
    return "fast" if film["settings"].get("frames") == "fast" else "draft"


def close_words(film, sc, shot):
    """The words for a close-up of one character in a Film that has a LoRA for who they are, or "": such a frame is
    drawn from the LoRA and words alone, with no picture to read. Drawn from the scene's first frame, three close-ups
    in five had the face cut off at the edge of the picture (2026-12-28); drawn this way the face is whole, in the
    middle and better lit, and the room behind it is out of focus, where a small difference does not show."""
    k = look_at(film, shot, shot["cast"][0]) if len(shot["cast"]) == 1 else None
    if k is None or shot["size"] not in CLOSE or not film["settings"].get("lora") or picture_model(film) == "flux":
        return ""
    o = film["outline"]
    return (f"{shot['size'].capitalize()} photograph. {shot['start'].rstrip(' .')}. {o['looks'][k]['spec'].rstrip(' .')}. "
            f"Behind, out of focus: {o['places'][sc['place']]['spec'].rstrip(' .')}. {sc['light']}. {o['look']}")


def look_prompt(film, look):
    """A character in one look, alone and at rest, lit evenly: what every Shot that shows the look is drawn from."""
    return (f"{look['spec'].rstrip(' .')}. One person, standing, facing the camera, arms relaxed at the sides, seen from head to "
            "knees, in front of a plain light grey wall, in even soft light. Photograph.")


def picture_model(film):
    """The image Model that draws the Film's cast and place pictures. Each Shot's frames are always FLUX Klein's: it is
    the one Model that draws from reference pictures, which is what keeps a face and a room the same in every Shot."""
    return film["settings"].get("image_model") or "flux"


def reader(model):
    """The image Model that draws a Film's Shots straight from the place's and the cast's pictures when this Model draws
    its cast and places: the Model itself if it reads pictures (flux.reads_ready), else one on this Mac that does, else
    None. FLUX Klein reads pictures in its own way, so it needs none. A reader keeps what a picture looks like, so anime
    cast and place pictures stay anime in the Shots it draws (checked on harmless pictures, 2026-12-25)."""
    from .flux import reads_ready  # flux talks to ComfyUI; a Film only asks it this
    if model == "flux":
        return None
    return next((k for k in [model] + list(models.names("image")) if reads_ready(k) and models.here(k)), None)


def reads(film):
    """Whether each Shot is drawn straight from the place's and the cast's pictures by a Model that reads them
    (reader). Then FLUX Klein lays nothing out and nothing is redrawn over a layout."""
    return reader(picture_model(film)) is not None


def redraw_strength(film):
    """How much the Film's own image Model redraws each Shot frame over FLUX Klein's layout: 0 (not at all) to 1. FLUX
    Klein draws the frame from the cast and place pictures, which is what keeps them the same in every Shot; the other
    Model then redraws that frame, so the more it changes, the more of its own drawing and the less likeness. A Model
    that reads the pictures itself (reads) needs no layout, so it redraws nothing."""
    return float(film["settings"].get("redraw") or 0) if picture_model(film) != "flux" and not reads(film) else 0.0


def continues(sc, n):
    """Whether this Shot starts on the very picture the Shot before it ends on, so that one action runs on through
    several Shots (a plan's "continues"): the one before must have an ending, and the Film's video Model must be able
    to end on a picture. Each such Shot is then filmed from one picture to the next, both drawn before any clip is made,
    which is how a change the video Model cannot make by itself (a garment coming off) is shown and not cut past."""
    shots = sc.get("shots") or []
    return bool(n and n < len(shots) and shots[n].get("continues") and shots[n - 1].get("end"))


def settled(film, sc, at):
    """The picture a moving Shot's end is drawn from (its step's key): the first frame of the run of moving Shots it is
    in, which is the last picture drawn before she began to move. Drawn each from the one before, the pictures of a
    run lost the room as soon as one of them was a close view of her face: the window and the lamp were gone from every
    picture after it, and so were her clothes (2026-12-28)."""
    s, n = (int(v) for v in at.split("."))
    while n > 0 and continues(sc, n) and sc["shots"][n - 1].get("moves"):
        n -= 1
    return f"start:{s}.{n}"


def anchor(sc, n):
    """The earlier Shot of this scene whose first frame a later Shot is drawn from, or None: the first Shot of the scene
    with the same people. Drawn from that frame, a Shot keeps what the place picture does not hold: who is on which
    side, and the things on the table. Always the scene's first such frame, never the Shot before, so a likeness is one
    copy from the cast pictures and does not wear away down the scene."""
    shots = sc.get("shots") or []
    cast = set(shots[n]["cast"]) if n < len(shots) else set()
    # the same people, or more: a Shot of one person in a two-person scene is drawn from the frame that has both. Drawn
    # afresh from the place and that one person, with a caption that names the other, it showed the one person twice
    # (a real run, 2026-12-25)
    # and in the same look: a frame drawn from one where she is dressed would dress her again
    return next((m for m in range(n) if cast and cast <= set(shots[m]["cast"]) and shots[m].get("wears") == shots[n].get("wears")), None)


def reads_step(film, sc, shot, kind, at):
    """The words and the pictures for one Shot frame drawn by a Model that reads pictures: (prompt, pictures, read_as).
    The Model takes a place and one person at a time, so a Shot with two characters is drawn in two passes: its
    "layout" step puts the first into the place, alone, and its first frame then adds the second beside them.
    A third character and beyond are drawn from their descriptions alone. The last frame is the first one, changed."""
    o, cast = film["outline"], cast_of(film, shot["cast"])
    pictures = cast_images(film, shot["cast"], shot)
    place = place_image(film, sc["place"])
    # a reader that is not the Film's own Model is told the look to keep: the pictures show it, the words confirm it
    draws = (models.MODELS.get(picture_model(film), {}).get("can") or {}).get("draws")
    kept = f" Drawn as {draws} illustration, in the same style as the pictures." if draws == "anime" else ""
    told = f"{specs(cast)} {sc['light']}. {o['look']}{kept}"
    if kind == "end" and shot.get("moves"):  # she ends somewhere else in the frame: the room and the camera stay, her pose does not
        return (f"The same room as the picture, seen from exactly the same fixed camera: the same walls, furniture, things and light, "
                f"each where it is in the picture. The same people in the same clothes, a few seconds later, now in a new position: "
                f"{shot['end']} {specs(cast)}{kept}", [image_of(film, settled(film, sc, at))], "person")
    if kind == "end":
        return (f"The same picture a few seconds later, with the same people, place, framing and light. Nothing new appears and nothing is "
                f"copied: a thing that is picked up or moved is no longer where it was. Only this has changed: "
                f"{shot['end']} {specs(cast)}{kept}", [image_of(film, f"start:{at}")], "same")
    if not cast:
        return f"{shot['size'].capitalize()} shot of this place. {shot['start']} {told}", [place], "same"
    first_of = anchor(sc, int(at.split(".")[1]))
    if kind == "start" and first_of is not None:  # a later Shot of the scene: the same room, sides and things, seen anew
        fewer = set(shot["cast"]) < set(sc["shots"][first_of]["cast"])
        only = f" This shot shows only {' and '.join(shot['cast'])}, once: no one else is in the frame." if fewer else ""
        return (f"{shot['size'].capitalize()} shot of the same scene as the picture: the same place, the same people in the same "
                f"clothes, each on the same side as in the picture, and the same things where they are.{only} {shot['start']} {told}",
                [image_of(film, f"start:{at.split('.')[0]}.{first_of}")], "person")
    if kind == "start" and len(cast) > 1:  # the proven use: a picture kept as it is, and one person placed into it
        first, second = cast[0], cast[1]
        return (f"Keep the first picture as it is: the place, the framing, the light, and {first['name']}, who is already in it "
                f"and stays the same person in the same clothes. Add one more person beside them: {second['name']}, the person "
                f"in the second picture, with that person's face, hair, body and clothes. There are exactly two people. "
                f"{shot['start']} {second['name']}: {second['spec']}{kept}", [image_of(film, f"layout:{at}"), pictures[1]], "person")
    first = cast[0]
    if kind == "layout":  # one person only: told of the other, the Model draws both from this one picture
        return (f"{shot['size'].capitalize()} shot. The place is the one in the first picture. {first['name']} is the person in the "
                f"second picture, with that person's face, hair, body and clothes, standing to one side of the frame and turned "
                f"toward the empty other side. {first['name']} is alone: no one else is in the picture. {first['name']}: "
                f"{first['spec']} {sc['light']}. {o['look']}", [place, pictures[0]], "person")
    return (f"{shot['size'].capitalize()} shot. The place is the one in the first picture. {first['name']} is the person in the second "
            f"picture, with that person's face, hair, body and clothes. {shot['start']} {told}", [place, pictures[0]], "person")


def over_prompt(film, sc, shot, caption):
    """A Shot frame in words alone, for the Model that redraws it: it sees no reference pictures."""
    o, cast = film["outline"], cast_of(film, shot["cast"])
    return (f"{shot['size'].capitalize()} shot. {caption} {specs(cast)} The place is {o['places'][sc['place']]['name']}: "
            f"{o['places'][sc['place']]['spec']} {sc['light']}. {o['look']}")


def queue_step(film, st, workflow):
    """Queue the Job that makes one step."""
    o, set_ = film["outline"], film["settings"]
    ref = {"id": film["id"], "key": st["key"]}
    kind = st["kind"]

    def image(prompt, refs, size, quality, model="flux", over=None, strength=None, likeness=(), reads=None, read_as=None):
        params = {"prompt": prompt, "size": size, "quality": quality, "model": model, "seed": -1, "refs": refs, "film": ref}
        # the Film's pictures are made where the Film says, except one whose Model the rented machine does not have
        # (a prop's layout by FLUX Klein, when only the Film's own Models were put there): that one is drawn here.
        # The first long Film sent there stopped at such a picture (2026-12-27)
        if set_.get("place") and (set_["place"] != places.RENTED or places.has("image", params)):
            params["place"] = set_["place"]
        if reads:
            params.update(reads=list(reads), read_as=read_as)
        if over:  # likeness: the cast's pictures, which a Model that can follow pictures is held to (flux.likeness_ready)
            params.update(over=over, strength=strength or (st.get("s") is not None and o["scenes"][st["s"]]["shots"][st["n"]].get("redraw"))
                          or redraw_strength(film), likeness=list(likeness))
        if model != "flux" and set_.get("lora"):  # the Film's own LoRA (who a character is), on every picture its Model draws
            params.update(lora=set_["lora"], lora_strength=set_.get("lora_strength") or 1.0)
        changes = []
        if model != "flux":  # the same check as a single image (POST /api/image)
            params, changes = models.admit("image", params)
        return enqueue("image", params, -1, run={"prompt": prompt, "refs": refs}, workflow=workflow, changes=changes)

    if kind == "castlayout" or (kind == "cast" and picture_model(film) == "flux"):
        return image(cast_prompt(film, o["cast"][st["i"]]), [], "3:4", "fast")
    if kind == "look":
        return image(look_prompt(film, o["looks"][st["i"]]), [], "3:4", "fast", picture_model(film))
    if kind == "cast":
        return image(cast_prompt(film, o["cast"][st["i"]]), [], "3:4", "fast", picture_model(film),
                     image_of(film, f"castlayout:{st['i']}"), CAST_REDRAW)
    if kind == "place":
        scene = next(sc for sc in o["scenes"] if sc["place"] == st["i"])
        return image(place_prompt(film, o["places"][st["i"]], scene["light"]), [], set_["size"], "fast", picture_model(film))
    if kind in ("fx", "amb"):  # a layer of the Film's sound: a step towards the mix, not a video to show
        s_, n_ = (int(v) for v in st["at"].split("."))
        told = heard(o["scenes"][s_]["shots"][n_]) if kind == "fx" else ambience(film, o["scenes"][s_])
        source = film["steps"][st["deps"][0]]["job"]
        return enqueue("sound", dict(sound.sound_params(source, plain_names(told), said=told), film=dict(ref, silent=True)), -1, workflow=workflow)
    if kind == "part":
        files = [str(VIDEO_DIR / film["steps"][k]["file"]) for k in st["deps"]]
        return enqueue("assemble", {"prompt": f"Film: {film['name']}, {st['label'].lower()}", "files": files, "shots": [film["steps"][k]["job"] for k in st["deps"]], "size": set_["size"],
                                    "res": set_["res"], "fps": set_["fps"], "seconds": "auto", "film": dict(ref, silent=True)}, -1,
                       workflow=workflow, note={"film_id": film["id"]})
    if kind == "join":
        keyed = lambda prefix: [str(VIDEO_DIR / film["steps"][k]["file"]) for k in st["deps"] if k.startswith(prefix)]
        files, layers = keyed("video:"), {"fx": keyed("fx:"), "ambience": keyed("amb:")}
        params = {**({"trim_tail": float(set_["trim"])} if set_.get("trim") else {}), **({"speed": float(set_["speed"])} if set_.get("speed") else {}),
                  "prompt": f"Film: {film['name']}", "files": files,
                  "shots": [film["steps"][k]["job"] for k in st["deps"] if k.startswith("video:")], "size": set_["size"],
                  "res": set_["res"], "fps": set_["fps"], "seconds": "auto", "film": ref}
        if layers["fx"] or layers["ambience"]:
            params["layers"] = layers
        return enqueue("assemble", params, -1, workflow=workflow, note={"film_id": film["id"]})
    sc = o["scenes"][st["s"]]
    shot = sc["shots"][st["n"]]
    at = f"{st['s']}.{st['n']}"
    if kind == "start" and close_words(film, sc, shot):
        return image(close_words(film, sc, shot), [], set_["size"], frame_quality(film), picture_model(film))
    if reads(film) and kind in ("layout", "start", "end"):  # the Film's own Model draws the frame from the pictures themselves
        prompt, pictures, read_as = reads_step(film, sc, shot, kind, at)
        return image(prompt, [], set_["size"], frame_quality(film), reader(picture_model(film)), reads=pictures, read_as=read_as)
    over = redraw_strength(film) > 0  # then FLUX Klein's frame is the layout, and the Film's own Model redraws it
    if kind == ("layout" if over else "start"):
        return image(start_prompt(film, sc, shot), cast_images(film, shot["cast"], shot) + [place_image(film, sc["place"])],
                     set_["size"], "draft")
    if kind == ("endlayout" if over else "end"):
        return image(end_prompt(film, sc, shot), [image_of(film, f"start:{at}")] + cast_images(film, shot["cast"], shot),
                     set_["size"], "draft")
    if kind == "start":
        return image(over_prompt(film, sc, shot, shot["start"]), [], set_["size"], "fast", picture_model(film), image_of(film, f"layout:{at}"),
                     likeness=cast_images(film, shot["cast"], shot))
    if kind == "end":
        return image(over_prompt(film, sc, shot, shot["end"]), [], set_["size"], "fast", picture_model(film), image_of(film, f"endlayout:{at}"),
                     likeness=cast_images(film, shot["cast"], shot))
    if kind == "video" and spoken(film, shot):  # a line: the talking Model, shown this Shot's first frame as its look
        prompt = talk_prompt(film, shot)
        params = {"prompt": prompt, "size": set_["size"], "res": set_["res"], "fps": 24, "quality": set_["quality"],
                  "seconds": str(talk_seconds(shot)), "model": TALK_MODEL, "seed": -1, "image": None, "end_image": None,
                  "look_image": image_of(film, f"start:{at}"), "beats": [], "film": ref}
        # on the rented machine with the rest of the Film, when that machine has the talking Model; else here
        if set_.get("place") and (set_["place"] != places.RENTED or places.has("video", params)):
            params["place"] = set_["place"]
        params, changes = models.admit("video", params)
        return enqueue("video", params, -1, run={"prompt": prompt, "guides": [params["look_image"]]}, workflow=workflow, changes=changes)
    if kind == "video":
        prompt = video_prompt(film, shot)
        each, beats = shot_parts(film, shot)
        ending = image_of(film, f"end:{at}") if shot["end"] and takes_end(film) else None
        if beats:  # the exact ending belongs to the last action
            beats[-1]["end_image"], ending = ending, None
        params = {"prompt": prompt, "size": set_["size"], "res": set_["res"], "fps": set_["fps"], "quality": set_["quality"],
                  "seconds": f"{each:g}", "model": set_["video_model"], "seed": -1, "image": image_of(film, f"start:{at}"),
                  "end_image": ending, "look_image": None, "beats": beats, "film": ref,
                  **({"place": set_["place"]} if set_.get("place") else {})}
        params, changes = models.admit("video", params)  # the same check as a single video (POST /api/video)
        return enqueue("video", params, -1, run={"prompt": prompt, "guides": []}, workflow=workflow, changes=changes)


# ---------------------------------------------------------------- driving a Film

def live(film, key):
    j = jobs.get((film["steps"].get(key) or {}).get("job"))
    return bool(j and j["status"] in ("queued", "running"))


def done(film, key):
    return bool((film["steps"].get(key) or {}).get("file"))


def stop_with(film, status, error=""):
    """End the Film's run with a status and its reason (call with flock held). A Film that failed gives the queue back:
    its Jobs still waiting are dropped. One already running is left to finish, and its result is kept for Resume. (A
    Stop by the Creator cancels the Film's Jobs, the running one too: stop().)"""
    film.update(status=status, error=error, updated=time.time())
    if status == "failed":
        for st in film["steps"].values():
            if not st.get("file") and drop_waiting(st.get("job")):
                st["tries"] = max(0, st["tries"] - 1)  # dropped, not failed: Resume may try it again


# What a Film's later steps will ask of the rented machines, in seconds, before they are queued: a Film queues a step
# only when what it waits on is done, so the queue alone shows a storyboard as a few short pictures and the machines
# for its clips were started late. Rough figures from the first night on an A100, good enough to count machines by.
FAR_PICTURE = 25  # seconds for one picture
FAR_CLIP = {"320p": 8, "480p": 15, "720p": 35}  # seconds for each second of clip


def far_work_coming():
    """Seconds of work for the rented machines in the Films that are being made there, not queued yet."""
    total = 0.0
    with flock:
        mine = [f for f in films.values() if f["status"] in ACTIVE and f.get("outline") and f["settings"].get("place") == places.RENTED]
        for film in mine:
            go = film["approved"] or film["settings"]["auto"]
            for st in step_list(film):
                if done(film, st["key"]) or live(film, st["key"]):
                    continue
                if st["phase"] == "draw":
                    total += FAR_PICTURE
                elif st["kind"] == "video" and go:
                    shot = film["outline"]["scenes"][st["s"]]["shots"][st["n"]]
                    total += shot["seconds"] * FAR_CLIP.get(film["settings"].get("res"), FAR_CLIP["480p"])
    return total


places.coming.append(far_work_coming)


def advance(film):
    """Queue whatever the Film can do next, and set its status. Safe to call at any time, any number of times. A fault
    in the Film itself stops that Film with the reason; it never reaches the queue's worker."""
    try:
        advance_steps(film)
    except Refused as e:  # a step the studio will not queue (models.admit): its own sentence is the reason
        with flock:
            stop_with(film, "failed", str(e.detail)[:600])
        save_films()
    except Exception as e:  # noqa: BLE001 - shown on the Film
        with flock:
            stop_with(film, "failed", f"The Film could not go on: {e!r}"[:600])
        save_films()


KEPT_TAKE = "That Shot could not be made longer, so it keeps the video it had."


def keep_takes(film):
    """A Shot whose longer take never finished (it failed, was cancelled, or the studio restarted under it) gets the
    video it had back (call with flock held)."""
    for key, st in film["steps"].items():
        if st.get("was") and not st.get("file") and not live(film, key):
            if (jobs.get(st.get("job")) or {}).get("status") != "cancelled":  # it failed, or was lost in a restart
                film["note"] = KEPT_TAKE
            st.update(st.pop("was"))


def advance_steps(film):
    with flock:
        keep_takes(film)
        if film["status"] not in ACTIVE + ("review",):
            return
        if not film["outline"]:
            if not live(film, "outline"):
                st = film["steps"].setdefault("outline", {"tries": 0})
                if st["tries"] >= MAX_TRIES:
                    stop_with(film, "failed", st.get("error") or "The Outline could not be written.")
                else:
                    st["tries"] += 1
                    st["job"] = enqueue("outline", {"prompt": film["prompt"], "seconds": film["settings"]["seconds"],
                                                    "size": film["settings"]["size"],
                                                    "video_model": film["settings"]["video_model"],
                                                    **({"speech": True} if speaks(film) else {}),
                                                    "film": {"id": film["id"], "key": "outline"}}, -1, front=True,
                                        workflow={"id": film["id"], "name": f"Film: {film['name']}", "step": "Outline",
                                                  "group": "Outline", "total": 1})["id"]
            save_films()
            return
        steps = step_list(film)
        go = film["approved"] or film["settings"]["auto"]
        plan = [{"step": "Outline", "group": "Outline"}] + [{"step": s["label"], "group": s["group"]} for s in steps]
        base = {"id": film["id"], "name": f"Film: {film['name']}", "total": len(plan)}
        if len(plan) <= PLAN_LIMIT:
            base["plan"] = plan
        busy = {phase: sum(live(film, s["key"]) for s in steps if (s["phase"] == "draw") == (phase == "draw")) for phase in ("draw", "other")}
        for s in steps:
            lane = "draw" if s["phase"] == "draw" else "other"
            if film["status"] == "failed":
                break
            if busy[lane] >= (MAX_DRAWING if lane == "draw" else MAX_LIVE):
                continue
            if done(film, s["key"]) or live(film, s["key"]) or (s["phase"] != "draw" and not go):
                continue
            if not all(done(film, d) for d in s["deps"]):
                continue
            st = film["steps"].setdefault(s["key"], {"tries": 0})
            if st["tries"] >= MAX_TRIES and s["kind"] in ("fx", "amb"):  # the Film is made; only its sound is not
                film.update(sound_failed=True, note=f"The Film is finished, without sound: {st.get('error', '')}"[:600])
                break
            if st["tries"] >= MAX_TRIES:
                stop_with(film, "failed", f"{s['group']}, {s['label']} failed {MAX_TRIES} times: {st.get('error', '')}"[:600])
                break
            if s["kind"] == "same":  # the very picture the Shot before ends on
                st.update(tries=1, job=film["steps"][s["deps"][0]].get("job"), file=film["steps"][s["deps"][0]]["file"])
                continue
            st["tries"] += 1
            st["job"] = library.filed(queue_step(film, s, dict(base, step=s["label"], group=s["group"])), film.get("collections"))["id"]
            busy[lane] += 1
        if film["status"] != "failed":
            drawn = all(done(film, s["key"]) for s in steps if s["phase"] == "draw")
            if done(film, last_step(film)):
                film.update(status="done", video=film["steps"][last_step(film)]["file"])
            elif drawn and not go:
                film["status"] = "review"
            else:
                film["status"] = "rendering" if drawn else "drawing"
        film["updated"] = time.time()
        save_films()


FROZEN_SHARE = 0.5  # a Shot whose picture stands still for this share of its length did not do its action


def shot_trouble(film, key, file):
    """Why a Shot's finished video should not go into the Film unremarked, as a sentence, or "". Today: most of it is
    one held picture. Measured with ffmpeg only, no model."""
    s, n = (int(x) for x in key.split(":")[1].split("."))
    seconds = film["outline"]["scenes"][s]["shots"][n]["seconds"]
    freeze = media.freeze_check(VIDEO_DIR / file)
    if freeze and freeze["longest"] >= FROZEN_SHARE * seconds:
        return f"The picture stands still for {freeze['longest']:g} of this Shot's {seconds} seconds."
    return ""


@on_ended
def job_ended(job):
    """A Film's Job finished, failed or was cancelled: record it on its step and move the Film on. A Shot whose video
    comes out standing still is taken again once by itself; if the second take does too, the Film goes on and the
    Storyboard says so."""
    ref = job["params"].get("film") or {}
    film = films.get(ref.get("id"))
    if not film:
        return
    is_take = job["status"] == "done" and ref.get("key", "").startswith("video:") and job["type"] != "extend" and film.get("outline")
    trouble = shot_trouble(film, ref["key"], job["result"]["file"]) if is_take else ""  # ffmpeg, so before the lock
    with flock:
        st = film["steps"].get(ref["key"])
        if not st or st.get("job") != job["id"]:
            return  # an older try of this step
        if job["status"] == "done":
            if ref["key"] == "outline":
                film["outline"] = job["result"]["outline"]
                if not takes_end(film):  # the planner may ask for exact endings; this Model cannot make them
                    for sc in film["outline"]["scenes"]:
                        for shot in sc["shots"]:
                            shot["end"] = ""
                film["brief"] = job["result"].get("brief")
                for key in ("seconds", "size"):  # what the Creator left open is now decided
                    film["settings"][key] = job["result"].get(key) or film["settings"][key]
                film["name"] = film["name"] or film["outline"]["title"]
                if film["status"] == "planning":  # a Film stopped meanwhile stays stopped, with its Outline kept
                    film["status"] = "script" if waits_at_script(film) else "drawing"
                st["file"] = "outline"
            else:
                st["file"] = job["result"]["file"]
                if is_take:
                    seen = film.setdefault("checks", {}).get(ref["key"], {})
                    if trouble and not seen.get("retaken") and film["status"] in ACTIVE:
                        film["checks"][ref["key"]] = {"retaken": True, "flag": ""}
                        film["steps"].pop(ref["key"])  # advance() takes it again, with a new seed
                    else:
                        film["checks"][ref["key"]] = {"retaken": bool(seen.get("retaken")), "flag": trouble}
                if st.pop("was", None) and job["type"] == "extend":  # a Shot made longer: the lengths follow
                    s, n = (int(x) for x in ref["key"].split(":")[1].split("."))
                    film["outline"]["scenes"][s]["shots"][n]["seconds"] += job["params"]["extend_seconds"]
                    total_seconds(film, s)
        elif st.get("was"):  # a longer take that failed or was cancelled: the Shot keeps the video it had
            keep_takes(film)
        elif job["status"] == "cancelled":
            if film["status"] in ACTIVE + ("review",):
                stop_with(film, "stopped", "Stopped: one of its Jobs was cancelled.")
            st["tries"] = max(0, st["tries"] - 1)  # a cancel is not a failed try
        else:
            st["error"] = (job.get("error") or "")[:400]
    save_films()
    advance(film)


def check_start(prompt, settings):
    """Refuse a Film that cannot be made, before anything is queued: no idea, a length the studio does not make, a
    video Model that cannot open a Shot on a picture or make this size, a word that Model is not given, an image Model
    for the cast and places that the studio does not have, or the planner or FLUX Klein not being installed."""
    if not prompt.strip():
        raise Refused(400, "Describe the film.")
    seconds = settings.get("seconds")
    if seconds is not None and not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise Refused(400, f"A Film is from {MIN_SECONDS} seconds to {MAX_SECONDS // 3600} hours long.")
    model = settings.get("video_model")
    can = models.can("video", model)  # an unknown Model is refused here
    if not can["start"]:  # every Shot of a Film opens on its Storyboard frame
        makes = "a prompt and a reference picture" if can["look"] else "a prompt"
        raise Refused(400, f"{models.MODELS[model]['name']} makes clips from {makes}, not from a start frame, so it cannot make a "
                           "Film, which starts every Shot from a picture.")
    check_video_settings(dict(settings, seconds=str(MIN_SECONDS), size=settings.get("size") or "16:9", model=model))
    # The Model is asked now about a clip like the Film's Shots (a start frame, this size) and about the Creator's own
    # words; each Shot's video is asked again when it is queued, with the prompt the planner wrote for it (queue_step).
    models.admit("video", {"model": model, "res": settings.get("res"), "seconds": str(MIN_SECONDS), "image": "storyboard",
                           "prompt": prompt, **({"place": settings["place"]} if settings.get("place") else {})})
    models.require("outline")  # a Film is planned by the planner and drawn by FLUX Klein: said now, not hours in
    models.require("image")
    if (settings.get("image_model") or "flux") != "flux":  # the Model for the cast and place pictures: known, here, and given these words
        models.admit("image", {"model": settings["image_model"], "prompt": prompt, "quality": "fast"})
    if not 0 <= float(settings.get("redraw") or 0) <= 0.9:
        raise Refused(400, "Redraw is from 0 (not at all) to 0.9.")
    if settings.get("speech"):  # its speaking Shots are filmed by the talking Model: known, here, and given these words
        models.admit("video", {"model": TALK_MODEL, "res": settings.get("res"), "seconds": str(TALK_SECONDS[0]), "look_image": "storyboard",
                               "prompt": prompt})
        models.require("video", {"model": TALK_MODEL})
    if settings.get("place") and queue_.check_place:  # a Film's clips are what is asked to run there: can they
        queue_.check_place("video", {"place": settings["place"], "model": model})


def create(prompt, settings, name="", collections=None, plan=None):
    """Start a Film: its Outline is written first, at the front of the queue. Refuses a Film that cannot be made
    (check_start). plan: the Outline, written by the Creator (outline.given_plan); nothing is planned then."""
    check_start(prompt, settings)
    given = [e["name"] for e in mentioned(prompt) if e["kind"] in ("character", "prop")]
    written = given_plan(plan, given) if plan else None
    now = time.time()
    film = {"id": uuid.uuid4().hex, "name": name.strip()[:120], "prompt": prompt.strip(), "created": now, "updated": now,
            "status": "planning", "error": "", "settings": settings, "approved": False, "outline": None, "brief": None,
            "given": {e["name"]: e["image"] for e in mentioned(prompt) if e["kind"] in ("character", "prop")},
            "given_places": {e["name"]: e["image"] for e in mentioned(prompt) if e["kind"] == "location"}, "steps": {}, "video": None,
            "collections": library.collection_names(collections or [])}  # every Generation the Film makes is filed in them
    if written:
        if not takes_end(film):
            for sc in written["scenes"]:
                for shot in sc["shots"]:
                    shot["end"] = ""
        film.update(outline=written, name=film["name"] or written["title"], status="script" if waits_at_script(film) else "drawing")
        film["settings"]["seconds"] = sum(sc["seconds"] for sc in written["scenes"])
        film["steps"]["outline"] = {"tries": 1, "job": None, "file": "outline"}
    with flock:
        films[film["id"]] = film
    advance(film)
    return film


def waits_at_script(film):
    """Whether a Film with its Outline written waits for the Creator to read and approve it before any picture is
    drawn (its "script" setting, until they approve)."""
    return bool(film["settings"].get("script")) and not film.get("script_ok")


SCRIPT_TEXT = 600  # the longest a description or caption can be, as for a frame redrawn from new words


def edit_script(film, cast=(), places=(), shots=()):
    """Change the words of a Film that waits at its script, before anything is drawn from them: a character's or a
    place's description (cast, places: [{"index", "spec"}]) and what a Shot's first frame shows, what happens in it and
    what its last frame shows (shots: [{"scene", "shot", "start", "action", "end"}], each optional). A character or
    place that is one of the Creator's Elements has its picture, so no words to change."""
    def said(text, what, needed=True):
        text = (text or "").strip()[:SCRIPT_TEXT]
        if needed and not text:
            raise Refused(400, f"{what} cannot be empty.")
        return text

    with flock:
        if film["status"] != "script":
            raise Refused(400, "The script can be changed only while the Film waits for you to approve it. After that, change a Shot or redraw a picture in the Storyboard.")
        o = film["outline"]
        for kind, items, parts in (("character", cast, o["cast"]), ("place", places, o["places"])):
            for item in items:
                if not 0 <= item["index"] < len(parts):
                    raise Refused(400, f"This Film has no such {kind}.")
                part = parts[item["index"]]
                if (kind == "character" and part["name"] in film["given"]) or (kind == "place" and given_place(film, item["index"])):
                    raise Refused(400, f"{part['name']} is one of your saved Elements, so its picture is yours. Change it under Elements.")
                part["spec"] = said(item.get("spec"), f"The description of {part['name']}")
        for item in shots:
            shot = shot_at(film, item["scene"], item["shot"])
            if item.get("start") is not None:
                shot["start"] = said(item["start"], "What the first frame shows")
            if item.get("action") is not None:
                shot["action"] = said(item["action"], "What happens in the Shot")
            if item.get("end") is not None:
                shot["end"] = said(item["end"], "", needed=False) if takes_end(film) else ""
            if item.get("then") is not None and chains(film["settings"]["video_model"]):  # what follows in the same camera setup
                more = [said(x, "What happens next in the Shot") for x in item["then"]][:CHAIN_ACTIONS - 1]
                low, high = SHOT_MIN * (1 + len(more)), SHOT_MAX * (1 + len(more))
                shot["then"], shot["seconds"] = more, min(high, max(low, shot["seconds"]))
                if not more:
                    shot.pop("then")
                total_seconds(film, item["scene"])
        film["updated"] = time.time()
    save_films()


def approve_script(film):
    """The Creator approved the script: the cast, the places and the Storyboard are drawn from it."""
    with flock:
        if film["status"] != "script":
            raise Refused(400, "This Film is not waiting at its script.")
        film.update(script_ok=True, status="drawing")
    advance(film)


def approve(film):
    """The Creator approved the Storyboard: the Shots' videos render, then the Film is joined."""
    with flock:
        if not film["outline"]:
            raise Refused(400, "The Film has no Storyboard yet.")
        if film["status"] == "script":
            raise Refused(400, "Approve the script first: the Storyboard is drawn from it.")
        if film["status"] in ("stopped", "failed"):
            raise Refused(400, "Resume the Film first.")
        film["approved"] = True
    advance(film)


def resume(film):
    """Carry on a stopped or failed Film: every unfinished step may be tried again."""
    with flock:
        for st in film["steps"].values():
            if not st.get("file"):
                st["tries"] = 0
        film.update(status=("script" if waits_at_script(film) else "drawing") if film["outline"] else "planning", error="")
    advance(film)


def cancel_jobs(ids):
    """Cancel a Film's own Jobs: a waiting one at once, the running one as soon as its runner stops. Outside flock: each
    cancelled Job comes back through job_ended."""
    for jid in ids:
        if jid in jobs:
            cancel(jobs[jid])


def stop(film):
    """Stop a Film where it is, and cancel its Jobs still queued or running. What it has made so far is kept."""
    with flock:
        ids = [st["job"] for key, st in film["steps"].items() if live(film, key)]
        if film["status"] in ACTIVE + ("review", "script"):
            stop_with(film, "stopped", "Stopped by the Creator.")
    save_films()
    cancel_jobs(ids)


def delete(film):
    """Delete a Film: its record goes, and it stops being driven. What it made (cast and place pictures, Storyboard
    frames, videos, the joined film) stays in the Library as ordinary Generations. Its Jobs still queued or running are
    cancelled."""
    with flock:
        ids = [st["job"] for key, st in film["steps"].items() if live(film, key)]
        films.pop(film["id"], None)
    save_films()
    cancel_jobs(ids)


def shot_at(film, s, n):
    """One Shot of the Film's Outline, by scene and Shot number (call with flock held)."""
    o = film["outline"]
    if not o or not (0 <= s < len(o["scenes"])) or not (0 <= n < len(o["scenes"][s]["shots"])):
        raise Refused(404, "That Shot is not in this Film.")
    return o["scenes"][s]["shots"][n]


def make_again(film, keys):
    """Forget these steps so advance() makes them again, and set the Film going (call with flock held). Refused while
    one of them is being made."""
    keys = list(keys)
    for k in [k for k in keys if k.startswith("video:")]:  # a remade Shot's own effects, and the bed of the part it is in
        at = k.split(":")[1]
        keys += [p for p in film["steps"] if p not in keys and (p == f"fx:{at}" or (p.startswith(("part:", "amb:")) and in_part(p, at)))]
    film.pop("sound_failed", None)
    if any(live(film, k) for k in keys):
        raise Refused(409, "That part of the Film is being made right now. Try again when it finishes.")
    for k in keys:
        film["steps"].pop(k, None)
        film.get("checks", {}).pop(k, None)  # what was found wrong with the old video says nothing about the new one
    film.update(video=None, error="", status="drawing")


def redraw(film, s, n, which, caption=None, strength=None, keep_layout=False):
    """Draw one Storyboard frame again, optionally from a new caption. What was made from it (the Shot's last frame,
    its video, the joined Film) is made again too. An empty caption for the last frame takes that frame away.
    strength: how much the Film's own image Model redraws this Shot from now on. keep_layout: only that Model's redraw
    is made again, over the layout the frame has; the words must then stay as they are, since the layout shows them."""
    with flock:
        shot = shot_at(film, s, n)
        redraws = redraw_strength(film) > 0
        if strength is not None:
            if not redraws:
                raise Refused(400, "This Film's pictures are all FLUX Klein's, so there is no redraw to set. Choose a style when you make a Film.")
            if not 0.2 <= float(strength) <= 0.9:
                raise Refused(400, "Redraw is from 0.2 (a light touch) to 0.9 (nearly a new picture).")
        layout = f"{'layout' if which == 'start' else 'endlayout'}:{s}.{n}"
        if keep_layout:
            if not redraws or not done(film, layout):
                raise Refused(400, "This frame has no layout to keep. Redraw it without keeping the layout.")
            if caption is not None and caption.strip() != shot[which]:
                raise Refused(400, "New words need a new layout. Redraw it without keeping the layout.")
        if which not in ("start", "end"):
            raise Refused(400, "Redraw the start or the end frame.")
        new = shot[which] if caption is None else caption.strip()[:600]
        if which == "start" and not new:
            raise Refused(400, "The first frame needs a caption.")
        if which == "end" and new and not takes_end(film):
            name = models.MODELS[film["settings"]["video_model"]]["name"]
            raise Refused(400, f"{name} does not take an end frame, so a Shot made with it cannot be given an ending.")
        if which == "end" and not new and not shot["end"]:
            raise Refused(400, "This Shot has no last frame. Give it a caption to add one.")
        at = f"{s}.{n}"
        keys = ([f"layout:{at}", f"start:{at}"] if which == "start" else []) + [f"endlayout:{at}", f"end:{at}", f"video:{at}", "join"]
        if which == "start" and reads(film):  # the scene's later Shots drawn from this frame (anchor) follow it
            scene = film["outline"]["scenes"][s]
            for m in range(n + 1, len(scene["shots"])):
                if anchor(scene, m) == n:
                    keys += [f"start:{s}.{m}", f"end:{s}.{m}", f"video:{s}.{m}"]
        if keep_layout:  # the first frame's redraw changes the last frame's layout too, which is drawn from it
            keys.remove(layout)
        make_again(film, keys)
        shot[which] = new
        if strength is not None:
            shot["redraw"] = float(strength)
    advance(film)


def redraw_part(film, kind, i, spec=None, shots=True):
    """Draw a character's or a place's picture again, optionally from a new description. With shots, every Shot that
    shows it is drawn again too (its frames, its video, the joined Film): they were drawn from the old picture."""
    with flock:
        o = film["outline"]
        if kind not in ("cast", "place") or not o:
            raise Refused(400, "Redraw a character or a place of a Film that has its Storyboard.")
        parts = o["cast"] if kind == "cast" else o["places"]
        if not 0 <= i < len(parts):
            raise Refused(404, "That is not in this Film.")
        part = parts[i]
        if (kind == "cast" and part["name"] in film["given"]) or (kind == "place" and given_place(film, i)):
            raise Refused(400, f"{part['name']} is one of your saved Elements, so its picture is yours. Change it under Elements.")
        new = part["spec"] if spec is None else spec.strip()[:600]
        if not new:
            raise Refused(400, "Describe it.")
        keys = [f"castlayout:{i}", f"cast:{i}"] if kind == "cast" else [f"place:{i}"]
        if shots:
            for s, sc in enumerate(o["scenes"]):
                for n, shot in enumerate(sc["shots"]):
                    if (kind == "cast" and part["name"] in shot["cast"]) or (kind == "place" and sc["place"] == i):
                        at = f"{s}.{n}"
                        keys += [f"layout:{at}", f"start:{at}", f"endlayout:{at}", f"end:{at}", f"video:{at}"]
            keys.append("join")
        make_again(film, keys)
        part["spec"] = new
    advance(film)


def total_seconds(film, s):
    """After a Shot's length changed: its Scene's length and the Film's follow (call with flock held)."""
    scenes = film["outline"]["scenes"]
    scenes[s]["seconds"] = sum(x["seconds"] for x in scenes[s]["shots"])
    film["settings"]["seconds"] = sum(sc["seconds"] for sc in scenes)


def shot_seconds(film):
    """[shortest, longest] a Shot of this Film may be. A Shot of a story holds one action best at SHOT_MIN to SHOT_MAX
    seconds; a Film that is one Shot may be as long as its video Model's longest clip, and no shorter than a Film."""
    longest = models.can("video", film["settings"]["video_model"])["max_seconds"]
    if film["outline"] and sum(len(sc["shots"]) for sc in film["outline"]["scenes"]) == 1:
        return [max(SHOT_MIN, MIN_SECONDS), longest]
    return [SHOT_MIN, min(SHOT_MAX, longest)]


def revise(film, s, n, action=None, camera=None, seconds=None):
    """Change what happens in one Shot, its camera move or its length. Its frames stay; its video and the joined Film
    are made again. Before the Storyboard is approved this costs nothing, and a change that changes nothing does nothing."""
    with flock:
        shot = shot_at(film, s, n)
        if action is None and camera is None and seconds is None:
            raise Refused(400, "Say what to change: the action, the camera move or the length.")
        if action is not None and not action.strip():
            raise Refused(400, "Say what happens in the Shot.")
        if camera is not None and camera not in CAMERA_WORDS:
            raise Refused(400, f"The camera move is one of: {', '.join(CAMERA_WORDS)}.")
        low, high = shot_seconds(film)
        if chains(film["settings"]["video_model"]):  # each of its actions gets the Shot's range
            low, high = low * len(actions(shot)), high * len(actions(shot))
        high = max(high, shot["seconds"])  # a Shot that was made longer may keep its length
        if seconds is not None and not low <= seconds <= high:
            raise Refused(400, f"A Shot of this Film is from {low} to {high} seconds long.")
        asked = {"action": action.strip()[:400] if action is not None else None, "camera": camera, "seconds": seconds}
        change = {k: v for k, v in asked.items() if v is not None and v != shot[k]}
        if not change:
            return
        make_again(film, [f"video:{s}.{n}", "join"])
        shot.update(change)
        total_seconds(film, s)
    advance(film)


LENGTH_INSTEAD = " Change the Shot's length instead: its video is then made again."


def cannot_extend(film, s, n):
    """Why this Shot cannot be made longer from its last moment, as a sentence, or None when it can (call with flock
    held). The Film's own reasons come first: it has no video yet, another Model than LTX-2.5 made it, or it is already
    as long as its Model's longest clip. Whether the video itself can be extended is extend.py's answer."""
    st = film["steps"].get(f"video:{s}.{n}") or {}
    if st.get("was"):
        return "That Shot is being made longer right now. Try again when it finishes."
    if not st.get("file"):
        return "This Shot has no video yet."
    model = models.MODELS[film["settings"]["video_model"]]
    if film["settings"]["video_model"] != "ltx":
        return f"{model['name']} cannot add seconds to a clip it made." + LENGTH_INSTEAD
    why = unavailable(jobs.get(st["job"]))
    if why:
        return why.rstrip(".") + "." + LENGTH_INSTEAD
    longest = models.can("video", film["settings"]["video_model"])["max_seconds"]
    if shot_at(film, s, n)["seconds"] >= longest:
        return f"This Shot is already as long as {model['name']} makes a clip ({longest} seconds)."
    return None


def finished_video(film, s, n):
    """The step of a Shot's finished video (call with flock held); refused while there is none."""
    shot_at(film, s, n)
    st = film["steps"].get(f"video:{s}.{n}") or {}
    if st.get("was"):
        raise Refused(409, "That Shot is being made longer right now. Try again when it finishes.")
    if not st.get("file"):
        raise Refused(400, "This Shot has no video yet.")
    return st


def take_again(film, s, n):
    """Make one Shot's video again from the same frames (another take, with a new seed), and join the Film again."""
    with flock:
        finished_video(film, s, n)
        make_again(film, [f"video:{s}.{n}", "join"])
    advance(film)


def extend_shot(film, s, n, seconds, prompt=""):
    """Make one Shot longer from its last moment, keeping what is there, and join the Film again. If the longer take
    fails or is cancelled the Shot keeps the video it had."""
    with flock:
        st = finished_video(film, s, n)
        why = cannot_extend(film, s, n)
        if why:
            raise Refused(400, why)
        if any(live(film, k) for k in film["steps"] if k == "join" or k.startswith(("part:", "amb:", "fx:"))):
            raise Refused(409, "The Film is being joined right now. Try again when it finishes.")
        shot, longest = shot_at(film, s, n), models.can("video", film["settings"]["video_model"])["max_seconds"]
        if shot["seconds"] + seconds > longest:
            raise Refused(400, f"A Shot of this Film can be {longest} seconds at most, and this one is {shot['seconds']}.")
        key = f"video:{s}.{n}"
        params = dict(extend_params(st["job"], seconds, plain_names(prompt), said=prompt), film={"id": film["id"], "key": key})
        scene = film["outline"]["scenes"][s]
        job = enqueue("extend", params, -1, workflow={"id": film["id"], "name": f"Film: {film['name']}",
                                                      "step": f"Shot {n + 1} longer", "group": f"Scene {s + 1}: {scene['title']}"})
        st.update(was={"job": st["job"], "file": st["file"]}, job=job["id"])
        del st["file"]
        for k in [k for k in film["steps"] if k in ("join", f"fx:{s}.{n}") or (k.startswith(("part:", "amb:")) and in_part(k, f"{s}.{n}"))]:
            film["steps"].pop(k)  # the joined Film, this Shot's effects, and the bed of the part this Shot is in
        film.pop("sound_failed", None)
        film.update(video=None, error="", note="", status="rendering")
    save_films()
    advance(film)


def resume_all():
    """At startup: Films that were in progress carry on (their interrupted Jobs do not count as failed tries)."""
    for film in list(films.values()):
        if film["status"] in ACTIVE:
            resume(film)


# ---------------------------------------------------------------- reading Films

def film_view(film):
    """A Film as the page shows it: the record, with each Shot's pictures and video as URLs and each step's state."""
    with flock:
        v = {k: film[k] for k in ("id", "name", "prompt", "created", "updated", "status", "error", "settings", "approved")}
        v["brief"] = film.get("brief")
        v["error"] = v["error"] or film.get("note", "")  # a note: something the Creator asked for did not happen, the Film is fine
        v["cameras"], v["shot_seconds"] = list(CAMERA_WORDS), shot_seconds(film)  # what a Shot can be changed to
        pm = picture_model(film)  # what the page needs to offer a redraw: who draws, how much, and whether it follows pictures
        v["style"] = {"model": pm, "name": models.MODELS[pm]["name"] if pm in models.MODELS else pm,
                      "draws": (models.MODELS.get(pm, {}).get("can") or {}).get("draws") or "standard", "redraw": redraw_strength(film),
                      "reads": reads(film)}
        v["sound"] = bool(film.get("outline")) and bool(sounds(film))  # the finished Film is given a soundtrack
        v["collections"] = film.get("collections", [])
        v["can_end"] = takes_end(film)  # whether a Shot can be given a last frame (the video Model takes one)
        o = film["outline"]
        v["video"] = f"/files/videos/{film['video']}" if film["video"] else None
        if not o:
            return dict(v, outline=None, scenes=[], cast=[], places=[], counts={"shots": 0, "seconds": 0, "frames": [0, 0], "videos": [0, 0]})

        def url(key, folder="images"):
            st = film["steps"].get(key) or {}
            f = st.get("file") or (st.get("was") or {}).get("file")  # while a Shot is made longer, the take it has
            return f"/files/{folder}/{f}" if f else None

        def state(key):
            st = film["steps"].get(key) or {}
            j = jobs.get(st.get("job"))
            return "done" if st.get("file") else (j or {}).get("status", "waiting") if st else "waiting"

        scenes, frames, vids, ends = [], [0, 0], [0, 0], takes_end(film)
        for s, sc in enumerate(o["scenes"]):
            shots = []
            for n, shot in enumerate(sc["shots"]):
                at = f"{s}.{n}"
                ending = shot["end"] if ends else ""  # a caption this video Model cannot use is not shown or counted
                frames[1] += 2 if ending else 1
                frames[0] += done(film, f"start:{at}") + (done(film, f"end:{at}") if ending else 0)
                vids[1] += 1
                vids[0] += done(film, f"video:{at}")
                why = cannot_extend(film, s, n)  # whether "Make longer" works on this Shot, and the reason when not
                shots.append(dict(shot, extend={"ok": why is None, "why": why or ""}, end=ending,
                                  faults=shot_faults(shot, o["cast"], asked_for(film["prompt"], film.get("brief"))),
                                  # what its finished video was found to do wrong, and whether it was already taken again
                                  check=dict({"retaken": False, "flag": ""}, **film.get("checks", {}).get(f"video:{at}", {})),  # the planning rules it breaks, as it reads now
                                  start_url=url(f"start:{at}"), end_url=url(f"end:{at}") if ending else None,
                                  video_url=url(f"video:{at}", "videos"),
                                  start_state=state(f"start:{at}"), end_state=state(f"end:{at}") if ending else None,
                                  video_state=state(f"video:{at}")))
            scenes.append({"title": sc["title"], "summary": sc["summary"], "place": o["places"][sc["place"]]["name"],
                           "seconds": sc["seconds"], "shots": shots})
        cast = [dict(c, url=(local_url(film["given"][c["name"]]) if c["name"] in film["given"] else url(f"cast:{i}")),
                     given=c["name"] in film["given"], state=state(f"cast:{i}")) for i, c in enumerate(o["cast"])]
        places = [dict(pl, url=local_url(given_place(film, i)) if given_place(film, i) else url(f"place:{i}"),
                       given=bool(given_place(film, i)), state=state(f"place:{i}")) for i, pl in enumerate(o["places"])]
        return dict(v, outline={k: o[k] for k in ("title", "logline", "look")}, scenes=scenes, cast=cast, places=places,
                    counts={"shots": vids[1], "seconds": sum(sc["seconds"] for sc in o["scenes"]), "frames": frames, "videos": vids})


def list_views():
    with flock:
        data = sorted(films.values(), key=lambda f: f["created"], reverse=True)
    return [film_view(f) for f in data]
