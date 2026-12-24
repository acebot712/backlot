"""The Outline of a Film: the local planner reads the prompt for what the Creator stated (the brief), then writes a
story, its Scenes and each Scene's Shots, one small call at a time.

A brief: {"seconds": int or None, "shape": an aspect or None, "medium", "look", "light", "camera", "pacing": the
Creator's own words or "", "one_moment": bool}. None and "" mean the prompt did not say, and Backlot decides.

An Outline: {"title", "logline", "look", "cast": [{"name", "spec"}], "places": [{"name", "spec"}],
  "scenes": [{"title", "place": index into places, "light", "summary", "seconds",
              "shots": [{"seconds", "size", "camera", "cast": [names], "start", "action", "end"}]}]}
A Shot's "start" is the caption of its first frame, "action" the one thing that happens, and "end" the caption of its
last frame, empty unless the ending must be exact. The rules the prompts enforce come from the tool makers' own guides
(one action and one camera move per Shot, Shots of 2 to 5 s, identity repeated word for word): see HANDOFF.md.
"""
import json
import math
import re

from .elements import mentioned, plain_names
from .flux import comfy_free
from .jobs import update
from .llm import ask

SHOT_MIN, SHOT_MAX, SHOT_TARGET = 2, 5, 4  # seconds: both video models hold one action best in this range
SCENE_SECONDS = 30  # a Scene is about this long: one place, one stretch of time
PART_LIMIT = 10  # most Scenes (or story beats) the planner is asked for in one reply
CAMERAS = ["static frame", "slow push in", "pull back", "pan left", "pan right", "tilt up", "tilt down",
           "tracking alongside", "orbit left", "orbit right", "crane up", "handheld follow"]
SIZES = ["wide", "full", "medium", "close-up", "extreme close-up"]
DEFAULT_SECONDS = 20  # a story's length when neither the Creator nor the prompt gives one: about five Shots
MIN_SECONDS, MAX_SECONDS = 4, 3 * 60 * 60
SHAPES = ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9")
STATED = (("MEDIUM", "medium"), ("LOOK", "look"), ("LIGHT", "light"), ("CAMERA", "camera"), ("PACING", "pacing"))

JSON_RULES = "Reply with ONLY one JSON object: no Markdown fences, no commentary, double quotes, no trailing commas. All prose in English."
BRIEF_SYSTEM = f"""You read an idea for a film and note only what its writer STATED about how the film should be made. You never invent or decide anything.
{JSON_RULES}
{{"seconds": null, "shape": null, "medium": "", "look": "", "light": "", "camera": "", "pacing": "", "one_moment": false}}
RULES
- seconds: the length of the whole film as a whole number of seconds, only when the idea gives one ("two minutes" is 120, "a 10 second clip" is 10). Time that passes inside the story ("a minute later") is not the film's length. Otherwise null.
- shape: one of "16:9", "9:16", "1:1", "4:3", "3:4", "21:9", only when the idea asks for one: vertical, portrait format or made for phones is "9:16"; widescreen or landscape is "16:9"; square format is "1:1"; cinemascope or ultra wide is "21:9". Otherwise null.
- medium: the kind of picture asked for, in the writer's words, such as "anime", "3D animated", "hand-drawn animation", "stop motion", "live action", "photorealistic". Empty when not said.
- look: any visual style, palette or era asked for, in the writer's words. Empty when not said.
- light: any lighting or time of day asked for the whole film. Empty when not said.
- camera: any camera style or movement asked for the whole film. Empty when not said.
- pacing: any tempo asked for, such as "slow and quiet" or "fast cuts". Empty when not said.
- one_moment: true only when the idea is a single continuous moment in one place, with no change of scene. false for a story with several events or places.
Copy the writer's words. An empty string or null is the right answer whenever the idea does not say."""
STORY_SYSTEM = f"""You are the writer and director of a short animated film made by AI image and video models. From the idea and the length, write the story plan.
{JSON_RULES}
{{
 "title": "2 to 5 words",
 "logline": "one sentence: who wants what, what stands in the way, how it ends",
 "look": "ONE sentence that fixes the look of every picture: the medium and drawing style, 3 to 5 named palette colours, and one lighting rule",
 "cast": [{{"name": "one word, letters only", "spec": "under 40 words: age group, build, hair, face, exact garments with their colours, one prop. Only what can be seen."}}],
 "parts": [{{"title": "2 to 5 words", "place_name": "1 to 3 words", "place": "under 40 words: the empty location, its layout and two or three anchor objects. No people.", "light": "time of day and light, under 12 words", "summary": "2 or 3 sentences: what happens here, in order, and how it ends"}}]
}}
RULES
- Write exactly the number of parts asked for. Each part is one place and one unbroken stretch of time. Reuse the same place_name, spelled the same, whenever the story returns to a place.
- Give the story a beginning, a turn and an ending the pictures can show without words. Prefer action and reaction to talk.
- Two to four characters unless the idea asks for more. Every character is an adult unless the idea says otherwise. Characters named in GIVEN CAST already exist: list them in cast with exactly that name and an empty spec.
- Keep every subject, place and event the idea gives. Decide everything left open.
- Lines under STATED BY THE WRITER are fixed for the whole film: the look sentence keeps the stated MEDIUM and LOOK in the writer's words, and every part's light follows a stated LIGHT."""
BEATS_NOTE = ("\nThis film is long, so each part here is a story BEAT covering several scenes, not one scene: give title and summary "
              "(4 to 6 sentences), and leave place_name, place and light as empty strings.")
