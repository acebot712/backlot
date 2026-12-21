"""The Library's files: Uploads, painted masks, Collections and removing Generations (optionally to the Trash)."""
import base64
import shutil
import urllib.parse
import uuid
from pathlib import Path

from . import media
from .director import is_continue
from .errors import Refused
from .jobs import jobs, lock, save_state
from .runners import move_to_trash
from .settings import IMAGE_DIR, UPLOAD_DIR, VIDEO_DIR


def local_url(path):
    """The page's URL for an Upload or Element image (served by /api/local-file)."""
    return "/api/local-file?path=" + urllib.parse.quote(str(path))


def save_upload(filename, stream):
    """Store an uploaded image in uploads and return its path."""
    ext = Path(filename or "").suffix.lower()
    if ext not in media.IMAGE_EXTS:
        raise Refused(400, "Use a PNG, JPG or WebP image.")
    dest = UPLOAD_DIR / f"{uuid.uuid4().hex[:10]}{ext}"
    with dest.open("wb") as f:
        shutil.copyfileobj(stream, f)
    return dest


def list_uploads():
    """The Creator's uploads, newest first; area masks and Element copies are internal and left out."""
    files = sorted((f for f in UPLOAD_DIR.iterdir() if f.suffix.lower() in media.IMAGE_EXTS
                    and not f.name.startswith(("mask_", "element_"))),
                   key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"path": str(f), "url": local_url(f)} for f in files]


def save_mask(data_url):
    """Store a browser-painted mask PNG in uploads and return its path."""
    head, _, b64 = data_url.partition(",")
    if head != "data:image/png;base64" or not b64:
        raise Refused(400, "The area mask must be a PNG.")
    try:
        raw = base64.b64decode(b64, validate=True)
    except ValueError:
        raise Refused(400, "The area mask could not be read.")
    if len(raw) > 40_000_000 or not raw.startswith(b"\x89PNG"):
        raise Refused(400, "The area mask is not a valid PNG.")
    dest = UPLOAD_DIR / f"mask_{uuid.uuid4().hex[:10]}.png"
    dest.write_bytes(raw)
    return str(dest)


def collection_names(raw):
    """Trimmed, at most 40 characters, no empty names, no duplicates ignoring case (the first spelling wins)."""
    names = []
    for n in raw:
        n = n.strip()[:40]
        if n and n.lower() not in (x.lower() for x in names):
            names.append(n)
    return names


def delete_job(job_id, trash):
    """Drop a finished job from the list; with trash, its files go to the Trash. A Continue Shot's start frame is the
    previous Shot's final frame, so it is left for that Shot."""
    job = jobs[job_id]
    if trash and job.get("result"):
        if job["type"] == "image":
            for f in {v["file"] for v in job.get("versions", [])} | {job["result"]["file"]}:
                move_to_trash(IMAGE_DIR / f)
        elif job["type"] == "director":
            if not is_continue(job["params"]):
                move_to_trash(IMAGE_DIR / job["result"]["start"]["file"])
            move_to_trash(IMAGE_DIR / job["result"]["final"]["file"])
            move_to_trash(VIDEO_DIR / job["result"]["file"])
            move_to_trash(VIDEO_DIR / (job["result"]["file"] + ".log"))
        elif job["type"] in ("plan", "enhance"):
            pass  # no files
        else:
            if job["result"].get("final"):  # a Scene Extend's saved last frame
                move_to_trash(IMAGE_DIR / job["result"]["final"]["file"])
            move_to_trash(VIDEO_DIR / job["result"]["file"])
            move_to_trash(VIDEO_DIR / (job["result"]["file"] + ".log"))
    with lock:
        jobs.pop(job_id, None)
    save_state()
