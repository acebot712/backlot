"""The Kernel's own routes, all under /api/kernel/ (ADR 0005, fifth step): what an App asks of Backlot over HTTP. An
App makes images and videos from its own words and pictures, makes a video longer or gives it sound, follows and
fetches its own Jobs, and sees the one queue every App shares. Nothing here, or in anything this module loads, knows
of Backlot's own App: its page, Presets, Elements, Library, Films and Scenes add their routes to the same `app` in
api.py. server.py --kernel serves this module alone.

Every request says which App asks in X-Backlot-App. An App sees and changes only its own Jobs; another App's answer
as if they were not there."""
import json
import os
import queue as queues
import threading
import time

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from . import animate, estimates, extend, lipsync, lora, music, media, models, pictures, places, pose, refine, sound, submit
from . import kernel  # noqa: F401 (the Kernel's nine kinds of Job are added as it loads)
from .errors import Refused
from .jobs import APP_NAME, NOTE_MAX, OWN, asking, enqueue, expected, jobs, line, lock, mine, on_changed, readable
from .jobs import cancel as cancel_job
from .kernel_schemas import EstimateReq, KernelAnimate, KernelExtend, KernelImage, KernelLipsync, KernelMusic, KernelRefine, KernelSound, KernelVideo
from .presets import ASPECTS, CLIP_SECONDS, IMAGE_SIZES, PROMPT_MAX, VIDEO_SIZES
from .settings import IMAGE_DIR, NAME, PORT, TEST_MODE, VERSION, VIDEO_DIR

app = FastAPI(title=NAME, version=VERSION)


@app.exception_handler(Refused)
async def refused(_request, e: Refused):
    """A request a domain module refused: answered exactly like an HTTPException with that status and detail."""
    return JSONResponse({"detail": e.detail}, status_code=e.status)


@app.middleware("http")
async def name_the_app(request, call_next):
    """Which App is asking: the X-Backlot-App header, a short name the App gives itself. None means Backlot's own page
    and commands. The name is not checked against anything (Backlot has no accounts): it keeps each App's Jobs apart."""
    name = (request.headers.get("x-backlot-app") or OWN).strip().lower()
    if not APP_NAME.fullmatch(name):
        return JSONResponse({"detail": "X-Backlot-App is a short name for the app that is asking: lower-case letters, digits, - and _, up to 40."}, status_code=400)
    mark = asking.set(name)
    try:
        return await call_next(request)
    finally:
        asking.reset(mark)


def note_of(r):
    """The asking App's own note for the Jobs of a request, or None. Kept on each Job and given back; never read here."""
    if r.note is not None and len(json.dumps(r.note)) > NOTE_MAX:
        raise HTTPException(400, f"The note is too long: keep it under {NOTE_MAX} characters as JSON.")
    return r.note


def job_or_404(job_id, own=False):
    """A Job the asking App may read by id (its own, one from before Jobs said who asked, or one shared with it). own:
    only its own, for what changes or removes it. Another App's Job answers as if it were not there."""
    job = jobs.get(job_id)
    if not job or not (mine(job) if own else readable(job)):
        raise HTTPException(404, "No such Job.")
    return job


def hidden_or_404(job_id):
    """Another App's Job answers as if it were not there. A Job that is truly unknown is left to the caller, which says
    in its own words why it cannot be used (an Extend or Add sound of nothing is a 400 with a sentence)."""
    job = jobs.get(job_id)
    if job and not readable(job):
        raise HTTPException(404, "No such Job.")


def shown(job):
    """A Job as the Kernel shows it: what was asked, where it stands and what it made. A finished one also says
    whether it can be made longer or given sound ("can": {"extend", "sound"}, each {"ok", "why"})."""
    d = dict(job)
    if job.get("status") == "done":
        whys = {"extend": extend.unavailable(job), "sound": sound.unavailable(job)}
        d["can"] = {k: {"ok": why is None, "why": why} for k, why in whys.items()}
    return d


# ---------------------------------------------------------------- making things

@app.post("/api/kernel/image")
def kernel_image(r: KernelImage):
    """Make images from a request used exactly as written: no Preset is applied and an @Name is only text. A picture
    to draw from is named by what made it (job:<id>, upload:<id>). Answers the Jobs it queued."""
    return submit.submit("image", r.model_dump(exclude={"count", "note"}), r.count, note_of(r))


