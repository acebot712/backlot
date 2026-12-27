"""The Kernel's own routes, all under /api/kernel/ (ADR 0005, fifth step): what an App asks of Backlot over HTTP. An
App makes images and videos from its own words and pictures, makes a video longer or gives it sound, follows and
fetches its own Jobs, and sees the one queue every App shares. Nothing here, or in anything this module loads, knows
of Backlot's own App: its page, Presets, Elements, Library, Films and Scenes add their routes to the same `app` in
api.py. server.py --kernel serves this module alone.

Every request says which App asks in X-Backlot-App. An App sees and changes only its own Jobs; another App's answer
as if they were not there."""
import json
import os

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from . import estimates, extend, lora, media, models, pictures, places, sound, submit
from . import kernel  # noqa: F401 (the Kernel's five kinds of Job are added as it loads)
from .errors import Refused
from .jobs import APP_NAME, NOTE_MAX, OWN, asking, enqueue, expected, jobs, line, lock, mine, readable
from .jobs import cancel as cancel_job
from .kernel_schemas import EstimateReq, KernelExtend, KernelImage, KernelSound, KernelVideo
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


@app.post("/api/kernel/upload")
async def kernel_upload(file: UploadFile = File(...)):
    """Keep a picture to start from. Answers its name, {"id": "upload:..."}, for any picture field of a request."""
    return {"id": pictures.name_of(pictures.save_upload(file.filename, file.file))}


@app.get("/api/kernel/uploads")
def kernel_uploads():
    """The asking App's own uploads by name, newest first."""
    folder = pictures.uploads_of(asking.get())
    files = [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in media.IMAGE_EXTS and not f.name.startswith(("mask_", "element_"))] if folder.is_dir() else []
    return [{"id": pictures.name_of(f)} for f in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)]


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
            "video_sizes": VIDEO_SIZES, "reads_negative": list(models.READS_NEGATIVE), "takes_lora": lora.takers(),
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
