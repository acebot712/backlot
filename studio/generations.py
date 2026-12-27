"""Generations: making the images and videos the Creator asks for, one request at a time. make() is the one way in:
the page, a script, a pasted Recipe and a retry all pass the same rules and get the same Jobs.

The rules here are about the request itself (a prompt, settings the studio knows, how many, pictures that exist). What
the chosen Model can do is models.admit's; the prompt that actually runs is presets.resolve's. Jobs the studio builds
for itself (a Film's frames and clips, an Edit, an Extend) do not come through here: they are queued by their owners.
"""
from pathlib import Path

from . import library, models, pictures
from .errors import Refused
from .jobs import enqueue
from .presets import PROMPT_MAX, check_image_settings, check_video_settings, resolve

COUNT = (1, 4)  # how many Generations one request can ask for
MAX_BEATS = 11  # with the first part, a clip of twelve parts: a minute at five seconds each
# the pictures a request can name, with the sentence for one that is not there
PICTURES = {"video": (("image", "Start image"), ("end_image", "End frame"), ("look_image", "Look reference"))}


def exact(kind, params):
    """What runs for a request used exactly as written: its own words and its own pictures, with nothing applied.
    No Preset is added and an @Name is only text: those are Backlot's own App's, applied by make() before this."""
    prompt = params["prompt"].strip()
    if kind == "video":
        return {"prompt": prompt, "guides": [params["look_image"]] if params.get("look_image") else []}
    refs = list(params.get("refs") or [])
    if refs and models.reader_for(params.get("model")):  # a Model that reads pictures through another takes one a pass
        if len(refs) > models.READS_REFS:
            raise Refused(400, f"Too many reference images: {models.READS_REFS} or fewer.")
        return {"prompt": prompt, "refs": refs, "read": [{"name": "", "kind": "picture"} for _ in refs]}
    return {"prompt": prompt, "refs": refs}


def _named(value):
    """A picture as the Kernel's own way in takes it: by name. A path is refused, with how to name one."""
    if not pictures.is_name(value):
        raise Refused(400, pictures.HOW)
    return value


def submit(kind, request, count=1, note=None):
    """The Kernel's way in: queue count Jobs of one image or video request and return them. The request is used exactly
    as written (see exact). What the Model can do, whether it is on this Mac and the adults-only rule are checked as
    for any Job; a negative prompt is added to the Model's own, or left out with a sentence where the Model reads none.
    Raises Refused (HTTP 400) with a plain sentence for a request that cannot run."""
    if kind not in ("image", "video"):
        raise Refused(400, "Kind must be image or video.")
    asked = dict(request)
    if not (asked.get("prompt") or "").strip():
        raise Refused(400, "Prompt is empty.")
    (check_image_settings if kind == "image" else check_video_settings)(asked)
    if not COUNT[0] <= count <= COUNT[1]:
        raise Refused(400, f"Count must be {COUNT[0]} to {COUNT[1]}.")
    params, changes = models.admit(kind, asked)
    if kind == "image":
        if params["size"] == "ref":
            raise Refused(400, "Choose a shape: a request to the Kernel names its own size.")
        for f in params.get("refs") or []:
            if not pictures.find(_named(f)):
                raise Refused(400, f"Reference image not found: {f}")
    for key, label in PICTURES.get(kind, ()):
        if params.get(key) and not pictures.find(_named(params[key])):
            raise Refused(400, f"{label} not found.")
    if kind == "video" and params.get("beats"):
        for b in params["beats"]:
            if b.get("end_image"):
                _named(b["end_image"])
        params["beats"] = check_beats(params)
    else:
        params.pop("beats", None)
    params["negative"], left_out = models.negative_for(kind, params)
    changes = list(changes) + ([left_out] if left_out else [])
    run, seed = exact(kind, params), params.get("seed", -1)
    return [enqueue(kind, params, seed + i if seed >= 0 else -1, run, changes=changes, note=note) for i in range(count)]


def check_beats(params):
    """A chained clip: more parts after the first, each starting on the last frame of the part before, each with its
    own words and, if wanted, a picture to arrive at. Returns the beats as the runner takes them."""
    from .elements import plain_names  # here, not at the top, as in presets.resolve
    beats = params.get("beats") or []
    if not beats:
        return []
    m = models.MODELS.get(params.get("model") or models.DEFAULT["video"], {})
    can = models.can("video", params.get("model"))
    if m.get("runner") != "wan" or can.get("start") != "required" or not can.get("end"):
        raise Refused(400, "Beats chain a clip part by part, which Wan 2.2 and Wan 2.2 DaSiWa do. Choose one of them, or leave the beats out.")
    if len(beats) > MAX_BEATS:
        raise Refused(400, f"A clip takes up to {MAX_BEATS} beats after its first part.")
    out = []
    for n, b in enumerate(beats, 2):
        words = (b.get("prompt") or "").strip()
        if not words:
            raise Refused(400, f"Part {n} has no prompt: say what happens in it.")
        if len(words) > PROMPT_MAX:
            raise Refused(400, f"Part {n}'s prompt is too long.")
        if b.get("end_image") and not (pictures.find(b["end_image"]) if pictures.is_name(b["end_image"]) else Path(b["end_image"]).is_file()):
            raise Refused(400, f"Part {n}'s end frame was not found.")
        out.append({"prompt": plain_names(words), "end_image": b.get("end_image") or None})
    return out


def make(kind, settings, count=1, workflow=None, collections=None, note=None):
    """Queue count Generations of one image or video request and return their Jobs. settings: the request's own fields
    (prompt, size, quality, model, seed and the rest of ImageReq or VideoReq). A fixed seed counts up from the given one.
    Raises Refused (HTTP 400) with a plain sentence for a request that cannot run; a Job that was changed to make it
    runnable says so in its "changes"."""
    settings = pictures.as_paths(settings)  # a picture may be named (pictures.py); Backlot's own Jobs keep its file
    if kind not in ("image", "video"):
        raise Refused(400, "Kind must be image or video.")
    asked = dict(settings)
    if not (asked.get("prompt") or "").strip():
        raise Refused(400, "Prompt is empty.")
    (check_image_settings if kind == "image" else check_video_settings)(asked)
    if not COUNT[0] <= count <= COUNT[1]:
        raise Refused(400, f"Count must be {COUNT[0]} to {COUNT[1]}.")
    params, changes = models.admit(kind, asked)  # what this Model takes and makes, and whether it is on this Mac
    if kind == "image":
        if params["size"] == "ref" and not params.get("refs"):
            raise Refused(400, "\"Match first reference\" needs at least one reference image.")
        for f in params.get("refs") or []:
            if not Path(f).is_file():
                raise Refused(400, f"Reference image not found: {f}")
    for key, label in PICTURES.get(kind, ()):
        if params.get(key) and not Path(params[key]).is_file():
            raise Refused(400, f"{label} not found.")
    if kind == "video" and params.get("beats"):
        params["beats"] = check_beats(params)
    run, seed = resolve(kind, params), params.get("seed", -1)
    return [library.filed(enqueue(kind, params, seed + i if seed >= 0 else -1, run, workflow=workflow, changes=changes, note=note), collections)
            for i in range(count)]
