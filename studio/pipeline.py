"""What the worker runs for each Job type, what happens when a Job finishes, and stopping work (Cancel and Quit)."""
import os
import signal
import threading
import time
from functools import partial

from . import edits, films, flux, jobs, media, runners, scenes
from .director import run_director
from .jobs import current, lock, queue, save_state, update
from .settings import VIDEO_DIR

RUNNERS = {
    "image": runners.run_image,
    "video": runners.run_video,
    "plan": runners.run_plan,
    "director": partial(run_director, render_image=runners.run_image, render_video=runners.run_video),
    "enhance": runners.run_enhance,
    "extend": partial(scenes.run_extend, extend_video=runners.run_extend),
    "assemble": runners.run_assemble,
    "outline": runners.run_outline,
}


def note_freeze(job, file):
    """Keep on a finished video Job how long its picture stands still. ffmpeg only, so it does not hold the queue."""
    freeze = media.freeze_check(VIDEO_DIR / file)
    if freeze:
        update(job["id"], result=dict(job["result"], freeze=freeze))


def after_done(job, result):
    """A finished Scene Shot or Scene Extend takes its place in its Scene; a finished Edit becomes a version of its image."""
    if job["type"] == "director" and job["params"].get("scene"):
        scenes.link_shot(job)
    if job["type"] == "extend" and job["params"].get("scene_extend"):
        scenes.link_extend(job)
    edits.add_version(job, result)
    if str(result.get("file", "")).endswith(".mp4"):  # every finished video: note where its picture stands still,
        threading.Thread(target=note_freeze, args=(job, result["file"]), daemon=True).start()  # while the next Job starts
    films.job_ended(job)  # a Film's step: the Film moves on


def start_worker():
    threading.Thread(target=jobs.worker, args=(RUNNERS, after_done, films.job_ended), daemon=True).start()


def cancel(job):
    """Cancel a queued Job, or stop the running one (its subprocess, else what ComfyUI is making)."""
    job["cancel"] = True
    if job["status"] == "queued":
        with lock:
            if job["id"] in queue:
                queue.remove(job["id"])
        update(job["id"], status="cancelled", stage="Cancelled")
        films.job_ended(job)
    elif job["status"] == "running" and current["id"] == job["id"]:
        if current["proc"]:
            os.killpg(current["proc"].pid, signal.SIGTERM)
        else:  # no subprocess: the Job is in ComfyUI (an image, or a Wan video)
            flux.interrupt()


def shutdown():
    """Cancel queued and running work, stop Backlot's ComfyUI if Backlot started it, exit. Comfy Desktop is never touched.
    A test server never reaches the real ComfyUI: its ComfyUI is disabled and refuses every call."""
    with lock:
        for j in jobs.jobs.values():
            if j["status"] in ("queued", "running"):
                j["cancel"] = True
        queue.clear()
    if current["proc"]:
        try:
            os.killpg(current["proc"].pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    flux.interrupt()
    flux.comfy_free()
    flux.COMFYUI.stop()  # only if this Backlot started it; Comfy Desktop is never touched
    time.sleep(1)
    with lock:
        for j in jobs.jobs.values():
            if j["status"] in ("queued", "running"):
                j["status"], j["stage"] = "cancelled", "Cancelled (studio quit)"
    save_state()
    os._exit(0)
