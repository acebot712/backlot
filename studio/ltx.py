"""The video runner: LTX-2.5 through the ltx-2-mlx command (a new video, or an Extend of a finished one)."""
import os
import re
import signal
import subprocess
import threading
import time

from . import media
from .comfy import free_mac as comfy_free
from .jobs import check_cancel, current, update
from .presets import extend_frames, job_run, video_dims, video_fps, video_frames
from .settings import LTX_DIR, LTX_MODEL, VIDEO_DIR

STEP_RE = re.compile(r"(\d+)/(\d+) \[")
SECTION_RE = re.compile(r"^\[([^\]]+)\] \.\.\.")
# A render that prints nothing for this long is taken as hung and stopped, so it fails instead of holding the queue
# forever. Measured renders print a line every 4 to 25 s while denoising; the silent phases (decode, saving) have not
# been timed at 1080p or 20 s, so the limit is generous.
STALL_SECONDS = 15 * 60


def watch_for_stall(proc, heard, done):
    """Until done is set, stop proc (its whole process group) once it has printed nothing for STALL_SECONDS. heard is
    a one-item list holding the time of its last output. Returns the thread and a one-item list set to True on a stop."""
    stalled = [False]

    def watch():
        while not done.wait(min(5, STALL_SECONDS / 4)):
            if time.monotonic() - heard[0] < STALL_SECONDS:
                continue
            stalled[0] = True
            for sig in (signal.SIGTERM, signal.SIGKILL):  # a hung process may ignore the polite request
                try:
                    os.killpg(proc.pid, sig)
                except ProcessLookupError:
                    return
                try:
                    proc.wait(timeout=10)
                    return
                except subprocess.TimeoutExpired:
                    pass
            return

    t = threading.Thread(target=watch, daemon=True)
    t.start()
    return t, stalled


def run_video(job, p=None, run=None, label="", span=(0.0, 1.0)):
    p = p or job["params"]
    comfy_free()  # give LTX the memory ComfyUI was holding
    W, H = video_dims(p)
    fps = video_fps(p)
    run = run or job_run(job, p, "video")
    name = media.stamped("studio", job, "mp4")
    cmd = ["uv", "run", "ltx-2-mlx", "generate", "--model", str(LTX_MODEL),
           "--two-stage" if p["quality"] == "final" else "--distilled",
           "-p", run["prompt"], "-H", str(H), "-W", str(W), "--frame-rate", str(fps),
           "--seed", str(job["seed"]), "-o", str(VIDEO_DIR / name)]
    frames = video_frames(p["seconds"], fps)
    if frames:
        cmd += ["-f", str(frames)]
    if p.get("res") == "1080p" or (p["seconds"] != "auto" and float(p["seconds"]) > 8):
        cmd += ["--tile-spatial", "2"]  # upstream advice for 1080p or clips over 8 s
    if p.get("image"):
        cmd += ["--image", p["image"], "0", "1.0"]
    if p.get("end_image"):
        cmd += ["--image", p["end_image"], "last", "1.0", "guide"]
    for i, g in enumerate(run["guides"]):  # look reference and @elements: stills just before the shot
        cmd += ["--image", g, str(-1 - i), "1.0", "guide"]
    return run_ltx(job, cmd, name, label, span)


def run_extend(job):
    """LTX extend in distilled mode: the source is kept as it is and only the new window is generated."""
    p = job["params"]
    comfy_free()  # give LTX the memory ComfyUI was holding
    fps = video_fps(p)
    name = media.stamped("studio", job, "mp4")
    cmd = ["uv", "run", "ltx-2-mlx", "extend", "--model", str(LTX_MODEL), "--distilled",
           "-p", p["prompt"], "--video", p["extend_source"], "--extend-frames", str(extend_frames(p["extend_seconds"], fps)),
           "--seed", str(job["seed"]), "-o", str(VIDEO_DIR / name)]
    return run_ltx(job, cmd, name, "", (0.0, 1.0))


def run_ltx(job, cmd, name, label, span):
    """Run one ltx-2-mlx command in LTX_DIR, turning its log into stage and progress updates; returns the video result."""
    lo, hi = span
    out = VIDEO_DIR / name
    log_path = VIDEO_DIR / (name + ".log")
    proc = subprocess.Popen(cmd, cwd=LTX_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=True)
    current["proc"] = proc
    stage, passes, buf = "Starting", 0, b""
    heard, done = [time.monotonic()], threading.Event()
    watcher, stalled = watch_for_stall(proc, heard, done)
    with open(log_path, "wb") as log:
        while True:
            ch = proc.stdout.read(1)
            if not ch:
                break
            heard[0] = time.monotonic()
            log.write(ch)
            if ch not in (b"\r", b"\n"):
                buf += ch
                continue
            line = buf.decode(errors="replace").strip()
            buf = b""
            if not line:
                continue
            sm = SECTION_RE.match(line)
            if sm:
                stage = sm.group(1)
                update(job["id"], stage=label + stage)
            m = STEP_RE.search(line)
            if m and "Denoising" in line:
                a, b = int(m.group(1)), int(m.group(2))
                if a == 0:
                    passes += 1
                stage_name = "Stage 1 (half resolution)" if passes <= 1 else "Stage 2 (full resolution)"
                # stage 1 ~ 60% of the time, stage 2 ~ 35%, decode ~ 5%
                frac = (a / b) * 0.6 if passes <= 1 else 0.6 + (a / b) * 0.35
                update(job["id"], progress=lo + (hi - lo) * frac, stage=f"{label}{stage_name}, step {a}/{b}")
            elif line.startswith("Saved to:"):
                update(job["id"], progress=hi, stage=label + "Saved")
    done.set()
    watcher.join()
    code = proc.wait()
    current["proc"] = None
    check_cancel(job)
    if stalled[0]:
        raise RuntimeError(f"The video stopped making progress: nothing was printed for {round(STALL_SECONDS / 60)} minutes "
                           f"(last stage: {stage}), so it was stopped. Try again. Log: {log_path}")
    if code != 0 or not out.exists():
        tail = log_path.read_text(errors="replace")[-600:]
        raise RuntimeError(f"Video generation failed (exit {code}). Log: {log_path}\n{tail}")
    return media.video_result(name)
