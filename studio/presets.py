"""Sizes, Presets and the prompt that actually runs: the Creator's prompt with @Elements and Presets applied."""
import re

from .elements import mentioned
from .errors import Refused

# FLUX 3 Klein sizes, about 1 megapixel, multiples of 16. The old names stay for jobs saved before aspect ratios.
IMAGE_SIZES = {
    "16:9": (1344, 768), "9:16": (768, 1344), "1:1": (1024, 1024),
    "4:3": (1152, 864), "3:4": (864, 1152), "21:9": (1536, 640),
    "square": (1024, 1024), "landscape": (1344, 768), "portrait": (768, 1344),
    "photo": (1152, 896), "photo-portrait": (896, 1152),
}
# Image models, id -> name. FLUX Klein reads reference images; the others read text only: NoobAI-XL, WAI-illustrious
# and One obsession draw anime, RealVisXL and FinePorn make photorealistic pictures.
IMAGE_MODELS = {"flux": "FLUX Klein", "noobai": "NoobAI-XL", "realvis": "RealVisXL", "wai": "WAI-illustrious",
                "obsession": "One obsession", "fineporn": "FinePorn"}
# Video models. LTX-2.5 makes clips from text or frames, with sound; Wan 2.2 animates a start frame, silent.
VIDEO_MODELS = {"ltx": "LTX-2.5", "wan": "Wan 2.2", "wan5b": "Wan 2.2 5B"}
# What each model can take and make. The API refuses what a model cannot do with these, and the page shows only the
# controls they allow (GET /api/options sends them as each model's "can"), so the two cannot drift apart.
#   refs: reference images it reads (0: text only); elements: an @Name brings its picture, not just its name
#   tags: it reads comma-separated tags better than sentences (Improve then writes tags)
#   looks: the Looks (STYLES keys) it can draw; None: every Look. An anime checkpoint stays anime whatever it is asked,
#   and a photo checkpoint stays a photo, so each is offered only the Looks it follows.
ANIME_LOOKS = ["modern-anime", "retro-cel", "shoujo", "shounen", "dark-sakuga", "dark-fantasy"]
PHOTO_LOOKS = ["photo", "cinematic"]
#   qualities: the quality names it takes. They mean different things: on FLUX Klein "max" (Best detail) runs the base
#   model, which setup does not install (GET /api/options leaves it out while that file is missing); on the SDXL
#   checkpoints and the other text-only models the three names are only step counts.
IMAGE_CAN = {"flux": {"refs": 10, "elements": True, "looks": None, "qualities": ["draft", "fast", "max"]},
             "noobai": {"refs": 0, "elements": False, "looks": ANIME_LOOKS, "draws": "anime", "tags": True,
                        "qualities": ["draft", "fast", "max"]},
             "realvis": {"refs": 0, "elements": False, "looks": PHOTO_LOOKS, "draws": "photos", "tags": True,
                         "qualities": ["draft", "fast", "max"]},
             "wai": {"refs": 0, "elements": False, "looks": ANIME_LOOKS, "draws": "anime", "tags": True,
                     "qualities": ["draft", "fast", "max"]},
             "obsession": {"refs": 0, "elements": False, "looks": ANIME_LOOKS, "draws": "anime", "tags": True,
                           "qualities": ["draft", "fast", "max"]},
             # a Krea 2 model reads sentences, so Improve writes sentences for it (no "tags")
             "fineporn": {"refs": 0, "elements": False, "looks": PHOTO_LOOKS, "draws": "photos", "qualities": ["draft", "fast", "max"]}}
