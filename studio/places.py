"""Where a Job's ComfyUI work runs (ADR 0006): on this Mac, or on a machine the Creator rents and controls.

One switch says which for a Job that does not say itself (place.json in the Library), and a Job may say: "place" in its
settings, "mac" or "rented". On the rented machine goes work ComfyUI does: an image, an Edit, a Wan 2.2 or MiniMax H3
video, a motion transfer. What runs on Apple's MLX (LTX-2.5, Extend, Add sound, the planner) stays on this Mac whatever
is said. The queue, the Library and the adults-only check never leave it. Work for the rented machine has a lane of its
own in the queue, one Job at a time, beside this Mac's one at a time: it takes none of this Mac's memory.

The rented machine is reached over an SSH tunnel and nothing else: its ComfyUI listens on that machine's own localhost,
and Backlot calls it at a 127.0.0.1 address here. A Machine says how one provider's machine is turned on and off and
where it is; everything else (the tunnel, what the far ComfyUI has, stopping a machine nobody is using) is here.

The rented machine is an extra for when this Mac is too slow or too short of memory, not where Backlot lives: nothing
is kept running there. Google Cloud's machine is made new for each use and deleted afterwards (GoogleCloud).

Three things keep a forgotten machine from running on: Backlot turns it off after "idle_minutes" with no call to it, or
two minutes after the switch goes back to this Mac; the machine turns itself off when nothing has been connected for 30
minutes; and Google Cloud deletes it after "max_hours" whatever happens.
When Backlot cannot turn it off (the provider refused its sign-in, 2026-12-30) the second of these does the work: the
tunnel is closed first, so nothing is connected, and the machine was off 45 minutes after its last Job. Backlot tries
again at every look, says so on this Mac at once, and books the run to when the machine turned itself off.
A Job never falls back to this Mac when the machine does not answer: it fails and says so."""
import atexit
import copy
import contextlib
import contextvars
import json
import queue
import re
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path

import comfyui
from model_files import LIKENESS_FILES, WAN_LORA_ENDS

from . import models
from .errors import Refused
from .settings import APP_DIR, CFG, CONFIG_FILE, LIBRARY_DIR, TEST_MODE

MAC, RENTED = "mac", "rented"
STATE_FILE = LIBRARY_DIR / "place.json"
RENTED_FILE = CONFIG_FILE.with_name("rented.json")  # the Creator's machine: its provider and that provider's own keys
KEEP_DIR = LIBRARY_DIR / ".rented"  # the machine's host key as first seen, and the tunnel's log
BOOT_SCRIPT = APP_DIR / "setup" / "rented_boot.sh"  # what a machine created for one use runs as it starts
STAYS_HERE = ["LTX-2.5", "Extend", "Add sound", "the planner"]  # what runs on this Mac whatever the switch says
IDLE_MINUTES = 15
LEAVE_SECONDS = 120  # how long after the switch goes back to this Mac the machine is turned off
SELF_OFF_SECONDS = 35 * 60  # the longest a machine Backlot could not turn off stays on: it turns itself off after 30 minutes with nothing connected, looked at every 5
NOT_OFF = "The rented machine could not be turned off"
NOT_SET_UP = "No rented machine is set up yet, so work runs on this Mac."
UNREACHED = ("The rented machine did not answer, so this was not made. Nothing ran on this Mac instead. "
             "Try again, or switch back to this Mac.")
REJOIN_SECONDS = 600  # how long a Job waits for its machine when the connection to it drops (the Mac's own network)
GONE = ("The rented machine stopped answering while making this. Nothing ran on this Mac instead. "
        "Try again, or switch back to this Mac.")
# One node of each ComfyUI add-on Backlot uses: the far ComfyUI has the add-on when it knows the node
ADDON_NODES = {"comfyui-krea2edit": "Krea2EditModelPatch", "ComfyUI_IPAdapter_plus": "IPAdapterAdvanced",
               "comfyui-krea2-ostris-edit": "Krea2OstrisEditModelPatch"}
