"""Everything Backlot says to ComfyUI, in one place: start it, hand it a picture, run a graph and follow it, stop it,
ask it to unload, and bring home what it made.

Nothing here reads ComfyUI's disk. A picture goes to it over HTTP (upload) and what it made comes back over HTTP (save),
so where ComfyUI is, is one fact: its address (comfyui.ComfyUI.url). On this Mac that is the ComfyUI Backlot starts
itself; with "comfyui_url" in the config it is one someone else runs, which Backlot calls and never starts or stops.

Which Models and add-ons are there is not asked here yet: that is still read from this Mac's disk (models.on_disk)."""
import atexit
import json
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect as ws_connect

import comfyui

from . import jobs, places
from .jobs import check_cancel, update
from .settings import CFG, LIBRARY_DIR, TEST_MODE

# Backlot's ComfyUI, with its state in the Library. Test mode never starts or calls it.
COMFYUI = comfyui.ComfyUI(CFG, LIBRARY_DIR / ".comfyui", enabled=not TEST_MODE)
MAC = COMFYUI  # this Mac's own, whichever one work is going to (places.py)
atexit.register(lambda: MAC.stop())  # also when the server is stopped with a signal rather than Quit

GONE = ("ComfyUI stopped while making this, most likely because the Mac ran out of memory. "
        "Close other apps, or use a smaller size, and try again.")


# Each lane of the queue has its own ComfyUI (ADR 0006): this Mac's for Jobs here, the rented machine's for Jobs there,
# and the two run at once. The one a Job's work goes to is kept for the thread that runs it (ensure).
_here = threading.local()


def use(engine):
    """Take this as this Mac's ComfyUI from now on (a test's own, or one at another address)."""
    global MAC
    MAC = engine
    _go(engine)


def _go(engine):
    """Send this thread's ComfyUI work to this one from now on: this Mac's, or the rented machine's. A thread that has
    been sent nowhere uses this Mac's. (COMFYUI is the last one any thread was sent to, kept for what reads it.)"""
    global COMFYUI
    COMFYUI = _here.engine = engine
    _held[_slot()] = None


def _engine():
    """The ComfyUI this thread's work goes to."""
    return getattr(_here, "engine", None) or MAC


def _lane():
    return places.MAC if _engine() is MAC else places.RENTED


def _slot():
    """What names the ComfyUI in use among them all: this Mac's, the rented machine's, or a further rented machine's."""
    n = getattr(getattr(_engine(), "seat", None), "n", 0)
    return f"{places.RENTED}:{n}" if n else _lane()


def call(path, body=None):
    return _engine().call(path, body)


def up():
    """Whether this Mac's ComfyUI is running (the page's engine light); the rented machine says its own in places.status()."""
    return MAC.up()


def ensure(job):
    """Make sure the ComfyUI this Job's work goes to answers: this Mac's own, started if it is not up yet, or the
    rented machine's, turned on and connected (places.py). The Job shows what it is waiting for meanwhile, and keeps
    where it ran."""
    def say(stage):
        update(job["id"], stage=stage)
    engine = places.engine(job, say) or MAC
    if engine is not MAC and places.switched() == places.RENTED and (engine is not _engine() or _held[places.MAC] is not None):
        free_mac()  # the switch sends everything away: this Mac's ComfyUI keeps nothing loaded meanwhile. A Job that
        # asked for the rented machine by itself leaves this Mac's ComfyUI alone: other Jobs are using it
    if engine is not _engine():
        _go(engine)
    update(job["id"], ran_on=_lane())
    engine.ensure(on_stage=say)


def stop():
    """Stop this Mac's ComfyUI, only if this Backlot started it. Comfy Desktop, or one at another address, is never
    touched; the rented machine is turned off by places.py."""
    MAC.stop()


def free():
    """Ask the ComfyUI in use to unload its models; quiet when it is not there."""
    _unload(_engine())


def free_mac():
    """Ask this Mac's ComfyUI to unload its models, so LTX or the planner get the memory, wherever ComfyUI work is
    going; quiet when it is not running."""
    _unload(MAC)
    _held[places.MAC] = None


def _unload(engine):
    try:
        if engine.own and not engine.up():
            return
        engine.call("/free", {"unload_models": True, "free_memory": True})
    except Exception:
        pass


# The Model ComfyUI last loaded for a Job, by its id. FLUX Klein's Best detail loads a different file (the base model)
# under the same id, so a Quick picture after a Best detail one would not free it; that base model is not installed here.
_held = {places.MAC: None, places.RENTED: None}  # for each lane's ComfyUI


