"""Models: the image and video models the studio can run. One record per Model says what it can take and make;
this module also answers whether a Model is on this Mac, which Models a Job loads, and whether a request can run.

The interface:
    admit(kind, params)   the params as they will run and a sentence for each change, or Refused in plain words
    offer()               every Model with what it can do on this Mac right now (GET /api/options)
    loads(kind, params)   the Models a Job runs, in the order it loads them; engine(job) is the one it holds in memory
    facts(job)            what a stored Job really was: its Model and its true frame rate
    use(probe)            the seam: what says whether a Model is here (on_disk, everything, or only(...))

Rules that do not depend on the Model (an empty prompt, how many copies, whether a file exists) are the caller's.
Loads without settings.py, so it can be tested in a plain Python (models_test.py).
"""
import contextlib
import re
import shlex
from pathlib import Path

import comfyui
from model_files import FILES, KREA2_EDIT_LORA, MMAUDIO_FILES, MMAUDIO_HELPERS, POSE_LORA, POSE_READER  # noqa: F401 (the pose files: places.py reads them here)

from . import kinds
from .errors import Refused
from .looks import STYLES

APP_DIR = Path(__file__).resolve().parent.parent  # Backlot's folder, as settings.APP_DIR (not imported: see above)

# The Looks (looks.STYLES keys) a checkpoint can draw. An anime checkpoint stays anime whatever it is asked, and a
# photo checkpoint stays a photo, so each is offered only the Looks it follows.
ANIME_LOOKS = ["modern-anime", "retro-cel", "shoujo", "shounen", "dark-sakuga", "dark-fantasy"]
PHOTO_LOOKS = ["photo", "cinematic"]

# One record per Model: its name, its kind (image or video), a line about it for the Model picker ("about") and what
# it can take and make ("can"). The API refuses what
# a Model cannot do with these, and the page shows only the controls they allow (offer() sends them), so the two cannot
# drift apart. Each record also gets its "guide" from GUIDE below.
#   An image Model's can:
#   refs: reference images it reads (0: text only); elements: an @Name brings its picture, not just its name
#   tags: it reads comma-separated tags better than sentences (Improve then writes tags); draws: the one thing it draws
#   looks: the Looks it can draw; None: every Look
#   qualities: the quality names it takes. They mean different things: on FLUX Klein "max" (Best detail) runs the base
#   model, which setup does not install (offer() leaves it out while that file is missing); on the other
#   image Models the three names are only step counts.
#   A video Model's can:
#   start: a start frame is "required", "optional" or not taken (False); end, look: an end frame, a look reference
#   sound: the clip has sound (dialogue, effects); sizes: the res values it makes; max_seconds: its longest clip
#   fps: the frame rates to choose from (one value: fixed)
MODELS = {
    # FLUX Klein reads reference images; the others read text only: NoobAI-XL, WAI-illustrious and One obsession draw
    # anime, RealVisXL and FinePorn make photorealistic pictures
    "flux": {"name": "FLUX Klein", "kind": "image",
             "about": "follows sentences, Elements and reference images",
             "can": {"refs": 10, "elements": True, "looks": None, "qualities": ["draft", "fast", "max"]}},
    "noobai": {"name": "NoobAI-XL", "kind": "image",
               "about": "anime, works best with comma-separated tags, text only",
               "can": {"refs": 0, "elements": False, "looks": ANIME_LOOKS, "draws": "anime", "tags": True,
                       "qualities": ["draft", "fast", "max"]}},
    "realvis": {"name": "RealVisXL", "kind": "image",
                "about": "photorealistic, from text only",
                "can": {"refs": 0, "elements": False, "looks": PHOTO_LOOKS, "draws": "photos", "tags": True,
                        "qualities": ["draft", "fast", "max"]}},
    "wai": {"name": "WAI-illustrious", "kind": "image",
            "about": "anime, comma-separated tags, text only",
            "can": {"refs": 0, "elements": False, "looks": ANIME_LOOKS, "draws": "anime", "tags": True,
                    "qualities": ["draft", "fast", "max"]}},
    "obsession": {"name": "One obsession", "kind": "image", "adults_only": True,
                  "about": "anime, detailed, tags or sentences, text only",
                  "can": {"refs": 0, "elements": False, "looks": ANIME_LOOKS, "draws": "anime", "tags": True,
                          "qualities": ["draft", "fast", "max"]}},
    # a Krea 2 model reads sentences, so Improve writes sentences for it (no "tags"). reads: with the identity-edit
    # add-on on this Mac (setup/add_likeness.sh) it also reads Elements and reference images (can_here)
    "fineporn": {"name": "FinePorn", "kind": "image", "adults_only": True, "reads": "krea2_edit",
                 "about": "photorealistic, full sentences, text only",
                 "about_reads": "photorealistic, full sentences, keeps up to 3 Elements or reference images",
                 "can": {"refs": 0, "elements": False, "looks": PHOTO_LOOKS, "draws": "photos",
                         "qualities": ["draft", "fast", "max"]}},
    # LTX-2.5 makes clips from text or frames, with sound; Wan 2.2 animates a start frame, silent
    # runner: which video runner makes its clips (runners.py)
    "ltx": {"name": "LTX-2.5", "kind": "video", "runner": "ltx",
            "about": "from text or frames, with sound",
            "can": {"start": "optional", "end": True, "look": True, "sound": True, "sizes": ["480p", "720p", "1080p"],
                    "max_seconds": 20, "fps": [24, 25, 30]}},
    "wan": {"name": "Wan 2.2", "kind": "video", "runner": "wan",
            "about": "cleaner motion, needs a start frame, up to 5 s, slow, no sound",
            "can": {"start": "required", "end": True, "look": False, "sound": False, "sizes": ["320p", "480p", "720p"],
                    "max_seconds": 5, "fps": [16]}},
    "wan5b": {"name": "Wan 2.2 5B", "kind": "video", "runner": "wan",
              "about": "quick tests from text or a start frame, up to 5 s, rougher, no sound",
              "can": {"start": "optional", "end": False, "look": False, "sound": False, "sizes": ["320p", "480p", "720p"],
                      "max_seconds": 5, "fps": [24]}},
    # a fine-tune of Wan 2.2 for people and their bodies, unfiltered; it always runs without guidance (cfg 1)
    # The Draft size only: on a 48 GB Mac a 5 s clip at 480p ran the machine 34 GB into swap and had not finished after
    # 26 minutes, where the same clip at 320p takes about 7. A Mac with more memory could offer 480p and 720p again.
    "dasiwa": {"name": "Wan 2.2 DaSiWa", "kind": "video", "runner": "wan", "adults_only": True,
               "about": "tuned for people, needs a start frame, up to 5 s at the Draft size, no sound",
               "can": {"start": "required", "end": True, "look": False, "sound": False, "sizes": ["320p"],
                       "max_seconds": 5, "fps": [16]}},
    # MiniMax H3 makes the clip and its sound together, from text and a reference picture (the look reference), not from
    # a start frame; a fine-tune for people, unfiltered, that runs without guidance
    "h3": {"name": "MiniMax H3 DaSiWa", "kind": "video", "runner": "h3", "adults_only": True,
           "about": "with sound, from text and a look reference, up to 10 s, slow",
           "can": {"start": False, "end": False, "look": True, "sound": True, "sizes": ["320p", "480p", "720p"],
                   "max_seconds": 10, "fps": [24]}},
}
# adults_only (on a record): an unfiltered Model that can run where its negative prompt is not read, so nothing in the
# graph keeps its characters adult. Such a Model is never given a prompt with one of these words (refused_word).
# The sizes a video Model also makes when its Job runs on the rented machine (a request's "place": "rented"). On this
# Mac's 48 GB DaSiWa's two experts leave room for the Draft size only; a 40 GB graphics card has room for more.
RENTED_SIZES = {"dasiwa": ["480p", "720p"]}

