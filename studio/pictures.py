"""How a request names a picture it starts from, and where the Kernel keeps it. An App never sends or is given a path
on this Mac (ADR 0005, fourth step): it names a picture by what made it.

  job:<id>     the picture a Job made: an image Job's picture, or the last frame a video Job kept (its result's
               "final": an Extend asked to keep it, a Director Shot)
  upload:<id>  a picture the App uploaded (POST /api/upload answers with this name)

A video is named the same way where a request takes one (the movement a motion transfer follows, animate.py):
upload:<id> for a video the App uploaded, job:<id> for the video a Job made (find_video).

An App can name only what it may read: its own Jobs and uploads, a Job from before Jobs said who asked, and a Job
shared with it. Anything else is as if it were not there. A Job keeps the names as they were asked for; the files are
found when it runs (found), so a picture removed in between fails the Job with a sentence that says which."""
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from . import media
from .errors import Refused
from .jobs import OWN, app_of, asking, jobs, lock, readable
from .settings import IMAGE_DIR, UPLOAD_DIR, VIDEO_DIR

NAME = re.compile(r"(job|upload):([A-Za-z0-9][A-Za-z0-9._-]{0,79})")
ONE = ("image", "end_image", "look_image", "pose")  # the settings that name one picture
MANY = ("refs", "guides")  # and those that name several (a Job's "run" holds the same under these)
HOW = "Name a picture by what made it: job:<id> for one a Job made, or upload:<id> for one you uploaded. A path on this Mac is not taken here."


def is_name(value):
    return isinstance(value, str) and bool(NAME.fullmatch(value))


def uploads_of(app):
    """Where an App's uploads are kept: Backlot's own in the uploads folder itself (its page lists them), another App's
    in a folder of its own beside them."""
    return UPLOAD_DIR if app == OWN else UPLOAD_DIR / "apps" / app


def save_upload(filename, stream, app=None):
    """Store an uploaded image for the App (the asking one when none is named) and return its file."""
    ext = Path(filename or "").suffix.lower()
    if ext not in media.IMAGE_EXTS:
        raise Refused(400, "Use a PNG, JPG or WebP image.")
    folder = uploads_of(app or asking.get())
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{uuid.uuid4().hex[:10]}{ext}"
    with dest.open("wb") as f:
        shutil.copyfileobj(stream, f)
    return dest


VIDEO_MAX_MB = 200  # an uploaded video's size
VIDEO_MAX_SECONDS = 120  # and its length


def save_video(filename, stream, app=None):
    """Store an uploaded video for the App (the asking one when none is named) and return its file. One that is too
    large, too long or not a video ffmpeg can read is refused and not kept."""
    ext = Path(filename or "").suffix.lower()
    if ext not in media.VIDEO_EXTS:
        raise Refused(400, "Use an MP4, MOV, M4V or WebM video.")
    folder = uploads_of(app or asking.get())
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{uuid.uuid4().hex[:10]}{ext}"
    size, why = 0, None
    with dest.open("wb") as f:
        while chunk := stream.read(1 << 20):
            size += len(chunk)
            if size > VIDEO_MAX_MB << 20:
                why = f"That video is too large: {VIDEO_MAX_MB} MB or less."
                break
            f.write(chunk)
    if not why:
        try:
            data = media.probe(dest, "format=duration:stream=codec_type")
            seconds = float(data.get("format", {}).get("duration") or 0)
            if not any(s.get("codec_type") == "video" for s in data.get("streams", [])) or seconds <= 0:
                why = "That file has no picture that can be read as a video."
            elif seconds > VIDEO_MAX_SECONDS:
                why = f"That video is {round(seconds)} s long: {VIDEO_MAX_SECONDS} s or less."
        except (OSError, ValueError, subprocess.CalledProcessError):
            why = "That file cannot be read as a video."
    if why:
        dest.unlink(missing_ok=True)
        raise Refused(400, why)
    return dest


