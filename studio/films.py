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

from . import media, models
from .elements import mentioned
from .errors import Refused
from .extend import extend_params, unavailable
from .jobs import cancel, drop_waiting, enqueue, jobs, on_ended
from .outline import MAX_SECONDS, MIN_SECONDS, SHOT_MAX, SHOT_MIN, asked_for, shot_faults
from .presets import check_video_settings, pictured
from .settings import IMAGE_DIR, STATE_FILE, VIDEO_DIR
from .storage import write_json

FILMS_FILE = STATE_FILE.with_name("films.json")
ACTIVE = ("planning", "drawing", "rendering")
MAX_LIVE = 3  # Jobs of one Film queued or running at a time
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


def cast_prompt(film, c):
    what, pose = CAST_POSE.get(c.get("kind"), CAST_POSE["person"])  # a Film from before kinds: every character is a person
    return (f"Character reference picture of {what}: {c['spec']} {pose}, plain light grey background, even soft light, "
            f"nothing else in the picture. {film['outline']['look']}")


def place_prompt(film, place, light):
    return (f"An empty location with no people in it: {place['spec']} {light}. Wide establishing view at eye level. "
            f"{film['outline']['look']}")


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


def video_prompt(film, shot):
    """Motion and camera only: the first frame already carries who, where and the look."""
    return f"{shot['action'].rstrip(' .')}. {CAMERA_WORDS[shot['camera']]} One continuous, seamless shot."


def takes_end(film):
    """Whether the Film's video Model can end a Shot on an exact picture. Where it cannot, no last frame is drawn."""
    return bool(models.can("video", film["settings"]["video_model"])["end"])


def step_list(film):
    """Every step of the Film in order: {"key", "kind", "phase": draw | video | join, "deps", "group", "label", ...}."""
    o, ends, over = film["outline"], takes_end(film), redraw_strength(film) > 0
    steps = []
    for i, c in enumerate(o["cast"]):
        if c["name"] not in film["given"]:
            steps.append({"key": f"cast:{i}", "kind": "cast", "phase": "draw", "deps": [], "group": "Cast and places", "label": c["name"], "i": i})
    for i, pl in enumerate(o["places"]):
        if not given_place(film, i):
            steps.append({"key": f"place:{i}", "kind": "place", "phase": "draw", "deps": [], "group": "Cast and places", "label": pl["name"], "i": i})
    names = [c["name"] for c in o["cast"]]
    videos = []
    for s, sc in enumerate(o["scenes"]):
        for n, shot in enumerate(sc["shots"]):
            at, group = f"{s}.{n}", f"Scene {s + 1}: {sc['title']}"
            deps = ([] if given_place(film, sc["place"]) else [f"place:{sc['place']}"]) + [
                f"cast:{names.index(x)}" for x in shot["cast"] if x not in film["given"]]
            if over:  # FLUX Klein lays the frame out from the cast and place pictures, then the Film's own Model redraws it
                steps.append({"key": f"layout:{at}", "kind": "layout", "phase": "draw", "deps": deps, "group": group,
                              "label": f"Shot {n + 1} first frame, layout", "s": s, "n": n})
                deps = [f"layout:{at}"]
            steps.append({"key": f"start:{at}", "kind": "start", "phase": "draw", "deps": deps, "group": group,
                          "label": f"Shot {n + 1} first frame", "s": s, "n": n})
            vdeps = [f"start:{at}"]
            if shot["end"] and ends:
                edeps = [f"start:{at}"]
                if over:
                    steps.append({"key": f"endlayout:{at}", "kind": "endlayout", "phase": "draw", "deps": edeps, "group": group,
                                  "label": f"Shot {n + 1} last frame, layout", "s": s, "n": n})
                    edeps = [f"endlayout:{at}"]
                steps.append({"key": f"end:{at}", "kind": "end", "phase": "draw", "deps": edeps, "group": group,
                              "label": f"Shot {n + 1} last frame", "s": s, "n": n})
                vdeps.append(f"end:{at}")
            steps.append({"key": f"video:{at}", "kind": "video", "phase": "video", "deps": vdeps, "group": group,
                          "label": f"Shot {n + 1} video", "s": s, "n": n})
            videos.append(f"video:{at}")
    steps.append({"key": "join", "kind": "join", "phase": "join", "deps": videos, "group": "Film", "label": "Join the Shots"})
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


