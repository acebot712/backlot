"""The Kernel's way in for an image or a video (ADR 0005): a request used exactly as written, for an App that has
already worked out its words and pictures. No Preset is added and an @Name is only text. What the Model can do, whether
it is on this Mac and the adults-only rule are checked as for any Job. Backlot's own App applies its Presets and
Elements first and then queues the same kind of Job (generations.make)."""
from pathlib import Path

from . import lora, models, pictures, pose
from .errors import Refused
from .jobs import enqueue
from .presets import PROMPT_MAX, check_image_settings, check_video_settings

COUNT = (1, 4)  # how many Generations one request can ask for
MAX_BEATS = 11  # with the first part, a clip of twelve parts: a minute at five seconds each
# the pictures a request can name, with the sentence for one that is not there
PICTURES = {"video": (("image", "Start image"), ("end_image", "End frame"), ("look_image", "Look reference")),
            "image": (("pose", "Pose picture"),)}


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
        lora.check(params)
        pose.check(params)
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


def check_beats(params, words=str):
    """A chained clip: more parts after the first, each starting on the last frame of the part before, each with its
    own words and, if wanted, a picture to arrive at. Returns the beats as the runner takes them. words: what an App
    does to each part's words first (Backlot's own turns an @Name into a plain name); the Kernel uses them as written."""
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
        said = (b.get("prompt") or "").strip()
        if not said:
            raise Refused(400, f"Part {n} has no prompt: say what happens in it.")
        if len(said) > PROMPT_MAX:
            raise Refused(400, f"Part {n}'s prompt is too long.")
        if b.get("end_image") and not (pictures.find(b["end_image"]) if pictures.is_name(b["end_image"]) else Path(b["end_image"]).is_file()):
            raise Refused(400, f"Part {n}'s end frame was not found.")
        out.append({"prompt": words(said), "end_image": b.get("end_image") or None})
    return out
