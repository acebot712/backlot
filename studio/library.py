"""The Library's files: Uploads, painted masks, Collections and removing Generations (optionally to the Trash).

What the Library knows of a Generation is its own: whether the Creator liked it and which Collections it is in, kept by
Job id in library.json beside the Job store. They were fields on the Job itself until Jobs said which App asked for
them (ADR 0005): a Job is the Kernel's record, and these are Backlot's. Only Backlot's own Jobs are in its Library.
"""
import base64
import json
import shutil
import urllib.parse
import uuid
from pathlib import Path

from . import films, media, pictures
from .director import is_continue
from .errors import Refused
from .jobs import OWN, app_of, jobs, lock, on_queued, save_state
from .runners import move_to_trash
from .settings import IMAGE_DIR, STATE_FILE, UPLOAD_DIR, VIDEO_DIR
from .storage import write_json

SHELF_FILE = STATE_FILE.with_name("library.json")
BEFORE_APPS = STATE_FILE.with_name(STATE_FILE.name + ".before-apps")  # the Job store as it was, kept once, before the facts moved
shelf: dict[str, dict] = {}  # Job id -> {"liked": bool, "collections": [names]}, for every Job the Library has ever had something on


def save_shelf():
    with lock:
        data = json.dumps(shelf, indent=1)
    write_json(SHELF_FILE, data)


def load_shelf():
    """Read the Library's own facts. The first time, they are still on the Jobs: each Job's liked and collections move
    here, and the Job store is copied aside first, as it was. Call after jobs.load_state()."""
    shelf.clear()
    if SHELF_FILE.exists():
        shelf.update(json.loads(SHELF_FILE.read_text()))
    carried = [j for j in jobs.values() if "liked" in j or "collections" in j]
    if not carried:
        return 0
    if STATE_FILE.exists() and not BEFORE_APPS.exists():
        shutil.copyfile(STATE_FILE, BEFORE_APPS)
    with lock:
        for j in carried:
            shelf[j["id"]] = {"liked": bool(j.pop("liked", False)), "collections": collection_names(j.pop("collections", None) or [])}
    save_shelf()
    save_state()
    return len(carried)


def facts(job_id):
    """What the Library knows of a Generation: {"liked", "collections"}."""
    got = shelf.get(job_id) or {}
    return {"liked": bool(got.get("liked")), "collections": list(got.get("collections") or [])}


def shown(job_id):
    """The Library's facts as they are added to a Job when it is read: both of them for a Generation the Library has
    something on, and nothing at all for one it has not, so such a Job reads exactly as it did before."""
    return facts(job_id) if job_id in shelf else {}


def note(job_id, **change):
    """Change what the Library knows of a Generation (liked, collections) and save. Once the Library has something on
    a Generation it keeps the entry, empty or not, until the Generation is removed: a Job that was filed and then taken
    out of every Collection still reads as one with no Collections, as it always did."""
    with lock:
        got = shelf[job_id] = dict(facts(job_id), **change)
    save_shelf()
    return got


def local_url(path):
    """The page's URL for an Upload or Element image (served by /api/local-file)."""
    return "/api/local-file?path=" + urllib.parse.quote(str(path))


def save_upload(filename, stream):
    """Store one of the Creator's uploaded images in uploads and return its path."""
    return pictures.save_upload(filename, stream, OWN)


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
    return queued or pictures.waiting_on(f) or films.holds(f)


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


@on_queued
def made_from_another(job):
    """A Generation made from another (an Extend of it, sound for it) joins that one's Collections as it is queued,
    whoever queued it: the page, or the Kernel giving a silent clip its sound. One that belongs to a Scene or a Film is
    left alone, since those are filed as a whole."""
    p = job.get("params") or {}
    source = p.get("extend_of") or p.get("sound_of")
    if not source or app_of(job) != OWN or p.get("film") or p.get("scene_extend"):
        return
    names = facts(source)["collections"]
    if names:
        note(job["id"], collections=names)


def filed(job, names):
    """Put a Job just queued into Collections (none: left as it is); returns the Job as the Library shows it, with its
    liked and collections. Another App's Job is returned as it is."""
    names = collection_names(names or [])
    if app_of(job) != OWN:  # another App's Job is not in Backlot's Library
        return job
    if names:
        note(job["id"], collections=names)
    return dict(job, **shown(job["id"]))  # as the page reads it: with what the Library knows of it, if anything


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
        for got in shelf.values():
            names = got.get("collections") or []
            if any(n.lower() == old.lower() for n in names):
                got["collections"] = retitled(names, old, new)
                changed += 1
    if changed:
        save_shelf()
    return changed


def delete_job(job_id, trash):
    """Drop a finished job from the list; with trash, its files go to the Trash. A Continue Shot's start frame is the
    previous Shot's final frame, so it is left for that Shot."""
    job = jobs[job_id]
    if trash and any(pictures.waiting_on(IMAGE_DIR / f) for f in pictures.files_of(job)):
        raise Refused(400, "Something in the queue starts from this picture. Delete it once that has finished.")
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
        forgot = shelf.pop(job_id, None)
    save_state()
    if forgot:
        save_shelf()