REFUSED_WORDS = ("loli", "lolicon", "shota", "shotacon", "child", "children", "toddler", "aged down", "kid", "kids", "minor",
                 "underage", "preteen", "young girl", "young boy", "little girl", "little boy", "schoolgirl", "schoolboy",
                 "elementary school", "middle school", "kindergarten", "infant")
DEFAULT = {"image": "flux", "video": "ltx"}  # the Model a request gets when it names none
# The image Models whose graph reads a negative prompt (they run with guidance). The others run at guidance 1, where
# ComfyUI does not read one, or take none at all. What a request adds is added to the Model's own, never in its place.
READS_NEGATIVE = ("noobai", "realvis", "wai", "obsession")
NEGATIVE_MAX = 600

# How to get the best from each model: "how" is a few plain tips the page shows beside the model, "examples" are prompts
# written the way that model reads them (Surprise me uses them, so a surprise always suits the chosen model).
GUIDE = {
    "flux": {"how": ["Write plain sentences: who or what, where, the light and the mood.",
                     "Add up to 10 reference images and name them in your words as <ref_image_0>, <ref_image_1> and so on.",
                     "Type @Name to bring in a saved Element, so a character or place looks the same every time.",
                     "For words in the picture, put them in quotes and say where they sit."],
             "examples": ["A lighthouse keeper in a yellow raincoat feeding three cats on wet rocks at dusk, warm light from the open door behind her",
                          "A tiny greenhouse on a windowsill at sunrise, dew on the glass, soft morning haze outside",
                          "A bakery run by owls, warm bread on wooden shelves, a chalkboard that says \"FRESH AT DAWN\" above the counter"]},
    "noobai": {"how": ["Write short tags separated by commas, not sentences: the subject first, then looks, clothes, pose, place and light.",
                       "It draws anime only. For photos choose RealVisXL or FLUX Klein.",
                       "Quality tags are added for you, so leave out words like masterpiece or best quality.",
                       "It reads text only: reference images are not used, and @Name adds just the name."],
               "examples": ["1woman, solo, silver hair, red scarf, long coat, looking back, city rooftop, sunset, wind, dramatic lighting",
                            "1man, solo, black hair, samurai armor, katana, standing, bamboo forest, morning mist, cinematic angle",
                            "2women, sitting, cafe, window seat, rain outside, warm light, smiling, coffee cups, cozy atmosphere",
                            "no humans, scenery, floating islands, waterfalls, giant tree, golden hour, clouds, wide shot"]},
    "realvis": {"how": ["Describe a photograph: the subject, the place, the light, and how it was shot (portrait, wide shot, 85 mm, shallow depth of field).",
                        "It makes photos only: the Photo and Cinematic Looks suit it. For drawings or anime choose another model.",
                        "Short descriptive phrases separated by commas work well.",
                        "It reads text only: reference images are not used, and @Name adds just the name."],
                "examples": ["portrait photo of a fisherman in his sixties mending a net on a wooden pier, overcast morning light, weathered hands, 85 mm, shallow depth of field",
                             "wide shot of a mountain cabin at blue hour, warm light in the windows, fresh snow, pine trees, long exposure",
                             "street photo of a woman with a red umbrella crossing a wet road at night, neon reflections, 35 mm, candid",
                             "close-up photo of a barista pouring latte art, steam rising, soft window light, shallow depth of field"]},
    "wai": {"how": ["Write short tags separated by commas, not sentences: the subject first, then looks, clothes, pose, place and light.",
                    "It draws anime only. For photos choose FinePorn or FLUX Klein.",
                    "A few quality tags are added for you. Keep your own short: long lists of quality words blur its pictures.",
                    "It reads text only: reference images are not used, and @Name adds just the name."],
            "examples": ["1woman, solo, short blue hair, pilot jacket, goggles, airship deck, clouds, wind, dynamic angle",
                         "1man, solo, red hair, chef uniform, tossing a wok, flames, busy kitchen, warm light",
                         "2women, back to back, swords drawn, ruined temple, moonlight, dramatic shadows",
                         "no humans, scenery, seaside town, tiled roofs, lighthouse, summer noon, bright colors"]},
    "obsession": {"how": ["Write short tags separated by commas, or a couple of full sentences, or both: it reads either.",
                          "It draws anime and illustration only. For photos choose FinePorn or FLUX Klein.",
                          "Quality tags are added for you, so leave out words like masterpiece or best quality.",
                          "It reads text only: reference images are not used, and @Name adds just the name.",
                          "It is slower than Anima: about 30 steps a picture. Characters are always adults."],
                  "examples": ["1woman, solo, silver hair, black dress, holding a violin, concert hall, spotlight, falling petals",
                               "1man, solo, glasses, lab coat, holding a glowing flask, cluttered laboratory, night, blue light",
                               "2women, walking, festival street, paper lanterns, yukata, fireworks, laughing",
                               "no humans, scenery, train crossing a viaduct, mountains, evening sky, long shadows"]},
    "fineporn": {"how": ["Describe a photograph in plain sentences: the subject, the place, the light, and how it was shot (portrait, wide shot, 85 mm, shallow depth of field).",
                         "It makes photos only: the Photo and Cinematic Looks suit it. For drawings or anime choose another model.",
                         "It follows full sentences better than lists of tags.",
                         "It reads text only: reference images are not used, and @Name adds just the name."],
                 "examples": ["A portrait photo of a woman in her thirties in a linen shirt by a window, soft morning light, 85 mm, shallow depth of field",
                              "A candid photo of a couple dancing in a kitchen at night, warm lamp light, 35 mm, slight motion blur",
                              "A wide shot of a surfer walking out of the sea at sunset, golden light, wet sand reflections",
                              "A close-up photo of a tattoo artist at work, focused expression, studio lights, shallow depth of field"]},
    "ltx": {"how": ["Say what happens in order, like a short scene: the place and light, who is there, what they do.",
                    "Name one camera move (a slow push in, a pan left) and the sounds you want: ambience, effects, a short line of dialogue in quotes.",
                    "Add a start frame to animate a picture, an end frame to arrive at one, or a look reference to guide the style.",
                    "Try Preview first. Final is cleaner and takes about six times longer."],
            "examples": ["Waves roll onto black sand at dusk. A woman in a red coat walks toward the water and stops. The camera slowly pushes in. Wind, surf and distant seabirds.",
                         "A cat leaps from a bookshelf and lands softly on a sunlit rug. The camera follows it down. A soft thud, then purring.",
                         "Rain streaks down a cafe window while a candle flickers inside. Slow pan right across the empty tables. Rain, a ticking clock, quiet jazz."]},
    "wan": {"how": ["Start from a picture: it animates the start frame you give it.",
                    "Describe only what moves and how the camera moves. The picture already says who and where.",
                    "Clips are silent and up to 5 seconds, so ask for one clear action.",
                    "Add an end frame when the clip must arrive at an exact picture."],
            "examples": ["She turns her head toward the camera and smiles, her hair lifting in the wind. The camera slowly pushes in.",
                         "The leaves sway and light flickers across the scene as the camera drifts slowly to the right.",
                         "He raises the lantern and steps forward, shadows sliding across the wall. The camera stays still.",
                         "Snow begins to fall and the subject looks up. The camera slowly pulls back."]},
    "dasiwa": {"how": ["Start from a picture: it animates the start frame you give it, and keeps who is in it.",
                       "Describe only what moves and how the camera moves. The picture already says who and where.",
                       "Clips are silent and up to 5 seconds, so ask for one clear action.",
                       "It is tuned for people and how bodies move. For scenery or objects, Wan 2.2 is the plainer choice.",
                       "Characters are always adults."],
               "examples": ["She turns toward the camera and smiles, brushing her hair behind her ear. The camera slowly pushes in.",
                            "He stretches his arms above his head and laughs, sunlight moving across his face. The camera stays still.",
                            "The two of them lean together and start to dance slowly, the camera circling to the right.",
                            "She walks toward the window and looks out, the curtain lifting in the breeze. The camera follows her."]},
    "h3": {"how": ["Describe the whole clip: who is there, what they do, the place and light, and the sounds or words you want to hear.",
                   "Add a look reference to keep a person or character: the clip is made to match that picture. Call it <Picture 1> if you want to say how to use it.",
                   "It does not take a start frame: the reference guides who is in the clip, not its first frame.",
                   "Clips come with sound and run up to 10 seconds. It is a large model: expect a long wait.",
                   "Characters are always adults."],
           "examples": ["A woman in a yellow raincoat walks along a wooden pier at sunrise and turns to smile at the camera. Waves and gulls, her footsteps on the boards.",
                        "A man laughs and raises a glass at a candlelit table, friends cheering around him. Warm chatter and clinking glasses.",
                        "Two dancers spin across an empty ballroom, the camera circling them. A slow waltz on piano, shoes on the wooden floor.",
                        "She sits by a rainy window with a cup of tea and says \"It finally stopped.\" Soft rain, a clock ticking."]},
    "wan5b": {"how": ["The quick one for trying an idea: from text alone, or from a start frame.",
                      "Ask for one simple action and one camera move. Clips are silent and up to 5 seconds.",
                      "Results are rougher than Wan 2.2 or LTX-2.5: use it to test, then make the keeper with one of those."],
              "examples": ["A paper boat drifts along a rain gutter past fallen leaves, the camera following beside it.",
                           "A red fox trots across a snowy field toward the camera, breath steaming in the cold air.",
                           "A paper lantern rises slowly into a starry sky, the camera tilting up to follow it.",
                           "Steam curls up from a bowl of ramen as chopsticks lift the noodles, close-up."]},
}

