"""Where a Job's ComfyUI work runs (ADR 0006): on this Mac, or on a machine the Creator rents and controls.

One switch says which (place.json in the Library). While it is on the rented machine, every Job that uses ComfyUI goes
there: an image, an Edit, a Wan 2.2 or MiniMax H3 video. What runs on Apple's MLX (LTX-2.5, Extend, Add sound, the
planner) stays on this Mac whatever the switch says. The queue, the Library and the adults-only check never leave it.

The rented machine is reached over an SSH tunnel and nothing else: its ComfyUI listens on that machine's own localhost,
and Backlot calls it at a 127.0.0.1 address here. A Machine says how one provider's machine is turned on and off and
where it is; everything else (the tunnel, what the far ComfyUI has, stopping a machine nobody is using) is here.

Two things keep a forgotten machine from running on: Backlot turns it off after "idle_minutes" with no call to it, or
two minutes after the switch goes back to this Mac, and the machine turns itself off too (its own setup, not this file).
A Job never falls back to this Mac when the machine does not answer: it fails and says so."""
import atexit
import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

import comfyui

from . import models
from .errors import Refused
from .settings import CFG, CONFIG_FILE, LIBRARY_DIR, TEST_MODE

MAC, RENTED = "mac", "rented"
STATE_FILE = LIBRARY_DIR / "place.json"
RENTED_FILE = CONFIG_FILE.with_name("rented.json")  # the Creator's machine: its provider and that provider's own keys
KEEP_DIR = LIBRARY_DIR / ".rented"  # the machine's host key as first seen, and the tunnel's log
STAYS_HERE = ["LTX-2.5", "Extend", "Add sound", "the planner"]  # what runs on this Mac whatever the switch says
IDLE_MINUTES = 15
LEAVE_SECONDS = 120  # how long after the switch goes back to this Mac the machine is turned off
NOT_SET_UP = "No rented machine is set up yet, so work runs on this Mac."
UNREACHED = ("The rented machine did not answer, so this was not made. Nothing ran on this Mac instead. "
             "Try again, or switch back to this Mac.")
GONE = ("The rented machine stopped answering while making this. Nothing ran on this Mac instead. "
        "Try again, or switch back to this Mac.")
# One node of each ComfyUI add-on Backlot uses: the far ComfyUI has the add-on when it knows the node
ADDON_NODES = {"comfyui-krea2edit": "Krea2EditModelPatch", "ComfyUI_IPAdapter_plus": "IPAdapterAdvanced"}


