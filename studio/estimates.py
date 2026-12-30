"""How long a Job is expected to take, in seconds. The one place a time is worked out: the queue runs the shortest
waiting Job first by it, and the page shows it ("expected" on a waiting or running Job, POST /api/estimate for settings
not queued yet, the Plan and Extend estimates).

The rule is the same for every kind: what this Mac's own finished Jobs like it took, and until there are some, a
starting guess (guess()). An image goes by the middle time of finished images of the same Model and quality. A video
and an Extend go by how the finished ones compared with their own starting guess, so a longer or larger one is scaled
from them. The starting guesses for images and videos are each Model's own ("takes" in models.py); this module names
no Model. A kind an App added (kinds.py) brings its own starting guess, and says whether it is scaled the same way.
Loads without settings.py (estimates_test.py).
"""
from statistics import median

from . import kinds, models

VIDEO_SIZES = {"320p": (576, 320), "480p": (864, 480), "720p": (1280, 704), "1080p": (1920, 1088)}  # 16:9, close enough for any shape
TILED = 1.15  # LTX-2.5 renders a 1080p clip, or one longer than 8 s between two frames, in tiles: that much slower
EXTEND_CARRY = 25  # frames of the source an Extend renders again before the new ones (extend.EXTEND_CARRY)
# The Kernel's kind whose time does not depend on its settings: a join, measured at 3 s on real Films.
FIXED = {"assemble": 5}
OTHER = 60  # a kind that gave no guess of its own
# Add sound (MMAudio): loading its models, then each second of clip. Timed 2026-12-24 on a 48 GB M5 Pro: a 4 s clip
# took 50 s and a 12 s clip 80 s.
SOUND_LOAD, SOUND_PER_SECOND = 35, 4


def seconds_of(p):
    try:
        return 5.0 if p.get("seconds") == "auto" else float(p.get("seconds") or 4)
    except (TypeError, ValueError):
        return 4.0


def video_work(p):
    """Pixels times frames: what a video's time grows with."""
    w, h = VIDEO_SIZES.get(p.get("res") or "720p", VIDEO_SIZES["720p"])
    fps = int(p.get("fps") or 24)
    parts = 1 + len(p.get("beats") or [])  # a chained clip is that many clips made one after another
    return w * h * (max(1, round(seconds_of(p) * fps / 8)) * 8 + 1) * parts


def clip(model, quality, work):
    """A video Model's starting guess for this much work: its load time, then its rate for the quality."""
    takes = models.MODELS.get(model, models.MODELS[models.DEFAULT["video"]])["takes"]
    return takes["load"] + takes.get(quality, takes["draft"]) * work / takes["per"]


def guess(kind, p):
    """The starting guess for a Job of this kind with these settings: what it takes before this Mac has finished one."""
    if kind == "image":
        takes = models.MODELS.get(p.get("model") or models.DEFAULT["image"], models.MODELS[models.DEFAULT["image"]])["takes"]
        return takes.get(p.get("quality") or "fast", takes["fast"])
    if kind == "video":
        return clip(p.get("model") or models.DEFAULT["video"], p.get("quality"), video_work(p))
    if kind == "extend":  # only the new window is rendered: the carried frames plus the added ones, at Preview
        w, h = VIDEO_SIZES.get(p.get("res") or "720p", VIDEO_SIZES["720p"])
        added = max(1, round(float(p.get("extend_seconds") or 4) * int(p.get("fps") or 24) / 8))
        return clip("ltx", "draft", w * h * (EXTEND_CARRY + 8 * added)) * (TILED if p.get("res") == "1080p" else 1)
    if kind == "sound":
        return SOUND_LOAD + SOUND_PER_SECOND * float(p.get("seconds") or 5)
    own = kinds.seconds(kind, p)  # a kind an App added gives its own guess as it is added (kinds.py)
    return FIXED.get(kind, OTHER) if own is None else own


def took(job):
    return job["finished"] - job["started"] if job.get("finished") and job.get("started") else 0


RECENT = 5  # how many finished Jobs like it a guess goes by, the latest ones


def _finished(kind, history):
    """This kind's finished Jobs, the latest last."""
    return sorted((j for j in history if j.get("status") == "done" and j.get("type") == kind and took(j) > 0), key=lambda j: j["finished"])


def _lately(runs):
    """The latest few of them. The same Model at the same quality can take four times as long from one batch to the
    next (40 seconds a picture, not 10), and the middle of everything ever made hides that: a batch of 42 pictures was
    once thought too short for a second rented machine."""
    return runs[-RECENT:]


def learned(kind, p, history=()):
    """How this Mac's finished videos, Extends or Jobs of a kind that learns compare with the starting guess, as a number to
    multiply the guess by (1.0 while there are none like it). history: finished Jobs to learn from (others are ignored)."""
    runs = _finished(kind, history)
    if kind == "video":  # like it: the same Model and quality. By the work done, not the guess: loading is part of what was measured
        runs = [j for j in runs if j["params"].get("quality") == p.get("quality")
                and (j["params"].get("model") or models.DEFAULT["video"]) == (p.get("model") or models.DEFAULT["video"])]
        return median(took(j) / video_work(j["params"]) for j in _lately(runs)) * video_work(p) / guess(kind, p) if runs else 1.0
    if kind == "extend" or kinds.get(kind).get("learns"):
        return median(took(j) / guess(kind, j["params"]) for j in _lately(runs)) if runs else 1.0
    return 1.0


def expected_seconds(job, history=()):
    """Seconds this Job is expected to take. history: finished Jobs to learn from (any others are ignored)."""
    kind, p = job["type"], job.get("params") or {}
    if kind == "image":  # the middle time of the latest finished images of the same Model and quality
        same = [j for j in _finished(kind, history)
                if (j["params"].get("quality") or "fast") == (p.get("quality") or "fast")
                and (j["params"].get("model") or models.DEFAULT["image"]) == (p.get("model") or models.DEFAULT["image"])]
        return median(took(j) for j in _lately(same)) if same else guess(kind, p)
    return guess(kind, p) * learned(kind, p, history)


def extend_estimate(p, history=()):
    """What the Extend box shows before a clip is made longer: {"frames", "video", "total"} seconds, the shape a
    Director Shot's estimate has."""
    video = max(1, round(expected_seconds({"type": "extend", "params": p}, history)))
    return {"frames": 0, "video": video, "total": video}