for _id, _guide in GUIDE.items():
    MODELS[_id]["guide"] = _guide
# takes (on a record): how long the Model takes before any of its Jobs has finished on this Mac, a starting guess from
# runs measured on a 48 GB Mac, the first load of the Model included (estimates.py uses the Mac's own finished Jobs as
# soon as there are some).
#   An image Model: seconds for each quality.
#   A video Model: seconds to load, then for each quality the seconds one "per" of work takes (pixels times frames).
MEDIUM_CLIP = 1280 * 704 * 97  # a 4 second clip at 720p in 16:9: the clip LTX-2.5 was timed on
_flat = lambda seconds: {"draft": seconds, "fast": seconds, "max": seconds}  # timed at Quick only: the same guess for each quality
# Wan 2.2 and its fine-tune, timed at 576x320 and 16 frames a second: 2 s took 214 to 231 s, 4 s about 330 s.
_WAN = {"load": 95, "draft": 120, "final": 240, "per": 576 * 320 * 33}
TAKES = {
    "flux": {"draft": 40, "fast": 90, "max": 600},  # Quick: 88 to 112 s
    "noobai": _flat(60), "realvis": _flat(60),
    "wai": _flat(75),  # 73 to 74 s
    "obsession": _flat(235), "fineporn": _flat(230),  # 232 to 237 s, 217 to 246 s
    # LTX-2.5, one 4 s Shot from a start frame: 480p Preview 165 s, 720p Preview 387 s, 480p Final 927 s. These figures put
    # them at 191, 380 and 927 s. (The first figures here, 192 and 1260, came from an earlier run and read low.)
    "ltx": {"load": 30, "draft": 350, "final": 1950, "per": MEDIUM_CLIP},
    "wan": _WAN, "dasiwa": _WAN,
    "wan5b": {"load": 30, "draft": 192, "final": 1260, "per": MEDIUM_CLIP},  # never timed here: LTX-2.5's figures stand in
    # MiniMax H3: a 5 s clip at 576x320 took 784 s at Preview, about 280 s of it loading. Final doubles the steps.
    "h3": {"load": 280, "draft": 500, "final": 1000, "per": 576 * 320 * 121},
}
for _id in MODELS:
    MODELS[_id]["takes"] = dict(TAKES[_id])