def make_room(model):
    """Before a Job for a different Model than the last one, ask ComfyUI to unload what it holds. ComfyUI keeps a model
    in memory after a Job, and on Apple silicon it does not drop one to make room for the next: FLUX Klein kept beside
    both Wan 2.2 experts grew past 55 GB on a 48 GB Mac, and macOS stopped ComfyUI in the middle of a Film's first clip.
    Jobs for the same Model in a row keep it loaded."""
    if _held.get(_slot()) not in (None, model):
        free()
    _held[_slot()] = model
    if _slot() == places.MAC:
        _worked["at"] = time.time()


REST_MINUTES = 5  # with nothing to make for this long, this Mac's ComfyUI lets its Model go
_worked = {"at": 0.0}  # when this Mac's ComfyUI was last seen with work


def rest(now=None):
    """Unload this Mac's ComfyUI once nothing has run or waited on this Mac for REST_MINUTES: True when it was asked to.
    A Model kept after the last Job held 27 GB of a 48 GB Mac for as long as Backlot was open. The next Job loads it
    again. A ComfyUI someone else runs is left as it is, and one with nothing loaded is not asked again."""
    now = now or time.time()
    with jobs.lock:
        busy = jobs.current["id"] or any(jobs.lane_of(jobs.jobs[jid]) == jobs.MAIN for jid in jobs.queue)
    if busy:
        _worked["at"] = now
        return False
    if not MAC.own or _held[places.MAC] is None or now - _worked["at"] < REST_MINUTES * 60:
        return False
    free_mac()
    return True


def start_rest(every=20):
    """Look every few seconds whether it is time to rest."""
    def loop():
        while True:
            time.sleep(every)
            try:
                rest()
            except Exception:  # a look that failed must not end the watching
                pass
    threading.Thread(target=loop, daemon=True).start()


def interrupt(far=False, seat=0):
    """Stop what ComfyUI is generating, if anything; quiet when ComfyUI is not there. far: the rented machine's, for
    whoever cancels a Job of that lane from another thread."""
    try:
        engine = places.far(seat) if far else _engine()
        if engine is not None:
            engine.call("/interrupt", {})
    except Exception:
        pass


