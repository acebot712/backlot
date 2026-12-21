"""The tools Backlot needs to run, installed inside Backlot's own folder: uv, ffmpeg and ffprobe, Backlot's Python
environment, headless ComfyUI with its own environment, and the LTX runner with its environment.

check_tools() looks at what is already there and returns one ToolCheck per step (what, where, why, how to tell it
is done, and whether it is). install_tools() performs the steps that are not done yet, in order, and stops at the
first failure with a plain message and a suggested fix (SetupFailed). Running it again only fills in what is missing.

Everything lands in <Backlot>/tools (uv, ffmpeg, Python builds, uv's download cache, logs) and in Backlot's own .venv,
except ComfyUI and the LTX runner, which go wherever config.json's comfyui, comfyui_python and ltx_runner point
(by default also under tools/). No Homebrew, no system Python, no git and no administrator rights: every download is
a pinned release checked against its published or recorded SHA-256, and Python itself comes from uv's managed builds.

Downloading and running commands go through two injectable functions so tests can replace them:
  fetch(url, dest)                  write the bytes at url to dest
  run(cmd, cwd, env) -> (code, out) run a command, return its exit code and combined output
"""
import hashlib
import os
import shutil
import stat
import subprocess
import tarfile
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Artifact:
    name: str
    version: str
    url: str
    sha256: str
    size: int      # bytes, as published
    source: str    # where the checksum comes from


UV_PIN = HERE / "uv.pin"


def read_pin(path):
    """The key=value lines of a pin file (install.sh reads the same file before any Python exists)."""
    lines = (line.strip() for line in Path(path).read_text().splitlines())
    return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


# uv and the Python of Backlot's own environment: named in setup/uv.pin, shared with install.sh and bin/backlot so the
# pin lives in one place.
_uv = read_pin(UV_PIN)
UV = Artifact("uv", _uv["version"], _uv["url"], _uv["sha256"], int(_uv["size"]), "published with the GitHub release")
BACKLOT_PYTHON = _uv["python"]
# ffmpeg and ffprobe: static macOS arm64 builds from Martin Riedl's FFmpeg build server (ffmpeg.martin-riedl.de).
# ffmpeg.org's macOS link (evermeet.cx) is Intel only. Checksums: the build server's .sha256 files.
_FF = "https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1"
FFMPEG = Artifact("ffmpeg", "9.1", f"{_FF}/ffmpeg.zip",
                  "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1", 28623086, "published by the build server")
FFPROBE = Artifact("ffprobe", "9.1", f"{_FF}/ffprobe.zip",
                   "6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd", 28541295, "published by the build server")
# ComfyUI v0.49.3 (the release Comfy Desktop runs on the dev Mac), as GitHub's source archive of that exact commit.
# Checksum: recorded here from two separate downloads (GitHub does not publish one for source archives).
COMFYUI_COMMIT = "a75193d3fb7218b5bc53d8be6f2542a6cbcc5def"
COMFYUI = Artifact("ComfyUI", "0.49.3", f"https://github.com/Comfy-Org/ComfyUI/archive/{COMFYUI_COMMIT}.tar.gz",
                   "84b3aeda4c7f8bc78dea725fb709115dcfa8891b6479e270db13988a40f12b45", 13219266, "recorded at pin time")
COMFYUI_PYTHON = "3.13"
COMFYUI_CONSTRAINTS = HERE / "comfyui-constraints.txt"
# ltx-2-mlx 0.18.0 (github.com/dgrauet/ltx-2-mlx, MIT): the commit the dev Mac renders with. Its uv.lock pins every
# dependency and its .python-version asks for 3.11.
LTX_COMMIT = "fb838fbdde30b8f93b6bdf27099528946181c524"
LTX = Artifact("ltx-2-mlx", "0.18.0", f"https://github.com/dgrauet/ltx-2-mlx/archive/{LTX_COMMIT}.tar.gz",
               "0dabc8dd1c78ec61aa61a424cab2fcb160f368cede523193b337c6aea8c188c5", 6320487, "recorded at pin time")
LTX_PYTHON = "3.11"  # what the runner's .python-version asks for and the dev Mac renders with; passed explicitly because
                     # uv with UV_NO_CONFIG picked 3.13 in the real test run

MB, GB = 10 ** 6, 10 ** 9


def tools_dir(app_dir):
    return Path(app_dir) / "tools"


def uv_path(app_dir):
    return tools_dir(app_dir) / "bin" / "uv"