@app.post("/api/kernel/video")
def kernel_video(r: KernelVideo):
    """Make videos from a request used exactly as written. Pictures are named as for an image; beats chain a clip part
    by part. Answers the Jobs it queued."""
    return submit.submit("video", r.model_dump(exclude={"count", "note"}), r.count, note_of(r))


@app.post("/api/kernel/jobs/{job_id}/extend")
def kernel_extend(job_id: str, r: KernelExtend):
    """Make a finished video longer from its last moment, with the words as written. The result is a new Job; the
    source is not changed. keep_last_frame also saves the longer video's last frame as a picture (result "final"),
    which a later request can start from as job:<this Job's id>."""
    hidden_or_404(job_id)
    return enqueue("extend", extend.extend_params(job_id, r.seconds, r.prompt, r.keep_last_frame), r.seed, note=note_of(r))


@app.post("/api/kernel/jobs/{job_id}/sound")
def kernel_sound(job_id: str, r: KernelSound):
    """Give a finished video a soundtrack made from its picture, steered by the words when given. Effects and
    ambience only, never speech. The result is a new Job with the same picture; the source is not changed."""
    hidden_or_404(job_id)
    return enqueue("sound", sound.sound_params(job_id, r.prompt), r.seed, note=note_of(r))


@app.post("/api/kernel/animate")
def kernel_animate(r: KernelAnimate):
    """Move the character in a picture the way a video moves (a motion transfer). Only the movement is taken from the
    video; who is in the clip comes from the picture, the place from the words. Answers the Job it queued."""
    return enqueue("animate", animate.animate_params(r.model_dump(exclude={"seed", "note"})), r.seed, note=note_of(r))


@app.post("/api/kernel/music")
def kernel_music(r: KernelMusic):
    """Give a video a track of instrumental music made for it, as long as the video, at the tempo asked for. The result
    is a new Job with the same picture; the video is not changed, and any sound it had is not kept. Answers the Job it
    queued."""
    return enqueue("music", music.music_params(r.model_dump(exclude={"seed", "note"})), r.seed, note=note_of(r))


@app.post("/api/kernel/refine")
def kernel_refine(r: KernelRefine):
    """Make a finished video smoother (stuck frames redrawn, twice as many frames a second), larger (twice the width and
    the height), or both. Answers the Jobs it queued: one, or one for each part asked for. Parts are joined by one more
    Job, queued when the last of them is done, with the same "group" in its settings and "join" naming them."""
    return [enqueue("refine", p, r.seed, note=note_of(r)) for p in refine.refine_params(r.model_dump(exclude={"seed", "note"}))]


@app.post("/api/kernel/lipsync")
def kernel_lipsync(r: KernelLipsync):
    """Draw the mouth in a video again so it matches speech: the video's own sound, or the sound of another video named
    as "sound". Everything else in the picture stays as it is. Runs on the rented machine only. Answers the Job it
    queued; its result says how many frames had no face to draw on ("no_face"), when there were any."""
    return enqueue("lipsync", lipsync.lipsync_params(r.model_dump(exclude={"seed", "note"})), r.seed, note=note_of(r))


@app.post("/api/kernel/upload")
def kernel_upload(file: UploadFile = File(...)):
    """Keep a picture to start from, or a video of movement for a motion transfer. Answers its name, {"id":
    "upload:...", "kind": "image" or "video"}: a picture for any picture field of a request, a video for the video
    field of POST /api/kernel/animate."""
    video = os.path.splitext(file.filename or "")[1].lower() in media.VIDEO_EXTS
    saved = (pictures.save_video if video else pictures.save_upload)(file.filename, file.file)
    return {"id": pictures.name_of(saved), "kind": "video" if video else "image"}


@app.get("/api/kernel/uploads")
def kernel_uploads():
    """The asking App's own uploads by name, newest first, each a picture ("image") or a video."""
    folder = pictures.uploads_of(asking.get())
    kept = media.IMAGE_EXTS + media.VIDEO_EXTS
    files = [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in kept and not f.name.startswith(("mask_", "element_"))] if folder.is_dir() else []
    return [{"id": pictures.name_of(f), "kind": "video" if f.suffix.lower() in media.VIDEO_EXTS else "image"}
            for f in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)]


# ---------------------------------------------------------------- following Jobs