def cast_images(film, names):
    index = [c["name"] for c in film["outline"]["cast"]]
    return [film["given"].get(n) or image_of(film, f"cast:{index.index(n)}") for n in names]


def picture_model(film):
    """The image Model that draws the Film's cast and place pictures. Each Shot's frames are always FLUX Klein's: it is
    the one Model that draws from reference pictures, which is what keeps a face and a room the same in every Shot."""
    return film["settings"].get("image_model") or "flux"


def redraw_strength(film):
    """How much the Film's own image Model redraws each Shot frame over FLUX Klein's layout: 0 (not at all) to 1. FLUX
    Klein draws the frame from the cast and place pictures, which is what keeps them the same in every Shot; the other
    Model then redraws that frame, so the more it changes, the more of its own drawing and the less likeness."""
    return float(film["settings"].get("redraw") or 0) if picture_model(film) != "flux" else 0.0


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

    def image(prompt, refs, size, quality, model="flux", over=None):
        params = {"prompt": prompt, "size": size, "quality": quality, "model": model, "seed": -1, "refs": refs, "film": ref}
        if over:
            params.update(over=over, strength=redraw_strength(film))
        changes = []
        if model != "flux":  # the same check as a single image (POST /api/image)
            params, changes = models.admit("image", params)
        return enqueue("image", params, -1, run={"prompt": prompt, "refs": refs}, workflow=workflow, changes=changes)

    if kind == "cast":
        return image(cast_prompt(film, o["cast"][st["i"]]), [], "3:4", "fast", picture_model(film))
    if kind == "place":
        scene = next(sc for sc in o["scenes"] if sc["place"] == st["i"])
        return image(place_prompt(film, o["places"][st["i"]], scene["light"]), [], set_["size"], "fast", picture_model(film))
    if kind == "join":
        files = [str(VIDEO_DIR / film["steps"][k]["file"]) for k in st["deps"]]
        return enqueue("assemble", {"prompt": f"Film: {film['name']}", "scene_id": None, "film_id": film["id"], "files": files,
                                    "shots": [film["steps"][k]["job"] for k in st["deps"]], "size": set_["size"], "res": set_["res"],
                                    "fps": set_["fps"], "seconds": "auto", "film": ref}, -1, workflow=workflow)
    sc = o["scenes"][st["s"]]
    shot = sc["shots"][st["n"]]
    at = f"{st['s']}.{st['n']}"
    over = redraw_strength(film) > 0  # then FLUX Klein's frame is the layout, and the Film's own Model redraws it
    if kind == ("layout" if over else "start"):
        return image(start_prompt(film, sc, shot), cast_images(film, shot["cast"]) + [place_image(film, sc["place"])],
                     set_["size"], "draft")
    if kind == ("endlayout" if over else "end"):
        return image(end_prompt(film, sc, shot), [image_of(film, f"start:{at}")] + cast_images(film, shot["cast"]),
                     set_["size"], "draft")
    if kind == "start":
        return image(over_prompt(film, sc, shot, shot["start"]), [], set_["size"], "fast", picture_model(film), image_of(film, f"layout:{at}"))
    if kind == "end":
        return image(over_prompt(film, sc, shot, shot["end"]), [], set_["size"], "fast", picture_model(film), image_of(film, f"endlayout:{at}"))
    if kind == "video":
        prompt = video_prompt(film, shot)
        params = {"prompt": prompt, "size": set_["size"], "res": set_["res"], "fps": set_["fps"], "quality": set_["quality"],
                  "seconds": str(shot["seconds"]), "model": set_["video_model"], "seed": -1, "image": image_of(film, f"start:{at}"),
                  "end_image": image_of(film, f"end:{at}") if shot["end"] and takes_end(film) else None, "look_image": None, "film": ref}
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
        busy = sum(live(film, s["key"]) for s in steps)
        for s in steps:
            if busy >= MAX_LIVE or film["status"] == "failed":
                break
            if done(film, s["key"]) or live(film, s["key"]) or (s["phase"] != "draw" and not go):
                continue
            if not all(done(film, d) for d in s["deps"]):
                continue
            st = film["steps"].setdefault(s["key"], {"tries": 0})
            if st["tries"] >= MAX_TRIES:
                stop_with(film, "failed", f"{s['group']}, {s['label']} failed {MAX_TRIES} times: {st.get('error', '')}"[:600])
                break
            st["tries"] += 1
            st["job"] = queue_step(film, s, dict(base, step=s["label"], group=s["group"]))["id"]
            busy += 1
        if film["status"] != "failed":
            drawn = all(done(film, s["key"]) for s in steps if s["phase"] == "draw")
            if done(film, "join"):
                film.update(status="done", video=film["steps"]["join"]["file"])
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
                    film["status"] = "drawing"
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
                           "prompt": prompt})
    models.require("outline")  # a Film is planned by the planner and drawn by FLUX Klein: said now, not hours in
    models.require("image")
    if (settings.get("image_model") or "flux") != "flux":  # the Model for the cast and place pictures: known, here, and given these words
        models.admit("image", {"model": settings["image_model"], "prompt": prompt, "quality": "fast"})
    if not 0 <= float(settings.get("redraw") or 0) <= 0.9:
        raise Refused(400, "Redraw is from 0 (not at all) to 0.9.")