class Machine:
    """One rented machine. A provider's adapter fills in the four things only it knows: whether the machine is on,
    how to turn it on and off, and its address. cfg is rented.json: "provider", "user" and "key" for SSH, "rate" (what
    an hour costs, as the Creator wrote it), "idle_minutes", "local_port", "comfyui_port" and "output" (the folder the
    far ComfyUI writes to, emptied after each Job), besides what the provider needs."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.rate = float(cfg.get("rate") or 0)
        self.idle_minutes = float(cfg.get("idle_minutes") or IDLE_MINUTES)
        self.port = int(cfg.get("local_port") or 8191)
        self.far_port = int(cfg.get("comfyui_port") or 8188)
        self.tunnel = None

    # ---- the provider's part

    def power(self):
        """ "on", "off", or anything else while it is between the two."""
        raise NotImplementedError

    def turn_on(self):
        raise NotImplementedError

    def turn_off(self):
        raise NotImplementedError

    def address(self):
        """Where SSH finds it now; a rented machine's address can change every time it is turned on."""
        raise NotImplementedError

    # ---- the same for every provider

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def ssh(self, *words):
        """An ssh command to the machine: no password prompt, and the host key it showed the first time is the only
        one accepted from then on (kept in the Library, apart from the Creator's own known hosts)."""
        KEEP_DIR.mkdir(parents=True, exist_ok=True)
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=15",
               "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={KEEP_DIR / 'known_hosts'}",
               "-o", "HostKeyAlias=backlot-rented"]
        if self.cfg.get("key"):
            cmd += ["-i", str(self.cfg["key"]), "-o", "IdentitiesOnly=yes"]
        return [*cmd, *words, f"{self.cfg.get('user') or 'backlot'}@{self.address()}"]

    def connected(self):
        return self.tunnel is not None and self.tunnel.poll() is None

    def open(self):
        """Open the tunnel: this Mac's local port to the far ComfyUI's own localhost."""
        self.close()
        with open(KEEP_DIR / "tunnel.log", "ab") as log:
            self.tunnel = subprocess.Popen(self.ssh("-N", "-o", "ExitOnForwardFailure=yes",
                                                    "-L", f"127.0.0.1:{self.port}:127.0.0.1:{self.far_port}"),
                                           stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)

    def close(self):
        proc, self.tunnel = self.tunnel, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def wipe(self):
        """Empty the folder the far ComfyUI wrote to, once Backlot has fetched what a Job made."""
        folder = self.cfg.get("output")
        if folder:
            subprocess.run([*self.ssh(), "find", str(folder), "-type", "f", "-delete"], timeout=30,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def connect(self, engine, on_stage=None, wait_on=600, wait_up=300, pause=3):
        """Turn the machine on if it is off, open the tunnel, and wait until its ComfyUI answers through it."""
        say = on_stage or (lambda _stage: None)
        if self.connected() and engine.up():
            return
        if self.power() != "on":
            say("Starting the rented machine")
            self.turn_on()
            end = time.time() + wait_on
            while self.power() != "on":
                if time.time() > end:
                    raise RuntimeError(f"it was not on after {wait_on // 60} minutes")
                time.sleep(pause)
        say("Connecting to the rented machine")
        end = time.time() + wait_up
        while True:
            if not self.connected():  # ssh refuses until the machine has finished starting: open it again
                self.open()
            if engine.up():
                return
            if time.time() > end:
                raise RuntimeError(f"its ComfyUI did not answer within {wait_up // 60} minutes")
            time.sleep(pause)


class Far(comfyui.ComfyUI):
    """The ComfyUI on the rented machine, as Backlot reaches it through the tunnel. Backlot never starts or stops that
    process: the machine does. Every call counts as the machine being used."""
    gone = GONE

    def __init__(self, machine):
        super().__init__(dict(CFG, comfyui_url=machine.url), KEEP_DIR, enabled=True)
        self.machine = machine

    def call(self, path, body=None, timeout=30):
        touch()
        return super().call(path, body, timeout)

    def touch(self):
        touch()

    def up(self):
        """Whether it answers. Asking is not using it: a look from the page must not keep the machine on."""
        try:
            comfyui.ComfyUI.call(self, "/system_stats", timeout=3)
            return True
        except Exception:
            return False

    def ensure(self, on_stage=None, timeout=180):
        if not self.up():
            raise RuntimeError(UNREACHED)

    def wipe(self):
        try:
            self.machine.wipe()
        except Exception:
            pass  # the machine empties that folder itself every time it starts


class GoogleCloud(Machine):
    """A Compute Engine machine, turned on and off with the Creator's own gcloud command and sign-in. rented.json names
    its "project", "zone" and "instance" (setup/rented_gcloud.sh writes it). Turned off, the machine costs only its disk."""

    def gcloud(self, *words, timeout=180):
        tool = self.cfg.get("gcloud") or shutil.which("gcloud") or str(Path.home() / "google-cloud-sdk" / "bin" / "gcloud")
        done = subprocess.run([tool, "compute", "instances", *words, self.cfg["instance"], "--project", self.cfg["project"],
                               "--zone", self.cfg["zone"], "--quiet"], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL)
        if done.returncode:
            raise RuntimeError("Google Cloud said: " + (done.stderr.strip().splitlines() or ["nothing"])[-1])
        return done.stdout

    def seen(self):
        return json.loads(self.gcloud("describe", "--format=json"))

    def power(self):
        return {"RUNNING": "on", "TERMINATED": "off", "STOPPED": "off"}.get(self.seen().get("status"), "between")

    def turn_on(self):
        self.ip = None
        self.gcloud("start", timeout=300)

    def turn_off(self):
        self.ip = None
        self.gcloud("stop", timeout=300)

    def address(self):
        if not getattr(self, "ip", None):
            nets = self.seen().get("networkInterfaces") or [{}]
            self.ip = ((nets[0].get("accessConfigs") or [{}])[0]).get("natIP")
            if not self.ip:
                raise RuntimeError("the machine has no public address yet")
        return self.ip


ADAPTERS = {"gcloud": GoogleCloud}  # a provider's name in rented.json -> its Machine

_lock = threading.RLock()  # the state below
_joining = threading.Lock()  # one connect or turning off at a time; either can take minutes, so never under _lock
_state = {"place": MAC, "since": None, "has": None, "nodes": None, "error": None, "last": None}
_used = {"at": time.time()}
_made = {"machine": None, "engine": None, "asked": False, "warming": None}


def _load():
    try:
        _state.update({k: v for k, v in json.loads(STATE_FILE.read_text()).items() if k in _state})
    except (OSError, ValueError):
        pass
    if _state["place"] not in (MAC, RENTED):
        _state["place"] = MAC


def _save():
    tmp = STATE_FILE.with_name(STATE_FILE.name + ".tmp")
    tmp.write_text(json.dumps(_state, indent=1))
    tmp.replace(STATE_FILE)


def use(machine):
    """Use this Machine from now on (a test's own); None forgets it."""
    with _lock:
        _made.update(machine=machine, engine=Far(machine) if machine else None, asked=True)


def machine():
    """The Creator's rented machine, or None when none is set up (or its provider is one this Backlot does not know)."""
    with _lock:
        if not _made["asked"]:
            _made["asked"] = True
            try:
                cfg = json.loads(RENTED_FILE.read_text())
            except (OSError, ValueError):
                cfg = None
            kind = ADAPTERS.get((cfg or {}).get("provider"))
            if kind and not TEST_MODE:
                use(kind(cfg))
        return _made["machine"]


def current():
    return _state["place"]


def touch():
    _used["at"] = time.time()


def switch(to):
    """Set where ComfyUI work runs. Turning it to the rented machine starts that machine right away, so the first Job
    waits less; turning it back leaves the machine to be turned off two minutes later (tick)."""
    if to not in (MAC, RENTED):
        raise Refused(400, 'A place is "mac" or "rented".')
    if to == RENTED and machine() is None:
        raise Refused(400, NOT_SET_UP)
    with _lock:
        _state.update(place=to, error=None)
        _save()
    touch()
    if to == RENTED:
        warm()
    return status()


def warm():
    """Start and connect the machine in the background; what went wrong, if anything, is kept for status()."""
    def go():
        try:
            _connect()
        except Exception as e:
            with _lock:
                _state["error"] = str(e)
                _save()
    with _lock:
        if _made["warming"] is None or not _made["warming"].is_alive():
            _made["warming"] = threading.Thread(target=go, daemon=True)
            _made["warming"].start()
    return _made["warming"]


def _connect(on_stage=None):
    m, far = machine(), _made["engine"]
    with _joining:
        touch()
        try:
            m.connect(far, on_stage)
        except Exception as e:
            raise RuntimeError(f"{UNREACHED} ({e})") from e
        touch()
        seen = look(far) if _state["has"] is None or not _state["since"] else {}
        with _lock:
            if not _state["since"]:
                _state["since"] = time.time()
            _state.update(seen, error=None)
            _save()
    return far


def look(far):
    """What the far ComfyUI has: the file names in each of its model folders, and which add-ons it knows."""
    def ask(path, empty):
        try:
            return far.call(path) or empty
        except Exception:
            return empty
    folders = sorted({f for names in comfyui.MODEL_FOLDERS.values() for f in names})
    return {"has": {f: [str(n) for n in ask(f"/models/{f}", [])] for f in folders},
            "nodes": [addon for addon, node in ADDON_NODES.items() if node in ask(f"/object_info/{node}", {})]}


def engine(job, on_stage=None):
    """The ComfyUI this Job's work goes to: None for this Mac's own, or the rented machine's, started and connected.
    A Model the machine does not have fails the Job here, by name, before anything is sent."""
    if current() != RENTED:
        return None
    if machine() is None:
        raise RuntimeError(NOT_SET_UP.replace(", so work runs on this Mac", "") + " Switch back to this Mac.")
    far = _connect(on_stage)
    key = models.missing(job["type"], job.get("params"))
    if key and key in FAR_KEYS:
        name = models.MODELS[key]["name"] if key in models.MODELS else key
        raise RuntimeError(f"The rented machine does not have {name}. Put its files there, or switch back to this Mac.")
    return far


# ---------------------------------------------------------------- what the far machine has

FAR_KEYS = set(models.FILES) | {"krea2_edit"}  # what ComfyUI loads; everything else is asked of this Mac


def far_file(folder, name):
    """Whether the far ComfyUI has this file in this model folder: None while work runs on this Mac (ask its disk), and
    True until the machine has been seen once (it is asked again when a Job goes to it)."""
    if current() != RENTED:
        return None
    has = _state["has"]
    return True if has is None else name in has.get(folder, [])


def far_addon(addon):
    if current() != RENTED:
        return None
    return True if _state["nodes"] is None else addon in _state["nodes"]


def probe(disk):
    """What says whether a Model is here (models.use): this Mac's disk, except that while work runs on the rented
    machine a Model ComfyUI loads is here when that machine has its files."""
    def ask(key):
        if current() != RENTED or key not in FAR_KEYS:
            return disk(key)
        if key == "krea2_edit":
            return bool(far_addon("comfyui-krea2edit")) and bool(far_file("loras", models.KREA2_EDIT_LORA))
        files = models.FILES.get(key)
        return bool(files) and all(any(far_file(f, name) for f in comfyui.MODEL_FOLDERS[kind]) for kind, name in files)
    return ask


# ---------------------------------------------------------------- turning it off

def stop_machine():
    """Close the tunnel and turn the machine off. What it cost this time is kept for status()."""
    m = machine()
    if m is None:
        return
    with _joining:
        m.close()
        m.turn_off()
        with _lock:
            if _state["since"]:
                hours = max(0.0, time.time() - _state["since"]) / 3600
                _state["last"] = {"hours": round(hours, 2), "cost": round(hours * m.rate, 2)}
            _state.update(since=None, has=None, nodes=None)
            _save()


def tick(now=None):
    """Turn the machine off when nobody has called it for long enough: its idle minutes, or two minutes once the
    switch is back on this Mac. A Job in the far ComfyUI calls it every few seconds, so one in progress is never idle."""
    m = machine()
    if m is None or not _state["since"]:
        return False
    idle = (now or time.time()) - _used["at"]
    if idle < (LEAVE_SECONDS if current() == MAC else m.idle_minutes * 60):
        return False
    try:
        stop_machine()
    except Exception as e:
        _state["error"] = f"The rented machine could not be turned off: {e}. Turn it off at the provider."
        return False
    return True


def start_watch(every=20):
    def loop():
        while True:
            time.sleep(every)
            try:
                tick()
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True).start()


def leave():
    """Backlot is stopping: turn off a machine that is on, so it does not run on with nobody to stop it."""
    m = _made["machine"]
    if m is None:
        return
    try:
        if _state["since"]:
            stop_machine()
        else:
            m.close()
    except Exception:
        pass


def status():
    """Where work runs, and the rented machine as far as Backlot knows it: on since when, and what that has cost."""
    m = machine()
    out = {"place": current(), "set_up": m is not None, "stays_here": STAYS_HERE, "machine": None}
    if m is not None:
        on = bool(_state["since"])
        hours = (time.time() - _state["since"]) / 3600 if on else 0.0
        out["machine"] = {"on": on, "starting": _joining.locked() and not on, "since": _state["since"], "minutes_on": round(hours * 60), "rate": m.rate,
                          "cost": round(hours * m.rate, 2), "idle_minutes": m.idle_minutes,
                          "last": _state["last"], "error": _state["error"]}
    return out


_load()
if not TEST_MODE:
    atexit.register(leave)
