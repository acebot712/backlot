"""Refine: a finished video made smoother, larger, or both. The result is a new clip; the video is not changed.

Smooth redraws the stuck frames a video Model leaves (a frame that hardly differs from the one before) and draws one new
frame between every two, so 16 frames a second become 32 (FILM, ComfyUI's own frame interpolation). It tears what moves
fastest, an arm in a dance: every new frame is compared with the two real ones beside it, and a torn one gives way to the
frame before it (refine_frames.tears). The result says which ("held"). A video's own frames are never the Model's copies.

Enlarge doubles the width and the height (Real-ESRGAN x2). Only frames that differ are enlarged, a repeat is not.

The video goes to ComfyUI in short clips, one after another, so neither machine ever holds all of it at the larger size.
A request may be cut into parts: each is a Job of its own, so each can go to another rented machine, and when the last is
done one more Job, which only joins them, makes the clip. A part starts on the frame the one before ends on, and its
frames are not encoded again as they are joined. Parts help when several rented machines are on already or the video is
long: a new machine takes about five minutes to start.

On a 48 GB M5 Pro (2026-12-30) 232 frames of 704x1280 took 3 minutes to smooth, and 388 took 15 to enlarge."""
import json
import math
import shutil
import subprocess
import tempfile
import threading
import uuid
from fractions import Fraction
from pathlib import Path

from model_files import ENLARGE_FILES, SMOOTH_FILES

from . import comfy, jobs, media, models, pictures
from .errors import Refused
from .jobs import app_of, check_cancel, update
from .settings import CFG, VIDEO_DIR

SMOOTH, ENLARGE = "smooth", "enlarge"  # their files in model storage (model_files.FILES)
NAMES = {SMOOTH: "FILM", ENLARGE: "Real-ESRGAN x2"}
SECONDS = (0.5, 60)
SMOOTH_FPS = 30  # a video with more frames a second than this is smooth already
LONGEST_SIDE = 1440  # of a video to enlarge: twice that is as large as anything asks for
PARTS = 8
RUN = {SMOOTH: 65, ENLARGE: 48}  # frames sent to ComfyUI at a time
_joining = threading.Lock()  # parts end on several threads at once, and only one of them may queue the join
HELPER = Path(__file__).with_name("refine_frames.py")


def loads(p):
    """What a Job loads: nothing for the one that joins parts."""
    return () if p.get("join") else tuple(k for k in (SMOOTH, ENLARGE) if p.get(k))


def guess(p):
    """A starting guess in seconds, from the first real run on a Mac. Finished runs correct it (learns)."""
    if p.get("join"):
        return 10
    n = float(p.get("seconds") or 10) * float(p.get("fps") or 16) / max(1, (p.get("part") or [1, 1])[1])
    big = float(p.get("width") or 704) * float(p.get("height") or 1280) / (704 * 1280)
    return 20 + n * big * ((0.8 if p.get(SMOOTH) else 0) + (2.3 * (1.7 if p.get(SMOOTH) else 1) if p.get(ENLARGE) else 0))


def refine_params(r):
    """Check a request and build the settings of its Jobs, one for each part."""
    if not pictures.is_name(r.get("video")):
        raise Refused(400, pictures.HOW.replace("a picture", "a video").replace("one you uploaded", "a video you uploaded")
                      if r.get("video") else "The video is missing.")
    video = pictures.find_video(r["video"])
    if not video:
        raise Refused(400, "The video was not found.")
    smooth, enlarge = bool(r.get("smooth", True)), bool(r.get("enlarge", True))
    if not (smooth or enlarge):
        raise Refused(400, "Ask for smooth, enlarge or both.")
    try:
        parts = int(r.get("parts") or 1)
    except (TypeError, ValueError):
        raise Refused(400, "Parts is a number.")
    try:
        length = media.media_info(video)[0]
        s = next(x for x in media.probe(video, "stream=codec_type,width,height,r_frame_rate")["streams"] if x.get("codec_type") == "video")
        fps, width, height = float(Fraction(s["r_frame_rate"])), int(s["width"]), int(s["height"])
    except (subprocess.CalledProcessError, ValueError, KeyError, StopIteration, ZeroDivisionError):
        raise Refused(400, "The video cannot be read.")
    if not SECONDS[0] <= length <= SECONDS[1] + 0.05:
        raise Refused(400, f"A video to refine is {SECONDS[0]:g} to {SECONDS[1]} seconds long; this one is {length:.1f} s.")
    if smooth and fps > SMOOTH_FPS:
        raise Refused(400, f"This video already has {fps:g} frames a second, so there is nothing to smooth. Ask with smooth off.")
    if enlarge and max(width, height) > LONGEST_SIDE:
        raise Refused(400, f"This video is {width}x{height}. One to enlarge is at most {LONGEST_SIDE} on its longer side.")
    if not 1 <= parts <= min(PARTS, max(1, int(length))):
        raise Refused(400, f"Parts is 1 to {PARTS}, and each at least a second long.")
    p = {"video": r["video"], SMOOTH: smooth, ENLARGE: enlarge, "seconds": round(length, 3), "fps": round(fps, 3), "width": width, "height": height,
         **({"place": r["place"]} if r.get("place") else {})}
    group = uuid.uuid4().hex  # what the parts of one video have in common
    return [dict(p, part=[i + 1, parts], group=group) for i in range(parts)] if parts > 1 else [p]