def create(prompt, settings, name=""):
    """Start a Film: its Outline is written first, at the front of the queue. Refuses a Film that cannot be made
    (check_start)."""
    check_start(prompt, settings)
    now = time.time()
    film = {"id": uuid.uuid4().hex, "name": name.strip()[:120], "prompt": prompt.strip(), "created": now, "updated": now,
            "status": "planning", "error": "", "settings": settings, "approved": False, "outline": None, "brief": None,
            "given": {e["name"]: e["image"] for e in mentioned(prompt) if e["kind"] in ("character", "prop")},
            "given_places": {e["name"]: e["image"] for e in mentioned(prompt) if e["kind"] == "location"}, "steps": {}, "video": None}
    with flock:
        films[film["id"]] = film
    advance(film)
    return film


def approve(film):
    """The Creator approved the Storyboard: the Shots' videos render, then the Film is joined."""
    with flock:
        if not film["outline"]:
            raise Refused(400, "The Film has no Storyboard yet.")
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
        film.update(status="drawing" if film["outline"] else "planning", error="")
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
        if film["status"] in ACTIVE + ("review",):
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
    if any(live(film, k) for k in keys):
        raise Refused(409, "That part of the Film is being made right now. Try again when it finishes.")
    for k in keys:
        film["steps"].pop(k, None)
        film.get("checks", {}).pop(k, None)  # what was found wrong with the old video says nothing about the new one
    film.update(video=None, error="", status="drawing")


def redraw(film, s, n, which, caption=None):
    """Draw one Storyboard frame again, optionally from a new caption. What was made from it (the Shot's last frame,
    its video, the joined Film) is made again too. An empty caption for the last frame takes that frame away."""
    with flock:
        shot = shot_at(film, s, n)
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
        make_again(film, ([f"layout:{at}", f"start:{at}"] if which == "start" else []) + [f"endlayout:{at}", f"end:{at}", f"video:{at}", "join"])
        shot[which] = new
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
        if live(film, "join"):
            raise Refused(409, "The Film is being joined right now. Try again when it finishes.")
        shot, longest = shot_at(film, s, n), models.can("video", film["settings"]["video_model"])["max_seconds"]
        if shot["seconds"] + seconds > longest:
            raise Refused(400, f"A Shot of this Film can be {longest} seconds at most, and this one is {shot['seconds']}.")
        key = f"video:{s}.{n}"
        params = dict(extend_params(st["job"], seconds, prompt), film={"id": film["id"], "key": key})
        scene = film["outline"]["scenes"][s]
        job = enqueue("extend", params, -1, workflow={"id": film["id"], "name": f"Film: {film['name']}",
                                                      "step": f"Shot {n + 1} longer", "group": f"Scene {s + 1}: {scene['title']}"})
        st.update(was={"job": st["job"], "file": st["file"]}, job=job["id"])
        del st["file"]
        film["steps"].pop("join", None)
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
        cast = [dict(c, url=(local_url(film["given"][c["name"]]) if c["name"] in film["given"] else url(f"cast:{i}")))
                for i, c in enumerate(o["cast"])]
        places = [dict(pl, url=local_url(given_place(film, i)) if given_place(film, i) else url(f"place:{i}"))
                  for i, pl in enumerate(o["places"])]
        return dict(v, outline={k: o[k] for k in ("title", "logline", "look")}, scenes=scenes, cast=cast, places=places,
                    counts={"shots": vids[1], "seconds": sum(sc["seconds"] for sc in o["scenes"]), "frames": frames, "videos": vids})


def list_views():
    with flock:
        data = sorted(films.values(), key=lambda f: f["created"], reverse=True)
    return [film_view(f) for f in data]
