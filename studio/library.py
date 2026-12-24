"""The Library's files: Uploads, painted masks, Collections and removing Generations (optionally to the Trash)."""
import base64
import shutil
import urllib.parse
import uuid
from pathlib import Path

from . import films, media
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


def _in_use(path):
    """Whether a Job that is queued or running reads this image file, or a Film was made with it."""
    f = Path(path).resolve()

    def reads(job):
        found = []
        for d in (job.get("params") or {}, job.get("run") or {}):
            found += [d.get(k) for k in ("image", "end_image", "look_image")]
            for k in ("refs", "guides"):
                found += d.get(k) or []
        return any(x and Path(x).resolve() == f for x in found if isinstance(x, str))
    with lock:
        queued = any(j["status"] in ("queued", "running") and reads(j) for j in jobs.values())
    return queued or films.holds(f)


def delete_upload(path):
    """Move one of the Creator's uploads to the Trash. Masks and Element copies are internal and never match.
    Generations made from it stay; making one of them again will ask for the image."""
    f = media.file_in(path, UPLOAD_DIR)
    if not f or f.name.startswith(("mask_", "element_")):
        raise Refused(404, "No such upload.")
    if _in_use(f):
        raise Refused(400, "Something in the queue is using this image. Delete it once that has finished.")
    move_to_trash(f)


def discard_element_image(path):
    """An Element's private copy it no longer uses (its image was replaced, or it was deleted): to the Trash, unless
    the queue still reads it. Tidying only: if the Trash cannot be reached, the copy is left and nothing fails."""
    try:
        f = media.file_in(path, UPLOAD_DIR)
        if f and f.name.startswith("element_") and not _in_use(f):
            move_to_trash(f)
    except Exception:  # noqa: BLE001 - a leftover hidden copy is harmless; a failed delete of the Element is not
        pass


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


def filed(job, names):
    """Put a Job just queued into Collections (none: left as it is); returns the Job."""
    names = collection_names(names or [])
    if names:
        with lock:
            job["collections"] = names
        save_state()
    return job


def collection_names(raw):
    """Trimmed, at most 40 characters, no empty names, no duplicates ignoring case (the first spelling wins)."""
    names = []
    for n in raw:
        n = n.strip()[:40]
        if n and n.lower() not in (x.lower() for x in names):
            names.append(n)
    return names


def retitled(names, old, new):
    """names with the Collection `old` renamed to `new`, or taken out when new is empty; no duplicates ignoring case."""
    out = []
    for n in names:
        n = new if n.lower() == old.lower() else n
        if n and n.lower() not in (x.lower() for x in out):
            out.append(n)
    return out


def rename_collection(old, new=""):
    """Rename a Collection on every Generation in it (new empty: take them all out of it). Returns how many changed.
    Scenes carry Collections too: scenes.rename_collection does the same for them."""
    changed = 0
    with lock:
        for j in jobs.values():
            names = j.get("collections") or []
            if any(n.lower() == old.lower() for n in names):
                j["collections"] = retitled(names, old, new)
                changed += 1
    if changed:
        save_state()
    return changed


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
