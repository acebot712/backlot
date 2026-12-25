"""What the worker runs for each Job type, and stopping the studio (Quit). What happens when a Job ends is each owner's
own (jobs.on_ended): Scenes, Edits and Films listen, and so does the still-picture check here."""
import os
import signal
import threading
import time
from functools import partial

from . import edits, films, flux, jobs, media, runners, scenes  # noqa: F401 (edits and films listen for ended Jobs)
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
    "sound": runners.run_sound,
    "outline": runners.run_outline,
}


def note_freeze(job, file):
    """Keep on a finished video Job how long its picture stands still. ffmpeg only, so it does not hold the queue."""
    freeze = media.freeze_check(VIDEO_DIR / file)
    if freeze:
        update(job["id"], result=dict(job["result"], freeze=freeze))


@jobs.on_ended
def note_frozen(job):
    """Every finished video: note where its picture stands still, while the next Job starts."""
    file = str((job.get("result") or {}).get("file", "")) if job["status"] == "done" else ""
    if file.endswith(".mp4"):
        threading.Thread(target=note_freeze, args=(job, file), daemon=True).start()


jobs.interrupt_engine = flux.interrupt  # how cancel() stops a Job that is in ComfyUI (an image, or a Wan video)
cancel = jobs.cancel  # the old name


def start_worker():
    threading.Thread(target=jobs.worker, args=(RUNNERS,), daemon=True).start()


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