for _id in MODELS:  # files: what must be in model storage for it to be installed (LTX-2.5 is a folder: see on_disk)
    MODELS[_id]["files"] = FILES.get(_id, [])

# What can be on this Mac besides the Models themselves: FLUX Klein's base model (its Best detail) and the planner.
# These four are the ones setup installs or names, so each has its own sentence (message()).
SETUP_NAMES = {"flux": "The image model (FLUX Klein)", "flux_base": "The Best detail image model (FLUX Klein base)",
               "ltx": "The video model (LTX-2.5)", "planner": "The planner model"}
# What a Job that is neither an image nor a video loads. The last four are kinds Backlot's own App adds, named here
# until the checks of this file (models_test.py) can move with them; a kind added from now on says its own as it is
# added (kinds.py). "director" renders two FLUX frames and the LTX video between.
LOADS = {"extend": ("ltx",), "sound": ("mmaudio",), "director": ("flux", "ltx"), "plan": ("planner",), "enhance": ("planner",), "outline": ("planner",)}



def names(kind):
    """The Models of one kind, id -> name, in the order the page lists them."""
    return {k: m["name"] for k, m in MODELS.items() if m["kind"] == kind}


def known(kind, model):
    """Whether this id is a Model of this kind."""
    return model in MODELS and MODELS[model]["kind"] == kind


