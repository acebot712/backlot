"""Sizes, Presets and the prompt that actually runs: the Creator's prompt with @Elements and Presets applied."""
import re

from . import models
from .errors import Refused
from .looks import STYLES  # noqa: F401 (the Looks, with the other Presets)

# FLUX 3 Klein sizes, about 1 megapixel, multiples of 16. The old names stay for jobs saved before aspect ratios.
IMAGE_SIZES = {
    "16:9": (1344, 768), "9:16": (768, 1344), "1:1": (1024, 1024),
    "4:3": (1152, 864), "3:4": (864, 1152), "21:9": (1536, 640),
    "square": (1024, 1024), "landscape": (1344, 768), "portrait": (768, 1344),
    "photo": (1152, 896), "photo-portrait": (896, 1152),
}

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


IMAGE_QUALITIES = ("draft", "fast", "max")  # Draft, Quick and Best detail; each Model says which it takes (models.py)
VIDEO_QUALITIES = ("draft", "final")  # Preview and Final
CLIP_SECONDS = (1, 20)  # the shortest and longest clip the studio makes, and what an Extend can add; each Model has its own longest
PROMPT_MAX = 4000  # characters the planner is given to rewrite, or an Extend takes as its description


def check_image_settings(p):
    """Refuse image settings (size, quality) that the studio does not make."""
    if (p["size"] not in IMAGE_SIZES and p["size"] != "ref") or p["quality"] not in IMAGE_QUALITIES:
        raise Refused(400, "Unknown size or quality.")


def check_video_settings(p):
    """Refuse video settings (size, res, quality, fps, seconds) that the studio does not make."""
    if LEGACY_VIDEO.get(p["size"], p["size"]) not in ASPECTS or p["res"] not in VIDEO_SIZES or p["quality"] not in VIDEO_QUALITIES:
        raise Refused(400, "Unknown aspect ratio, resolution or quality.")
    if p["res"] == "320p" and p.get("model", "ltx") == "ltx":
        raise Refused(400, "The Draft size is for Wan 2.2. LTX-2.5 starts at 480p.")
    rates = models.can("video", p.get("model"))["fps"]
    if len(rates) > 1 and p["fps"] not in rates:  # a Model with one frame rate uses it whatever is asked (models.admit)
        raise Refused(400, f"Frame rate must be {models.rates_said(rates)}.")
    if p["seconds"] != "auto":
        try:
            s = float(p["seconds"])
        except ValueError:
            raise Refused(400, "Length must be a number of seconds or auto.")
        if not CLIP_SECONDS[0] <= s <= CLIP_SECONDS[1]:
            raise Refused(400, f"Length must be {CLIP_SECONDS[0]} to {CLIP_SECONDS[1]} seconds.")


def pictured(name, kind, k):
    """How a prompt names something FLUX Klein is shown a picture of: Mika (the character shown in <ref_image_0>). k is
    the picture's place among the reference images. One wording, so every prompt that points at a picture reads alike."""
    return f"{name} (the {kind} shown in <ref_image_{k}>)"


def resolve(kind, p):
    """Work out what actually runs: the prompt with @mentions and presets applied, plus the images to use."""
    prompt = p["prompt"].strip()
    if prompt and prompt[-1] not in ".!?" and preset_text(p, kind):
        prompt += "."
    from .elements import mentioned  # here, not at the top: this module loads without settings.py, so models_test.py can read its sizes
    mention = mentioned(prompt)
    if kind == "image" and models.reader_for(p.get("model")) and (mention or p.get("refs")):  # one picture a pass (flux.read_passes): a place first, then each person
        pictures = [{"image": f, "name": "", "kind": "picture"} for f in p.get("refs") or []]
        for e in mention:
            if e["image"] not in [x["image"] for x in pictures]:
                pictures.append({"image": e["image"], "name": e["name"], "kind": e["kind"]})
            prompt = re.sub(rf"@{re.escape(e['name'])}\b", e["name"], prompt, flags=re.I)
        if len(pictures) > models.READS_REFS:
            raise Refused(400, f"Too many reference images: references plus @elements must be {models.READS_REFS} or fewer.")
        pictures.sort(key=lambda x: x["kind"] != "location")  # stable: a place leads, the rest keep their order
        return {"prompt": prompt + preset_text(p, kind), "refs": [x["image"] for x in pictures],
                "read": [{"name": x["name"], "kind": x["kind"]} for x in pictures]}
    if kind == "image" and not models.can("image", p.get("model"))["elements"]:  # a text-only Model: an @mention is just the name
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
            prompt = re.sub(rf"@{re.escape(e['name'])}\b", pictured(e["name"], e["kind"], k), prompt, flags=re.I)
        if len(refs) > models.can("image", p.get("model"))["refs"]:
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