#   start: a start frame is "required", "optional" or not taken (False); end, look: an end frame, a look reference
#   sound: the clip has sound (dialogue, effects); sizes: the res values it makes; max_seconds: its longest clip
#   fps: the frame rates to choose from (one value: fixed)
VIDEO_CAN = {"ltx": {"start": "optional", "end": True, "look": True, "sound": True, "sizes": ["480p", "720p", "1080p"],
                     "max_seconds": 20, "fps": [24, 25, 30]},
             "wan": {"start": "required", "end": True, "look": False, "sound": False, "sizes": ["320p", "480p", "720p"],
                     "max_seconds": 5, "fps": [16]},
             "wan5b": {"start": "optional", "end": False, "look": False, "sound": False, "sizes": ["320p", "480p", "720p"],
                       "max_seconds": 5, "fps": [24]}}
# A model with no entry yet is given the least: text only, short and silent. The page then promises nothing it may not do.
CAN_LEAST = {"image": {"refs": 0, "elements": False, "looks": [], "qualities": ["draft", "fast"]},
             "video": {"start": "optional", "end": False, "look": False, "sound": False, "sizes": ["480p", "720p"], "max_seconds": 5,
                       "fps": [24]}}


# How to get the best from each model: "how" is a few plain tips the page shows beside the model, "examples" are prompts
# written the way that model reads them (Surprise me uses them, so a surprise always suits the chosen model).
MODEL_GUIDE = {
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
    "wan5b": {"how": ["The quick one for trying an idea: from text alone, or from a start frame.",
                      "Ask for one simple action and one camera move. Clips are silent and up to 5 seconds.",
                      "Results are rougher than Wan 2.2 or LTX-2.5: use it to test, then make the keeper with one of those."],
              "examples": ["A paper boat drifts along a rain gutter past fallen leaves, the camera following beside it.",
                           "A red fox trots across a snowy field toward the camera, breath steaming in the cold air.",
                           "A paper lantern rises slowly into a starry sky, the camera tilting up to follow it.",
                           "Steam curls up from a bowl of ramen as chopsticks lift the noodles, close-up."]},
}


def model_guide(model):
    return MODEL_GUIDE.get(model, {"how": [], "examples": []})


def image_can(model):
    return IMAGE_CAN.get(model, CAN_LEAST["image"])


def video_can(model):
    return VIDEO_CAN.get(model, CAN_LEAST["video"])


def look_ok(model, style):
    """Whether an image model can draw a Look. Auto (or a name that is not a Look) asks for nothing, so it always is."""
    looks = image_can(model)["looks"]
    return style not in STYLES or looks is None or style in looks
ASPECTS = ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]
# LTX-2.5 sizes, multiples of 32
VIDEO_SIZES = {
    # a draft size for Wan 2.2 only: LTX-2.5 has not been run this small
    "320p": {"16:9": (576, 320), "9:16": (320, 576), "1:1": (448, 448), "4:3": (512, 384), "3:4": (384, 512), "21:9": (736, 320)},
    "480p": {"16:9": (864, 480), "9:16": (480, 864), "1:1": (512, 512), "4:3": (640, 480), "3:4": (480, 640), "21:9": (1120, 480)},
    "720p": {"16:9": (1280, 704), "9:16": (704, 1280), "1:1": (960, 960), "4:3": (960, 736), "3:4": (736, 960), "21:9": (1664, 704)},
    "1080p": {"16:9": (1920, 1088), "9:16": (1088, 1920), "1:1": (1440, 1440), "4:3": (1440, 1088), "3:4": (1088, 1440), "21:9": (2528, 1088)},
}
LEGACY_VIDEO = {"landscape": "16:9", "portrait": "9:16", "square": "1:1"}