# ---------------------------------------------------------------- which frames go where

def span(frames, stuck, part):
    """The first and the last frame of the video a part takes: the last is the next part's first. Parts meet on a frame
    that is not stuck, so each can redraw its own stuck frames."""
    i, of = part or (1, 1)

    def edge(n):
        at = round((frames - 1) * n / of)
        while 0 < at < frames - 1 and at in stuck:
            at += 1
        return at
    return edge(i - 1), edge(i)


def smooth_clips(first, last, stuck, run=RUN[SMOOTH]):
    """What FILM is given between these frames: [{"frames", "times", "slot"}]. The frames go in as they come, each clip
    starting on the frame the one before ended on, and one new frame is drawn between every two. A stuck frame is left
    out, and the gap over it is filled in one go, itself and the frames beside it: a clip of the two good frames around
    it, with as many between as the gap has slots. slot: where a clip's first frame belongs, two slots to a frame."""
    good = [i for i in range(first, last + 1) if i not in stuck]
    clips, now = [], [good[0]]
    for a, b in zip(good, good[1:]):
        if b - a > 1 or len(now) == run:
            if len(now) > 1:
                clips.append({"frames": now, "times": 2, "slot": 2 * now[0]})
            now = [a]
        if b - a > 1:
            clips.append({"frames": [a, b], "times": 2 * (b - a), "slot": 2 * a})
            now = [b]
        else:
            now.append(b)
    return clips + ([{"frames": now, "times": 2, "slot": 2 * now[0]}] if len(now) > 1 else [])


def graph(kind, clip_name, fps, prefix, times=2):
    """One short clip through one model, saved nearly without loss."""
    load, name = {SMOOTH: ("FrameInterpolationModelLoader", SMOOTH_FILES["model"][1]), ENLARGE: ("UpscaleModelLoader", ENLARGE_FILES["model"][1])}[kind]
    work = {"class_type": "FrameInterpolate", "inputs": {"interp_model": ["m", 0], "images": ["f", 0], "multiplier": times}} if kind == SMOOTH else \
           {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["m", 0], "image": ["f", 0]}}
    return {
        "m": {"class_type": load, "inputs": {"model_name": name}},
        "v": {"class_type": "LoadVideo", "inputs": {"file": clip_name}},
        "f": {"class_type": "GetVideoComponents", "inputs": {"video": ["v", 0]}},
        "k": work,
        "out": {"class_type": "CreateVideo", "inputs": {"images": ["k", 0], "fps": float(fps)}},
        "save": {"class_type": "SaveVideo", "inputs": {"video": ["out", 0], "filename_prefix": prefix, "format": "mp4", "format.codec": "h264",
                                                       "format.codec.encoding": "re-encode", "format.codec.encoding.crf": 6.0}},
    }


# ---------------------------------------------------------------- the run

