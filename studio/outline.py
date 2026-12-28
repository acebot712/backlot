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

from . import models
from .elements import mentioned, plain_names
from .comfy import free_mac as comfy_free
from .jobs import record_inputs, update
from .llm import ask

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
 "look": "ONE sentence that fixes the look of every picture: the medium (the one the idea asks for, else the one that suits it best) and its visual style, 3 to 5 named palette colours, and one lighting rule. It names no person, garment or object: it is added to every picture, the empty places too",
 "cast": [{{"name": "one word, letters only", "kind": "one of: {', '.join(CAST_KINDS)}", "spec": "under 40 words, only what can be seen. For a person: age group, build, hair, face, exact garments with their colours, and nothing in the hands. For anything else: what it is, its size, body shape, colours and markings."}}],
 "parts": [{{"title": "2 to 5 words", "place_name": "1 to 3 words", "place": "under 40 words: the empty location, its layout and two or three anchor objects. No people.", "light": "time of day and light, under 12 words", "summary": "2 or 3 sentences: what happens here, in order, and how it ends"}}]
}}
RULES
- Write exactly the number of parts asked for. Each part is one place and one unbroken stretch of time. Reuse the same place_name, spelled the same, whenever the story returns to a place.
- Give the story a beginning, a turn and an ending the pictures can show without words. Prefer action and reaction to talk.
- Two to four characters unless the idea asks for more. Every person is an adult unless the idea says otherwise. A character keeps its kind: an animal in the idea is that animal, with its own body and the way it stands and moves, wearing nothing unless the idea says so, never a person in costume. A name in GIVEN CAST marked (an object) is a thing, with kind object. Characters named in GIVEN CAST already exist: list them in cast with exactly that name and an empty spec.
- Keep every subject, place and event the idea gives. Decide everything left open.
- Invent no story fact: no event, character, object, magic or change of place that the idea does not say or plainly imply. A plain thing stays plain: nothing glows, sparkles or floats unless the idea says so. Staging is yours: where everyone stands, the camera, the order of small movements.
- A cast spec describes the character alone and at rest: what it looks like, never its pose, what it does in the story, or a story object it holds. An object the story turns on (a kettle, a key, a letter) is its own cast member of kind object.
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
 "look": "ONE sentence that fixes the look: the medium (the one the idea asks for, else the one that suits it best) and its visual style, 3 to 5 named palette colours, and one lighting rule. It names no person, garment or object: it is added to every picture, the empty places too",
 "cast": [{{"name": "one word, letters only", "kind": "one of: {', '.join(CAST_KINDS)}", "spec": "under 40 words, only what can be seen. For a person: age group, build, hair, face, exact garments with their colours, and nothing in the hands. For anything else: what it is, its size, body shape, colours and markings."}}],
 "place_name": "1 to 3 words",
 "place": "under 40 words: the empty location, its layout and two or three anchor objects. No people.",
 "light": "time of day and light, under 12 words",
 "shot": {{"size": "wide", "camera": "static frame", "cast": ["names of the characters visible"], "start": "caption of the FIRST frame as a still picture, 40 to 80 words", "action": "what moves during the shot, as timed beats, 30 to 100 words", "end": "caption of the LAST frame, under 60 words, or an empty string", "sound": "what is heard during the shot: one to three sounds, 3 to 10 words in all, the ones that what moves would make, in the order they happen (a cup set down, rain on glass). Never more than three. No music, no speech"}}
}}
HOW TO PLAN (decide in this order)
1. The ending first. Decide what the viewer must understand in the last image: what changed, what someone chose, what it cost. Pick one small visual clue that sets it up and make sure it is already visible in the first frame.
2. Before and after. The first frame shows the BEFORE state only. Nothing that happens later may appear in it: if a cup is filled, it starts empty; if a door opens, it starts closed; if someone arrives, they are not there yet.
3. Timing. Give the setup a beat, put the change in the middle, and keep the last 1 to 2 seconds for the reaction, which is itself a small motion. A short shot (up to 5 s) holds one action; 6 to 12 s can hold a setup, a turn and a response; a longer one may add one more reversal.
4. Staging, by the kind of action. Movement or chase: map the route (start side, destination, one landmark) and keep screen direction constant. Contact or force: show the load before the swing, hold the camera steady at the moment of contact and keep the point of contact visible. A quiet moment between people: decide which small gesture reveals the change, and give the listener time to react. Light, weather and mood: choose one light event and let the reaction follow it. A change of reality: set an ordinary rule, then break exactly one detail while something familiar stays readable.
5. Camera. One move that serves the staging and fits the length.
RULES
- size is one of: {', '.join(SIZES)}. camera is one of: {', '.join(CAMERAS)}.
- start: the shot size and angle, each visible character by name with their pose and where they stand, what they hold or carry, and where in the place this is. Do not describe faces, hair or clothes; reference pictures supply those. No text or captions in the picture.
- action: only motion, in time order, as timed beats that cover the whole length ("0-2s ...", "2-5s ..."). Say who moves and where to. Never mention an event before its beat.
- An action is something that character's own body can do, by its kind. An animal uses its mouth, nose and paws the way that animal does: it does not lift, carry or hold things the way a person does, unless the idea says it is that sort of story. Where the idea asks for something the body cannot do, stage the nearest thing it can.
- A character can reach what it touches from where the first frame puts it, in the time its beat gives it.
- Every beat has motion. Never ask for stillness ("holds still", "remains", "pauses", "holds the pose").
- end: the same place, characters, light and style as start, seen at the end of the camera move, with only the earned change. Leave it empty when the ending need not be exact.
- One to three characters unless the idea asks for more. Every person is an adult unless the idea says otherwise. A character keeps its kind: an animal in the idea is that animal, with its own body and the way it stands and moves, wearing nothing unless the idea says so, never a person in costume. A name in GIVEN CAST marked (an object) is a thing, with kind object. Characters named in GIVEN CAST already exist: list them in cast with exactly that name and an empty spec.
- A place named in GIVEN PLACES already exists with its own picture: set the shot there, using exactly that place_name.
- A cast spec describes the character alone and at rest: what it looks like, never its pose, what it does in the story, or a story object it holds. An object the story turns on (a kettle, a key, a letter) is its own cast member of kind object.
- A studio, film or series the idea mentions is a request for a visual style only. Invent your own characters and place; never use the characters, titles or places of an existing film or series.
- Lines under STATED BY THE WRITER are fixed: the look sentence keeps the stated MEDIUM and LOOK in the writer's words, light follows a stated LIGHT, and the camera follows a stated CAMERA where one from the list fits.
- Keep every subject, place and event the idea gives. Decide everything left open as one concrete plan.
- Invent no story fact: no event, character, object, magic or change of place that the idea does not say or plainly imply. A plain thing stays plain: nothing glows, sparkles or floats unless the idea says so. Staging is yours: where everyone stands, the camera, the order of small movements.
CHECK BEFORE ANSWERING
Does the change read from the pictures alone? Can each character reach what they touch from where they stand? Does the framing show both the hand and its target at the moment of contact? Do left and right, gaze and travel direction stay consistent? Does the first frame avoid showing the outcome?"""
SHOTS_SYSTEM = f"""You are the director of one scene of a short film. Each shot is made in two steps: an image model draws its first frame, then a video model animates that frame for a few seconds. Break the scene into shots.
{JSON_RULES}
{{"shots": [{{"seconds": 4, "size": "wide", "camera": "static frame", "cast": ["names of the characters visible in this shot"], "start": "caption of the FIRST frame as a still picture, 30 to 60 words", "action": "what moves during the shot, 15 to 40 words", "end": "", "sound": "what is heard during the shot: one to three sounds, 3 to 10 words in all, the ones that what moves would make, in the order they happen (a cup set down, rain on glass). Never more than three. No music, no speech"}}]}}
RULES
- seconds is one whole number from {SHOT_MIN} to {SHOT_MAX}. size is one of: {', '.join(SIZES)}. camera is one of: {', '.join(CAMERAS)}.
- Write exactly the number of shots asked for, and make their seconds add up to the scene's length.
- ONE action and ONE camera move per shot. If two things happen, they are two shots. A fast or complex action gets a static frame.
- A contact and what it causes are two shots: the shot with the touch, grab or lift ends on the contact, and the next shot shows what follows from it. Never join a cause to its effect in one action ("causing", "which makes", "so that").
- An action is something that character's own body can do, by its kind. An animal uses its mouth, nose and paws the way that animal does: it does not lift, carry or hold things the way a person does, unless the idea says it is that sort of story. Where the idea asks for something the body cannot do, stage the nearest thing it can ("the dog closes its jaws on the stick and raises its head").
- A character can reach what it touches from where the first frame puts it: within a step or two for a short shot.
- Every shot has motion. Never ask for stillness ("holds still", "remains", "pauses", "holds the pose"): if nothing else moves, the eyes or hands settle on something named, or the camera pushes in slowly.
- start: the shot size and angle, each visible character by name with their pose and where they stand (left, right, centre, near, far), what they hold or carry, and where in the place this is. It shows the moment BEFORE the action: nothing that happens later is in it. Do not describe faces, hair or clothes; reference pictures supply those. No text or captions in the picture.
- action: only motion, in time order, as one or two beats ("she takes two steps, then raises the cup"). Say who moves and where to. Do not describe appearance or the place again.
- end: leave it as an empty string, except when the scene needs this shot to finish on an exact picture (a reveal, an object now in a hand, a door now open). Then write the LAST frame in under 40 words: the same framing and camera position as start, with only that one change.
- Each shot is a new camera setup on the same place. Vary the shot size from one shot to the next, keep each character on the same side of the frame through the scene, and open the scene with a wide shot that shows where everyone is.
- Use only the characters in CAST, by exactly those names. A shot of the place alone has an empty cast.
- Invent no story fact: no event, character, object, magic or change of place that the idea does not say or plainly imply. A plain thing stays plain: nothing glows, sparkles or floats unless the idea says so. Staging is yours: where everyone stands, the camera, the order of small movements.
- When the film has a stated CAMERA or PACING, follow it in every shot that allows it, still choosing camera from the list."""


CHAIN_ACTIONS = 3  # the most one Shot carries on a Model that chains: its action and two more
# On a video Model that chains (wan.wan_chain_graph), a Shot can carry on through further actions without a cut: each
# is made as its own part, starting on the last frame of the part before. So the planner is asked to cut only for a new
# camera setup, and to keep what follows in the same setup in the same Shot. Built from SHOTS_SYSTEM, rule for rule.
_CHAIN_RULES = (
    ('"action": "what moves during the shot, 15 to 40 words", ',
     '"action": "what moves first, 15 to 40 words", "then": ["what moves next in the same camera setup, written like action"], '),
    (f"- seconds is one whole number from {SHOT_MIN} to {SHOT_MAX}.",
     f"- seconds is one whole number for the whole shot: {SHOT_MIN} to {SHOT_MAX} for each of its actions, so a shot with one entry in then "
     f"lasts {2 * SHOT_MIN} to {2 * SHOT_MAX} and one with two lasts {3 * SHOT_MIN} to {3 * SHOT_MAX}."),
    ("- ONE action and ONE camera move per shot. If two things happen, they are two shots.",
     f"- ONE camera setup and ONE camera move per shot, carried through one to {CHAIN_ACTIONS} actions with no cut. The first action is "
     "\"action\"; each thing that happens next in the same camera setup is one string in \"then\" (none, one or two), in time order. "
     "then is an empty list when the shot has one action. Start a new shot only when the camera setup changes."),
    ("- A contact and what it causes are two shots: the shot with the touch, grab or lift ends on the contact, and the next shot shows what follows from it.",
     "- A contact and what it causes are two actions: the action with the touch, grab or lift ends on the contact, and the next one (in then, "
     "or the next shot) shows what follows from it."),
    ("- end: leave it as an empty string,", "- end: the last frame after the shot's final action. Leave it as an empty string,"),
)


SAYS_MAX = 24  # the most words one Shot's line has: about ten seconds of speech
# A Film with speech: a Shot may carry one line that one character says aloud. Such a Shot is filmed by a Model that
# makes the voice and moves the lips with it (films.py), so it is framed for a face and holds one speaker.
_SPEECH_RULES = (
    ('"sound": "what is heard during the shot:',
     '"says": "the words one character speaks aloud in this shot, or an empty string", "speaker": "the name of the character who says them, or an empty string", '
     '"sound": "what is heard during the shot:'),
    ("- Use only the characters in CAST, by exactly those names.",
     f"- says: this film has speech. Give a line to the shots where a character would speak: plain words as spoken, no quotation marks, "
     f"no stage directions, at most {SAYS_MAX} words, one speaker a shot. A shot with a line is a medium or close-up shot of its speaker, who faces "
     "the camera or the person spoken to, and lasts long enough to say it at an unhurried pace. Leave says and speaker empty in a shot with no "
     "speech. Do not put the words in start or action.\n- Use only the characters in CAST, by exactly those names."),
)


def shots_system(chain, speech=False):
    """The system prompt for a Scene's Shots: SHOTS_SYSTEM, with the rules a chaining Model changes and, for a Film
    with speech, the line a Shot may carry."""
    text = SHOTS_SYSTEM
    for old, new in _CHAIN_RULES if chain else ():
        text = text.replace(old, new)
    for old, new in _SPEECH_RULES if speech else ():
        assert old in text
        text = text.replace(old, new)
    return text


def chains(video_model):
    """Whether this video Model makes a Shot of several actions as one clip, part by part (Wan 2.2 and its fine-tunes)."""
    m = models.MODELS.get(video_model or models.DEFAULT["video"], {})
    can = models.can("video", video_model)
    return m.get("runner") == "wan" and can.get("start") == "required" and bool(can.get("end"))


def actions(shot):
    """What happens in a Shot, in order: its action, then what follows in the same camera setup."""
    return [shot["action"], *(shot.get("then") or [])]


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
             "one_moment": said["one_moment"] or d.get("one_moment") is True,
             "one_moment_stated": said["one_moment"]}  # said outright ("one continuous shot"), not the planner's reading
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


def fit_seconds(shots, total, parts=None):
    """Shot lengths as whole seconds that add up to total where the count allows it: SHOT_MIN to SHOT_MAX for each
    action a Shot carries (parts: how many each has; one when not given)."""
    parts = list(parts or [1] * len(shots))
    low, high = [SHOT_MIN * k for k in parts], [SHOT_MAX * k for k in parts]
    secs = [min(high[i], max(low[i], round(float(s) if str(s).replace(".", "", 1).isdigit() else SHOT_TARGET * parts[i]))) for i, s in enumerate(shots)]
    room = lambda limit, sign: [sign * (secs[i] - limit[i]) for i in range(len(secs))]   # how far each is from its limit
    while sum(secs) > total and max(room(low, 1)) > 0:
        secs[room(low, 1).index(max(room(low, 1)))] -= 1
    while sum(secs) < total and max(room(high, -1)) > 0:
        secs[room(high, -1).index(max(room(high, -1)))] += 1
    return secs


def split_actions(action, then, seconds):
    """A chaining Model's Shot as (its first action, the actions that follow). The planner is asked to list what
    follows in "then", but asked for a Shot of eight seconds it wrote every action into "action" as sentences and left
    the list empty (a real run, 2026-12-26). So a Shot longer than one part can hold has its action divided by
    sentence into the parts its length needs, in order; what the planner did list is kept after them."""
    listed = [then] if isinstance(then, str) else then if isinstance(then, list) else []
    listed = [text(x, 400) for x in listed if text(x)][:CHAIN_ACTIONS - 1]
    try:
        needed = math.ceil(float(seconds) / SHOT_MAX)
    except (TypeError, ValueError):
        needed = 1
    parts = min(CHAIN_ACTIONS, max(needed, 1 + len(listed))) - len(listed)   # how many the action itself should make
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", action) if x.strip()]
    if parts < 2 or len(sentences) < parts:
        return action, listed
    size, extra = divmod(len(sentences), parts)
    groups, at = [], 0
    for i in range(parts):   # in order, the earlier parts taking the odd sentence
        take = size + (1 if i < extra else 0)
        groups.append(" ".join(sentences[at:at + take]))
        at += take
    return groups[0], (groups[1:] + listed)[:CHAIN_ACTIONS - 1]


def clean_shots(d, n, seconds, names, action_limit=400, chain=False):
    known = {x.lower(): x for x in names}
    shots = []
    for s in d.get("shots") or []:
        if not isinstance(s, dict) or not text(s.get("start")) or not text(s.get("action")):
            continue
        camera = text(s.get("camera"), 40).lower()
        size = text(s.get("size"), 40).lower()
        cast = [known[str(x).lower()] for x in s.get("cast") or [] if str(x).lower() in known]
        # a character or prop the Shot names is in the shot, whatever the cast list says
        action, then = split_actions(text(s.get("action"), action_limit), s.get("then"), s.get("seconds")) if chain else (text(s.get("action"), action_limit), [])
        said = " ".join([text(s.get(k)) for k in ("start", "action", "end")] + then)
        cast += [x for x in names if x not in cast and re.search(rf"\b{re.escape(x)}\b", said, re.I)]
        line = " ".join(text(s.get("says"), 400).replace('"', "").split()[:SAYS_MAX])
        speaker = known.get(str(s.get("speaker") or "").lower()) or (cast[0] if cast else "")
        if line and speaker and speaker not in cast:
            cast.insert(0, speaker)
        shots.append({"seconds": s.get("seconds"), "size": size if size in SIZES else "medium",
                      "camera": camera if camera in CAMERAS else "static frame", "cast": cast[:4],
                      "start": text(describe_style(text(s.get("start")))), "action": action,
                      "end": text(describe_style(text(s.get("end"), 400)), 400), "sound": text(s.get("sound"), 160),
                      **({"then": then} if then else {}),
                      **({"says": line, "speaker": speaker} if line and speaker else {})})
    if not shots:
        return None
    shots = shots[:max(n, 1) + 2]
    fit = lambda: fit_seconds([s["seconds"] for s in shots], seconds, [len(actions(s)) for s in shots])
    while chain and sum(fit()) < seconds:
        # the Shots cannot fill the scene: a real plan came back as two Shots for twenty seconds, and stopped at
        # fifteen. The Shot with the most sentences still in one action gives one of them up as a further action.
        count = lambda x: len([y for y in re.split(r"(?<=[.!?])\s+", x["action"]) if y.strip()])
        wide = max((x for x in shots if len(actions(x)) < CHAIN_ACTIONS and count(x) > 1), key=count, default=None)
        if wide is None:
            break
        first, more = split_actions(wide["action"], [], 2 * SHOT_MAX)
        wide["action"], wide["then"] = first, (more + (wide.get("then") or []))[:CHAIN_ACTIONS - 1]
    for s, sec in zip(shots, fit()):
        s["seconds"] = sec
    return shots


# Rules a plan must keep, checked without a model. Each is worded for the planner (it is sent back with the reason) and
# for the Creator (the Storyboard shows what a Shot still breaks, worked out from the plan as it stands). Only wordings that cannot mean anything else count.
# ---------------------------------------------------------------- a plan the Creator wrote
# The planner writes a Film scene by scene, and does not remember from one scene to the next what a character is
# wearing: in the first long Film it planned (2026-12-27) she undressed six times. A Creator, or whoever directs for
# them, may hand the whole plan in instead: the look, the cast, the places, and every Shot. Such a plan can also say
# what each character looks like in each state it passes through (its looks: dressed, then in lingerie, then nude) and
# which of them a Shot shows (wears). A picture is drawn of each look, and a Shot's frames are drawn from the picture of
# the look it shows, so nothing is reset at a cut. The looks are in story order, and a plan that goes back to an
# earlier one is refused unless it says that is meant ("wardrobe": "free").

def given_plan(plan, given=()):
    """An Outline from a plan written by hand: {"title", "look", "cast": [{"name", "kind", "spec"}], "places": [{"name",
    "spec"}], "looks": [{"cast", "name", "spec"}], "scenes": [{"title", "summary", "place": a place's name, "light",
    "shots": [a Shot as the planner writes one, with "wears": the name of a look]}]}. Refuses, with every fault in one
    sentence each, a plan a Film cannot be made from. given: the Creator's Elements the prompt named, always in the cast."""
    from .errors import Refused
    if not isinstance(plan, dict):
        raise Refused(400, "A plan is an object with a look, places and scenes.")
    cast = []
    for c in plan.get("cast") or []:
        name = re.sub(r"[^A-Za-z0-9_]", "", str((c or {}).get("name", "")))[:32] if isinstance(c, dict) else ""
        if name and name.lower() not in (x["name"].lower() for x in cast):
            cast.append({"name": name, "kind": cast_kind(c.get("kind")), "spec": "" if name in given else text(c.get("spec"), 320)})
    cast += [{"name": n, "kind": "person", "spec": ""} for n in given if n.lower() not in (x["name"].lower() for x in cast)]
    names = [c["name"] for c in cast]
    places = [{"name": text(p.get("name"), 80), "spec": text(p.get("spec"), 400)} for p in plan.get("places") or [] if isinstance(p, dict) and text(p.get("name"), 80)]
    looks = []
    for lk in plan.get("looks") or []:
        who, name = str((lk or {}).get("cast") or ""), re.sub(r"[^a-z0-9_ -]", "", str((lk or {}).get("name") or "").lower()).strip()[:32]
        if who in names and name and text(lk.get("spec"), 500) and (who, name) not in ((x["cast"], x["name"]) for x in looks):
            looks.append({"cast": who, "name": name, "spec": text(lk.get("spec"), 500)})
    faults = []
    if not text(plan.get("look")):
        faults.append("The plan has no look.")
    if not places:
        faults.append("The plan has no places.")
    scenes = []
    for s, sc in enumerate(plan.get("scenes") or []):
        if not isinstance(sc, dict):
            continue
        at = next((i for i, p in enumerate(places) if p["name"].lower() == str(sc.get("place") or "").lower()), None)
        if at is None:
            faults.append(f"Scene {s + 1} is set in a place the plan does not have.")
            continue
        asked = [x for x in sc.get("shots") or [] if isinstance(x, dict)]
        total = sum(min(CHAIN_ACTIONS * SHOT_MAX, max(SHOT_MIN, int(x.get("seconds") or SHOT_TARGET))) for x in asked)
        shots = clean_shots({"shots": asked}, len(asked), total, names, action_limit=600, chain=True) if asked else None
        if not shots or len(shots) != len(asked):
            faults.append(f"Scene {s + 1}: every Shot needs a first frame (start) and an action.")
            continue
        for shot, said in zip(shots, asked):
            wears = said.get("wears")
            wears = {n: str(wears).lower() for n in shot["cast"]} if isinstance(wears, str) else {str(k): str(v).lower() for k, v in (wears or {}).items()}
            wears = {n: w for n, w in wears.items() if (n, w) in ((x["cast"], x["name"]) for x in looks)}
            if wears:
                shot["wears"] = wears
            if said.get("continues"):
                shot["continues"] = True
            if said.get("moves") and shot.get("end"):  # the Shot ends with a character somewhere else in the frame (films.reads_step)
                shot["moves"] = True
        faults += [f"Scene {s + 1}, {f}" for f in plan_faults([], shots, cast)]
        scenes.append({"title": text(sc.get("title"), 80) or f"Scene {s + 1}", "summary": text(sc.get("summary"), 400), "place": at,
                       "light": text(sc.get("light"), 200), "seconds": sum(x["seconds"] for x in shots), "shots": shots})
    if not scenes and not faults:
        faults.append("The plan has no scenes.")
    if plan.get("wardrobe") != "free":
        faults += wardrobe_faults(looks, scenes)
    if faults:
        raise Refused(400, " ".join(faults)[:1500])
    return {"title": text(plan.get("title"), 80) or "Untitled film", "logline": text(plan.get("logline"), 300), "look": text(plan.get("look"), 400),
            "cast": cast[:8], "places": places, "looks": looks, "scenes": scenes}