# Prompt presets (the Style / Genre / Color, Tempo / Frame rate and Language pickers)
STYLES = {
    "photo": "photograph, photorealistic, natural light, true-to-life colors, sharp realistic detail",
    "cinematic": "cinematic film still, photorealistic, natural film lighting",
    "modern-anime": "modern TV anime style, clean cel shading, crisp line art, vivid backgrounds",
    "retro-cel": "1990s retro cel anime style, hand-painted backgrounds, soft film grain",
    "shoujo": "shoujo anime style, soft sparkling highlights, delicate expressive features, floral accents",
    "shounen": "shounen action anime style, dynamic poses, bold speed lines, dramatic impact frames",
    "dark-sakuga": "dark sakuga anime style, intense high-contrast lighting, fluid dramatic animation",
    "dark-fantasy": "dark fantasy anime style, gothic architecture, moody atmospheric lighting",
    "3d-animation": "3D animated feature film style, soft global illumination, stylized characters",
    "watercolor": "watercolor painting, soft washes, visible paper texture",
    "oil-painting": "oil painting, visible brushstrokes, rich texture",
    "comic": "western comic book style, bold ink outlines, halftone shading",
    "pixel-art": "pixel art, limited palette, crisp pixels",
}
GENRES = ["action", "romance", "family", "thriller", "horror", "fantasy", "sci-fi", "comedy", "sports", "supernatural", "drama"]
COLORS = {
    "vibrant": "vibrant saturated colors", "pastel": "soft pastel color palette", "muted": "muted desaturated colors",
    "monochrome": "black and white monochrome", "duotone": "two-tone duotone color palette",
    "warm": "warm golden color palette", "cool": "cool blue and teal color palette", "neon": "neon glowing colors on dark tones",
}
TEMPOS = {
    "slow": "slow, calm pacing with gentle, steady camera movement",
    "moderate": "natural, moderate pacing",
    "fast": "fast-paced, energetic action with quick camera moves",
    "slowmo": "shot in slow motion, every movement stretched and graceful",
    "speed-ramp": "speed ramp: real-time action that slows into slow motion at the key moment, then snaps back",
    "timelapse": "timelapse, time visibly compressed, light and crowds moving fast",
}
# Camera moves for video (Higgsfield-style presets): appended to the prompt as one clear instruction
CAMERAS = {
    "static": "static locked-off camera, no camera movement",
    "push-in": "slow dolly push-in toward the subject",
    "pull-out": "slow dolly pull-back that reveals the surroundings",
    "pan-left": "smooth pan to the left across the scene",
    "pan-right": "smooth pan to the right across the scene",
    "tilt-up": "camera tilts up from the ground to the subject and sky",
    "crane-up": "crane shot rising up and over the scene",
    "orbit": "camera orbits around the subject in a smooth arc",
    "tracking": "tracking shot moving alongside the subject as it moves",
    "handheld": "handheld camera with natural, subtle shake",
    "crash-zoom": "sudden fast crash zoom into the subject",
    "dolly-zoom": "dolly zoom, vertigo effect: the background stretches while the subject stays the same size",
    "fpv": "FPV drone shot flying fast and low through the scene",
    "bullet-time": "bullet time: the action freezes while the camera sweeps around the subject",
}
LANGUAGES = ["English", "Japanese", "Spanish", "French", "German", "Hindi", "Korean", "Mandarin Chinese", "Portuguese", "Italian"]


def preset_text(p, kind):
    """Turn the chosen presets into prompt text appended after the user's prompt."""
    parts = []
    if p.get("style") in STYLES:
        parts.append(STYLES[p["style"]])
    if p.get("genre") in GENRES:
        parts.append(f"staged with the mood and drama of a {p['genre']} story")
    if p.get("color") in COLORS:
        parts.append(COLORS[p["color"]])
    if kind == "video" and p.get("tempo") in TEMPOS:
        parts.append(TEMPOS[p["tempo"]])
    s = ". ".join(x[0].upper() + x[1:] for x in parts)
    if s:
        s = " Style: " + s + "."
    if kind == "video" and p.get("camera") in CAMERAS:
        s += f" Camera: {CAMERAS[p['camera']]}."
    if kind == "video" and p.get("language") in LANGUAGES:
        s += f" Any spoken dialogue is in {p['language']}."
    return s