def uv_env(app_dir, base=None):
    """The environment every uv command runs with: uv's cache, its Python builds and any links it makes stay in tools/,
    only uv's own managed Python is used (never a system Python), and no user or system uv config is read."""
    t = tools_dir(app_dir)
    env = dict(os.environ if base is None else base)
    for k in [k for k in env if k.startswith("UV_") or k in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH")]:
        del env[k]
    env.update({
        "UV_CACHE_DIR": str(t / "cache" / "uv"),
        "UV_PYTHON_INSTALL_DIR": str(t / "python"),
        "UV_PYTHON_BIN_DIR": str(t / "python" / "bin"),
        "UV_TOOL_DIR": str(t / "uv-tools"),
        "UV_TOOL_BIN_DIR": str(t / "uv-tools" / "bin"),
        "UV_PYTHON_PREFERENCE": "only-managed",
        "UV_PYTHON_DOWNLOADS": "automatic",
        "UV_NO_CONFIG": "1",
        "UV_NO_PROGRESS": "1",
        "PATH": f"{t / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin",
    })
    return env


def _site_packages(venv):
    return sorted(Path(venv).glob("lib/python3*/site-packages"))


def _venv_has(venv, package_dir):
    return any((sp / package_dir).exists() for sp in _site_packages(venv))


@dataclass
class ToolCheck:
    id: str
    what: str
    where: Path
    why: str
    check: str                 # how setup tells this step is already done
    done: bool
    download_bytes: int        # roughly what this step downloads when it runs
    disk_bytes: int            # roughly what it adds on disk, download cache included
    artifacts: tuple = ()
    extra: dict = field(default_factory=dict)

    def to_dict(self):
        return {"id": self.id, "what": self.what, "where": str(self.where), "why": self.why, "check": self.check,
                "done": self.done, "download_bytes": 0 if self.done else self.download_bytes,
                "disk_bytes": 0 if self.done else self.disk_bytes,
                "sources": [{"name": a.name, "version": a.version, "url": a.url, "sha256": a.sha256} for a in self.artifacts]}


def check_tools(app_dir, locations):
    """One ToolCheck per install step, in the order they run. Reads only."""
    app = Path(app_dir)
    t = tools_dir(app)
    bin_ = t / "bin"
    comfy = Path(locations["comfyui"])
    comfy_py = Path(locations["comfyui_python"])
    comfy_venv = comfy_py.parent.parent
    ltx = Path(locations["ltx_runner"])
    steps = [
        ToolCheck("uv", f"uv {UV.version}", bin_ / "uv",
                  "makes Backlot's Python environments and fetches their Python, without Homebrew or a system Python",
                  "tools/bin/uv exists", (bin_ / "uv").is_file(), UV.size, 45 * MB, (UV,)),
        ToolCheck("ffmpeg", f"ffmpeg and ffprobe {FFMPEG.version} (static builds)", bin_,
                  "joins Shots into Scenes, reads video lengths and makes the test-mode stand-ins",
                  "tools/bin/ffmpeg and tools/bin/ffprobe exist", (bin_ / "ffmpeg").is_file() and (bin_ / "ffprobe").is_file(),
                  FFMPEG.size + FFPROBE.size, 230 * MB, (FFMPEG, FFPROBE)),
        ToolCheck("backlot-env", f"Backlot's Python environment (Python {BACKLOT_PYTHON})", app / ".venv",
                  "runs Backlot's server and the backlot command",
                  ".venv/bin/python exists and has fastapi and uvicorn",
                  (app / ".venv" / "bin" / "python").exists() and _venv_has(app / ".venv", "fastapi")
                  and _venv_has(app / ".venv", "uvicorn"), 45 * MB, 200 * MB),
        ToolCheck("comfyui", f"ComfyUI {COMFYUI.version} (code)", comfy,
                  "renders images headless on a local port; no Comfy Desktop app needed",
                  "main.py exists in the ComfyUI folder", (comfy / "main.py").is_file(), COMFYUI.size, 60 * MB, (COMFYUI,)),
        ToolCheck("comfyui-env", f"ComfyUI's Python environment (Python {COMFYUI_PYTHON}, torch)", comfy_venv,
                  "the Python ComfyUI runs with (config key comfyui_python)",
                  "comfyui_python exists and its environment has torch",
                  comfy_py.exists() and _venv_has(comfy_venv, "torch"), 1200 * MB, int(3.2 * GB),
                  extra={"python": comfy_py}),
        ToolCheck("ltx", f"LTX runner (ltx-2-mlx {LTX.version}, code)", ltx,
                  "renders video with LTX-2.5 on MLX; its environment also runs the Director planner",
                  "pyproject.toml and uv.lock exist in the runner folder",
                  (ltx / "pyproject.toml").is_file() and (ltx / "uv.lock").is_file(), LTX.size, 40 * MB, (LTX,)),
        ToolCheck("ltx-env", f"LTX runner's Python environment (Python {LTX_PYTHON}, MLX)", ltx / ".venv",
                  "the environment `uv run ltx-2-mlx` and the planner use",
                  ".venv/bin/ltx-2-mlx exists and the environment has mlx_lm",
                  (ltx / ".venv" / "bin" / "ltx-2-mlx").exists() and _venv_has(ltx / ".venv", "mlx_lm"),
                  250 * MB, 900 * MB),
    ]
    return steps


class SetupFailed(Exception):
    """A step that could not finish: what went wrong, in plain words, and what to try."""

    def __init__(self, step, message, fix):
        super().__init__(f"{message} {fix}")
        self.step, self.message, self.fix = step, message, fix


def default_fetch(url, dest, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "backlot-setup"})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f, 1024 * 1024)


