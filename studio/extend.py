"""Extend: a finished video made longer from its last moment. The result is a new Generation; the source is unchanged."""
from . import estimates, models
from .errors import Refused
from .jobs import jobs
from .presets import CLIP_SECONDS, PROMPT_MAX, video_dims
from .settings import VIDEO_DIR

EXTEND_FROM = ("video", "director", "extend")  # job types whose result is one video file
EXTEND_CARRY = estimates.EXTEND_CARRY  # pixel frames of the source that LTX pins at the start of the new window


def extend_estimate(p):
    """Rough time of an Extend, in seconds, in the same shape as a Director Shot's estimate (estimates.py)."""
    return estimates.extend_estimate(p, list(jobs.values()))


def cannot_extend(src):
    """Why this Generation cannot be made longer, as one sentence, or None when it can. (Whether LTX-2.5, which adds
    the seconds, is on this Mac is the queue's question: models.require.)"""
    if not src or src["type"] not in EXTEND_FROM or src["status"] != "done" or not src.get("result"):
        return "Only finished videos can be extended."
    if not (VIDEO_DIR / src["result"]["file"]).is_file():
        return "The video file for this Generation is missing."
    sp = src["params"]
    W, H = video_dims({"size": sp.get("size", "16:9"), "res": sp.get("res") or "720p"})
    if W % 64 or H % 64:  # LTX's distilled extend renders at the source size on its two-stage grid
        return ("This video can't be made longer at its size. Videos made at 720p in 16:9, 9:16 or 1:1, "
                "or at 1080p in 16:9, can be.")
    return None


def unavailable(src):
    """Why "Make it longer" is not offered for this Generation, in a few words or a sentence, or None when it is."""
    return (None if models.here("ltx") else models.needs_said("ltx")) or cannot_extend(src)


def extend_params(job_id, seconds, prompt, keep_last_frame=False, said=None):
    """Check an Extend request against its source and build the new job's params. The words are used as written.
    keep_last_frame: also save the longer video's last frame as a picture (its result's "final"). said: the words as
    whoever asked first wrote them, kept as the Job's "description", when prompt is those words made ready for the Model."""
    src = jobs.get(job_id)
    if cannot_extend(src):
        raise Refused(400, cannot_extend(src))
    path, sp = VIDEO_DIR / src["result"]["file"], src["params"]
    if not CLIP_SECONDS[0] <= seconds <= CLIP_SECONDS[1]:
        raise Refused(400, f"Add {CLIP_SECONDS[0]} to {CLIP_SECONDS[1]} seconds.")
    desc = prompt.strip()
    if len(desc) > PROMPT_MAX:
        raise Refused(400, "That description is too long.")
    base = (src.get("run") or {}).get("prompt") or sp.get("prompt", "")
    seconds = int(seconds) if float(seconds).is_integer() else seconds
    return {"prompt": desc or base, "description": desc if said is None else said.strip(), "extend_of": job_id,
            "extend_source": str(path), "extend_seconds": seconds, **({"keep_last_frame": True} if keep_last_frame else {}),
            "size": sp.get("size", "16:9"), "res": sp.get("res") or "720p", "fps": models.facts(src)["fps"], "quality": "draft"}
