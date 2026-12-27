"""Backlot's locations: one config file (config.json in Backlot's folder) instead of paths written into the code.

Keys and what they point at:
  library        the Library and job list: jobs.json, elements.json and uploads/
  images         image outputs
  videos         video outputs
  models         model storage; can be any folder, for example on an external drive
  ltx_runner     the ltx-2-mlx checkout that renders video (its venv also runs the planner)
  ltx_model      the LTX video model folder
  planner_model  the planner LLM folder
  enhance_model  the LLM folder for Improve (the prompt rewrite); empty means the planner's model
  sound_runner   the MMAudio checkout that makes sound for a silent video (Add sound), with its own Python
  sound_model    the folder of MMAudio's files
  comfyui        the ComfyUI code (the folder with main.py) that Backlot runs headless for images
  comfyui_python the Python that runs it
  comfyui_port   the local port Backlot's ComfyUI listens on (8190, so it never collides with Comfy Desktop's 8188)
  comfyui_url    empty unless Backlot is to use a ComfyUI it does not start itself: that ComfyUI's address, such as
                 http://127.0.0.1:8191. Backlot then never starts or stops one, and comfyui_port is not used
Setup also keeps "profile" here (images or full: what the last install chose), which the server does not read.
Relative paths count from the folder that holds config.json; "~" is the Creator's home. ltx_model, planner_model,
sound_model and enhance_model are names inside "models" unless given as full paths, so moving model storage is one edit.

On first start without a config, the defaults under Backlot's folder are written in. A config from before a key existed
gets that key's default written in the same way; every key already there is read as it is.
"""
import json
import os
from pathlib import Path

from model_files import LTX_FOLDER, MMAUDIO_FOLDER, PLANNER_FOLDER

DEFAULTS = {
    "library": "library",
    "images": "library/images",
    "videos": "library/videos",
    "models": "models",
    "ltx_runner": "tools/ltx-2-mlx",
    "ltx_model": LTX_FOLDER,
    "planner_model": PLANNER_FOLDER,
    "enhance_model": "",
    "sound_runner": "tools/MMAudio",
    "sound_model": MMAUDIO_FOLDER,
    "comfyui": "tools/ComfyUI",
    "comfyui_python": "tools/ComfyUI/.venv/bin/python",
    "comfyui_port": 8190,
    "comfyui_url": "",
}
NUMBERS = ("comfyui_port",)  # keys that are not locations
WORDS = ("comfyui_url",)  # nor these: kept as written


def test_mode_and_port(env=None):
    """(test_mode, port) from the environment; reads only. STUDIO_TEST=1 is test mode, on STUDIO_TEST_PORT (default
    8766); otherwise the real server, on BACKLOT_PORT (default 8765)."""
    env = os.environ if env is None else env
    if env.get("STUDIO_TEST") == "1":
        return True, int(env.get("STUDIO_TEST_PORT") or 8766)
    return False, int(env.get("BACKLOT_PORT") or 8765)


def read(path):
    """The raw keys in the config file at path, or {} when there is none."""
    path = Path(path)
    return json.loads(path.read_text()) if path.exists() else {}


def save(path, raw):
    """Write raw as the config file at path, atomically (a reader never sees half a file)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(raw, indent=2) + "\n")
    tmp.replace(path)


def set_key(path, key, value):
    """Set one key in the config file at path, keeping every other key. Returns True when the file changed."""
    raw = read(path)
    if key in raw and raw[key] == value:
        return False
    raw[key] = value
    save(path, raw)
    return True


def load(path, write=True, migrate=None):
    """Read the config at path, writing it first if missing. Returns every location as an absolute Path,
    comfyui_port as a number and comfyui_url as written (no slash at its end).

    write=False works out the same locations without writing anything (setup's dry run uses this).
    migrate is ignored: it is accepted only until studio/settings.py stops passing it."""
    path = Path(path)
    base = path.parent
    raw = read(path)
    missing = {k: v for k, v in DEFAULTS.items() if k not in raw}
    raw.update(missing)
    if missing and write:  # a new file, or one from before a key existed: write the missing keys in so the Creator sees them
        save(path, raw)
    cfg = {}
    for key, default in DEFAULTS.items():  # a key left empty in a hand-edited file takes its default
        if key in NUMBERS or key in WORDS:
            continue
        p = Path(str(raw.get(key) or default)).expanduser()
        cfg[key] = p if p.is_absolute() else (base / p)
    for key in ("ltx_model", "planner_model", "sound_model"):
        p = Path(str(raw.get(key) or DEFAULTS[key])).expanduser()
        cfg[key] = p if p.is_absolute() else (cfg["models"] / p)
    own = Path(str(raw.get("enhance_model") or "")).expanduser()  # Improve's own model, when one is named
    cfg["enhance_model"] = cfg["planner_model"] if not raw.get("enhance_model") else own if own.is_absolute() else cfg["models"] / own
    # a Python inside a venv must be run through its venv link, so only the folder holding it is resolved
    cfg = {k: Path(v).parent.resolve() / Path(v).name if k == "comfyui_python" else Path(v).resolve() for k, v in cfg.items()}
    for key in NUMBERS:
        cfg[key] = int(raw.get(key) or DEFAULTS[key])
    for key in WORDS:
        cfg[key] = str(raw.get(key) or DEFAULTS[key]).strip().rstrip("/")
    return cfg
