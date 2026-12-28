"""Generations: making the images and videos the Creator asks for, one request at a time. make() is the one way in:
the page, a script, a pasted Recipe and a retry all pass the same rules and get the same Jobs.

The rules here are about the request itself (a prompt, settings the studio knows, how many, pictures that exist). What
the chosen Model can do is models.admit's; the prompt that actually runs is presets.resolve's. Jobs the studio builds
for itself (a Film's frames and clips, an Edit, an Extend) do not come through here: they are queued by their owners.
"""
from pathlib import Path

from . import library, lora, models, pictures, pose
from .elements import plain_names
from .errors import Refused
from .jobs import enqueue
from .presets import PROMPT_MAX, check_image_settings, check_video_settings, resolve
from .submit import COUNT, MAX_BEATS, PICTURES, exact, submit  # noqa: F401 (the Kernel's own way in lives in submit.py)
from .submit import check_beats as kernel_beats


def check_beats(params):
    """A chained clip's parts as Backlot's own App asks for them: an @Name in a part's words is a plain name."""
    return kernel_beats(params, plain_names)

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
        lora.check(params)
        pose.check(params)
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