def can(kind, model=None):
    """What a Model of this kind can take and make; no id means the default Model of the kind."""
    model = model or DEFAULT[kind]
    if not known(kind, model):
        raise Refused(400, f"Unknown {kind} model.")
    return MODELS[model]["can"]


# ---------------------------------------------------------------- is it here: the seam

_probe = None


def use(probe):
    """Set what says whether a Model is on this Mac: probe(key) for a Model id, "flux_base" or "planner". The server
    uses the files on disk (on_disk, chosen in runners.py), test mode uses everything, and a test can pass only(...)."""
    global _probe
    _probe = probe


def everything(key):
    """The probe for test mode: the stand-ins need no models, so everything counts as here. The one thing that is not
    is "borrow" (reader_for): in test mode each Model keeps its own abilities, so the checks say what it does alone."""
    return key != "borrow"


def only(*keys):
    """A probe for tests: just these are here."""
    return lambda key: key in keys


def on_disk(storage, ltx, planner, planner_elsewhere=False, sound=None, sound_runner=None, addons=None):
    """The probe for a real server: a Model is here when every one of its files is in model storage (storage, where
    each kind of file may sit in any of ComfyUI's folders for it). LTX-2.5 and the planner are here when their folder
    (ltx, planner) holds something; planner_elsewhere says the planner was pointed at another model. MMAudio (Add
    sound) is here when its runner has its own Python and its folder (sound) holds its files and helper models."""
    def folder(path):
        return Path(path).is_dir() and any(Path(path).iterdir())

    def probe(key):
        if key == "ltx":
            return folder(ltx)
        if key == "planner":
            return planner_elsewhere or folder(planner)
        if key == "mmaudio":
            return bool(sound and sound_runner) and (Path(sound_runner) / ".venv" / "bin" / "python").exists() \
                and all((Path(sound) / f).is_file() for f in MMAUDIO_FILES) \
                and all(folder(Path(sound) / "hf" / "hub" / ("models--" + r.replace("/", "--")) / "snapshots") for r in MMAUDIO_HELPERS)
        if key == "borrow":  # a Model that reads text only given references through one that reads them (reader_for): off.
            # On real runs (2026-12-25) WAI's picture showed neither of the two people it was given. The tag prompt
            # ("2people, ...") is the suspect: it also goes to the reader's pass for the empty setting. Until that is
            # found and fixed, these Models read text only; an anime picture with references is FinePorn's, given
            # anime pictures, which it keeps the look of.
            return False
        if key == "krea2_edit":  # what lets a Krea 2 Model read pictures: the identity-edit LoRA and its ComfyUI add-on (addons: custom_nodes)
            return bool(addons) and (Path(addons) / "comfyui-krea2edit").is_dir() and (Path(storage) / "loras" / KREA2_EDIT_LORA).is_file()
        files = FILES.get(key)  # an id the studio does not have is not here
        return bool(files) and all(any((Path(storage) / f / name).is_file() for f in comfyui.MODEL_FOLDERS[kind]) for kind, name in files)
    return probe


def here(key):
    if _probe is None:
        raise RuntimeError("models.use() has not been called, so nothing says which Models are on this Mac.")
    return bool(_probe(key))


def needs_said(key):
    """A missing Model in a few words, for a step that cannot be taken: Needs FLUX Klein, not installed yet."""
    name = MODELS[key]["name"] if key in MODELS else {"flux_base": "FLUX Klein's Best detail model", "planner": "the planner", "mmaudio": "MMAudio", "animate": "Wan Animate 2", "follow": "Wan 2.2 Fun Control", "follow_vace": "Wan 2.2 Fun VACE", "lipsync": "the lip-sync model", "music": "ACE-Step 1.5", "smooth": "FILM", "enlarge": "Real-ESRGAN x2"}.get(key, key)
    return f"Needs {name}, not installed yet"


def setup_command(profile=None):
    """The command that gets the models, written so it works even when `backlot` is not on PATH yet."""
    return f"{shlex.quote(str(APP_DIR / 'bin' / 'backlot'))} setup" + (f" --profile {profile}" if profile else "")


