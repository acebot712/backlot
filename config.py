"""Backlot's locations: one config file (config.json in Backlot's folder) instead of paths written into the code.

Keys and what they point at:
  library        the Library and job list: jobs.json, elements.json and uploads/
  images         image outputs (must be the folder ComfyUI saves into)
  videos         video outputs
  models         model storage; can be any folder, for example on an external drive
  ltx_runner     the ltx-2-mlx checkout that renders video (its venv also runs the planner)
  ltx_model      the LTX video model folder
  planner_model  the planner LLM folder
  comfyui        the ComfyUI code (the folder with main.py) that Backlot runs headless for images
  comfyui_python the Python that runs it
  comfyui_port   the local port Backlot's ComfyUI listens on (8190, so it never collides with Comfy Desktop's 8188)
Setup also keeps "profile" here (images or full: what the last install chose), which the server does not read.
Relative paths count from the folder that holds config.json; "~" is the Creator's home. ltx_model and
planner_model are names inside "models" unless given as full paths, so moving model storage is one edit.

On first start without a config: an install that already has a Library in Backlot's folder gets today's
locations written in, so nothing moves; a new install gets the defaults under Backlot's folder. A config from before
a key existed gets that key written in the same way (today's location for an existing install, else the default).
"""
import json
import os
from pathlib import Path

DEFAULTS = {
    "library": "library",
    "images": "library/images",
    "videos": "library/videos",
    "models": "models",
    "ltx_runner": "tools/ltx-2-mlx",
    "ltx_model": "ltx-2.5-mlx-q8",
    "planner_model": "qwen3.5-9b-mlx-8bit",
    "comfyui": "tools/ComfyUI",
    "comfyui_python": "tools/ComfyUI/.venv/bin/python",
    "comfyui_port": 8190,
}
# Where an install from before this config kept everything (the Library sat in Backlot's folder itself).
LEGACY = {
    "library": ".",
    "images": "~/ComfyUI-Shared/output",
    "videos": "~/video-gen/outputs",
    "models": "~/video-gen/models",
    "ltx_runner": "~/video-gen/ltx-2-mlx",
    "ltx_model": "ltx-2.5-mlx-q8",
    "planner_model": "qwen3.5-9b-mlx-8bit",
    "comfyui": "~/ComfyUI-Installs/ComfyUI/ComfyUI",  # Comfy Desktop's ComfyUI: run read-only, never changed
    "comfyui_python": "~/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/bin/python3",  # the venv Comfy Desktop runs it with
    "comfyui_port": 8190,
}
NUMBERS = ("comfyui_port",)  # keys that are not locations
LIBRARY_MARKERS = ("jobs.json", "elements.json", "uploads")


def test_mode_and_port(env=None):
    """(test_mode, port) from the environment; reads only. STUDIO_TEST=1 is test mode, on STUDIO_TEST_PORT (default
    8766); otherwise the real server, on BACKLOT_PORT (default 8765)."""
    env = os.environ if env is None else env
    if env.get("STUDIO_TEST") == "1":
        return True, int(env.get("STUDIO_TEST_PORT") or 8766)
    return False, int(env.get("BACKLOT_PORT") or 8765)


def is_existing_install(folder):
    """True when Backlot's folder already holds a Library from before the config existed."""
    return any((Path(folder) / m).exists() for m in LIBRARY_MARKERS)


def load(path, migrate=True, write=True):
    """Read the config at path, writing it first if missing. Returns every location as an absolute Path
    and comfyui_port as a number.

    migrate=False always writes the plain defaults (test mode uses this so it never points at real data).
    write=False works out the same locations without writing anything (setup's dry run uses this)."""
    path = Path(path)
    base = path.parent
    fill = LEGACY if migrate and is_existing_install(base) else DEFAULTS
    raw = json.loads(path.read_text()) if path.exists() else {}
    missing = {k: v for k, v in fill.items() if k not in raw}
    raw.update(missing)
    if missing and write:  # a new file, or one from before a key existed: write the missing keys in so the Creator sees them
        base.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2) + "\n")
        tmp.replace(path)
    cfg = {}
    for key, default in DEFAULTS.items():  # a key left empty in a hand-edited file takes its default
        if key in NUMBERS:
            continue
        p = Path(str(raw.get(key) or default)).expanduser()
        cfg[key] = p if p.is_absolute() else (base / p)
    for key in ("ltx_model", "planner_model"):
        p = Path(str(raw.get(key) or DEFAULTS[key])).expanduser()
        cfg[key] = p if p.is_absolute() else (cfg["models"] / p)
    # a Python inside a venv must be run through its venv link, so only the folder holding it is resolved
    cfg = {k: Path(v).parent.resolve() / Path(v).name if k == "comfyui_python" else Path(v).resolve() for k, v in cfg.items()}
    for key in NUMBERS:
        cfg[key] = int(raw.get(key) or DEFAULTS[key])
    return cfg