def wardrobe_faults(looks, scenes):
    """Where a character goes back to an earlier look: the looks are in story order, so each Shot shows the same look as
    the Shot before with that character, or a later one."""
    order = {(lk["cast"], lk["name"]): i for i, lk in enumerate(looks)}
    last, faults = {}, []
    for s, sc in enumerate(scenes):
        for n, shot in enumerate(sc["shots"]):
            for who, look in (shot.get("wears") or {}).items():
                if who in last and order[(who, look)] < order[(who, last[who])]:
                    faults.append(f"Scene {s + 1}, Shot {n + 1}: {who} is {look} again after being {last[who]}. "
                                  "A look comes back only when the plan says the wardrobe is free.")
                last[who] = look
    return faults


CAUSE_WORDS = re.compile(r"\b(?:causing|which (?:makes|causes|sets off|triggers)|so that|triggering)\b", re.I)
STILL_WORDS = re.compile(r"\b(?:holds? (?:perfectly |very )?still|stands? (?:perfectly )?(?:still|motionless)|remains? (?:still|motionless|frozen|in place|unmoving)|"
                         r"stays? (?:still|frozen)|hold(?:s|ing) the pose)\b", re.I)
CAMERA_CLAUSE = re.compile(r"\b(?:the )?(?:camera|frame|shot) [^,.;]*", re.I)  # "the camera remains still" is a static frame, not a still subject
ARRIVES = re.compile(r"\b(?:enters?|arrives?|appears?|emerges?|returns?|(?:walks?|steps?|comes?|runs?|rides?|flies|drives?) in(?:to)?)\b", re.I)
HELD_WORDS = re.compile(r"\b(?:holding|carrying|clutching|gripping|wielding|grasping)\b", re.I)
# a person's spec is added to every Shot they are in, so a pose or a held thing in it is drawn in every frame: the
# teapot never leaves the hand, the hands never leave the pockets
POSED_WORDS = re.compile(r"\b(?:holds?|carries|clutches|grips|hands? (?:in|on|behind)|arms? (?:crossed|folded)|sitting|seated|kneeling|leaning|standing)\b", re.I)
UPRIGHT_WORDS = re.compile(r"\bon (?:(?:its|his|her|their|two) )?hind legs\b|\bstanding upright\b|\bupright on\b", re.I)