SCENES_SYSTEM = f"""You are the writer of one stretch of a short animated film. From the film's plan and this beat's summary, write the scenes of this beat.
{JSON_RULES}
{{"parts": [{{"title": "2 to 5 words", "place_name": "1 to 3 words", "place": "under 40 words: the empty location, its layout and two or three anchor objects. No people.", "light": "time of day and light, under 12 words", "summary": "2 or 3 sentences: what happens here, in order, and how it ends"}}]}}
RULES
- Write exactly the number of parts asked for. Each part is one place and one unbroken stretch of time.
- Use only the characters in CAST, by exactly those names. Reuse a place_name from KNOWN PLACES, spelled the same, when the story is there again.
- Pick up from WHAT CAME BEFORE and end where this beat's summary ends."""
SHOTS_SYSTEM = f"""You are the director of one scene of a short animated film. Each shot is made in two steps: an image model draws its first frame, then a video model animates that frame for a few seconds. Break the scene into shots.
{JSON_RULES}
{{"shots": [{{"seconds": 4, "size": "wide", "camera": "static frame", "cast": ["names of the characters visible in this shot"], "start": "caption of the FIRST frame as a still picture, 30 to 60 words", "action": "what moves during the shot, 15 to 40 words", "end": ""}}]}}
RULES
- seconds is one whole number from {SHOT_MIN} to {SHOT_MAX}. size is one of: {', '.join(SIZES)}. camera is one of: {', '.join(CAMERAS)}.
- Write exactly the number of shots asked for, and make their seconds add up to the scene's length.
- ONE action and ONE camera move per shot. If two things happen, they are two shots. A fast or complex action gets a static frame.
- start: the shot size and angle, each visible character by name with their pose and where they stand (left, right, centre, near, far), what their hands hold, and where in the place this is. It shows the moment BEFORE the action: nothing that happens later is in it. Do not describe faces, hair or clothes; reference pictures supply those. No text or captions in the picture.
- action: only motion, in time order, as one or two beats ("she takes two steps, then raises the lantern"). Say who moves and where to. Do not describe appearance or the place again.
- end: leave it as an empty string, except when the scene needs this shot to finish on an exact picture (a reveal, an object now in a hand, a door now open). Then write the LAST frame in under 40 words: the same framing and camera position as start, with only that one change.
- Each shot is a new camera setup on the same place. Vary the shot size from one shot to the next, keep each character on the same side of the frame through the scene, and open the scene with a wide shot that shows where everyone is.
- Use only the characters in CAST, by exactly those names. A shot of the place alone has an empty cast.
- When the film has a stated CAMERA or PACING, follow it in every shot that allows it, still choosing camera from the list."""