def preset_tags(p):
    """The image presets as comma-separated tags, for the checkpoints that read tags rather than sentences."""
    parts = []
    if p.get("style") in STYLES:
        parts.append(STYLES[p["style"]])
    if p.get("genre") in GENRES:
        parts.append(f"{p['genre']} mood")
    if p.get("color") in COLORS:
        parts.append(COLORS[p["color"]])
    return ", ".join(parts)


def video_dims(p):
    aspect = LEGACY_VIDEO.get(p["size"], p["size"])
    return VIDEO_SIZES[p.get("res") or "720p"][aspect]


def video_fps(p):
    return int(p.get("fps") or 24)


def video_frames(seconds, fps=24):
    """Frame count on LTX's 8k+1 grid for a length in seconds (None = let the model choose)."""
    if seconds == "auto":
        return None
    n = round(float(seconds) * fps / 8)
    return max(n, 1) * 8 + 1


def extend_frames(seconds, fps):
    """Latent frames an Extend adds for a length in seconds: LTX appends 8 pixel frames per latent frame."""
    return max(1, round(float(seconds) * fps / 8))


def check_video_settings(p):
    """Refuse video settings (size, res, quality, fps, seconds) that the studio does not make."""
    if LEGACY_VIDEO.get(p["size"], p["size"]) not in ASPECTS or p["res"] not in VIDEO_SIZES or p["quality"] not in ("draft", "final"):
        raise Refused(400, "Unknown aspect ratio, resolution or quality.")
    if p["res"] == "320p" and p.get("model", "ltx") == "ltx":
        raise Refused(400, "The Draft size is for Wan 2.2. LTX-2.5 starts at 480p.")
    if p["fps"] not in (24, 25, 30):
        raise Refused(400, "Frame rate must be 24, 25 or 30.")
    if p["seconds"] != "auto":
        try:
            s = float(p["seconds"])
        except ValueError:
            raise Refused(400, "Length must be a number of seconds or auto.")
        if not 1 <= s <= 20:
            raise Refused(400, "Length must be 1 to 20 seconds.")


def resolve(kind, p):
    """Work out what actually runs: the prompt with @mentions and presets applied, plus the images to use."""
    prompt = p["prompt"].strip()
    if prompt and prompt[-1] not in ".!?" and preset_text(p, kind):
        prompt += "."
    mention = mentioned(prompt)
    if kind == "image" and p.get("model", "flux") != "flux":  # a text-only model: an @mention is just the name
        prompt = p["prompt"].strip()
        for e in mention:
            prompt = re.sub(rf"@{re.escape(e['name'])}\b", e["name"], prompt, flags=re.I)
        tags = preset_tags(p)  # these checkpoints read tags: the Look joins the prompt as tags, not as a sentence
        return {"prompt": prompt.rstrip(" .,") + ", " + tags if tags else prompt, "refs": []}
    if kind == "image":
        refs = list(p.get("refs") or [])
        for e in mention:
            if e["image"] not in refs:
                refs.append(e["image"])
            k = refs.index(e["image"])
            prompt = re.sub(rf"@{re.escape(e['name'])}\b", f"{e['name']} (the {e['kind']} shown in <ref_image_{k}>)", prompt, flags=re.I)
        if len(refs) > 10:
            raise Refused(400, "Too many reference images: references plus @elements must be 10 or fewer.")
        return {"prompt": prompt + preset_text(p, kind), "refs": refs}
    guides = [p["look_image"]] if p.get("look_image") else []
    for e in mention:
        if e["image"] not in guides:
            guides.append(e["image"])
        prompt = re.sub(rf"@{re.escape(e['name'])}\b", e["name"], prompt, flags=re.I)
    return {"prompt": prompt + preset_text(p, kind), "guides": guides}


def job_run(job, p, kind):
    """The resolved prompt and images a runner uses: stored on the job when it was queued, else made from p."""
    if kind == "image":
        return job.get("run") or {"prompt": p["prompt"], "refs": p.get("refs") or []}
    return job.get("run") or {"prompt": p["prompt"], "guides": [p["look_image"]] if p.get("look_image") else []}