@app.get("/api/kernel/jobs")
def kernel_jobs():
    """The asking App's own Jobs, newest first, each as GET /api/kernel/jobs/{id} shows it, with "expected" seconds on
    one that is waiting or running. "line" is the whole queue, as GET /api/kernel/queue gives it."""
    with lock:
        data = [shown(j) for j in sorted((j for j in jobs.values() if mine(j)), key=lambda j: j["created"], reverse=True)]
        live = [j for j in data if j["status"] in ("queued", "running")]
        for j, seconds in zip(live, expected([j["id"] for j in live]).values()):
            j["expected"] = max(1, round(seconds))
        return {"jobs": data, "line": line()}


# ---------------------------------------------------------------- Job changes as they happen

EVENT_GAP = 0.5  # a Job's progress is sent at most this often; a change of status is sent at once
EVENT_KEEP = 15  # a line with nothing in it this often, so a listener that has gone is noticed and one that waits knows the Kernel is there
listening = []  # one Listener for each open stream
listening_lock = threading.Lock()


class Listener:
    """One App's open stream. A Job's change of status is put in its line at once; its progress is held back so that
    the line carries each Job at most once every EVENT_GAP, always as it stands when it is sent."""

    def __init__(self, app_name):
        self.app, self.line, self.sent, self.held = app_name, queues.Queue(), {}, set()

    def hear(self, job):
        if not readable(job, self.app):
            return
        status, at = self.sent.get(job["id"], (None, 0.0))
        if job["status"] != status or time.time() - at >= EVENT_GAP:
            self.line.put(job["id"])
        else:
            self.held.add(job["id"])

    def say(self, job_id):
        """One Job as an event, as GET /api/kernel/jobs/{id} shows it this instant; None if it is gone."""
        job = jobs.get(job_id)
        if not job:
            return None
        asking.set(self.app)  # what a Job can still do is said for the App that listens
        self.sent[job_id] = (job["status"], time.time())
        self.held.discard(job_id)
        if job["status"] not in ("queued", "running"):
            self.sent.pop(job_id, None)  # it has ended: nothing more is held for it
        return f"event: job\ndata: {json.dumps(shown(job), default=str)}\n\n"


@on_changed
def _tell_listeners(job):
    for one in list(listening):
        one.hear(job)


def events_of(one, beat=EVENT_GAP, keep=EVENT_KEEP):
    """What one stream sends: the App's Jobs that are waiting or running, then "ready", then each change as it comes."""
    try:
        with lock:
            now = [j["id"] for j in sorted(jobs.values(), key=lambda j: j["created"]) if j["status"] in ("queued", "running") and readable(j, one.app)]
        for job_id in now:
            yield one.say(job_id) or ""
        yield "event: ready\ndata: {}\n\n"
        quiet = time.time()
        while True:
            try:
                first = [one.line.get(timeout=beat)]
            except queues.Empty:
                first = []
            due = list(dict.fromkeys(first + [i for i in list(one.held) if time.time() - one.sent.get(i, (None, 0.0))[1] >= EVENT_GAP]))
            for job_id in due:
                said = one.say(job_id)
                if said:
                    quiet = time.time()
                    yield said
            if time.time() - quiet >= keep:
                quiet = time.time()
                yield ": still here\n\n"
    finally:
        with listening_lock:
            if one in listening:
                listening.remove(one)


