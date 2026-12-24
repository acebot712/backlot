"""How long a Job is expected to take, in seconds: the middle time of finished Jobs like it, or a starting guess when
there are none yet. The queue uses it to run the shortest waiting Job first; the page works out the same figures for
what it shows (static/js/jobs.js estimateFor), so the two agree on the order.
"""
from statistics import median

BASE_WORK = 1280 * 704 * 97  # one Medium 16:9 clip of 4 seconds: the clip the starting guesses were measured on
VIDEO_SIZES = {"320p": (576, 320), "480p": (864, 480), "720p": (1280, 704), "1080p": (1920, 1088)}  # 16:9, close enough for any shape


def video_work(p):
    """Pixels times frames: what a video's time grows with."""
    w, h = VIDEO_SIZES.get(p.get("res") or "720p", VIDEO_SIZES["720p"])
    seconds = p.get("seconds")
    try:
        secs = 5.0 if seconds == "auto" else float(seconds or 4)
    except (TypeError, ValueError):
        secs = 4.0
    fps = int(p.get("fps") or 24)
    return w * h * (max(1, round(secs * fps / 8)) * 8 + 1)


def took(job):
    return job["finished"] - job["started"] if job.get("finished") and job.get("started") else 0


def expected_seconds(job, history=()):
    """Seconds this Job is expected to take. history: finished Jobs to learn from (any others are ignored)."""
    kind, p = job["type"], job.get("params") or {}
    runs = [j for j in history if j.get("status") == "done" and j.get("type") == kind and took(j) > 0]
    if kind == "image":
        same = [took(j) for j in runs if (j["params"].get("quality") or "fast") == (p.get("quality") or "fast")
                and (j["params"].get("model") or "flux") == (p.get("model") or "flux")]
        if same:
            return median(same)
        model, quality = p.get("model") or "flux", p.get("quality") or "fast"
        if model in ("obsession", "fineporn"):  # the large text-only models: about four minutes with the first load
            return 150
        return 60 if model in ("noobai", "realvis", "wai") else 600 if quality == "max" else 40 if quality == "draft" else 90
    if kind == "video":
        same = [took(j) / video_work(j["params"]) for j in runs if j["params"].get("quality") == p.get("quality")
                and (j["params"].get("model") or "ltx") == (p.get("model") or "ltx")]
        if same:
            return median(same) * video_work(p)
        if (p.get("model") or "ltx") == "h3":
            # MiniMax H3, measured once on a 48 GB Mac: a 5 s clip at 576x320 took 784 s at Preview, about 280 s of it
            # loading the model. Final doubles the steps.
            return 280 + (1000 if p.get("quality") == "final" else 500) * video_work(p) / (576 * 320 * 121)
        return 30 + (1260 if p.get("quality") == "final" else 192) * video_work(p) / BASE_WORK
    if kind in ("enhance", "plan"):
        return 25
    if kind == "outline":
        return 180
    if kind == "assemble":
        return 30
    if kind == "extend":
        return median([took(j) for j in runs]) if runs else 60 + 50 * float(p.get("extend_seconds") or 4)
    if kind == "director":
        return median([took(j) for j in runs]) if runs else 400
    return 60
