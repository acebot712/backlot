"""The Outline of a Film: the local planner reads the prompt for what the Creator stated (the brief), then writes a
story, its Scenes and each Scene's Shots, one small call at a time.

A brief: {"seconds": int or None, "shape": an aspect or None, "medium", "look", "light", "camera", "pacing": the
Creator's own words or "", "one_moment": bool}. None and "" mean the prompt did not say, and Backlot decides.

An Outline: {"title", "logline", "look", "cast": [{"name", "kind": one of CAST_KINDS, "spec"}], "places": [{"name", "spec"}],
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
from .presets import video_can

SHOT_MIN, SHOT_MAX, SHOT_TARGET = 2, 5, 4  # seconds: both video models hold one action best in this range
SCENE_SECONDS = 30  # a Scene is about this long: one place, one stretch of time
PART_LIMIT = 10  # most Scenes (or story beats) the planner is asked for in one reply
CAMERAS = ["static frame", "slow push in", "pull back", "pan left", "pan right", "tilt up", "tilt down",
           "tracking alongside", "orbit left", "orbit right", "crane up", "handheld follow"]
SIZES = ["wide", "full", "medium", "close-up", "extreme close-up"]
CAST_KINDS = ("person", "animal", "creature", "machine", "object")  # what a character is; it is drawn and counted as that
KIND_WORDS = {"human": "person", "man": "person", "woman": "person", "boy": "person", "girl": "person", "adult": "person",
              "robot": "machine", "android": "machine", "vehicle": "machine", "car": "machine", "drone": "machine",
              "bird": "animal", "fish": "animal", "insect": "animal", "pet": "animal", "beast": "animal",
              "thing": "object", "toy": "object", "prop": "object"}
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
STORY_SYSTEM = f"""You are the writer and director of a short film made by AI image and video models. It can be in any medium: drawn, painted, 3D animated, stop motion, or photographed live action. From the idea and the length, write the story plan.
{JSON_RULES}
{{
 "title": "2 to 5 words",
 "logline": "one sentence: who wants what, what stands in the way, how it ends",
 "look": "ONE sentence that fixes the look of every picture: the medium (the one the idea asks for, else the one that suits it best) and its visual style, 3 to 5 named palette colours, and one lighting rule",
 "cast": [{{"name": "one word, letters only", "kind": "one of: {', '.join(CAST_KINDS)}", "spec": "under 40 words, only what can be seen. For a person: age group, build, hair, face, exact garments with their colours, one prop. For anything else: what it is, its size, body shape, colours and markings."}}],
 "parts": [{{"title": "2 to 5 words", "place_name": "1 to 3 words", "place": "under 40 words: the empty location, its layout and two or three anchor objects. No people.", "light": "time of day and light, under 12 words", "summary": "2 or 3 sentences: what happens here, in order, and how it ends"}}]
}}
RULES
- Write exactly the number of parts asked for. Each part is one place and one unbroken stretch of time. Reuse the same place_name, spelled the same, whenever the story returns to a place.
- Give the story a beginning, a turn and an ending the pictures can show without words. Prefer action and reaction to talk.
- Two to four characters unless the idea asks for more. Every person is an adult unless the idea says otherwise. A character keeps its kind: an animal in the idea is that animal, with its own body and the way it stands and moves, wearing nothing unless the idea says so, never a person in costume. A name in GIVEN CAST marked (an object) is a thing, with kind object. Characters named in GIVEN CAST already exist: list them in cast with exactly that name and an empty spec.
- Keep every subject, place and event the idea gives. Decide everything left open.
- A cast spec describes the character alone and at rest: what it looks like, never its pose, what it does in the story, or a story object it holds. An object the story turns on (a lantern, a key, a letter) is its own cast member of kind object.
- A studio, film or series the idea mentions is a request for a visual style only. Invent your own characters, places and story; never use the characters, titles or places of an existing film or series.
- Places named in GIVEN PLACES already exist, each with its own picture. Set the parts that happen there in them, using exactly that place_name, and use every given place at least once.
- Lines under STATED BY THE WRITER are fixed for the whole film: the look sentence keeps the stated MEDIUM and LOOK in the writer's words, and every part's light follows a stated LIGHT."""
BEATS_NOTE = ("\nThis film is long, so each part here is a story BEAT covering several scenes, not one scene: give title and summary "
              "(4 to 6 sentences), and leave place_name, place and light as empty strings.")
SCENES_SYSTEM = f"""You are the writer of one stretch of a short film. From the film's plan and this beat's summary, write the scenes of this beat.
{JSON_RULES}
{{"parts": [{{"title": "2 to 5 words", "place_name": "1 to 3 words", "place": "under 40 words: the empty location, its layout and two or three anchor objects. No people.", "light": "time of day and light, under 12 words", "summary": "2 or 3 sentences: what happens here, in order, and how it ends"}}]}}
RULES
- Write exactly the number of parts asked for. Each part is one place and one unbroken stretch of time.
- Use only the characters in CAST, by exactly those names. Reuse a place_name from KNOWN PLACES, spelled the same, when the story is there again. A place marked (the writer's own) exists already with its own picture: set a scene there wherever the story allows.
- Pick up from WHAT CAME BEFORE and end where this beat's summary ends."""
# One moment as one Shot. Its staging rules are the ones Director's planner has used since the start (director_system.txt).
ONE_SYSTEM = f"""You are the director of ONE short shot made by AI image and video models. An image model draws its first frame, then a video model animates that frame; when the ending must be exact, the image model also draws the last frame. Plan it as one continuous take with no cuts and one clear camera move. It can be in any medium: drawn, painted, 3D animated, stop motion, or photographed live action.
{JSON_RULES}
{{
 "title": "2 to 5 words",
 "logline": "one sentence: what the viewer understands at the end that they did not at the start",
 "look": "ONE sentence that fixes the look: the medium (the one the idea asks for, else the one that suits it best) and its visual style, 3 to 5 named palette colours, and one lighting rule",
 "cast": [{{"name": "one word, letters only", "kind": "one of: {', '.join(CAST_KINDS)}", "spec": "under 40 words, only what can be seen. For a person: age group, build, hair, face, exact garments with their colours, one prop. For anything else: what it is, its size, body shape, colours and markings."}}],
 "place_name": "1 to 3 words",
 "place": "under 40 words: the empty location, its layout and two or three anchor objects. No people.",
 "light": "time of day and light, under 12 words",
 "shot": {{"size": "wide", "camera": "static frame", "cast": ["names of the characters visible"], "start": "caption of the FIRST frame as a still picture, 40 to 80 words", "action": "what moves during the shot, as timed beats, 30 to 100 words", "end": "caption of the LAST frame, under 60 words, or an empty string"}}
}}
HOW TO PLAN (decide in this order)
1. The ending first. Decide what the viewer must understand in the last image: what changed, what someone chose, what it cost. Pick one small visual clue that sets it up and make sure it is already visible in the first frame.
2. Before and after. The first frame shows the BEFORE state only. Nothing that happens later may appear in it: if a lantern flares, it starts dim; if a door opens, it starts closed; if someone arrives, they are not there yet.
3. Timing. Give the setup a beat, put the change in the middle, and keep the last 1 to 2 seconds for the reaction and a quiet hold. A short shot (up to 5 s) holds one action; 6 to 12 s can hold a setup, a turn and a response; a longer one may add one more reversal.
4. Staging, by the kind of action. Movement or chase: map the route (start side, destination, one landmark) and keep screen direction constant. Contact or force: show the load before the swing, hold the camera steady at the moment of contact and keep the point of contact visible. A quiet moment between people: decide which small gesture reveals the change, and give the listener time to react. Light, weather and mood: choose one light event and allow a quiet beat after it. A change of reality: set an ordinary rule, then break exactly one detail while something familiar stays readable.
5. Camera. One move that serves the staging and fits the length.
RULES
- size is one of: {', '.join(SIZES)}. camera is one of: {', '.join(CAMERAS)}.
- start: the shot size and angle, each visible character by name with their pose and where they stand, what they hold or carry, and where in the place this is. Do not describe faces, hair or clothes; reference pictures supply those. No text or captions in the picture.
- action: only motion, in time order, as timed beats that cover the whole length ("0-2s ...", "2-5s ..."). Say who moves and where to. Never mention an event before its beat.
- end: the same place, characters, light and style as start, seen at the end of the camera move, with only the earned change. Leave it empty when the ending need not be exact.
- One to three characters unless the idea asks for more. Every person is an adult unless the idea says otherwise. A character keeps its kind: an animal in the idea is that animal, with its own body and the way it stands and moves, wearing nothing unless the idea says so, never a person in costume. A name in GIVEN CAST marked (an object) is a thing, with kind object. Characters named in GIVEN CAST already exist: list them in cast with exactly that name and an empty spec.
- A place named in GIVEN PLACES already exists with its own picture: set the shot there, using exactly that place_name.
- A cast spec describes the character alone and at rest: what it looks like, never its pose, what it does in the story, or a story object it holds. An object the story turns on (a lantern, a key, a letter) is its own cast member of kind object.
- A studio, film or series the idea mentions is a request for a visual style only. Invent your own characters and place; never use the characters, titles or places of an existing film or series.
- Lines under STATED BY THE WRITER are fixed: the look sentence keeps the stated MEDIUM and LOOK in the writer's words, light follows a stated LIGHT, and the camera follows a stated CAMERA where one from the list fits.
- Keep every subject, place and event the idea gives. Decide everything left open as one concrete plan.
CHECK BEFORE ANSWERING
Does the change read from the pictures alone? Can each character reach what they touch from where they stand? Does the framing show both the hand and its target at the moment of contact? Do left and right, gaze and travel direction stay consistent? Does the first frame avoid showing the outcome?"""
SHOTS_SYSTEM = f"""You are the director of one scene of a short film. Each shot is made in two steps: an image model draws its first frame, then a video model animates that frame for a few seconds. Break the scene into shots.
{JSON_RULES}
{{"shots": [{{"seconds": 4, "size": "wide", "camera": "static frame", "cast": ["names of the characters visible in this shot"], "start": "caption of the FIRST frame as a still picture, 30 to 60 words", "action": "what moves during the shot, 15 to 40 words", "end": ""}}]}}
RULES
- seconds is one whole number from {SHOT_MIN} to {SHOT_MAX}. size is one of: {', '.join(SIZES)}. camera is one of: {', '.join(CAMERAS)}.
- Write exactly the number of shots asked for, and make their seconds add up to the scene's length.
- ONE action and ONE camera move per shot. If two things happen, they are two shots. A fast or complex action gets a static frame.
- start: the shot size and angle, each visible character by name with their pose and where they stand (left, right, centre, near, far), what they hold or carry, and where in the place this is. It shows the moment BEFORE the action: nothing that happens later is in it. Do not describe faces, hair or clothes; reference pictures supply those. No text or captions in the picture.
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


# A studio or film named for its look is turned into a description of that look: the pictures get the style, never the
# name, and never that studio's characters (ADR 0003).
STUDIO_STYLES = (
    (r"pixar", "3D animated feature film style, rounded stylized characters, rich detailed textures, soft global illumination"),
    (r"dreamworks", "3D animated feature film style, expressive caricatured characters, bold cinematic lighting"),
    (r"(?:studio )?ghibli|(?:hayao )?miyazaki", "hand-painted anime feature film style, lush watercolour backgrounds, soft natural light, gentle clean linework"),
    (r"(?:walt )?disney", "classic hand-drawn animated feature film style, fluid expressive characters, painted storybook backgrounds"),
    (r"aardman|wallace (?:and|&) gromit", "clay stop-motion style, handmade sets, visible fingerprints in the clay"),
    (r"laika", "stop-motion puppet film style, handmade miniature sets, moody directional light"),
    (r"spider[ -]?verse", "comic-book 3D animation style, halftone dots, ink lines, offset print colours"),
)
RECENT_DISNEY = "3D animated feature film style, expressive rounded characters, rich colour, soft cinematic lighting"
_NAMES = "|".join(f"(?P<s{i}>{name})" for i, (name, _) in enumerate(STUDIO_STYLES))
_ERA = r"(?P<era>19\d0s|20\d0s|classic|old|early|modern|new|recent)"
_LEAD = r"(?P<lead>\b(?:in the style of|like|inspired by) (?:an? |the )?)"
_TAIL = r"(?P<tail>[ -]?(?:styled?|esque|inspired|like)\b| (?:animated |animation |feature )*(?:film|movie|look|animation)s?\b)"
# anywhere in a text, a name counts only when it is named as a style ("like a Pixar film", "Ghibli-style"); a name on
# its own may be a place or a dog ("Disney World", "Laika the space dog")
STYLE_NAMED = re.compile(rf"(?:{_LEAD})?(?:{_ERA} )?\b(?:{_NAMES})(?:'s)?(?:{_TAIL})?(?(lead)|(?(tail)|(?!)))", re.I)
# in a field that is already a statement of style (the brief's medium and look), the bare name is enough
STYLE_BARE = re.compile(rf"(?:{_LEAD})?(?:{_ERA} )?\b(?:{_NAMES})\b(?:'s)?(?:{_TAIL})?", re.I)


# wordings that can only mean the film is one unbroken shot ("a single shot" alone can be a gunshot or an espresso)
ONE_MOMENT = re.compile(r"\b(?:single|one) (?:continuous|unbroken|long) (?:shot|take)\b|\b(?:a single|in one|in a single|one) take\b"
                        r"|\bone[- ]shot (?:film|video|clip)\b|\bone continuous moment\b", re.I)


def describe_style(words, bare=False):
    """The same words with a studio or film that is named as a style replaced by a description of that style. A decade
    the Creator gave is kept. One pass, so a description is never read again as a name."""
    def swap(m):
        style = STUDIO_STYLES[int(next(k for k, v in m.groupdict().items() if k[0] == "s" and k[1:].isdigit() and v)[1:])][1]
        era = (m.group("era") or "").lower()
        if "disney" in m.group(0).lower() and (era in ("modern", "new", "recent") or era[:3] in ("201", "202")):
            style = RECENT_DISNEY
        return f"{era} {style}" if era[:2] in ("19", "20") else style
    return (STYLE_BARE if bare else STYLE_NAMED).sub(swap, words)


def _plain(words):
    return re.sub(r"[^a-z0-9]+", "", words.lower())


def keep_stated(look, brief):
    """The Film's look sentence, with the medium and look the Creator stated put in front when the planner left them
    out. Spacing, hyphens and case do not count as a difference ("35mm" is "35 mm")."""
    missing = [v for v in (text(brief.get(k), 160).rstrip(" .") for k in ("medium", "look")) if v and _plain(v) not in _plain(look)]
    lead = ", ".join(missing)
    return f"{lead[0].upper()}{lead[1:]}. {look}" if lead else look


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
    return {"seconds": seconds, "shape": shape, "one_moment": bool(ONE_MOMENT.search(prompt))}


def clean_brief(d, prompt=""):
    """A brief in its fixed shape. What the prompt says outright (stated) wins over what the planner made of it."""
    said = stated(prompt)
    try:
        seconds = said["seconds"] or (round(float(d.get("seconds"))) if d.get("seconds") not in (None, "", False) else None)
    except (TypeError, ValueError):
        seconds = None
    shape = said["shape"] or (d.get("shape") if d.get("shape") in SHAPES else None)
    brief = {"seconds": min(MAX_SECONDS, max(MIN_SECONDS, seconds)) if seconds else None, "shape": shape,
             "one_moment": said["one_moment"] or d.get("one_moment") is True}
    for _, key in STATED:
        brief[key] = text(d.get(key), 200)
    for key in ("medium", "look"):  # a statement of style: a studio's name in it is that studio's style
        brief[key] = text(describe_style(brief[key], bare=True), 320)
    if not brief["medium"] and not brief["look"]:  # the planner missed a style the prompt names outright
        named = STYLE_NAMED.search(prompt)
        brief["look"] = describe_style(named.group(0)) if named else ""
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
    parts = [{"title": text(p.get("title"), 80), "place_name": text(p.get("place_name"), 40), "place": text(describe_style(text(p.get("place")))),
              "light": text(p.get("light"), 120), "summary": text(p.get("summary"), 900)}
             for p in d.get("parts") or [] if isinstance(p, dict) and text(p.get("summary"))]
    if not parts or (not beats and any(not p["place"] for p in parts)):
        return None
    return parts[:n]


def cast_kind(said):
    """One of CAST_KINDS from what the planner wrote. Left empty it is a person; a word that is not a kind ("ghost",
    "dragon") is a creature, which is posed in its natural stance and never called an adult person by mistake."""
    kind = text(said, 20).lower()
    return kind if kind in CAST_KINDS else KIND_WORDS.get(kind, "creature" if kind else "person")


def clean_story(d, n, given, beats, objects=(), empty_cast=False):
    parts = clean_parts(d, n, beats)
    cast = []
    for c in d.get("cast") or []:
        name = re.sub(r"[^A-Za-z0-9_]", "", str((c or {}).get("name", "")))[:32] if isinstance(c, dict) else ""
        if name and name.lower() not in (x["name"].lower() for x in cast):
            cast.append({"name": name, "kind": cast_kind(c.get("kind")), "spec": text(describe_style(text(c.get("spec"), 320)), 320)})
    for name in given:  # an Element the Creator named is always in the cast, under its own name and picture
        hit = next((c for c in cast if c["name"].lower() == name.lower()), None)
        kind = "object" if name in objects else (hit or {}).get("kind", "person")  # a saved prop is a thing, whatever the planner wrote
        if hit:
            hit.update(name=name, kind=kind, spec="")
        else:
            cast.append({"name": name, "kind": kind, "spec": ""})
    if not parts or not (cast or empty_cast) or not text(d.get("look")):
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


def clean_shots(d, n, seconds, names, action_limit=400):
    known = {x.lower(): x for x in names}
    shots = []
    for s in d.get("shots") or []:
        if not isinstance(s, dict) or not text(s.get("start")) or not text(s.get("action")):
            continue
        camera = text(s.get("camera"), 40).lower()
        size = text(s.get("size"), 40).lower()
        cast = [known[str(x).lower()] for x in s.get("cast") or [] if str(x).lower() in known]
        # a character or prop the Shot names is in the shot, whatever the cast list says
        said = " ".join(text(s.get(k)) for k in ("start", "action", "end"))
        cast += [x for x in names if x not in cast and re.search(rf"\b{re.escape(x)}\b", said, re.I)]
        shots.append({"seconds": s.get("seconds"), "size": size if size in SIZES else "medium",
                      "camera": camera if camera in CAMERAS else "static frame", "cast": cast[:4],
                      "start": text(describe_style(text(s.get("start")))), "action": text(s.get("action"), action_limit),
                      "end": text(describe_style(text(s.get("end"), 400)), 400)})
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


def clean_one(d, given, objects, seconds):
    """A one-Shot plan in the shape of a story with one part, plus its Shot; None when the reply cannot be used."""
    if not isinstance(d.get("shot"), dict):
        return None
    part = {"title": d.get("title") or "The shot", "place_name": d.get("place_name"), "light": d.get("light"),
            "place": d.get("place") or "the place as its picture shows it",  # a given place needs no words
            "summary": d.get("logline") or d["shot"].get("action")}
    story = clean_story(dict(d, parts=[part]), 1, given, False, objects, empty_cast=True)  # a moment may have no one in it
    if not story:
        return None
    # timed beats for the whole length need more room than a story Shot's one action
    shots = clean_shots({"shots": [d["shot"]]}, 1, seconds, [c["name"] for c in story["cast"]], action_limit=900)
    if not shots:
        return None
    shots[0]["seconds"] = seconds  # one Shot is as long as the Film, not held to a story Shot's few seconds
    return dict(story, shot=shots[0])


def cast_lines(cast):
    def known(c):  # one of the Creator's own Elements: it has a picture, so it needs no description
        return f"an existing {'character' if c.get('kind', 'person') == 'person' else c['kind']} with its own reference picture"
    return "\n".join(f"- {c['name']} ({c.get('kind', 'person')}): {c['spec'] or known(c)}" for c in cast)


def place_key(name):
    """A place name for comparing: "The Harbor" and "harbor" are one place."""
    return re.sub(r"^(?:the|a|an) ", "", re.sub(r"[^a-z0-9 ]+", "", name.lower()).strip())


def add_scenes(outline, parts, seconds):
    """Turn planned parts into Scenes of the Outline, sharing one place record per place name."""
    each = max(SHOT_MIN, round(seconds / max(len(parts), 1)))
    for p in parts:
        key = place_key(p["place_name"] or p["title"])
        i = next((i for i, x in enumerate(outline["places"]) if place_key(x["name"]) == key), None)
        if i is None:
            outline["places"].append({"name": p["place_name"] or p["title"], "spec": p["place"]})
            i = len(outline["places"]) - 1
        elif not outline["places"][i]["spec"]:  # a given place: the planner's words for it help it plan the Shots there
            outline["places"][i]["spec"] = p["place"]  # (the pictures show the Creator's own picture, not these words)
        outline["scenes"].append({"title": p["title"], "place": i, "light": p["light"], "summary": p["summary"],
                                  "seconds": each, "shots": []})


def use_given_places(outline, names):
    """A place the Creator named with @ that no Scene is set in takes the first Scene set in a place the studio would
    have drawn. With more given places than such Scenes, the ones left over stay listed on the Film, unused. Places the
    studio would have drawn that no Scene is set in any more are dropped."""
    given = {place_key(x) for x in names}
    is_given = lambda i: place_key(outline["places"][i]["name"]) in given
    for i in range(len(outline["places"])):
        if is_given(i) and not any(sc["place"] == i for sc in outline["scenes"]):
            free = next((sc for sc in outline["scenes"] if not is_given(sc["place"])), None)
            if free:
                free["place"] = i
    used = {sc["place"] for sc in outline["scenes"]}
    keep = [i for i in range(len(outline["places"])) if i in used or is_given(i)]
    outline["places"] = [outline["places"][i] for i in keep]
    for sc in outline["scenes"]:
        sc["place"] = keep.index(sc["place"])


def is_one_shot(brief, seconds, video_model):
    """Whether a Film is planned as one Shot: the prompt is one moment, and its video Model makes a clip that long."""
    return brief["one_moment"] and seconds <= video_can(video_model or "ltx")["max_seconds"]


def one_shot(job, idea, seconds, size, brief, given, objects, own_places):
    """The Outline of a Film that is one moment: one Scene with one Shot, planned in a single call. One Shot is in one
    place, so only the first place the Creator named is used."""
    own_places = own_places[:1]
    update(job["id"], stage="Planning the shot", progress=0.3)
    asked = (f"IDEA: {idea}\nLENGTH: {seconds} seconds"
             + (f"\nGIVEN CAST: {', '.join(x + (' (an object)' if x in objects else '') for x in given)}" if given else "")
             + (f"\nGIVEN PLACES: {', '.join(own_places)}" if own_places else "") + stated_lines(brief))
    plan = ask_json(job, ONE_SYSTEM, asked, lambda d: clean_one(d, given, objects, seconds), "Shot")
    outline = {"title": plan["title"], "logline": plan["logline"], "look": keep_stated(describe_style(plan["look"]), brief),
               "cast": plan["cast"], "places": [{"name": x, "spec": ""} for x in own_places], "scenes": []}
    add_scenes(outline, plan["parts"], seconds)
    use_given_places(outline, own_places)
    outline["scenes"][0].update(seconds=seconds, shots=[plan["shot"]])
    return {"kind": "outline", "outline": outline, "brief": brief, "seconds": seconds, "size": size}


def run_outline(job):
    """Write a Film's Outline: the story, then (for a long film) each beat's Scenes, then each Scene's Shots."""
    p = job["params"]
    comfy_free()  # the planner needs GPU memory too
    idea = plain_names(p["prompt"])
    update(job["id"], stage="Reading your prompt", progress=0.01)
    brief = read_brief(job, idea)
    idea = describe_style(idea)  # from here on the planner works from the style, not from a studio's name
    seconds, size = settle(p, brief)
    wishes = stated_lines(brief)
    named = mentioned(p["prompt"])  # the Creator's saved Elements: characters and props join the cast, locations are places
    given = [e["name"] for e in named if e["kind"] in ("character", "prop")]
    objects = [e["name"] for e in named if e["kind"] == "prop"]
    own_places = [e["name"] for e in named if e["kind"] == "location"]
    if is_one_shot(brief, seconds, p.get("video_model")):
        return one_shot(job, idea, seconds, size, brief, given, objects, own_places)
    n = scene_count(seconds)
    beats = n > PART_LIMIT
    n_parts = min(math.ceil(n / PART_LIMIT), 2 * PART_LIMIT) if beats else n
    update(job["id"], stage="Writing the story", progress=0.02)
    asked = (f"IDEA: {idea}\nLENGTH: {seconds} seconds\nPARTS: exactly {n_parts}"
             + (f"\nGIVEN CAST: {', '.join(x + (' (an object)' if x in objects else '') for x in given)}" if given else "")
             + (f"\nGIVEN PLACES: {', '.join(own_places)}" if own_places else "") + wishes)
    story = ask_json(job, STORY_SYSTEM + (BEATS_NOTE if beats else ""), asked,
                     lambda d: clean_story(d, n_parts, given, beats, objects), "Story")
    outline = {"title": story["title"], "logline": story["logline"], "look": keep_stated(describe_style(story["look"]), brief),
               "cast": story["cast"],
               "places": [{"name": x, "spec": ""} for x in own_places], "scenes": []}
    film = f"FILM: {outline['title']}. {outline['logline']}\nLOOK: {outline['look']}\nCAST:\n{cast_lines(outline['cast'])}{wishes}"
    if beats:
        before = "The film begins here."
        for i, beat in enumerate(story["parts"]):
            update(job["id"], stage=f"Writing the scenes of part {i + 1} of {len(story['parts'])}", progress=0.05 + 0.25 * i / len(story["parts"]))
            k = min(max(1, round(n / len(story["parts"]))), PART_LIMIT + 2)
            known = ", ".join(x["name"] + (" (the writer's own)" if x["name"] in own_places else "") for x in outline["places"]) or "none yet"
            parts = ask_json(job, SCENES_SYSTEM, f"{film}\nKNOWN PLACES: {known}\nWHAT CAME BEFORE: {before}\n"
                             f"THIS BEAT: {beat['title']}. {beat['summary']}\nPARTS: exactly {k}",
                             lambda d, k=k: clean_parts(d, k), "Scenes")
            add_scenes(outline, parts, seconds * len(parts) / n)
            before = parts[-1]["summary"]
    else:
        add_scenes(outline, story["parts"], seconds)
    use_given_places(outline, own_places)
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