def default_run(cmd, cwd, env):
    p = subprocess.run([str(c) for c in cmd], cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True)
    return p.returncode, p.stdout


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class Installer:
    """Performs the tool steps. Everything it writes is under app_dir or at the config's ComfyUI and LTX locations."""

    def __init__(self, app_dir, locations, fetch=None, run=None, say=print, base_env=None):
        self.app = Path(app_dir)
        self.locations = locations
        self.fetch = fetch or default_fetch
        self.run_cmd = run or default_run
        self.say = say
        self.tools = tools_dir(self.app)
        self.env = uv_env(self.app, base_env)

    # downloads -------------------------------------------------------------------------------------------------
    def download(self, step, art):
        dl = self.tools / "downloads"
        dl.mkdir(parents=True, exist_ok=True)
        dest = dl / Path(art.url).name
        part = dest.with_name(dest.name + ".part")
        self.say(f"    downloading {art.name} {art.version} ({art.size / MB:.0f} MB)")
        try:
            self.fetch(art.url, part)
        except Exception as e:  # noqa: BLE001 (any network or disk error ends the same way)
            part.unlink(missing_ok=True)
            raise SetupFailed(step, f"Could not download {art.name} from {art.url} ({e}).",
                              "Check your internet connection and run setup again; finished steps are kept.") from e
        got = sha256(part)
        if got != art.sha256:
            part.unlink(missing_ok=True)
            raise SetupFailed(step, f"The {art.name} download did not match its checksum (expected {art.sha256[:12]}..., "
                                    f"got {got[:12]}...), so it was thrown away.",
                              "Run setup again. If it happens again, the file may have changed at its source: "
                              "report it at https://github.com/acebot712/backlot/issues.")
        part.replace(dest)
        return dest

    def _staging(self, name):
        s = self.tools / "staging" / name
        if s.exists():
            shutil.rmtree(s)
        s.mkdir(parents=True)
        return s

    def _finish_download(self, archive):
        archive.unlink(missing_ok=True)
        for d in (self.tools / "downloads", self.tools / "staging"):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()

    def _install_binary(self, step, archive, member, dest):
        """Take one executable out of a .zip or .tar.gz and put it at dest."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".new")
        try:
            if archive.name.endswith(".zip"):
                with zipfile.ZipFile(archive) as z:
                    name = next(n for n in z.namelist() if Path(n).name == member)
                    with z.open(name) as src, open(tmp, "wb") as out:
                        shutil.copyfileobj(src, out)
            else:
                with tarfile.open(archive) as t:
                    m = next(m for m in t.getmembers() if m.isfile() and Path(m.name).name == member)
                    with t.extractfile(m) as src, open(tmp, "wb") as out:
                        shutil.copyfileobj(src, out)
        except (StopIteration, OSError, zipfile.BadZipFile, tarfile.TarError) as e:
            tmp.unlink(missing_ok=True)
            raise SetupFailed(step, f"Could not unpack {member} from {archive.name} ({e or 'not in the archive'}).",
                              "Run setup again; if it fails the same way, report it.") from e
        tmp.chmod(tmp.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        tmp.replace(dest)

    def _install_source(self, step, archive, dest, config_key):
        """Unpack a GitHub source archive (one top folder) so its contents end up at dest."""
        dest = Path(dest)
        if dest.exists() and any(dest.iterdir()):
            raise SetupFailed(step, f"{dest} already exists and is not a complete {step.what}.",
                              f"Move that folder somewhere else and run setup again, or point {config_key} in config.json "
                              "at a working copy.")
        stage = self._staging(step.id)
        try:
            with tarfile.open(archive) as t:
                t.extractall(stage, filter="data")
        except (OSError, tarfile.TarError) as e:
            raise SetupFailed(step, f"Could not unpack {archive.name} ({e}).", "Run setup again; finished steps are kept.") from e
        tops = [p for p in stage.iterdir()]
        if len(tops) != 1 or not tops[0].is_dir():
            raise SetupFailed(step, f"{archive.name} does not look like a source archive.", "Report it; setup cannot continue.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            dest.rmdir()  # empty, checked above
        tops[0].replace(dest)
        shutil.rmtree(stage)

    # commands --------------------------------------------------------------------------------------------------
    def uv(self, step, args, cwd):
        cmd = [uv_path(self.app), *args]
        self.say(f"    uv {' '.join(str(a) for a in args)}")
        code, out = self.run_cmd(cmd, cwd, self.env)
        logs = self.tools / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        log = logs / f"{step.id}.log"
        log.write_text(f"$ {' '.join(str(c) for c in cmd)}\n(in {cwd})\n\n{out or ''}")
        if code != 0:
            tail = "\n".join((out or "").strip().splitlines()[-8:])
            raise SetupFailed(step, f"Setting up {step.what} failed (uv exited with {code}). Last lines:\n{tail}\n",
                              f"Check your internet connection and run setup again. The full output is in {log}.")
        return out

    # the steps -------------------------------------------------------------------------------------------------
    def do_uv(self, step):
        a = self.download(step, UV)
        self._install_binary(step, a, "uv", step.where)
        self._install_binary(step, a, "uvx", step.where.with_name("uvx"))
        self._finish_download(a)

    def do_ffmpeg(self, step):
        for art in (FFMPEG, FFPROBE):
            a = self.download(step, art)
            self._install_binary(step, a, art.name, step.where / art.name)
            self._finish_download(a)

    def do_backlot_env(self, step):
        self.uv(step, ["sync", "--frozen", "--no-dev", "--python", BACKLOT_PYTHON], self.app)

    def do_comfyui(self, step):
        a = self.download(step, COMFYUI)
        self._install_source(step, a, step.where, "comfyui")
        self._finish_download(a)

    def do_comfyui_env(self, step):
        comfy = Path(self.locations["comfyui"])
        req = comfy / "requirements.txt"
        if not req.is_file():
            raise SetupFailed(step, f"{req} is missing, so ComfyUI's environment cannot be made.",
                              "Point comfyui in config.json at a ComfyUI folder, or move that folder away and run setup again.")
        venv, py = step.where, step.extra["python"]
        if not py.exists():
            self.uv(step, ["venv", "--python", COMFYUI_PYTHON, venv], comfy)
        self.uv(step, ["pip", "install", "--python", py, "-r", req, "-c", COMFYUI_CONSTRAINTS], comfy)

    def do_ltx(self, step):
        a = self.download(step, LTX)
        self._install_source(step, a, step.where, "ltx_runner")
        self._finish_download(a)

    def do_ltx_env(self, step):
        self.uv(step, ["sync", "--frozen", "--python", LTX_PYTHON], Path(self.locations["ltx_runner"]))


def install_tools(app_dir, locations, fetch=None, run=None, say=print, base_env=None):
    """Install every tool step that is not done yet, in order. Returns the ids of the steps that ran.
    Raises SetupFailed at the first step that fails; the steps before it stay installed."""
    inst = Installer(app_dir, locations, fetch=fetch, run=run, say=say, base_env=base_env)
    ran = []
    for step in check_tools(app_dir, locations):
        if step.done:
            say(f"  {step.what}: already installed")
            continue
        say(f"  {step.what}: installing into {step.where}")
        getattr(inst, "do_" + step.id.replace("-", "_"))(step)
        again = next(s for s in check_tools(app_dir, locations) if s.id == step.id)
        if not again.done:
            raise SetupFailed(step, f"{step.what} finished but is still not in place ({step.check} is not true).",
                              "Run setup again; if it fails the same way, report it.")
        ran.append(step.id)
    return ran