def message(key):
    """One plain sentence: what is missing and, where setup installs it, the command that gets it."""
    if key == "flux_base":
        return (f"{SETUP_NAMES[key]} is not installed on this Mac, and setup does not install it. "
                "Choose Quick or Draft quality instead.")
    if key in SETUP_NAMES:
        return (f"{SETUP_NAMES[key]} is not installed on this Mac yet. To get it, open Terminal and run: "
                f"{setup_command('full' if key in ('ltx', 'planner') else None)}")
    if key == "mmaudio":
        return ("MMAudio, which makes sound for a silent video, is not installed on this Mac, and setup does not install it. "
                "HANDOFF.md says how to add it.")
    if key == "animate":
        return ("Wan Animate 2, which moves a character the way a video moves, is not installed on this Mac, and setup does not "
                "install it. docs/api.md says which files it needs.")
    if key == "music":
        return ("ACE-Step 1.5, which makes music for a video, is not installed on this Mac, and setup does not install it. "
                "docs/api.md says which file it needs.")
    if key in ("smooth", "enlarge"):
        return (f"{'FILM, which makes a video smoother,' if key == 'smooth' else 'Real-ESRGAN, which makes a video larger,'} is not installed "
                "on this Mac, and setup does not install it. docs/api.md says which file it needs.")
    if key == "lipsync":
        return ("The lip-sync model is not in the rented machine's bucket, and lip sync runs there only. "
                "setup/rented_gcloud.sh puts it there.")
    return f"{MODELS[key]['name'] if key in MODELS else key} is not installed on this Mac."


def status():
    """What the page needs to say before the Creator tries: which models are here, and the command for the rest."""
    ready = {key: here(key) for key in ("flux", "ltx", "planner")}
    return {"image": ready["flux"], "video": ready["ltx"], "director": all(ready.values()),
            "best_detail": here("flux_base"),
            "messages": {"image": None if ready["flux"] else message("flux"),
                         "video": None if ready["ltx"] else message("ltx"),
                         "director": next((message(k) for k in ("flux", "ltx", "planner") if not ready[k]), None),
                         "film": next((message(k) for k in ("flux", "ltx", "planner") if not ready[k]), None)}}


# ---------------------------------------------------------------- what a Job loads

def loads(kind, params=None):
    """The Models a Job of this kind runs, in the order it loads them."""
    p = params or {}
    if kind == "image":
        model = p.get("model") or DEFAULT["image"]
        return ("flux", "flux_base") if model == "flux" and p.get("quality") == "max" else (model,)
    if kind == "video":
        return (p.get("model") or DEFAULT["video"],)
    return LOADS.get(kind) or kinds.loads(kind, p)


def missing(kind, params=None):
    """The first Model this Job needs that is not here, or None."""
    return next((key for key in loads(kind, params) if not here(key)), None)


_elsewhere = None  # (where, again), set by kept_elsewhere


def kept_elsewhere(where, again):
    """Say how a Job that runs somewhere other than this Mac is asked after (places.py, set in runners.py).
    where(kind, params): a context in which here() answers for the place that Job will run at. again(kind, params):
    ask that place afresh what it has, and say whether it was asked. Without these a request for a Model that only
    the rented machine has was refused while the switch said this Mac, and a Model put in the bucket while a machine
    was on was never found by an image or a video request, which is checked here before it is queued (2026-12-31)."""
    global _elsewhere
    _elsewhere = (where, again)


def require(kind, params=None):
    """Refuse a Job whose Model is not here (HTTP 400, with message() as the detail). Here is where the Job will run."""
    where, again = _elsewhere or (None, None)

    def first_missing():
        with (where(kind, params or {}) if where else contextlib.nullcontext()):
            return missing(kind, params)
    key = first_missing()
    if key and again and again(kind, params or {}):
        key = first_missing()
    if key:
        raise Refused(400, message(key))


def engine(job):
    """The model a Job needs in memory, as a name to compare; None for a Job that loads several or none (a Director
    Shot, an assembly). The queue keeps Jobs with the same engine together."""
    kind, p = job["type"], job.get("params") or {}
    if kind == "image":
        return f"image:{p.get('model') or 'flux'}:{'max' if p.get('quality') == 'max' else 'fast'}"
    if kind == "video":
        return f"video:{p.get('model') or 'ltx'}"
    if kind == "extend":
        return "video:ltx"
    if kind == "sound":
        return "sound"
    if kind in ("plan", "enhance", "outline"):
        return "llm"
    return kinds.get(kind).get("engine")  # a kind added since says its own (kinds.py)


# ---------------------------------------------------------------- may this request run

def can_here(model):
    """What a Model can do on this Mac right now: FLUX Klein's Best detail only while its base model is here, and a
    Model that can read pictures with an add-on (its "reads") takes Elements and reference images while that is here."""
    can = dict(MODELS[model]["can"])
    if model == "flux" and not here("flux_base"):
        can["qualities"] = [q for q in can["qualities"] if q != "max"]
    if reader_for(model):  # its own reading, or another Model's: then that one places the pictures and this one finishes
        can.update(refs=READS_REFS, elements=True, reads=True)
        if reader_for(model) != model:
            can["reads_by"] = MODELS[reader_for(model)]["name"]
    return can


# A Model that reads pictures through an add-on takes one a pass (flux.read_passes), so a few is all it is given
READS_REFS = 3


def reads_here(model):
    """Whether this Model reads Elements and reference images on this Mac through its add-on."""
    key = MODELS[model or DEFAULT["image"]].get("reads")
    return bool(key) and here(key)


def reader_for(model):
    """The Model that reads Elements and reference images for an image by this Model, or None: the Model itself when it
    reads them through its add-on, else, for a Model that reads text only, another on this Mac that does. That one puts
    the people and things into the picture, and this Model then repaints it lightly in its own look (flux.run_image),
    so every image Model can be given references. FLUX Klein reads pictures in its own way and needs none."""
    model = model or DEFAULT["image"]
    if MODELS[model]["kind"] != "image" or MODELS[model]["can"]["refs"]:
        return None
    if reads_here(model):
        return model
    return next((k for k, m in MODELS.items() if m["kind"] == "image" and k != model and reads_here(k) and here(k)), None) if here("borrow") else None


