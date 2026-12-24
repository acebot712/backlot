"""Extend: a finished video made longer from its last moment. The result is a new Generation; the source is unchanged."""
from . import models
from .elements import plain_names
from .errors import Refused
from .jobs import jobs
from .presets import CLIP_SECONDS, PROMPT_MAX, extend_frames, video_dims, video_fps
from .settings import VIDEO_DIR

EXTEND_FROM = ("video", "director", "extend")  # job types whose result is one video file
EXTEND_CARRY = 25  # pixel frames of the source that LTX pins at the start of the new window


def extend_estimate(p):
    """Distilled extend denoises only the new window (the source's last 25 frames plus the added ones), so it costs
    about what a draft clip of that window costs, with the same measured numbers as director.estimate()."""
    W, H = video_dims(p)
    fps = video_fps(p)
    window = EXTEND_CARRY + 8 * extend_frames(p["extend_seconds"], fps)
    video = 30 + 192 * (W * H * window) / (1280 * 704 * 97)
    if p.get("res") == "1080p":
        video *= 1.15
    return {"frames": 0, "video": round(video), "total": round(video)}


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


def extend_params(job_id, seconds, prompt):
    """Check an Extend request against its source and build the new job's params."""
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
    return {"prompt": plain_names(desc) if desc else base, "description": desc, "extend_of": job_id,
            "extend_source": str(path), "extend_seconds": seconds,
            "size": sp.get("size", "16:9"), "res": sp.get("res") or "720p", "fps": models.facts(src)["fps"], "quality": "draft"}