# an effect a plain story does not have, and the words in an idea that make such an effect its own (a light source, a
# fantasy): with none of either in what the Creator asked for, the planner made the effect up
EFFECT_WORDS = re.compile(r"\b(?:glow(?:s|ing|ed)?|magic(?:al|ally)?|sparkl(?:e|es|ing)|shimmer(?:s|ing)?|enchanted|luminous|ignit(?:e|es|ing)|levitat(?:e|es|ing)|"
                          r"floats? in (?:the|mid)[ -]?air)\b", re.I)
EFFECT_SOURCES = re.compile(r"glow|magic|sparkl|shimmer|enchant|lumin|ignit|levitat|float|wizard|witch|spell|fairy|faerie|dragon|ghost|spirit|fantas|myth|dream|"
                            r"sci-?fi|neon|fire|flame|candle|lamp|lantern|torch|\bstars?\b|starry|moon|\bsun\b|sunset|sunrise|lightning|screen|laser|crystal|potion|alien|robot|superhero|power", re.I)


def invented(words, asked):
    """The effect word in a planner's text that nothing the Creator asked for calls for, or None. asked is the idea
    with the look it states; None (not known) never faults."""
    hit = EFFECT_WORDS.search(words) if asked is not None and not EFFECT_SOURCES.search(asked) else None
    return hit.group(0).lower() if hit else None


