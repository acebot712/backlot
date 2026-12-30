"""Backlot's own ComfyUI: run headless on a local port, started when an image is needed and stopped when Backlot quits.

Backlot never opens, quits or changes the Comfy Desktop app. It runs the ComfyUI code named by the config ("comfyui") with
the Python named by the config ("comfyui_python") on its own port ("comfyui_port", 8190 by default, so it never collides
with Comfy Desktop on 8188). Everything ComfyUI writes goes to a state folder Backlot owns: what it makes (fetched from
it over HTTP and saved by Backlot, see studio/comfy.py), uploads, temp files, settings and its database. Models are read from Backlot's model
storage ("models") through an extra model paths file that Backlot writes, as well as from ComfyUI's own models folder.
"""
import json
import os
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

# ComfyUI model kinds and the folders under Backlot's model storage that hold them (ComfyUI's own names, so a
# Hugging Face repo in ComfyUI layout downloads straight into place). The first folder of each kind is the default.
MODEL_FOLDERS = {
    "diffusion_models": ["diffusion_models", "unet"],
    "text_encoders": ["text_encoders", "clip"],
    "vae": ["vae"],
    "checkpoints": ["checkpoints"],
    "loras": ["loras"],
    "upscale_models": ["upscale_models"],
    "frame_interpolation": ["frame_interpolation"],
    "latent_upscale_models": ["latent_upscale_models"],
    "background_removal": ["background_removal"],
    "clip_vision": ["clip_vision"],
    "controlnet": ["controlnet"],
    "embeddings": ["embeddings"],
    "model_patches": ["model_patches"],
    "ipadapter": ["ipadapter"],
    "latentsync": ["latentsync"],  # lip sync's own two files: no ComfyUI node reads them (model_files.LIPSYNC_FILES)
}
# The ComfyUI add-ons Backlot lets load (every other custom node stays off), both for following reference pictures,
# which core ComfyUI has no node for: IP-Adapter for the SDXL image models, and the Krea 2 edit nodes that let a
# Krea 2 model (FinePorn) read pictures of a person and a place. Installed by setup/add_likeness.sh.
ADDONS = ["ComfyUI_IPAdapter_plus", "comfyui-krea2edit", "comfyui-krea2-ostris-edit"]


def extra_model_paths(models_dir):
    """The extra model paths file (ComfyUI's extra_model_paths.yaml format) that points ComfyUI at model storage."""
    lines = ["# Written by Backlot on every ComfyUI start; edit the config's \"models\" instead.", "backlot:",
             f"  base_path: {json.dumps(str(models_dir))}", "  is_default: true"]
    for kind, folders in MODEL_FOLDERS.items():
        lines.append(f"  {kind}: |")
        lines += [f"    {f}" for f in folders]
    return "\n".join(lines) + "\n"


class ComfyUI:
    """The ComfyUI Backlot uses: one headless process that Backlot starts and owns, or, when the config names an address
    ("comfyui_url"), one that someone else runs and Backlot only calls. enabled=False (test mode) never starts a process
    or calls ComfyUI."""

    def __init__(self, cfg, state_dir, enabled=True):
        self.code = Path(cfg["comfyui"])
        self.python = Path(cfg["comfyui_python"])
        self.port = int(cfg["comfyui_port"])
        self.models = Path(cfg["models"])
        self.state = Path(state_dir)
        self.enabled = enabled
        self.own = not cfg.get("comfyui_url")  # False: someone else runs it, at the address the config names
        self.url = cfg.get("comfyui_url") or f"http://127.0.0.1:{self.port}"
        self.ws_url = "ws" + self.url[len("http"):] + "/ws"  # http to ws, https to wss
        self.output = self.state / "output"  # where the process Backlot starts writes; what it made is fetched from it
        self.paths_file = self.state / "extra_model_paths.yaml"
        self.log_file = self.state / "comfyui.log"
        self.proc = None  # the process this Backlot started (None when it is not running or someone else started it)

    def command(self):
        """The command line that starts ComfyUI headless with every location set to Backlot's folders."""
        return [str(self.python), str(self.code / "main.py"),
                "--listen", "127.0.0.1", "--port", str(self.port),
                "--output-directory", str(self.output),
                "--input-directory", str(self.state / "input"),
                "--temp-directory", str(self.state / "temp"),
                "--user-directory", str(self.state / "user"),
                "--extra-model-paths-config", str(self.paths_file),
                "--disable-auto-launch", "--disable-all-custom-nodes",
                *self.addons()]

    def addons(self):
        """The command line words that let Backlot's own add-ons load, for those that are installed."""
        here = [a for a in ADDONS if (self.code / "custom_nodes" / a).is_dir()]
        return ["--whitelist-custom-nodes", *here] if here else []

    def call(self, path, body=None, timeout=30):
        if not self.enabled:
            raise RuntimeError("Test mode never calls ComfyUI.")
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
        return json.loads(raw) if raw else None

    def up(self):
        if not self.enabled:
            return False
        try:
            self.call("/system_stats", timeout=3)
            return True
        except Exception:
            return False

    def running(self):
        """True while the process this Backlot started is alive."""
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        """Start ComfyUI headless in the background and keep its handle. Does not wait for it to answer."""
        if not self.enabled:
            raise RuntimeError("Test mode never starts ComfyUI.")
        if not (self.code / "main.py").is_file():
            raise RuntimeError(f"ComfyUI is not installed at {self.code} (config \"comfyui\").")
        if not self.python.is_file():
            raise RuntimeError(f"ComfyUI's Python is missing at {self.python} (config \"comfyui_python\").")
        for d in ("input", "temp", "user", "output"):
            (self.state / d).mkdir(parents=True, exist_ok=True)
        self.paths_file.write_text(extra_model_paths(self.models))
        # no .pyc files written into the ComfyUI folder: it may belong to a Comfy Desktop install Backlot must not change
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
        with open(self.log_file, "ab") as log:
            self.proc = subprocess.Popen(self.command(), cwd=self.state, stdin=subprocess.DEVNULL, stdout=log,
                                         stderr=subprocess.STDOUT, env=env, start_new_session=True)

    def ensure(self, on_stage=None, timeout=180):
        """Make sure ComfyUI answers on its port, starting it if needed; raises with the log's tail if it does not come up."""
        if self.up():
            return
        if not self.own:
            raise RuntimeError(f"ComfyUI does not answer at {self.url} (config \"comfyui_url\"). Backlot does not start that one: "
                               "start it there, or empty the setting to use Backlot's own.")
        if not self.running():
            if on_stage:
                on_stage("Starting ComfyUI")
            self.start()
        end = time.time() + timeout
        while time.time() < end:
            if self.up():
                return
            if not self.running():
                raise RuntimeError("ComfyUI stopped while starting. " + self.log_tail())
            time.sleep(1)
        raise RuntimeError(f"ComfyUI did not answer on port {self.port} within {timeout} s. " + self.log_tail())

    def log_tail(self, lines=5):
        try:
            tail = self.log_file.read_text(errors="replace").strip().splitlines()[-lines:]
        except OSError:
            return ""
        return f"Last lines of {self.log_file}: " + " | ".join(tail)

    def stop(self, grace=10):
        """Stop ComfyUI only if this Backlot started it. Never touches a ComfyUI it did not start (such as Comfy Desktop)."""
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 5)):
                try:
                    os.killpg(proc.pid, sig)
                except ProcessLookupError:
                    break
                try:
                    proc.wait(timeout=wait)
                    break
                except subprocess.TimeoutExpired:
                    continue