def about_here(model):
    """A Model's line for the picker as it is on this Mac: one that can be given references here says so."""
    m, by = MODELS[model], reader_for(model) if MODELS[model]["kind"] == "image" else None
    if by == model:
        return m["about_reads"]
    return m["about"].replace("text only", f"references through {MODELS[by]['name']}") if by else m["about"]


def offer():
    """Every Model, whether it is here, what it can do here and how to write for it, with the default of each kind."""
    def listed(kind):
        return [{"id": k, "name": m["name"], "about": about_here(k), "installed": here(k),
                 "can": can_here(k), "guide": m["guide"]}
                for k, m in MODELS.items() if m["kind"] == kind]
    return {"image_models": listed("image"), "video_models": listed("video"), "default": dict(DEFAULT)}


def refused_word(prompt):
    """The word in a prompt that an adults-only Model is not given, or None. Characters are always adults."""
    text = " " + re.sub(r"[^a-z0-9]+", " ", prompt.lower()) + " "
    return next((w for w in REFUSED_WORDS if f" {w} " in text), None)


def keep_adult(kind, params, run=None):
    """Refuse a Job whose words, as they will reach an adults-only Model, name a child. Called for every Job as it is
    queued (jobs.enqueue), whatever asked for it and by whichever way in: the page, another App, a Film, a retry. It
    reads what was asked for, what that was resolved to (run), and every part of a chained clip, so nothing added on
    the way to the Model goes unread. admit() says the same to a request sooner; this is the one no caller can go round."""
    params, run = params or {}, run or {}
    if kind not in ("image", "video"):  # a kind that says its own model is held to the rule (kinds.add), by the settings that hold its words
        own = kinds.get(kind).get("adults_only")
        word = refused_word(" . ".join(str(params.get(k) or "") for k in own["words"])) if own else None
        if word:
            raise Refused(400, f"{own['name']} shows adult characters only, so it is not given the word \"{word}\". Take it out of the prompt.")
        return
    model = params.get("model") or DEFAULT[kind]
    rec = MODELS.get(model) or {}
    by = reader_for(model) if kind == "image" and (params.get("refs") or run.get("refs")) else None
    if not (rec.get("adults_only") or (by and MODELS[by].get("adults_only"))):
        return
    said = " . ".join([str(params.get("prompt") or ""), str(run.get("prompt") or "")]
                      + [str((b or {}).get("prompt") or "") for b in params.get("beats") or []])
    word = refused_word(said)
    if word:
        shows = "draws" if kind == "image" else "shows"
        raise Refused(400, f"{rec.get('name', model)} {shows} adult characters only, so it is not given the word \"{word}\". Take it out of the prompt.")


def negative_for(kind, params):
    """A request's own negative prompt as it will be used: (the text, a sentence when it is left out). It is added to
    the Model's own negative prompt and never replaces it. A Model that reads none is not given it, and says so."""
    text = " ".join(str(params.get("negative") or "").split())[:NEGATIVE_MAX]
    if not text:
        return "", None
    model = params.get("model") or DEFAULT[kind]
    if kind == "image" and model in READS_NEGATIVE:
        return text, None
    return "", f"{MODELS[model]['name']} does not read a negative prompt, so yours was left out: say it in the prompt instead."


def rates_said(rates):
    """Frame rates as words: 24, 25 or 30."""
    return ", ".join(str(r) for r in rates[:-1]) + (" or " if len(rates) > 1 else "") + str(rates[-1])


def offered_quality(model, quality):
    """The quality a picture is made at: the one asked for, or Quick where this Mac cannot make it (FLUX Klein's Best
    detail without its base model)."""
    return "fast" if quality in MODELS[model]["can"]["qualities"] and quality not in can_here(model)["qualities"] else quality


def _or_use(kind, model, fits):
    """The end of a refusal: ", or use A or B", naming the other Models of this kind that are on this Mac and can do
    what was asked (fits(can)); nothing when there is none, so a refusal never sends the Creator to a Model that is not here."""
    names = [m["name"] for k, m in MODELS.items() if m["kind"] == kind and k != model and fits(m["can"]) and here(k)]
    return ", or use " + (", ".join(names[:-1]) + " or " if len(names) > 1 else "") + names[-1] if names else ""


def _known(kind, p):
    abilities = can(kind, p.get("model"))  # refuses an id that is not a Model of this kind
    return MODELS[p.get("model") or DEFAULT[kind]]["name"], abilities