def invented_fault(what, word):
    return f"{what} adds \"{word}\", which the idea does not ask for. Invent no story fact: keep it plain."


CAUSE_FAULT = "The action joins a cause to its effect. Keep only the contact in this shot, ending on it; its effect belongs to the shot after it."


def shot_faults(shot, cast, asked=None):
    """The rules one planned Shot breaks, each as a sentence; [] when it breaks none. asked: see invented()."""
    faults, action = [], " ".join(actions(shot))   # every action of the Shot: the rules are about each of them
    word = invented(f"{shot['start']} {action} {shot.get('end') or ''}", asked)
    if word:
        faults.append(invented_fault("The shot", word))
    if CAUSE_WORDS.search(action):
        faults.append(CAUSE_FAULT)
    if STILL_WORDS.search(CAMERA_CLAUSE.sub("", action)):
        faults.append("The action asks for stillness. Every shot has motion: say what moves, or let the camera push in slowly.")
    if not ARRIVES.search(action):  # someone who arrives during the Shot is rightly not in its first frame
        for c in cast:  # only the cast's own names as written (a cast member called Will is not the word "will")
            if re.search(rf"\b{re.escape(c['name'])}\b", action) and not re.search(rf"\b{re.escape(c['name'])}\b", shot["start"], re.I):
                faults.append(f"The action uses {c['name']}, which the first frame does not show. Put {c['name']} in the first frame, within reach.")
    return faults