ASKED_NOT_SET_UP = "No rented machine is set up yet, so nothing can be asked to run there. Leave the place out, or set one up."
MAC_ONLY = ("This runs on this Mac only: the rented machine does the work ComfyUI does (an image, a Wan 2.2 or MiniMax H3 "
            "video, a motion transfer). Leave the place out.")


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
        self.tag = ""  # what tells a further machine's own files and name from the first one's (another)

    def another(self, n):
        """One more machine like this one, the nth beside it (1, 2, ...): its own name, its own local port and its own
        host key, and nothing else different."""
        m = copy.copy(self)
        m.cfg, m.port, m.tag, m.tunnel, m.ip, m.made_in = dict(self.cfg, seat=n), self.port + n, f"-{n + 1}", None, None, None
        return m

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

    def stock(self):
        """The model files the machine can have, by ComfyUI model folder, when they are kept somewhere other than on
        it; None when its own ComfyUI is the one to ask."""
        return None

    def bring(self, files):
        """Put these model files (folder/name) on the machine, for a provider that keeps them elsewhere."""

    # ---- the same for every provider
    wait_up = 300

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def ssh(self, *words):
        """An ssh command to the machine: no password prompt, and the host key it showed the first time is the only
        one accepted from then on (kept in the Library, apart from the Creator's own known hosts)."""
        KEEP_DIR.mkdir(parents=True, exist_ok=True)
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=15",
               "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={KEEP_DIR / ('known_hosts' + self.tag)}",
               "-o", f"HostKeyAlias=backlot-rented{self.tag}"]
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

    def script(self, path, *args, on_line=None, stopped=None, timeout=3600):
        """Run a script of Backlot's own on the machine, as root, and wait for it: the script is sent over SSH each
        time, so the machine needs no copy and always runs the current one. on_line: called with each line it prints
        (a progress bar's steps come as lines too). stopped: asked every second; when it says yes the run is ended,
        here and on the machine, and this returns False. A script that fails raises with the last thing it said."""
        with open(path, "rb") as src:
            proc = subprocess.Popen([*self.ssh(), "sudo -n bash -s -- " + shlex.join(args)], stdin=src,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        lines, said = queue.Queue(), []

        def read():
            rest = b""
            while chunk := proc.stdout.read1(4096):
                *whole, rest = re.split(rb"[\r\n]", rest + chunk)
                for line in whole:
                    lines.put(line.decode(errors="replace"))
            lines.put(rest.decode(errors="replace"))
            lines.put(None)

        threading.Thread(target=read, daemon=True).start()
        until = time.time() + timeout
        while True:
            try:
                line = lines.get(timeout=1)
            except queue.Empty:
                line = ""
            if line is None:
                break
            if line.strip():
                said.append(line.strip())
                del said[:-20]
                if on_line:
                    on_line(line.strip())
            if (stopped and stopped()) or time.time() > until:
                proc.kill()
                try:  # what the script started on the machine outlives the connection: end that too
                    subprocess.run([*self.ssh(), "sudo -n pkill -f scripts.inference"], timeout=20, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except (OSError, subprocess.SubprocessError):
                    pass
                if stopped and stopped():
                    return False
                raise RuntimeError("the rented machine did not finish in time")
        if proc.wait():
            raise RuntimeError("the rented machine said: " + (said[-1] if said else "nothing"))
        return True

    def wipe(self):
        """Empty the folder the far ComfyUI wrote to, once Backlot has fetched what a Job made."""
        folder = self.cfg.get("output")
        if folder:
            subprocess.run([*self.ssh(), "find", str(folder), "-type", "f", "-delete"], timeout=30,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def connect(self, engine, on_stage=None, wait_on=600, wait_up=None, pause=3):
        """Turn the machine on if it is off, open the tunnel, and wait until its ComfyUI answers through it. True when
        the machine had to be turned on."""
        say = on_stage or (lambda _stage: None)
        wait_up, started = wait_up or self.wait_up, False
        if self.connected() and engine.up():
            return False
        if self.power() != "on":
            started = True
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
                return started
            if time.time() > end:
                raise RuntimeError(f"its ComfyUI did not answer within {wait_up // 60} minutes")
            time.sleep(pause)


class Far(comfyui.ComfyUI):
    """The ComfyUI on the rented machine, as Backlot reaches it through the tunnel. Backlot never starts or stops that
    process: the machine does. Every call counts as the machine being used."""
    gone = GONE

    def __init__(self, machine, seat=None):
        super().__init__(dict(CFG, comfyui_url=machine.url), KEEP_DIR, enabled=True)
        self.machine, self.seat = machine, seat  # seat: a further machine's own record (Seat); None for the first

    def call(self, path, body=None, timeout=30):
        self.touch()
        return super().call(path, body, timeout)

    def touch(self):
        if self.seat is None:
            touch()
        else:
            self.seat.used = time.time()

    def up(self):
        """Whether it answers. Asking is not using it: a look from the page must not keep the machine on."""
        try:
            comfyui.ComfyUI.call(self, "/system_stats", timeout=3)
            return True
        except Exception:
            return False

    def rejoin(self, check=lambda: None, wait=None, pause=3):
        """Reach a machine that is still on after the connection to it dropped: open the tunnel again until its ComfyUI
        answers, for up to ten minutes. False when it does not. check: raises to stop waiting (a cancelled Job)."""
        end, opened = time.time() + (REJOIN_SECONDS if wait is None else wait), time.time()
        while time.time() < end:
            check()
            self.touch()  # still wanted: tick() must not turn the machine off meanwhile
            if self.up():
                return True
            if not self.machine.connected() or time.time() - opened > 30:  # an ssh that is there but passes nothing
                try:
                    self.machine.open()
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    pass
                opened = time.time()
            time.sleep(pause)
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
    """A Compute Engine machine that exists only while it is used: created when work is switched to it, and deleted,
    disk and all, when Backlot is done with it. Nothing is left running or stored on a machine. What stays at Google
    Cloud is one storage bucket with the model files (no picture and no prompt is ever put there), so a new machine has
    them in minutes: each Model's files are copied from the bucket to the machine the first time a Job needs them.

    rented.json (setup/rented_gcloud.sh writes it) names the "project", "zone", "instance", "machine_type",
    "image_family", "image_project", "disk_gb", "bucket" and "max_hours": Google Cloud itself deletes the machine after
    that many hours whatever happens, and the machine turns itself off when nothing has been connected for 30 minutes
    (setup/rented_boot.sh, which it runs as it starts)."""
    wait_up = 1500  # a new machine installs its drivers and unpacks ComfyUI before it answers; the first one ever builds it
    NONE_FREE = ("STOCKOUT", "does not have enough resources", "Quota", "QUOTA")  # what Google Cloud says when a zone will not give one
    made_in = None  # the zone this machine was made in, when it is not the first of zones()

    @property
    def zone(self):
        return self.made_in or self.cfg["zone"]

    def zones(self):
        """The zones this machine may be made in, in order: the one rented.json names, then the others it lists
        ("zones"). On the first night one zone had no A100 free for half an hour at a time, and Jobs failed for want of
        a machine while other regions had their whole allowance unused. A machine outside the bucket's region pays
        Google Cloud to copy its Models across, a dollar or so each time it starts, so its own zone is asked first."""
        return [self.cfg["zone"]] + [z for z in self.cfg.get("zones") or [] if z != self.cfg["zone"]]

    def tool(self, *words, timeout=180, fine=()):
        """Run the Creator's own gcloud, under his sign-in. fine: what Google Cloud may say that is not a fault."""
        tool = self.cfg.get("gcloud") or shutil.which("gcloud") or str(Path.home() / "google-cloud-sdk" / "bin" / "gcloud")
        done = subprocess.run([tool, *words, "--project", self.cfg["project"], "--quiet"], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
        if done.returncode:
            if any(f in done.stderr for f in fine):
                return None
            raise RuntimeError("Google Cloud said: " + (done.stderr.strip().splitlines() or ["nothing"])[-1])
        return done.stdout

    def instances(self, verb, *words, **how):
        return self.tool("compute", "instances", verb, self.cfg["instance"] + self.tag, "--zone", self.zone, *words, **how)

    def seen(self):
        out = self.instances("describe", "--format=json", fine=("was not found",))
        return json.loads(out) if out else None

    def power(self):
        """ "off" when there is no machine, "on" when it runs, "spent" when it turned itself off and waits to be deleted."""
        seen = self.seen()
        if seen is None:
            return "off"
        return {"RUNNING": "on", "TERMINATED": "spent", "STOPPED": "spent", "SUSPENDED": "spent"}.get(seen.get("status"), "between")

    def turn_on(self):
        """Create the machine. One that turned itself off is deleted first, so every start is a new machine."""
        self.ip = None
        state = self.power()
        if state == "spent":
            self.turn_off()
        if state not in ("off", "spent"):
            return
        c = self.cfg
        KEEP_DIR.mkdir(parents=True, exist_ok=True)
        (KEEP_DIR / ("known_hosts" + self.tag)).unlink(missing_ok=True)  # a new machine has a new host key
        keys = KEEP_DIR / "ssh-keys.txt"
        keys.write_text(f"{c.get('user') or 'backlot'}:{Path(str(c['key']) + '.pub').read_text().strip()}\n")
        refused = None
        for zone in self.zones():  # the next zone when this one has none free
            self.made_in = zone
            try:
                self.instances("create", "--machine-type", c["machine_type"], "--image-family", c["image_family"],
                               "--image-project", c["image_project"], "--boot-disk-size", f"{int(c['disk_gb'])}GB",
                               "--boot-disk-type", "pd-ssd", "--maintenance-policy", "TERMINATE", "--scopes", "storage-rw",
                               "--metadata", f"install-nvidia-driver=True,backlot-bucket={c['bucket']}",
                               "--metadata-from-file", f"startup-script={BOOT_SCRIPT},ssh-keys={keys}",
                               "--max-run-duration", f"{int(c.get('max_hours') or 8)}h", "--instance-termination-action", "DELETE",
                               "--labels", "purpose=backlot-comfyui,temporary=true", timeout=600)
                return
            except RuntimeError as e:
                if not any(w in str(e) for w in self.NONE_FREE):
                    raise
                refused = e
        self.made_in = None
        raise refused

    def turn_off(self):
        """Delete the machine and its disk. Nothing is kept of it."""
        self.ip = None
        self.instances("delete", "--delete-disks", "all", fine=("was not found",), timeout=600)

    def sweep(self, keep_first=False):
        """Remove every machine of Backlot's that is found, wherever it was made, in one look: what is left over when
        Backlot starts. keep_first: all but the first machine, which Backlot was restarted with."""
        out = self.tool("compute", "instances", "list", "--filter", "labels.purpose=backlot-comfyui",
                        "--format", "value(name,zone.basename())") or ""
        for line in out.splitlines():
            name, _, zone = line.partition("\t")
            if name.startswith(self.cfg["instance"]) and zone and not (keep_first and name == self.cfg["instance"]):
                self.tool("compute", "instances", "delete", name, "--zone", zone, "--delete-disks", "all", fine=("was not found",), timeout=600)

    def clear(self):
        """Remove a machine found left over when Backlot starts, in whichever zone it was made."""
        for zone in self.zones():
            self.made_in = zone
            self.turn_off()
        self.made_in = None

    def address(self):
        if not getattr(self, "ip", None):
            nets = (self.seen() or {}).get("networkInterfaces") or [{}]
            self.ip = ((nets[0].get("accessConfigs") or [{}])[0]).get("natIP")
            if not self.ip:
                raise RuntimeError("the machine has no public address yet")
        return self.ip

    def far(self, *words, timeout=60):
        """Run one command on the machine, over SSH."""
        done = subprocess.run([*self.ssh(), shlex.join(words)], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        if done.returncode:
            raise RuntimeError("the rented machine said: " + (done.stderr.strip().splitlines() or ["nothing"])[-1])
        return done.stdout

    def stock(self):
        """The model files in the bucket, by ComfyUI model folder: what any machine made from it can have."""
        out = self.tool("storage", "ls", f"gs://{self.cfg['bucket']}/models/**", fine=("matched no objects",)) or ""
        has = {}
        for line in out.split():
            folder, _, name = line.partition("/models/")[2].partition("/")
            if name:
                has.setdefault(folder, []).append(name)
        return has

    def bring(self, files):
        """Copy these model files (folder/name) from the bucket to the machine; the ones already there are skipped."""
        self.far("sudo", "-n", "/opt/backlot/bring", *files, timeout=3600)

    def wipe(self):
        self.far("sudo", "-n", "find", "/opt/backlot/made", "-type", "f", "-delete", timeout=30)


ADAPTERS = {"gcloud": GoogleCloud}  # a provider's name in rented.json -> its Machine

_lock = threading.RLock()  # the state below
_joining = threading.Lock()  # one connect or turning off at a time; either can take minutes, so never under _lock
_state = {"place": MAC, "since": None, "has": None, "nodes": None, "error": None, "last": None, "zone": None, "tried_off": None}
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
        _seats.clear()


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
                if _state["since"] and _state.get("zone"):  # the machine Backlot was restarted with, where it was made
                    _made["machine"].made_in = _state["zone"]
        return _made["machine"]


# ---------------------------------------------------------------- where one Job runs
# The switch says where a Job runs that does not say itself. A Job may say ("place" in its settings: "mac" or
# "rented"), so a long piece of work can go to the rented machine while everything else stays on this Mac. Work for the
# rented machine has a lane of its own in the queue (jobs.worker): one Job at a time there, beside one at a time here.
_asked = contextvars.ContextVar("place", default=None)  # the place of the Job being queued or run on this thread
_left = {"soon": False}  # the switch was just turned back to this Mac: the machine goes after two minutes, not fifteen
busy = lambda: False  # whether a Job for the rented machine is waiting or running (the Kernel says: it has the queue)


def far(n=0):
    """The rented machine's ComfyUI as Backlot calls it (n: a further machine's), or None when no machine is set up."""
    if machine() is None:
        return None
    return seat(n).engine if n else _made["engine"]


def switched():
    """What the switch says: where a Job runs that does not say itself."""
    return _state["place"]


def current():
    """Where the work of the Job at hand runs: its own place while one is being queued or run (at), else the switch."""
    return _asked.get() or _state["place"]


@contextlib.contextmanager
def at(place, n=0):
    """Queue or run what is inside for this place, whatever the switch says. n: on which of the rented machines."""
    mark, which = _asked.set(place if place in (MAC, RENTED) else None), _seat.set(n if place == RENTED else 0)
    try:
        yield
    finally:
        _asked.reset(mark)
        _seat.reset(which)


def far_work(kind, params=None):
    """Whether everything a Job of this kind loads is ComfyUI's, so that it can run on the rented machine."""
    keys = models.loads(kind, params or {})
    return bool(keys) and all(k in FAR_KEYS for k in keys)


def lane(job):
    """The lane a Job runs in: "rented" when it asked for the rented machine, or said nothing while the switch is
    there, and ComfyUI does all of its work; else "mac"."""
    p = job.get("params") or {}
    place = p.get("place") if p.get("place") in (MAC, RENTED) else switched()
    return RENTED if place == RENTED and far_work(job["type"], p) else MAC


def check(kind, params):
    """Refuse, as a Job is queued, a place it cannot run at (HTTP 400, a plain sentence)."""
    place = (params or {}).get("place")
    if place in (None, ""):
        return
    if place not in (MAC, RENTED):
        raise Refused(400, 'A place is "mac" or "rented".')
    if place == RENTED and machine() is None:
        raise Refused(400, ASKED_NOT_SET_UP)
    if place == RENTED and not far_work(kind, params):
        raise Refused(400, MAC_ONLY)
    if place == RENTED:
        restock(kind, params)


_looked = {"at": 0.0}


def restock(kind, params):
    """Ask again what the machines can have when a Job for them needs a Model or a LoRA they were not seen to have: files put
    where they are kept (the bucket) while a machine is on were not known until it had been turned off and on again.
    At most once a minute."""
    with at(RENTED):
        lora = (params or {}).get("lora")
        unseen = models.missing(kind, params or {}) is not None or (lora and lora not in (_state["has"] or {}).get("loras", []))
        if _state["has"] is None or not unseen or time.time() - _looked["at"] < 60:
            return
    _looked["at"] = time.time()
    try:
        stock = machine().stock()
    except Exception:
        return
    if stock is not None:
        with _lock:
            _state["has"] = stock
            _save()


def look_again(kind, params):
    """For models.require: when a Job for the rented machine needs a Model it was not seen to have, ask again what the
    machines can have (restock). Says whether it asked, so the caller looks once more."""
    if lane({"type": kind, "params": params or {}}) != RENTED:
        return False
    before = _looked["at"]
    restock(kind, params)
    return _looked["at"] != before


def has(kind, params=None):
    """Whether the rented machine has what a Job of this kind with these settings loads, as far as is known."""
    with at(RENTED):
        return models.missing(kind, params or {}) is None


def placed(kind, params):
    """The place a Job of this kind with these settings will run at, to queue it for (at)."""
    return at(lane({"type": kind, "params": params or {}}))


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
    _left["soon"] = to == MAC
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
            started = m.connect(far, on_stage)
        except Exception as e:
            raise RuntimeError(f"{UNREACHED} ({e})") from e
        touch()
        seen = look(far) if started or _state["has"] is None or not _state["since"] else {}
        with _lock:
            if started or not _state["since"]:
                _state["since"] = time.time()
            _state.update(seen, error=None, zone=getattr(m, "made_in", None))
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
    stock = far.machine.stock()  # kept elsewhere for a machine that is made new each time
    return {"has": stock if stock is not None else {f: [str(n) for n in ask(f"/models/{f}", [])] for f in folders},
            "nodes": [addon for addon, node in ADDON_NODES.items() if node in ask(f"/object_info/{node}", {})]}


def engine(job, on_stage=None):
    """The ComfyUI this Job's work goes to: None for this Mac's own, or the rented machine's, started and connected.
    A Model the machine does not have fails the Job here, by name, before anything is sent."""
    if current() != RENTED:
        return None
    if machine() is None:
        raise RuntimeError(NOT_SET_UP.replace(", so work runs on this Mac", "") + " Switch back to this Mac.")
    _left["soon"] = False  # a Job is using it
    s = seat(_seat.get()) if _seat.get() else None  # a further machine: already started for this Job's lane (ready)
    far = _join(s, on_stage) if s else _connect(on_stage)
    key = models.missing(job["type"], job.get("params"))
    if key and key in FAR_KEYS:
        name = models.MODELS[key]["name"] if key in models.MODELS else key
        raise RuntimeError(f"The rented machine does not have {name}. Put its files there, or switch back to this Mac.")
    files = needed(job)
    if files:
        with (s.joining if s else _joining):  # the machine is in use while they are copied: tick() leaves it alone
            if on_stage:
                on_stage("Getting the Model onto the rented machine")
            try:
                far.machine.bring(files)
            except Exception as e:
                raise RuntimeError(f"{UNREACHED} ({e})") from e
            far.touch()
    return far


# ---------------------------------------------------------------- more machines than one
# A long piece of work is many Jobs that do not wait on each other (a Film's clips), and a second machine makes them in
# half the time for the same money: each is paid for half as long. So the rented lane has seats: the first machine,
# which all of the above is about, and further ones like it, each with a worker of its own in the queue (jobs.worker).
# A further machine is started only while it shortens the wait by more than the time it takes to start (wanted), is
# given a Job only once it answers (ready), and is deleted two minutes after its last Job. One that Google Cloud will
# not give (none free, or over the allowance) is left alone for a while; the others carry on.
MAX_MACHINES = 8  # the most at once, unless rented.json says ("max_machines"); 1 is the one machine of before
START_SECONDS = 300  # what a new machine takes before its first Job, as measured on the first night
RETRY_SECONDS = 300  # how long a seat that could not get a machine waits before it asks again
FAR_SPEED = 5  # how much faster the rented machine made a clip than this Mac's starting guess, the first night
waiting = lambda: 0.0  # seconds of work for the rented machines, waiting or running (the Kernel says: it has the queue)
coming = []  # each: seconds of work for the rented machines that is known but not queued yet (a Film's later steps)
_seat = contextvars.ContextVar("seat", default=0)  # which rented machine the Job on this thread runs on
_seats = {}  # n -> Seat, for the further machines
_swept = threading.Event()  # what was left over from before has been removed (start_watch); until then no seat starts
_swept.set()
_spent = {"hours": 0.0, "cost": 0.0}  # what further machines that are gone again cost, since Backlot started


class Seat:
    """A further rented machine: when it came on, when it was last used, and why it is not on if it could not be."""

    def __init__(self, n, machine):
        self.n, self.machine, self.engine = n, machine, None
        self.since, self.used, self.error, self.wait_until = None, time.time(), None, 0.0
        self.joining = threading.Lock()  # one connect, copy of files or turning off at a time
        self.engine = Far(machine, self)


def limit():
    """The most rented machines at once."""
    m = machine()
    if m is None:
        return 0
    try:
        return max(1, int(m.cfg.get("max_machines") or MAX_MACHINES))
    except (TypeError, ValueError):
        return MAX_MACHINES


def seat(n):
    """The nth further machine (1, 2, ...), made the first time it is asked for."""
    with _lock:
        if n not in _seats:
            _seats[n] = Seat(n, machine().another(n))
        return _seats[n]


def wanted(seconds=None):
    """How many machines the waiting work is worth: one more is added only while it shortens the wait by more than the
    time it takes to start. With k machines the work takes seconds / k, so the next one saves seconds / (k (k + 1))."""
    seconds, k, most = waiting() + sum(more() for more in coming) if seconds is None else seconds, 1, limit()
    while k < most and seconds / (k * (k + 1)) > START_SECONDS:
        k += 1
    return min(k, most) if most else 0


def _join(s, on_stage=None):
    """Start and connect a further machine, and learn what the machines have if no machine has said yet."""
    with s.joining:
        s.used = time.time()
        try:
            started = s.machine.connect(s.engine, on_stage)
        except Exception as e:
            raise RuntimeError(f"{UNREACHED} ({e})") from e
        if started or not s.since:
            s.since = time.time()
        s.used, s.error = time.time(), None
        if _state["has"] is None:
            seen = look(s.engine)
            with _lock:
                _state.update(seen)
    return s.engine


def ready(lane, n):
    """Whether the queue's worker for this seat may take a Job now. The first machine always may: it is started by its
    first Job, and a Job that cannot reach it fails and says so. A further one may once it is on and answering, and is
    started here, which takes minutes, when the waiting work is worth it. Nothing of a Job is lost if it does not come."""
    if n == 0 or lane != RENTED:
        return True
    if machine() is None or n >= limit() or not _swept.is_set():
        return False
    s = seat(n)
    if s.since and s.machine.connected():
        return True
    if s.since:  # it stopped answering between Jobs
        _stop(s)
    if time.time() < s.wait_until or wanted() <= n:
        return False
    try:
        _join(s)
    except Exception as e:
        s.error, s.wait_until = str(e), time.time() + RETRY_SECONDS
        try:  # whatever part of it was made is removed
            s.machine.close()
            s.machine.turn_off()
        except Exception:
            pass
        return False
    return True


def _stop(s):
    """Close a further machine's tunnel and turn it off; what it cost is added to what such machines have cost."""
    with s.joining:
        s.machine.close()
        s.machine.turn_off()
        if s.since:
            hours = max(0.0, time.time() - s.since) / 3600
            _spent["hours"] += hours
            _spent["cost"] += hours * s.machine.rate
        s.since = None


def tick_seats(now=None):
    """Turn off each further machine nothing has called for two minutes; how many were turned off."""
    gone = 0
    for s in list(_seats.values()):
        if s.since and not s.joining.locked() and (now or time.time()) - s.used >= LEAVE_SECONDS:
            try:
                _stop(s)
                gone += 1
            except Exception as e:
                s.error = f"A rented machine could not be turned off: {e}. Turn it off at the provider."
    return gone


def needed(job):
    """The model files this Job's work loads, as folder/name, for a machine that is handed them Job by Job: its
    Model's own, the Model that reads pictures for it, and for an image what holds it to reference pictures."""
    has, p = _state["has"] or {}, job.get("params") or {}
    keys = [k for k in models.loads(job["type"], p) if k in FAR_KEYS]
    pairs = [(f, name) for k in keys for kind, name in models.FILES.get(k, []) for f in comfyui.MODEL_FOLDERS[kind]]
    if any(models.MODELS.get(k, {}).get("kind") == "image" for k in keys):
        reader = models.reader_for(p.get("model")) if models.known("image", p.get("model") or models.DEFAULT["image"]) else None
        pairs += [(f, name) for kind, name in models.FILES.get(reader or "", []) for f in comfyui.MODEL_FOLDERS[kind]]
        pairs += [*LIKENESS_FILES, ("loras", models.KREA2_EDIT_LORA)]
    if p.get("lora"):  # the one LoRA the request named (lora.py); a motion transfer's is a pair of files (animate.py)
        pairs += [("loras", n) for n in ([p["lora"] + end for end in WAN_LORA_ENDS] if job["type"] == "animate" else [p["lora"]])]
    if p.get("pose"):  # the pose LoRA and the model that finds the skeleton (pose.py)
        pairs += [("loras", models.POSE_LORA), ("checkpoints", models.POSE_READER)]
    return list(dict.fromkeys(f"{f}/{name}" for f, name in pairs if name in has.get(f, [])))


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

def _booked(m, until):
    """Write down a run that has ended (the caller holds _lock): how long the machine was on and what that cost. One
    Backlot could not turn off at first was on until it turned itself off, at the latest SELF_OFF_SECONDS after that
    first try, however much later Backlot got through: on 2026-12-30 a machine that had turned itself off after 2 h 15
    was booked as 10 hours and $38, to the minute Google took Backlot's sign-in again. The notice goes with it."""
    if _state["since"]:
        if _state["tried_off"]:
            until = min(until, _state["tried_off"] + SELF_OFF_SECONDS)
        hours = max(0.0, until - _state["since"]) / 3600
        _state["last"] = {"hours": round(hours, 2), "cost": round(hours * m.rate, 2)}
    if str(_state["error"] or "").startswith(NOT_OFF):
        _state["error"] = None
    _state.update(since=None, has=None, nodes=None, tried_off=None)
    _save()


def tell(words):
    """Say something to the Creator at once, as a notification on this Mac: for what costs money if it is missed.
    Never in test mode, and never a reason for anything to fail."""
    if TEST_MODE:
        return
    try:
        subprocess.run(["osascript", "-e", f'display notification {json.dumps(words)} with title "Backlot"'], capture_output=True, timeout=10)
    except Exception:
        pass


def stop_machine():
    """Close the tunnel and turn the machine off. What it cost this time is kept for status()."""
    m = machine()
    if m is None:
        return
    with _joining:
        m.close()
        m.turn_off()
        with _lock:
            _booked(m, time.time())


def forget_gone():
    """Stop saying the machine is on when it no longer exists; True when that was so."""
    m = machine()
    if m is None or not _state["since"] or _joining.locked() or m.power() != "off":
        return False
    with _lock:
        _booked(m, _used["at"])
    return True


def tick(now=None):
    """Turn the machine off when nobody has called it for long enough: its idle minutes, or two minutes once the
    switch has just been turned back to this Mac. A Job in the far ComfyUI calls it every few seconds, so one in
    progress is never idle, and it is never turned off while a Job for it is waiting or running."""
    m = machine()
    if m is None or not _state["since"] or _joining.locked() or busy():
        return False
    idle = (now or time.time()) - _used["at"]
    if idle < (LEAVE_SECONDS if switched() == MAC and _left["soon"] else m.idle_minutes * 60):
        return False
    try:
        stop_machine()
    except Exception as e:  # tried again at every look; the Creator is told the first time, not left to find a notice on the page
        first = not _state["tried_off"]
        with _lock:
            _state["tried_off"] = _state["tried_off"] or time.time()
            _state["error"] = f"{NOT_OFF}: {e}. Turn it off at the provider."
            _save()
        if first:
            tell("The rented machine could not be turned off. It turns itself off within 35 minutes; look at the provider to be sure.")
        return False
    return True


def start_watch(every=20):
    _swept.clear()

    def loop():
        try:  # a machine left over from before (it turned itself off, or Backlot stopped badly) is removed
            m = machine()
            if m is not None and not _state["since"] and hasattr(m, "clear"):
                m.clear()
        except Exception:
            pass
        try:  # and the other way round: Backlot was stopped while the machine was being deleted, and still says it is
            # on. On the first night it ran, the page went on counting minutes and dollars for a machine that was gone
            forget_gone()
        except Exception:
            pass
        try:  # further machines left over from before. No further machine is started until this is done: the look
            # used to go seat by seat and zone by zone, minutes long, and deleted a machine a seat had just been given
            m = machine()
            if m is not None and hasattr(m, "sweep"):
                m.sweep(keep_first=bool(_state["since"]))
        except Exception:
            pass
        finally:
            _swept.set()
        while True:
            time.sleep(every)
            for step in (tick, tick_seats):
                try:
                    step()
                except Exception:
                    pass
    threading.Thread(target=loop, daemon=True).start()


_kept = {"on": False}


def leave(keep=False):
    """Backlot is stopping: turn off a machine that is on, so it does not run on with nobody to stop it. keep: Backlot
    is restarted, so the first machine stays on for the Backlot that starts next, which finds it by what is kept in
    place.json: every restart used to cost a new machine its five minutes to start and to copy its Models again. If
    that Backlot never comes, the machine turns itself off after thirty minutes with nothing connected, and Google
    Cloud deletes it after its longest run whatever happens. The further machines are always turned off."""
    m = _made["machine"]
    if m is None or _kept["on"]:
        return
    _kept["on"] = keep
    for s in list(_seats.values()):
        try:
            if s.since or s.joining.locked():
                s.machine.close()
                s.machine.turn_off()
        except Exception:
            pass
    try:
        if _state["since"] and not keep:
            stop_machine()
        else:
            m.close()
    except Exception:
        pass


def status():
    """Where work runs, and the rented machine as far as Backlot knows it: on since when, and what that has cost."""
    m = machine()
    out = {"place": switched(), "set_up": m is not None, "stays_here": STAYS_HERE, "machine": None}
    if m is not None:
        on = bool(_state["since"])
        hours = (time.time() - _state["since"]) / 3600 if on else 0.0
        out["machine"] = {"on": on, "starting": _joining.locked() and not on, "since": _state["since"], "minutes_on": round(hours * 60), "rate": m.rate,
                          "cost": round(hours * m.rate, 2), "idle_minutes": m.idle_minutes,
                          "last": _state["last"], "error": _state["error"]}
        more = [s for s in list(_seats.values()) if s.since]
        cost = sum((time.time() - s.since) / 3600 * s.machine.rate for s in more)
        # the further machines: how many are on beside the first, what they cost so far, and what the ones gone again cost
        out["more"] = {"limit": limit(), "on": len(more), "starting": sum(s.joining.locked() and not s.since for s in list(_seats.values())),
                       "cost": round(cost, 2), "spent": round(_spent["cost"], 2),
                       "errors": sorted({s.error for s in list(_seats.values()) if s.error and not s.since})}
    return out


_load()
if not TEST_MODE:
    atexit.register(leave)