def upload(path, timeout=60) -> str:
    """Hand ComfyUI a picture through its API; returns the name its LoadImage uses. timeout: longer for a whole clip
    sent to the rented machine."""
    data = Path(path).read_bytes()
    boundary = uuid.uuid4().hex
    name = f"studio_ref_{uuid.uuid4().hex[:8]}{Path(path).suffix.lower()}"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + \
           f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(_engine().url + "/upload/image", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        res = json.loads(r.read())
    _used()
    return f"{res['subfolder']}/{res['name']}" if res.get("subfolder") else res["name"]


def run(job, graph, on_progress, label=""):
    """Queue a graph on ComfyUI and wait for it to finish; returns what it made, for save().
    on_progress(node, value, top) is called for every sampler step. A cancelled Job stops ComfyUI and raises. When the
    connection drops and ComfyUI is no longer there (macOS stops it when memory runs out), the error says so in plain
    words instead of the socket's own."""
    try:
        return _run(job, graph, on_progress, label)
    except (ConnectionClosed, OSError) as e:
        if _engine().up():
            raise
        _held[_slot()] = None  # the next ComfyUI starts with nothing loaded
        raise RuntimeError(getattr(_engine(), "gone", GONE)) from e


def _run(job, graph, on_progress, label):
    client, pid = uuid.uuid4().hex, None
    while True:
        try:
            with ws_connect(f"{_engine().ws_url}?clientId={client}", open_timeout=10) as ws:
                if pid is None:
                    check_cancel(job)  # cancelled while ComfyUI was starting or a frame was uploading: queue nothing
                    pid = call("/prompt", {"prompt": graph, "client_id": client})["prompt_id"]
                    update(job["id"], comfy_prompt_id=pid, stage=f"{label}Loading models")
                _follow(job, ws, pid, on_progress)
            h = call(f"/history/{pid}")[pid]
            break
        except (ConnectionClosed, OSError):
            # The Mac's own network went for a moment (a phone's hotspot does) and the rented machine works on: join it
            # again and wait for the same work. A ComfyUI that was started anew no longer has it: that is a failure.
            if pid is None or not _rejoin(job):
                raise
            try:
                known = _has(pid)
            except OSError:
                continue  # it dropped again: the next turn joins it again
            if not known:
                raise RuntimeError(_engine().gone)
    if h.get("status", {}).get("status_str") == "error":
        raise RuntimeError("ComfyUI reported an error for this Job.")
    return h


def _rejoin(job):
    """Reach the rented machine again after its connection dropped: whether it answers. This Mac's own ComfyUI has no
    connection to lose, so there it is False."""
    return hasattr(_engine(), "rejoin") and _engine().rejoin(lambda: check_cancel(job))


def _has(pid):
    """Whether the ComfyUI in use still knows this work: finished, being made, or waiting."""
    if pid in call(f"/history/{pid}"):
        return True
    q = call("/queue")
    return any(pid in item for item in q.get("queue_running", []) + q.get("queue_pending", []))


def _follow(job, ws, pid, on_progress):
    """Wait on this socket until ComfyUI has finished the work, telling on_progress each sampler step."""
    while True:
        h = call(f"/history/{pid}")
        if pid in h and h[pid].get("status", {}).get("completed"):
            return
        try:
            msg = ws.recv(timeout=5)
        except TimeoutError:
            msg = None
        if job.get("cancel"):  # Cancel's own interrupt can land before the graph is queued: stop it here too,
            interrupt()        # so ComfyUI is never still rendering when the next Job starts
        check_cancel(job)
        if isinstance(msg, str):
            m = json.loads(msg)
            d = m.get("data", {})
            if m["type"] == "progress" and d.get("prompt_id") == pid:
                on_progress(d.get("node"), d["value"], d["max"])
            elif m["type"] == "execution_error" and d.get("prompt_id") == pid:
                raise RuntimeError(d.get("exception_message", "ComfyUI error").strip())
            elif m["type"] == "executing" and d.get("prompt_id") == pid and d.get("node") is None:
                return


def _used():
    """A long upload or fetch counts as the rented machine being used, like every call to it."""
    if hasattr(_engine(), "touch"):
        _engine().touch()


def made(history, ext, node=None):
    """The first file of this kind (".png", ".mp4") a finished graph saved, as ComfyUI names it, or None. A node that
    loads a video also reports that video, as a preview of what it was given (type "input"): that is never what was
    made. The first real motion transfer came home as its own video of the movement before this was told apart."""
    for name, out in history["outputs"].items():
        if node is not None and name != node:  # a graph that saves several: the one this node saved
            continue
        for items in out.values():
            for it in items if isinstance(items, list) else []:
                if isinstance(it, dict) and it.get("type", "output") != "input" and str(it.get("filename", "")).lower().endswith(ext):
                    return it
    return None


def save(history, dest, node=None, keep=False):
    """Bring home the file a finished graph made, of dest's kind, and write it at dest: fetched from ComfyUI over HTTP,
    so it need not share a disk with Backlot. ComfyUI's own copy is cleared when Backlot started that ComfyUI."""
    dest = Path(dest)
    what = "an image" if dest.suffix == ".png" else "a video"
    it = made(history, dest.suffix, node)
    if not it:
        raise RuntimeError(f"ComfyUI finished without {what}.")
    query = urllib.parse.urlencode({"filename": it["filename"], "subfolder": it.get("subfolder", ""), "type": it.get("type", "output")})
    part = dest.with_name(dest.name + ".part")
    _used()
    try:
        for again in (True, True, False):  # a fetch cut off by the Mac's network is asked for again
            try:
                with urllib.request.urlopen(f"{_engine().url}/view?{query}", timeout=600) as r, open(part, "wb") as f:
                    shutil.copyfileobj(r, f)
                break
            except urllib.error.HTTPError:
                raise
            except OSError:
                if not (again and hasattr(_engine(), "rejoin") and _engine().rejoin()):
                    raise
        if not part.stat().st_size:
            raise OSError("the file came back empty")
        part.replace(dest)
    except (urllib.error.URLError, OSError) as e:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"ComfyUI made {what}, but it could not be fetched from {_engine().url}: {e}") from e
    if _engine().own and it.get("type", "output") == "output":  # its copy, in the folder Backlot gave it
        (_engine().output / it.get("subfolder", "") / it["filename"]).unlink(missing_ok=True)
    elif hasattr(_engine(), "wipe") and not keep:  # the rented machine keeps nothing that was made (keep: more of this Job's files are still to fetch)
        _engine().wipe()
    return dest


def has_file(folder, name):
    """Whether the ComfyUI in use has this file in this model folder: this Mac's model storage, or the rented machine's."""
    far = places.far_file(folder, name)
    return (Path(CFG["models"]) / folder / name).is_file() if far is None else far


def has_addon(addon):
    """Whether the ComfyUI in use has this add-on."""
    far = places.far_addon(addon)
    return (MAC.code / "custom_nodes" / addon).is_dir() if far is None else far