def _admit_image(p):
    name, can = _known("image", p)
    model = p.get("model") or DEFAULT["image"]
    refs = p.get("refs") or []
    reads = bool(reader_for(model))  # then it takes reference images, though not an Edit or a reference's shape
    # a redraw ("over") is the one Edit a text-only Model can make: it starts from the picture, it does not read it
    if not can["refs"] and ((not reads and (refs or p.get("size") == "ref")) or (p.get("edit_of") and not p.get("over"))):
        raise Refused(400, f"{name} makes images from text only. Remove the reference images{_or_use('image', model, lambda c: c['refs'])}.")
    if not can["refs"] and p.get("size") == "ref":
        raise Refused(400, f"{name} cannot match a reference image's shape. Choose a shape{_or_use('image', model, lambda c: c['refs'])}.")
    if reads:
        can = can_here(model)
    by = reader_for(model) if refs else None  # the Model that reads the references is given these words too
    word = refused_word(p.get("prompt") or "") if MODELS[model].get("adults_only") or (by and MODELS[by].get("adults_only")) else None
    if word:
        raise Refused(400, f"{name} draws adult characters only, so it is not given the word \"{word}\". Take it out of the prompt.")
    style = p.get("style")
    if style in STYLES and can["looks"] is not None and style not in can["looks"]:
        raise Refused(400, f"{name} draws {can.get('draws', 'its own look')} only, so it cannot make the Look "
                           f"\"{style}\". Choose Auto or one of: {', '.join(can['looks']) or 'none'}{_or_use('image', model, lambda c: c['looks'] is None)}.")
    if len(refs) > can["refs"]:
        raise Refused(400, f"Use at most {can['refs']} reference images.")
    quality = p.get("quality") or "fast"
    if offered_quality(model, quality) != quality:  # a quality this Mac cannot make: made at Quick, and said
        p["quality"] = offered_quality(model, quality)
        return [f"{name} cannot make Best detail on this Mac, so this one is made at Quick."]
    return []


def _admit_video(p):
    name, can = _known("video", p)
    model = p.get("model") or DEFAULT["video"]
    # every part of a chained clip is given to the Model, so every part's words are checked, not only the first's
    said = " . ".join([p.get("prompt") or ""] + [str((b or {}).get("prompt") or "") for b in p.get("beats") or []])
    word = refused_word(said) if MODELS[model].get("adults_only") else None
    if word:
        raise Refused(400, f"{name} shows adult characters only, so it is not given the word \"{word}\". Take it out of the prompt.")
    if can["start"] == "required" and not p.get("image"):
        raise Refused(400, f"{name} animates a picture: add a start frame{_or_use('video', model, lambda c: c['start'] != 'required')}.")
    if p.get("image") and not can["start"]:
        raise Refused(400, f"{name} does not take a start frame. Remove it{_or_use('video', model, lambda c: c['start'])}.")
    if p.get("end_image") and not can["end"]:
        raise Refused(400, f"{name} does not take an end frame. Remove it{_or_use('video', model, lambda c: c['end'])}.")
    if p.get("look_image") and not can["look"]:
        raise Refused(400, f"{name} does not take a look reference. Remove it{_or_use('video', model, lambda c: c['look'])}.")
    try:
        seconds = 0.0 if p.get("seconds", "auto") == "auto" else float(p["seconds"])
    except (TypeError, ValueError):
        seconds = 0.0  # not a number: the caller's own check says so
    sizes = can["sizes"] + (RENTED_SIZES.get(model, []) if p.get("place") == "rented" else [])
    if (p.get("res") or "720p") not in sizes or seconds > can["max_seconds"]:
        raise Refused(400, f"{name} makes clips of up to {can['max_seconds']} seconds, at {' or '.join(sizes)}.")
    rates = can["fps"]
    if len(rates) == 1:  # a Model with one frame rate makes its clips at it whatever is asked, so that is what is stored
        p["fps"] = rates[0]
    elif "fps" in p and p["fps"] not in rates:
        raise Refused(400, f"Frame rate must be {rates_said(rates)}.")
    return []


def admit(kind, params):
    """Check a request against the Model it names and against what is on this Mac. Returns the params as they will run
    and a sentence for each thing that was changed to make it runnable; raises Refused (HTTP 400) with a plain sentence
    when it cannot run. Two things are changed: a quality this Mac cannot make becomes Quick (with a sentence), and a
    Model with one frame rate gets that rate (without one: the Creator never chose it)."""
    p = dict(params or {})
    changes = _admit_image(p) if kind == "image" else _admit_video(p) if kind == "video" else []
    require(kind, p)
    return p, changes


# ---------------------------------------------------------------- what a stored Job was

def facts(job):
    """What a stored Job really was: the Model that made its picture or video (None for a Job that makes neither), that
    Model's name (None when the studio no longer has it) and, for a video, its true frame rate: a Model with one frame
    rate made its clip at that rate whatever the Job stored."""
    kind, p = job["type"], job.get("params") or {}
    if kind == "image":
        model = p.get("model") or DEFAULT["image"]
    elif kind == "video":
        model = p.get("model") or DEFAULT["video"]
    elif kind in ("extend", "director"):
        model = "ltx"
    elif kind == "sound":  # the picture is its source's, at the source's frame rate; MMAudio made only the sound
        return {"model": None, "name": None, "fps": int(p.get("fps") or 24)}
    else:
        return {"model": None, "name": None, "fps": None}
    rec = MODELS.get(model)
    fps = None
    if kind != "image":
        rates = rec["can"]["fps"] if rec else []
        fps = rates[0] if len(rates) == 1 else int(p.get("fps") or 24)
    return {"model": model, "name": rec["name"] if rec else None, "fps": fps}
