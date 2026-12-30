"""The Kernel as it starts: the nine kinds of Job it runs itself, the one worker that runs every kind one at a time, and
stopping it all (Quit). Nothing here, or in anything this module loads, knows of an App: not Backlot's own (its Films,
Scenes, Edits, Director, Elements and Library) nor any other. An App in this process adds its own kinds beside these
(kinds.add; Backlot's does in pipeline.py) and listens for what it cares about (jobs.on_queued, jobs.on_ended). An App
outside it asks over HTTP. kernel_alone_test.py holds this module to that."""
import os
import signal
import threading
import time

from . import animate, comfy, estimates, jobs, kinds, lipsync, music, media, pictures, places, refine, runners
from .jobs import app_of, current, lock, queue, save_state, update
from .errors import Refused
from .settings import IMAGE_DIR, VIDEO_DIR


def run_extend(job):
    """An Extend. One asked to keep its last frame (params["keep_last_frame"]) also saves it as a picture, in its
    result's "final", so whatever asked can start the next clip exactly where this one ends."""
    result = runners.run_extend(job)
    if job["params"].get("keep_last_frame"):
        result["final"] = media.last_frame(VIDEO_DIR / result["file"], job)
    return result


def with_pictures(run):
    """The runner for a Job whose pictures may be named (pictures.py): each name is turned into its file as the Job
    runs, for the App that asked. A Job that names none runs as it is."""
    def runner(job):
        if not pictures.named(job):
            return run(job)
        app = app_of(job)
        return run(job, pictures.found(job["params"], app), pictures.found(job["run"], app) if job.get("run") else None)
    return runner


kinds.add("image", with_pictures(runners.run_image), words="an image")  # what an image or a video loads and takes is its Model's own (models.py)
kinds.add("video", with_pictures(runners.run_video), words="a video")
kinds.add("extend", run_extend, words="a longer video")
kinds.add("sound", runners.run_sound, words="sound for a video")
kinds.add("assemble", runners.run_assemble, words="a join")
kinds.add("animate", runners.run_animate, loads=(animate.KEY,), engine="video:animate", seconds=animate.guess, learns=True,
          words="a motion transfer", adults_only=animate.ADULTS_ONLY)
# lip sync takes no words: it redraws the mouth of a video that already exists, so there is nothing for the adults-only
# rule to read here; the video's own Job was held to it when it was made
# the words of a music Job describe music, and its Model draws no one: the adults-only rule has nothing to hold here
kinds.add("music", runners.run_music, loads=(music.KEY,), engine="music", seconds=music.guess, learns=True, words="music for a video")
kinds.add("lipsync", runners.run_lipsync, loads=(lipsync.KEY,), engine="lipsync", seconds=lipsync.guess, learns=True, words="a lip sync")

# nor has a refine: it takes no words, and draws only what lies between a video's own frames, or the same frames larger
kinds.add("refine", runners.run_refine, loads=refine.loads, engine="refine", seconds=refine.guess, learns=True, words="a smoother, larger video")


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


jobs.interrupt_engine = comfy.interrupt  # how cancel() stops a Job that is in ComfyUI (an image, or a Wan video)
jobs.interrupt_far = lambda seat=0: comfy.interrupt(far=True, seat=seat)  # and one in a rented machine's
# Work for the rented machine runs in a lane of its own, beside this Mac's (ADR 0006): places says which Job is whose
jobs.lane_of, jobs.in_lane, jobs.check_place, jobs.placed = places.lane, places.at, places.check, places.placed
places.busy = lambda: any(j.get("status") in ("queued", "running") and places.lane(j) == places.RENTED for j in list(jobs.jobs.values()))
jobs.seat_ready = places.ready  # a further rented machine takes a Job only once it is on (places.py)


def far_seconds():
    """Seconds of work waiting or running for the rented machines: what says how many of them are worth starting. It
    goes by what the rented machines' own finished Jobs took; until there are some, by this Mac's starting guess,
    made smaller by how much faster the rented machine was the first night."""
    with lock:
        mine = [j for j in jobs.jobs.values() if j.get("status") in ("queued", "running") and places.lane(j) == places.RENTED]
        there = [j for j in jobs.jobs.values() if j.get("status") == "done" and j.get("ran_on") == places.RENTED]
    total = 0.0
    for j in mine:
        learned = any(d.get("type") == j["type"] for d in there)
        total += estimates.expected_seconds(j, there) / (1 if learned else places.FAR_SPEED)
    return total


places.waiting = far_seconds
cancel = jobs.cancel  # the old name


def remove(job, trash=False):
    """Take a finished Job off the list. With trash, what it made goes to the Trash: its picture or video and the
    video's log, earlier versions of a picture, and a last frame it kept."""
    if trash:
        result = job.get("result") or {}
        if any(pictures.waiting_on(IMAGE_DIR / f) for f in pictures.files_of(job)):
            raise Refused(400, "Something in the queue starts from this picture. Delete it once that has finished.")
        made = {result.get("file"), (result.get("final") or {}).get("file")} | {v.get("file") for v in job.get("versions") or []}
        for name in (n for n in made if n):
            for folder in (IMAGE_DIR, VIDEO_DIR):
                runners.move_to_trash(folder / name)
            runners.move_to_trash(VIDEO_DIR / (name + ".log"))
    with lock:
        jobs.jobs.pop(job["id"], None)
    save_state()


def start_worker():
    threading.Thread(target=jobs.worker, args=(kinds.runners,), daemon=True).start()
    threading.Thread(target=jobs.worker, args=(kinds.runners, jobs.FAR), daemon=True).start()  # the rented machine's lane
    for n in range(1, places.limit()):  # and one more worker for each further rented machine there may be
        threading.Thread(target=jobs.worker, args=(kinds.runners, jobs.FAR, n), daemon=True).start()
    places.start_watch()  # turns off a rented machine nobody is using
    comfy.start_rest()  # and lets go of the memory a Model holds on this Mac once nothing needs it


def shutdown(again=False):
    """Cancel queued and running work, stop Backlot's ComfyUI if Backlot started it, exit. Comfy Desktop is never touched.
    A test server never reaches the real ComfyUI: its ComfyUI is disabled and refuses every call. again: Backlot is
    started again straight after, so the first rented machine is kept on for it."""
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
    comfy.interrupt()
    comfy.free_mac()
    comfy.stop()  # only if this Backlot started it; Comfy Desktop is never touched
    places.leave(keep=again)  # a rented machine that is on is turned off, unless Backlot comes straight back
    time.sleep(1)
    with lock:
        for j in jobs.jobs.values():
            if j["status"] in ("queued", "running"):
                j["status"], j["stage"] = "cancelled", "Cancelled (studio quit)"
    save_state()
    os._exit(0)