def spec_faults(c, cast, asked=None):
    """The rules one cast spec breaks: it must describe the character alone and at rest, with nothing made up."""
    faults, spec = [], c.get("spec") or ""
    if invented(spec, asked):
        faults.append(invented_fault(f"The spec of {c['name']}", invented(spec, asked)))
    if c.get("kind", "person") == "person" and (HELD_WORDS.search(spec) or POSED_WORDS.search(spec)):
        faults.append(f"The spec of {c['name']} gives a pose or something held. Describe only how {c['name']} looks: body, hair, face and "
                      "clothes. What they hold or do belongs in the Shots.")
    # an object may hold its own parts ("a lantern holding a candle")
    if c.get("kind", "person") not in ("person", "object") and HELD_WORDS.search(spec):
        faults.append(f"The spec of {c['name']} says what it holds. Describe it alone: what it holds gets its own entry in the cast, of kind object.")
    if c.get("kind") == "animal" and UPRIGHT_WORDS.search(spec):
        faults.append(f"The spec of {c['name']} poses an animal upright like a person. Describe the animal as it is, with no pose.")
    for other in cast:
        if other["name"] != c["name"] and re.search(rf"\b{re.escape(other['name'])}\b", spec):  # as written: Rusty is not "rusty"
            faults.append(f"The spec of {c['name']} names {other['name']}. Describe each character alone.")
    return faults