def find_video(name, app=None):
    """The video file a name stands for, for this App (the asking one when none is named), or None: one it uploaded,
    or the video one of the Jobs it may read made."""
    m = NAME.fullmatch(name) if isinstance(name, str) else None
    if not m:
        return None
    app = app or asking.get()
    if m.group(1) == "upload":
        f = media.file_in(uploads_of(app) / m.group(2), uploads_of(app))
        return f if f and f.suffix.lower() in media.VIDEO_EXTS else None
    job = jobs.get(m.group(2))
    result = (job or {}).get("result") or {}
    if not job or not readable(job, app) or job.get("status") != "done" or result.get("kind") != "video":
        return None
    return media.file_in(VIDEO_DIR / result["file"], VIDEO_DIR) if result.get("file") else None


def name_of(upload):
    return f"upload:{Path(upload).name}"


def find(name, app=None):
    """The file a name stands for, for this App (the asking one when none is named), or None when there is no such
    picture or it is not this App's to use."""
    m = NAME.fullmatch(name) if isinstance(name, str) else None
    if not m:
        return None
    app = app or asking.get()
    if m.group(1) == "upload":
        f = media.file_in(uploads_of(app) / m.group(2), uploads_of(app))
        return f if f and f.suffix.lower() in media.IMAGE_EXTS and not f.name.startswith(("mask_", "element_")) else None
    job = jobs.get(m.group(2))
    result = (job or {}).get("result") or {}
    if not job or not readable(job, app) or job.get("status") != "done":
        return None
    file = result.get("file") if job["type"] == "image" else (result.get("final") or {}).get("file")
    return media.file_in(IMAGE_DIR / file, IMAGE_DIR) if file else None


def named(job):
    """Every picture name in a Job's settings and in what it runs: [(where, name)]."""
    out = []
    for d in (job.get("params") or {}, job.get("run") or {}):
        out += [(k, d[k]) for k in ONE if is_name(d.get(k))]
        out += [(k, x) for k in MANY for x in d.get(k) or [] if is_name(x)]
        out += [("end_image", b["end_image"]) for b in d.get("beats") or [] if is_name(b.get("end_image"))]
    return out


def found(settings, app):
    """A copy of a Job's settings (or of what it runs) with every name turned into its file, for the runner. Raises with
    a sentence when a picture is no longer there."""
    def file(name):
        f = find(name, app)
        if not f:
            raise RuntimeError(f"A picture this was to start from is no longer there: {name}")
        return str(f)
    d = dict(settings)
    for k in ONE:
        if is_name(d.get(k)):
            d[k] = file(d[k])
    for k in MANY:
        if d.get(k):
            d[k] = [file(x) if is_name(x) else x for x in d[k]]
    if d.get("beats"):
        d["beats"] = [dict(b, end_image=file(b["end_image"])) if is_name(b.get("end_image")) else b for b in d["beats"]]
    return d


def as_paths(settings, app=None):
    """For Backlot's own routes, whose Jobs keep paths as its page reads them: the settings with every name turned into
    its file now. A name that stands for nothing is left as it is, for the check that follows to refuse."""
    app = app or asking.get()
    swap = lambda x: str(find(x, app) or x) if is_name(x) else x
    d = dict(settings)
    for k in ONE:
        if is_name(d.get(k)):
            d[k] = swap(d[k])
    if d.get("refs"):
        d["refs"] = [swap(x) for x in d["refs"]]
    if d.get("beats"):
        d["beats"] = [dict(b, end_image=swap(b.get("end_image"))) for b in d["beats"]]
    return d


def waiting_on(file):
    """Whether a Job that is queued or running names a picture kept in this file."""
    f = Path(file).resolve()
    with lock:
        live = [j for j in jobs.values() if j.get("status") in ("queued", "running")]
    return any(find(name, app_of(j)) == f for j in live for _, name in named(j))


def files_of(job):
    """Every file a Job made, by its name in the images or videos folder: what its own App may fetch."""
    result = job.get("result") or {}
    names = {result.get("file")} | {(result.get(k) or {}).get("file") for k in ("start", "final")}
    names |= {v.get("file") for v in job.get("versions") or []}
    return {n for n in names if n}