def helper(what, **asked):
    """Ask refine_frames.py, with ComfyUI's Python."""
    done = subprocess.run([str(CFG["comfyui_python"]), str(HELPER), what, json.dumps(asked)], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError("The video's frames could not be worked on: " + (done.stderr.strip().splitlines() or ["no reason given"])[-1])
    return json.loads(done.stdout)


def through(job, kind, clips, fps, span_of):
    """Each clip through ComfyUI, one after another: adds "made", the file that came back. span_of: the share of the
    Job's progress this takes."""
    comfy.make_room(kind)
    low, high = span_of
    said = "Smoothing" if kind == SMOOTH else "Enlarging"
    for n, c in enumerate(clips):
        check_cancel(job)

        def progress(node, value, top, n=n):
            if node == "k":
                update(job["id"], progress=low + (high - low) * (n + value / top) / len(clips), stage=f"{said}, {round(100 * (n + value / top) / len(clips))}%")

        g = graph(kind, comfy.upload(c["file"], timeout=600), fps, f"refine/studio_{job['id'][:6]}", c.get("times", 2))
        c["made"] = str(comfy.save(comfy.run(job, g, progress), Path(c["file"]).with_suffix(".made.mp4")))


def render(job, p, video, work):
    """The real run of one part, or of the whole: a silent clip in the folder work, and what was done to its frames."""
    comfy.ensure(job)
    update(job["id"], stage="Looking at the frames")
    seen, video = helper("look", video=str(video)), str(video)
    part, stuck = p.get("part"), set(seen["stuck"]) if p.get(SMOOTH) else set()
    first, last = span(seen["frames"], stuck, part)
    ends = not part or part[0] == part[1]
    fps, share = Fraction(seen["fps"]), 0.25 if p.get(ENLARGE) else 0.9
    source, note = work / "frames.mp4", {}
    if p.get(SMOOTH):
        clips = smooth_clips(first, last, stuck)
        for n, c in enumerate(clips):
            c["file"] = str(work / f"s{n:03d}.mp4")
        helper("cut", video=video, clips=[{"file": c["file"], "frames": c["frames"]} for c in clips])
        through(job, SMOOTH, clips, fps, (0.0, share))
        update(job["id"], stage="Checking the new frames")
        settled = helper("settle", video=video, clips=clips, first=first, last=last, out=str(source))
        order, count, fps = settled["order"], settled["frames"], fps * 2
        order = order + order[-1:] if ends else order[:-1]  # the last frame is shown as long as any other; a part leaves it to the next
        note = {"held": settled["held"], "redrawn": settled["redrawn"]}
    else:
        share, count = 0.0, last - first + 1
        order = list(range(count if ends else count - 1))
        helper("cut", video=video, clips=[{"file": str(source), "frames": list(range(first, last + 1))}])
    files = [str(source)]
    if p.get(ENLARGE):
        size = RUN[ENLARGE]
        clips = [{"file": str(work / f"e{n:03d}.mp4"), "frames": list(range(n * size, min(count, (n + 1) * size)))} for n in range(math.ceil(count / size))]
        helper("cut", video=str(source), clips=clips)
        through(job, ENLARGE, clips, fps, (share, 0.95))
        files = [c["made"] for c in clips]
    update(job["id"], stage="Saving")
    helper("lay", files=files, order=order, out=str(work / "clip.mp4"), fps=str(fps))
    return work / "clip.mp4", dict(note, fps=float(fps))


def with_sound(job, clip, video):
    """The clip under a name of Backlot's own, its picture copied as it is, with the video's own sound when it has any."""
    name = media.stamped("studio", job, "mp4")
    sound = ["-i", str(video), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"] if media.media_info(video)[1] else ["-map", "0:v:0"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clip), *sound, "-c:v", "copy", "-t", f"{media.media_info(clip)[0]:.3f}",
                    "-movflags", "+faststart", str(VIDEO_DIR / name)], check=True)
    return name


def join(job, p, video, work):
    """The parts put end to end, their frames copied as they are."""
    made = [jobs.jobs.get(i) for i in p["join"]]
    files = [VIDEO_DIR / ((j or {}).get("result") or {}).get("file", "") for j in made]
    if not all(f.is_file() for f in files):
        raise RuntimeError("A part of this video is no longer there, so the parts cannot be joined.")
    (work / "parts.txt").write_text("".join(f"file '{f.resolve()}'\n" for f in files))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(work / "parts.txt"), "-an", "-c", "copy", str(work / "clip.mp4")], check=True)
    note = {"fps": made[0]["result"].get("fps")}
    for key in ("held", "redrawn"):  # slots of the whole clip, so they need no moving
        if key in made[0]["result"]:
            note[key] = sorted({s for j in made for s in j["result"][key]})
    return work / "clip.mp4", note


def run_refine(job, render=render):
    """Run one refine Job. render: what makes the silent clip (the real run, or test mode's stand-in: runners.py)."""
    p = job["params"]
    video = pictures.find_video(p["video"], app_of(job))
    if not video:
        raise RuntimeError(f"The video this was to be made from is no longer there: {p['video']}")
    work = Path(tempfile.mkdtemp(prefix=f".refine_{job['id'][:6]}_", dir=VIDEO_DIR))
    try:
        clip, note = (join if p.get("join") else render)(job, p, video, work)
        if p.get("part"):  # silent until it is joined: sound cut into parts would click where they meet
            name = media.stamped("studio", job, "mp4")
            shutil.move(clip, VIDEO_DIR / name)
        else:
            name = with_sound(job, clip, video)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    update(job["id"], progress=1.0, stage="Saved")
    return dict(media.video_result(name), **note)


@jobs.on_ended
def join_parts(job):
    """The last part of a video is done: queue the Job that joins them. A part that failed or was cancelled leaves the
    others as they are, and nothing is joined."""
    p = job.get("params") or {}
    if job.get("type") != "refine" or job.get("status") != "done" or not p.get("part"):
        return
    with _joining:
        with jobs.lock:
            ours = [j for j in jobs.jobs.values() if j.get("type") == "refine" and (j.get("params") or {}).get("group") == p["group"]]
        parts = sorted((j for j in ours if j["params"].get("part")), key=lambda j: j["params"]["part"][0])
        if any(j["params"].get("join") for j in ours) or len(parts) < p["part"][1] or any(j["status"] != "done" for j in parts):
            return
        settings = {k: v for k, v in p.items() if k not in ("part", "place")}
        jobs.enqueue("refine", dict(settings, join=[j["id"] for j in parts]), job["seed"], note=job.get("note"))


def unavailable(kind):
    """Why this cannot be asked for here, in a few words, or None when it can."""
    return None if models.here(kind) else models.needs_said(kind)