def plan_faults(cast, shots, known=None, asked=None):
    """Every fault of the cast specs and Shots of one planner reply, in order. known is the cast the Shots may name
    when the reply itself carries none (a Scene's Shots, planned after the story). asked: see invented()."""
    numbered = len(shots) > 1  # the planner is told which Shot of the Scene broke the rule
    return ([f for c in cast for f in spec_faults(c, cast, asked)]
            + [f"Shot {i + 1}: {f}" if numbered else f for i, s in enumerate(shots) for f in shot_faults(s, known or cast, asked)])


def asked_for(idea, brief=None):
    """What the Creator asked for, as the checks read it: the idea and the look, medium and light it states."""
    return " ".join([idea] + [(brief or {}).get(k) or "" for k in ("medium", "look", "light")])


def broke_note(faults):
    return "\nYOUR LAST PLAN BROKE THESE RULES. Write it again and keep all of them:\n" + "\n".join(f"- {f}" for f in faults)


def kept_rules(job, system, brief, check, what, faults_of):
    """A plan from the planner, sent back once with the reasons when it breaks a rule a check can see. The second
    plan is kept only when it breaks fewer rules; otherwise the first stands and the Storyboard says what it breaks."""
    plan = ask_json(job, system, brief, check, what)
    faults = faults_of(plan)
    if faults:
        try:
            again = ask_json(job, system, brief + broke_note(faults), check, what, tries=2)
        except RuntimeError as e:
            if str(e) == "Cancelled":
                raise
            again = None  # the second try could not be read: the first plan stands
        if again is not None and len(faults_of(again)) < len(faults):
            plan = again
    return plan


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
    """Whether a Film is planned as one Shot: the prompt is one moment, and its video Model makes a clip that long.
    A prompt that says so outright gets its one Shot at any length the Model makes. One the planner only reads as one
    moment gets it up to SHOT_MAX seconds: longer than that, one clip does not carry out its beats, and Shots do."""
    fits = seconds <= models.can("video", video_model)["max_seconds"]
    return bool(brief["one_moment"] and fits and (brief.get("one_moment_stated") or seconds <= SHOT_MAX))