def parse_json(text):
    """Lenient JSON: drop thinking and fences, take the outermost {...}; None when that is not an object."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return None
    body = re.sub(r",\s*([}\]])", r"\1", text[a:b + 1])  # trailing commas are the usual slip
    body = re.sub(r":\s*\d+\s*(?:to|-)\s*(\d+)\s*([,}])", r": \1\2", body)  # a range where one number belongs: take its end
    try:
        d = json.loads(body)
    except json.JSONDecodeError:
        return None
    return d if isinstance(d, dict) else None


def ask_json(job, system, brief, check, what, tries=3):
    """One planner call that must return JSON passing check(d) (which returns the cleaned value, or None to refuse);
    a refused reply is asked again with a new seed, up to tries times."""
    raw = ""
    for i in range(tries):
        raw = ask(job, {"system": system, "brief": brief, "seed": job["seed"] + i, "raw": True, "max_tokens": 3000}, what)["raw"]
        got = check(parse_json(raw) or {})
        if got is not None:
            return got
    raise RuntimeError(f"{what}: the planner did not return a usable plan after {tries} tries. Its last reply began: {raw.strip()[:300]}")


UNIT_SECONDS = {"s": 1, "sec": 1, "second": 1, "min": 60, "minute": 60, "hr": 3600, "hour": 3600}
FILM_WORDS = r"(?:film|movie|clip|video|short|episode|animation|anime|cartoon|piece|reel|trailer|long|runtime)"
UNITS = r"(seconds?|secs?|minutes?|mins?|hours?|hrs?)"
SHAPE_WORDS = ((r"\b(9:16|16:9|1:1|4:3|3:4|21:9)\b", None),
               (r"\bvertical(?:ly)?\b|\bportrait (?:mode|format|orientation|video|film)\b|\bfor (?:phones?|tiktok|reels|shorts)\b", "9:16"),
               (r"\bwide ?screen\b|\blandscape (?:mode|format|orientation|video|film)\b", "16:9"),
               (r"\bsquare (?:format|video|film|frame|aspect|crop)\b", "1:1"),
               (r"\bcinemascope\b|\bultra[ -]?wide\b|\banamorphic\b", "21:9"))


def stated(prompt):
    """What a prompt says outright about length and shape, read without the planner: {"seconds", "shape"}, None for
    each it does not give. Only wordings that cannot mean anything else count ("a 2 minute film", "90 seconds long",
    "runtime: 45 seconds", "vertical", "9:16"); time passing inside the story ("a minute later") does not."""
    s = prompt.lower()
    between = r"(?:[ -](?!later|after|before|into|ago|until|in|of|the|and|then)[a-z0-9:]+){0,2}"  # "40 second vertical film"
    m = (re.search(rf"(\d+(?:\.\d+)?)[ -]?{UNITS}{between}[ -]{FILM_WORDS}\b", s)
         or re.search(rf"\b(?:length|duration|runtime|lasting|lasts|runs for)\b\W{{0,6}}(?:of |about |around )?(\d+(?:\.\d+)?)[ -]?{UNITS}\b", s))
    seconds = None
    if m:
        unit = re.sub(r"s$", "", m.group(2)) if m.group(2) not in ("s",) else "s"
        seconds = round(float(m.group(1)) * UNIT_SECONDS.get(unit, 1))
    shape = None
    for pattern, value in SHAPE_WORDS:
        hit = re.search(pattern, s)
        if hit:
            shape = value or hit.group(1)
            break
    return {"seconds": seconds, "shape": shape}


def clean_brief(d, prompt=""):
    """A brief in its fixed shape. What the prompt says outright (stated) wins over what the planner made of it."""
    said = stated(prompt)
    try:
        seconds = said["seconds"] or (round(float(d.get("seconds"))) if d.get("seconds") not in (None, "", False) else None)
    except (TypeError, ValueError):
        seconds = None
    shape = said["shape"] or (d.get("shape") if d.get("shape") in SHAPES else None)
    brief = {"seconds": min(MAX_SECONDS, max(MIN_SECONDS, seconds)) if seconds else None, "shape": shape,
             "one_moment": d.get("one_moment") is True}
    for _, key in STATED:
        brief[key] = text(d.get(key), 200)
    return brief


def settle(asked, brief):
    """The Film's (seconds, size): what the Creator set, else what the prompt stated, else Backlot's default."""
    seconds = asked.get("seconds") or brief["seconds"] or (SHOT_MAX if brief["one_moment"] else DEFAULT_SECONDS)
    return int(seconds), asked.get("size") or brief["shape"] or "16:9"


def stated_lines(brief):
    """The brief's stated wishes as lines for the planner's later calls; "" when the prompt stated none."""
    rows = [f"{label}: {brief[key]}" for label, key in STATED if brief.get(key)]
    return "\nSTATED BY THE WRITER (fixed for the whole film):\n" + "\n".join(rows) if rows else ""


def read_brief(job, prompt):
    """Ask the planner what the prompt states. A reply that cannot be read costs nothing: the Film goes on with what
    the prompt says outright and Backlot decides the rest."""
    try:
        d = ask_json(job, BRIEF_SYSTEM, f"IDEA: {prompt}", lambda d: d or None, "Reading the prompt", tries=2)
    except RuntimeError:
        d = {}
    return clean_brief(d, prompt)


def text(v, limit=600):
    return re.sub(r"\s+", " ", str(v or "")).strip()[:limit]


def clean_parts(d, n, beats=False):
    parts = [{"title": text(p.get("title"), 80), "place_name": text(p.get("place_name"), 40), "place": text(p.get("place")),
              "light": text(p.get("light"), 120), "summary": text(p.get("summary"), 900)}
             for p in d.get("parts") or [] if isinstance(p, dict) and text(p.get("summary"))]
    if not parts or (not beats and any(not p["place"] for p in parts)):
        return None
    return parts[:n]


def clean_story(d, n, given, beats):
    parts = clean_parts(d, n, beats)
    cast = []
    for c in d.get("cast") or []:
        name = re.sub(r"[^A-Za-z0-9_]", "", str((c or {}).get("name", "")))[:32] if isinstance(c, dict) else ""
        if name and name.lower() not in (x["name"].lower() for x in cast):
            cast.append({"name": name, "spec": text(c.get("spec"), 320)})
    for name in given:  # an Element the Creator named is always in the cast, under its own name and picture
        hit = next((c for c in cast if c["name"].lower() == name.lower()), None)
        if hit:
            hit.update(name=name, spec="")
        else:
            cast.append({"name": name, "spec": ""})
    if not parts or not cast or not text(d.get("look")):
        return None
    return {"title": text(d.get("title"), 80) or "Untitled film", "logline": text(d.get("logline"), 300),
            "look": text(d.get("look"), 400), "cast": cast[:8], "parts": parts}


def fit_seconds(shots, total):
    """Shot lengths as whole seconds from SHOT_MIN to SHOT_MAX that add up to total where the count allows it."""
    secs = [min(SHOT_MAX, max(SHOT_MIN, round(float(s) if str(s).replace(".", "", 1).isdigit() else SHOT_TARGET))) for s in shots]
    while sum(secs) > total and max(secs) > SHOT_MIN:
        secs[secs.index(max(secs))] -= 1
    while sum(secs) < total and min(secs) < SHOT_MAX:
        secs[secs.index(min(secs))] += 1
    return secs


def clean_shots(d, n, seconds, names):
    known = {x.lower(): x for x in names}
    shots = []
    for s in d.get("shots") or []:
        if not isinstance(s, dict) or not text(s.get("start")) or not text(s.get("action")):
            continue
        camera = text(s.get("camera"), 40).lower()
        size = text(s.get("size"), 40).lower()
        cast = [known[str(x).lower()] for x in s.get("cast") or [] if str(x).lower() in known]
        # a character named in the first frame is in the shot, whatever the cast list says
        cast += [x for x in names if x not in cast and re.search(rf"\b{re.escape(x)}\b", text(s.get("start")), re.I)]
        shots.append({"seconds": s.get("seconds"), "size": size if size in SIZES else "medium",
                      "camera": camera if camera in CAMERAS else "static frame", "cast": cast[:4],
                      "start": text(s.get("start")), "action": text(s.get("action"), 400), "end": text(s.get("end"), 400)})
    if not shots:
        return None
    shots = shots[:max(n, 1) + 2]
    for s, sec in zip(shots, fit_seconds([s["seconds"] for s in shots], seconds)):
        s["seconds"] = sec
    return shots


def shot_count(seconds):
    return max(1, round(seconds / SHOT_TARGET))


def scene_count(seconds):
    return max(1, round(seconds / SCENE_SECONDS))


def cast_lines(cast):
    return "\n".join(f"- {c['name']}: {c['spec'] or 'an existing character with its own reference picture'}" for c in cast)


def add_scenes(outline, parts, seconds):
    """Turn planned parts into Scenes of the Outline, sharing one place record per place name."""
    each = max(SHOT_MIN, round(seconds / max(len(parts), 1)))
    for p in parts:
        key = (p["place_name"] or p["title"]).lower()
        i = next((i for i, x in enumerate(outline["places"]) if x["name"].lower() == key), None)
        if i is None:
            outline["places"].append({"name": p["place_name"] or p["title"], "spec": p["place"]})
            i = len(outline["places"]) - 1
        outline["scenes"].append({"title": p["title"], "place": i, "light": p["light"], "summary": p["summary"],
                                  "seconds": each, "shots": []})


def run_outline(job):
    """Write a Film's Outline: the story, then (for a long film) each beat's Scenes, then each Scene's Shots."""
    p = job["params"]
    comfy_free()  # the planner needs GPU memory too
    idea = plain_names(p["prompt"])
    update(job["id"], stage="Reading your prompt", progress=0.01)
    brief = read_brief(job, idea)
    seconds, size = settle(p, brief)
    wishes = stated_lines(brief)
    given = [e["name"] for e in mentioned(p["prompt"]) if e["kind"] == "character"]
    n = scene_count(seconds)
    beats = n > PART_LIMIT
    n_parts = min(math.ceil(n / PART_LIMIT), 2 * PART_LIMIT) if beats else n
    update(job["id"], stage="Writing the story", progress=0.02)
    brief = (f"IDEA: {idea}\nLENGTH: {seconds} seconds\nPARTS: exactly {n_parts}"
             + (f"\nGIVEN CAST: {', '.join(given)}" if given else "") + wishes)
    story = ask_json(job, STORY_SYSTEM + (BEATS_NOTE if beats else ""), brief,
                     lambda d: clean_story(d, n_parts, given, beats), "Story")
    outline = {"title": story["title"], "logline": story["logline"], "look": story["look"], "cast": story["cast"],
               "places": [], "scenes": []}
    film = f"FILM: {outline['title']}. {outline['logline']}\nLOOK: {outline['look']}\nCAST:\n{cast_lines(outline['cast'])}{wishes}"
    if beats:
        before = "The film begins here."
        for i, beat in enumerate(story["parts"]):
            update(job["id"], stage=f"Writing the scenes of part {i + 1} of {len(story['parts'])}", progress=0.05 + 0.25 * i / len(story["parts"]))
            k = min(max(1, round(n / len(story["parts"]))), PART_LIMIT + 2)
            known = ", ".join(x["name"] for x in outline["places"]) or "none yet"
            parts = ask_json(job, SCENES_SYSTEM, f"{film}\nKNOWN PLACES: {known}\nWHAT CAME BEFORE: {before}\n"
                             f"THIS BEAT: {beat['title']}. {beat['summary']}\nPARTS: exactly {k}",
                             lambda d, k=k: clean_parts(d, k), "Scenes")
            add_scenes(outline, parts, seconds * len(parts) / n)
            before = parts[-1]["summary"]
    else:
        add_scenes(outline, story["parts"], seconds)
    names = [c["name"] for c in outline["cast"]]
    before, total = "The film begins here.", len(outline["scenes"])
    for i, sc in enumerate(outline["scenes"]):
        update(job["id"], stage=f"Planning the shots of scene {i + 1} of {total}", progress=0.3 + 0.7 * i / total)
        k = shot_count(sc["seconds"])
        place = outline["places"][sc["place"]]
        sc["shots"] = ask_json(job, SHOTS_SYSTEM, f"{film}\nPLACE: {place['name']}. {place['spec']}\nLIGHT: {sc['light']}\n"
                               f"WHAT CAME BEFORE: {before}\nTHIS SCENE: {sc['title']}. {sc['summary']}\n"
                               f"LENGTH: {sc['seconds']} seconds\nSHOTS: exactly {k}",
                               lambda d, k=k, sc=sc: clean_shots(d, k, sc["seconds"], names), "Shots")
        sc["seconds"] = sum(s["seconds"] for s in sc["shots"])
        before = sc["summary"]
    return {"kind": "outline", "outline": outline, "brief": brief, "seconds": seconds, "size": size}
