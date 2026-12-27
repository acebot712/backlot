"""How long a Director Shot is expected to take: the frames FLUX Klein draws, then the clip LTX-2.5 makes between them.
The Kernel's estimates (estimates.py) know nothing of a Director Shot; this is what Backlot's App tells them as it adds
the kind (pipeline.py), and what the Plan card shows. Loads without settings.py, like estimates.py."""
from . import estimates

FRAME_SECONDS = 75  # one Director frame drawn by FLUX Klein


def continues(p):
    """A Scene Shot joined to the previous Shot by a Continue: it starts on that Shot's final frame, so only one frame is drawn."""
    return (p.get("scene") or {}).get("join") == "continue"


def parts(p):
    """A Director Shot's starting guess in its parts: {"frames", "video"} seconds."""
    video = estimates.clip("ltx", p.get("quality"), estimates.video_work(p))
    if p.get("res") == "1080p" or (p.get("seconds") != "auto" and estimates.seconds_of(p) > 8):
        video *= estimates.TILED
    return {"frames": (1 if continues(p) else 2) * FRAME_SECONDS, "video": video}


def guess(p):
    """The whole Shot's starting guess, in seconds: what the kind gives the queue (kinds.add seconds=)."""
    return sum(parts(p).values())


def estimate(p, history=()):
    """What the Plan card shows before a Director Shot is rendered: {"frames", "video", "total"} seconds, scaled by how
    this Mac's finished Shots compared with their own guess."""
    each, scale = parts(p), estimates.learned("director", p, history)
    frames, video = each["frames"] * scale, each["video"] * scale
    return {"frames": round(frames), "video": round(video), "total": max(1, round(frames + video))}  # never "no time at all"