def one_shot(job, idea, seconds, size, brief, given, objects, own_places):
    """The Outline of a Film that is one moment: one Scene with one Shot, planned in a single call. One Shot is in one
    place, so only the first place the Creator named is used."""
    own_places = own_places[:1]
    update(job["id"], stage="Planning the shot", progress=0.3)
    asked = (f"IDEA: {idea}\nLENGTH: {seconds} seconds"
             + (f"\nGIVEN CAST: {', '.join(x + (' (an object)' if x in objects else '') for x in given)}" if given else "")
             + (f"\nGIVEN PLACES: {', '.join(own_places)}" if own_places else "") + stated_lines(brief))
    plan = kept_rules(job, ONE_SYSTEM, asked, lambda d: clean_one(d, given, objects, seconds), "Shot",
                      # one Shot cannot give an effect a Shot of its own, so that rule is not sent back here
                      lambda p: [f for f in plan_faults(p["cast"], [p["shot"]], asked=asked_for(idea, brief)) if f != CAUSE_FAULT])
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
    story = kept_rules(job, STORY_SYSTEM + (BEATS_NOTE if beats else ""), asked,
                       lambda d: clean_story(d, n_parts, given, beats, objects), "Story",
                       lambda st: plan_faults(st["cast"], [], asked=asked_for(idea, brief)))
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
        chain = chains(p.get("video_model"))
        if chain:  # fewer, longer Shots: each may carry several actions, and a cut is only for a new camera setup
            k = max(1, math.ceil(k / 2))
        place = outline["places"][sc["place"]]
        sc["shots"] = kept_rules(job, shots_system(chain, bool(p.get("speech"))), f"{film}\nPLACE: {place['name']}. {place['spec']}\nLIGHT: {sc['light']}\n"
                                 f"WHAT CAME BEFORE: {before}\nTHIS SCENE: {sc['title']}. {sc['summary']}\n"
                                 f"LENGTH: {sc['seconds']} seconds\nSHOTS: exactly {k}",
                                 lambda d, k=k, sc=sc: clean_shots(d, k, sc["seconds"], names, chain=chain), "Shots",
                                 lambda shots: plan_faults([], shots, outline["cast"], asked_for(idea, brief)))
        sc["seconds"] = sum(s["seconds"] for s in sc["shots"])
        before = sc["summary"]
    return {"kind": "outline", "outline": outline, "brief": brief, "seconds": seconds, "size": size}