@app.get("/api/kernel/events")
def kernel_events():
    """The asking App's Jobs as they change, as Server-Sent Events, so it need not ask again and again. It opens with
    every Job of the App's that is waiting or running (event "job", the Job as GET /api/kernel/jobs/{id} shows it),
    then "ready", then one "job" event for each change: queued, started and ended at once, progress at most twice a
    second for each Job. A line starting with ":" every 15 seconds says the Kernel is still there. Nothing is replayed:
    a stream that is opened again starts from what is waiting or running now, and GET /api/kernel/jobs/{id} stays the
    truth for a Job that ended in between."""
    one = Listener(asking.get())
    with listening_lock:
        listening.append(one)
    return StreamingResponse(events_of(one), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/kernel/jobs/{job_id}")
def kernel_job(job_id: str):
    """One Job by id: poll this until status is done (then fetch its file), failed (see error) or cancelled."""
    with lock:
        return shown(job_or_404(job_id))


@app.get("/api/kernel/jobs/{job_id}/file")
def kernel_file(job_id: str, name: str = "", download: bool = False):
    """What a Job made: its picture or video, or with name= another of its own files (a kept last frame)."""
    job = job_or_404(job_id)
    name = name or (job.get("result") or {}).get("file")
    if not name or name not in pictures.files_of(job):
        raise HTTPException(404, "This Job made no such file.")
    f = media.file_in(IMAGE_DIR / name, IMAGE_DIR) or media.file_in(VIDEO_DIR / name, VIDEO_DIR)
    if not f:
        raise HTTPException(404, "The file is no longer here.")
    return FileResponse(f, filename=name if download else None)


@app.post("/api/kernel/jobs/{job_id}/cancel")
def kernel_cancel(job_id: str):
    """Cancel one of the asking App's own Jobs: a waiting one at once, a running one as soon as it can be stopped."""
    cancel_job(job_or_404(job_id, own=True))
    return {"ok": True}


@app.delete("/api/kernel/jobs/{job_id}")
def kernel_remove(job_id: str, trash: bool = False):
    """Remove one of the asking App's own finished Jobs from its list; with trash=true its files go to the Trash."""
    job = job_or_404(job_id, own=True)
    if job["status"] in ("queued", "running"):
        raise HTTPException(400, "Only finished jobs can be deleted.")
    kernel.remove(job, trash)
    return {"ok": True}


@app.get("/api/kernel/queue")
def kernel_queue():
    """Everything running or waiting, from every App, in the order it will run: {"line": [{"id", "app", "type", "what",
    "status", "expected", "started", "progress"}]}. It says which App each Job is and how long it should take, and
    nothing of what was asked for."""
    with lock:
        return {"line": line()}


@app.post("/api/kernel/estimate")
def kernel_estimate(r: EstimateReq):
    """How long Jobs would take if asked for now, in seconds, for one or several sets of settings: what this Mac's
    finished Jobs like them took, or a starting guess. Nothing is queued."""
    if len(r.requests) > 64:
        raise HTTPException(400, "Ask about at most 64 at once.")
    with lock:
        history = [j for j in jobs.values() if j["status"] == "done"]
    return {"seconds": [max(1, round(estimates.expected_seconds({"type": q.kind, "params": q.settings}, history))) for q in r.requests]}


@app.get("/api/kernel/options")
def kernel_options():
    """What can be asked for on this Mac: each Model with whether it is installed, what it can take and make ("can")
    and how to write for it; the sizes; which image Models read a negative prompt; and the limits a request must keep."""
    return {"name": NAME, **models.offer(), "aspects": ASPECTS, "image_sizes": {a: IMAGE_SIZES[a] for a in ASPECTS},
            "video_sizes": VIDEO_SIZES, "reads_negative": list(models.READS_NEGATIVE), "takes_lora": lora.takers(), "loras": lora.names(), "takes_pose": pose.takers(),
            "animate": {"name": animate.NAME, "installed": models.here(animate.KEY), "sizes": list(animate.SIZES), "fps": animate.FPS,
                        "seconds": [1, animate.MAX_SECONDS], "strength": list(animate.STRENGTH), "video_mb": pictures.VIDEO_MAX_MB, "video_seconds": pictures.VIDEO_MAX_SECONDS},
            "music": {"name": music.NAME, "installed": models.here(music.KEY), "bpm": list(music.BPM), "bars": list(music.BARS),
                      "keys": list(music.KEYS), "seconds": [3, music.MAX_SECONDS]},
            "refine": {"smooth": {"name": refine.NAMES["smooth"], "installed": models.here("smooth"), "max_fps": refine.SMOOTH_FPS},
                       "enlarge": {"name": refine.NAMES["enlarge"], "installed": models.here("enlarge"), "longest_side": refine.LONGEST_SIDE},
                       "seconds": list(refine.SECONDS), "parts": [1, refine.PARTS]},
            "lipsync": {"name": "LatentSync 1.6", "available": lipsync.unavailable() is None, "why_not": lipsync.unavailable(),
                        "place": places.RENTED, "seconds": [1, lipsync.MAX_SECONDS]},
            "limits": {"count": list(submit.COUNT), "prompt": PROMPT_MAX, "clip_seconds": list(CLIP_SECONDS), "beats": submit.MAX_BEATS}}


@app.get("/api/kernel/place")
def kernel_place():
    """Where ComfyUI work runs: "mac" or "rented", whether a rented machine is set up, whether it is on, since when and
    what that has cost, and what stays on this Mac either way. Any App may read it; only Backlot's own page changes it."""
    return places.status()


@app.get("/api/kernel/health")
@app.get("/api/health")
def health():
    """Who is answering: the backlot command uses this to tell a running Backlot apart and to find its process."""
    return {"name": NAME, "pid": os.getpid(), "port": PORT, "test": TEST_MODE}
