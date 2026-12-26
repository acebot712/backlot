"""How long a Job is expected to take, in seconds. The one place a time is worked out: the queue runs the shortest
waiting Job first by it, and the page shows it ("expected" on a waiting or running Job, POST /api/estimate for settings
not queued yet, the Plan and Extend estimates).

The rule is the same for every kind: what this Mac's own finished Jobs like it took, and until there are some, a
starting guess (guess()). An image goes by the middle time of finished images of the same Model and quality. A video,
a Director Shot and an Extend go by how the finished ones compared with their own starting guess, so a longer or
larger one is scaled from them. The starting guesses for images and videos are each Model's own ("takes" in
models.py); this module names no Model. Loads without settings.py (estimates_test.py).
"""
from statistics import median

from . import models

VIDEO_SIZES = {"320p": (576, 320), "480p": (864, 480), "720p": (1280, 704), "1080p": (1920, 1088)}  # 16:9, close enough for any shape
FRAME_SECONDS = 75  # one Director frame drawn by FLUX Klein
TILED = 1.15  # LTX-2.5 renders a 1080p clip, or a Director Shot longer than 8 s, in tiles: that much slower
EXTEND_CARRY = 25  # frames of the source an Extend renders again before the new ones (extend.EXTEND_CARRY)
# The kinds whose time does not depend on their settings. Measured on real Films: an Outline 39 to 51 s (two or three
# planner calls), a join 3 s.
FIXED = {"enhance": 25, "plan": 25, "outline": 45, "assemble": 5}
OTHER = 60  # a kind this module does not know
# Add sound (MMAudio): loading its models, then each second of clip. Timed 2026-12-24 on a 48 GB M5 Pro: a 4 s clip
# took 50 s and a 12 s clip 80 s.
SOUND_LOAD, SOUND_PER_SECOND = 35, 4


def continues(p):
    """A Scene Shot joined to the previous Shot by a Continue: it starts on that Shot's final frame, so only one frame is drawn."""
    return (p.get("scene") or {}).get("join") == "continue"


def _seconds(p):
    try:
        return 5.0 if p.get("seconds") == "auto" else float(p.get("seconds") or 4)
    except (TypeError, ValueError):
        return 4.0


def video_work(p):
    """Pixels times frames: what a video's time grows with."""
    w, h = VIDEO_SIZES.get(p.get("res") or "720p", VIDEO_SIZES["720p"])
    fps = int(p.get("fps") or 24)
    parts = 1 + len(p.get("beats") or [])  # a chained clip is that many clips made one after another
    return w * h * (max(1, round(_seconds(p) * fps / 8)) * 8 + 1) * parts


def _clip(model, quality, work):
    """A video Model's starting guess for this much work: its load time, then its rate for the quality."""
    takes = models.MODELS.get(model, models.MODELS[models.DEFAULT["video"]])["takes"]
    return takes["load"] + takes.get(quality, takes["draft"]) * work / takes["per"]


def director_parts(p):
    """A Director Shot's starting guess in its parts: {"frames", "video"} seconds (the frames FLUX Klein draws, then the
    clip LTX-2.5 makes between them)."""
    video = _clip("ltx", p.get("quality"), video_work(p))
    if p.get("res") == "1080p" or (p.get("seconds") != "auto" and _seconds(p) > 8):
        video *= TILED
    return {"frames": (1 if continues(p) else 2) * FRAME_SECONDS, "video": video}


def guess(kind, p):
    """The starting guess for a Job of this kind with these settings: what it takes before this Mac has finished one."""
    if kind == "image":
        takes = models.MODELS.get(p.get("model") or models.DEFAULT["image"], models.MODELS[models.DEFAULT["image"]])["takes"]
        return takes.get(p.get("quality") or "fast", takes["fast"])
    if kind == "video":
        return _clip(p.get("model") or models.DEFAULT["video"], p.get("quality"), video_work(p))
    if kind == "director":
        return sum(director_parts(p).values())
    if kind == "extend":  # only the new window is rendered: the carried frames plus the added ones, at Preview
        w, h = VIDEO_SIZES.get(p.get("res") or "720p", VIDEO_SIZES["720p"])
        added = max(1, round(float(p.get("extend_seconds") or 4) * int(p.get("fps") or 24) / 8))
        return _clip("ltx", "draft", w * h * (EXTEND_CARRY + 8 * added)) * (TILED if p.get("res") == "1080p" else 1)
    if kind == "sound":
        return SOUND_LOAD + SOUND_PER_SECOND * float(p.get("seconds") or 5)
    return FIXED.get(kind, OTHER)


def took(job):
    return job["finished"] - job["started"] if job.get("finished") and job.get("started") else 0


def _finished(kind, history):
    return [j for j in history if j.get("status") == "done" and j.get("type") == kind and took(j) > 0]


def learned(kind, p, history=()):
    """How this Mac's finished videos, Director Shots or Extends compare with the starting guess, as a number to
    multiply the guess by (1.0 while there are none like it). history: finished Jobs to learn from (others are ignored)."""
    runs = _finished(kind, history)
    if kind == "video":  # like it: the same Model and quality. By the work done, not the guess: loading is part of what was measured
        runs = [j for j in runs if j["params"].get("quality") == p.get("quality")
                and (j["params"].get("model") or models.DEFAULT["video"]) == (p.get("model") or models.DEFAULT["video"])]
        return median(took(j) / video_work(j["params"]) for j in runs) * video_work(p) / guess(kind, p) if runs else 1.0
    if kind in ("director", "extend"):
        return median(took(j) / guess(kind, j["params"]) for j in runs) if runs else 1.0
    return 1.0


def expected_seconds(job, history=()):
    """Seconds this Job is expected to take. history: finished Jobs to learn from (any others are ignored)."""
    kind, p = job["type"], job.get("params") or {}
    if kind == "image":  # the middle time of finished images of the same Model and quality
        same = [took(j) for j in _finished(kind, history)
                if (j["params"].get("quality") or "fast") == (p.get("quality") or "fast")
                and (j["params"].get("model") or models.DEFAULT["image"]) == (p.get("model") or models.DEFAULT["image"])]
        return median(same) if same else guess(kind, p)
    return guess(kind, p) * learned(kind, p, history)


def director_estimate(p, history=()):
    """What the Plan card shows before a Director Shot is rendered: {"frames", "video", "total"} seconds."""
    parts, scale = director_parts(p), learned("director", p, history)
    frames, video = parts["frames"] * scale, parts["video"] * scale
    return {"frames": round(frames), "video": round(video), "total": max(1, round(frames + video))}  # never "no time at all"


def extend_estimate(p, history=()):
    """What the Extend box shows before a clip is made longer, in the same shape as director_estimate."""
    video = max(1, round(expected_seconds({"type": "extend", "params": p}, history)))
    return {"frames": 0, "video": video, "total": video}