def stand_in(job):
    """Test mode: a canned Outline, no LLM at all: one Scene per 30 s (three at most), two Shots each, the second with a last frame."""
    p = job["params"]
    said = p["prompt"].lower()  # a canned reading of the prompt: a few words the checks use
    brief = clean_brief({"look": "storybook" if "storybook" in said else "",
                         "medium": next((m for m in ("anime", "live action", "stop motion") if m in said), "")}, p["prompt"])
    seconds, size = settle(p, brief)
    named = mentioned(p["prompt"])
    names = [e["name"] for e in named if e["kind"] in ("character", "prop")] or ["Hero"]
    props = [e["name"] for e in named if e["kind"] == "prop"]
    own_places = [{"name": e["name"], "spec": "the Creator's own place"} for e in named if e["kind"] == "location"]
    scenes = [{"title": f"Test scene {i + 1}", "place": i % 2, "light": "noon light", "summary": plain_names(p["prompt"]), "seconds": 4,
               "shots": [{"seconds": 2, "size": "wide", "camera": "static frame", "cast": names, "start": f"{names[0]} stands at the left.",
                          "action": f"{names[0]} walks to the right.", "end": ""},
                         {"seconds": 2, "size": "close-up", "camera": "slow push in", "cast": names[:1], "start": f"{names[0]} looks up.",
                          "action": f"{names[0]} smiles.", "end": f"{names[0]} is smiling."}]}
              for i in range(min(3, max(1, round(seconds / 30))))]
    outline = {"title": "Test film", "logline": "A canned test story.", "look": keep_stated("Flat test colours.", brief),
               "cast": [{"name": n, "kind": "object" if n in props else "animal" if "fox" in said else "person",
                         "spec": "" if mentioned("@" + n) else "a small red test fox" if "fox" in said else "a test person in a grey coat"}
                        for n in names],
               "places": (own_places + [{"name": "Yard", "spec": "an empty yard"}, {"name": "Hall", "spec": "an empty hall"}])[:max(1, min(2, len(scenes)))],
               "scenes": scenes}
    if is_one_shot(brief, seconds, p.get("video_model")):  # one moment: one Shot, as long as the Film
        scenes[:] = [dict(scenes[0], seconds=seconds, shots=[dict(scenes[0]["shots"][1], seconds=seconds)])]
        outline["places"] = outline["places"][:1]
    record_inputs(job, "", {"prompt": p["prompt"], "start_image": None, "end_image": None, "refs": [], "seconds": p["seconds"]})
    update(job["id"], progress=1.0, stage="Test outline")
    return {"kind": "outline", "outline": outline, "brief": brief, "seconds": seconds, "size": size}
