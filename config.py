"""Backlot's locations: one config file (config.json in Backlot's folder) instead of paths written into the code.

Keys and what they point at:
  library        the Library and job list: jobs.json, elements.json and uploads/
  images         image outputs (must be the folder ComfyUI saves into)
  videos         video outputs
  models         model storage; can be any folder, for example on an external drive
  ltx_runner     the ltx-2-mlx checkout that renders video (its venv also runs the planner)
  ltx_model      the LTX video model folder
  planner_model  the planner LLM folder
Relative paths count from the folder that holds config.json; "~" is the Creator's home. ltx_model and
planner_model are names inside "models" unless given as full paths, so moving model storage is one edit.

On first start without a config: an install that already has a Library in Backlot's folder gets today's
locations written in, so nothing moves; a new install gets the defaults under Backlot's folder.
"""
import json
from pathlib import Path

DEFAULTS = {
    "library": "library",
    "images": "library/images",
    "videos": "library/videos",
    "models": "models",
    "ltx_runner": "tools/ltx-2-mlx",
    "ltx_model": "ltx-2.5-mlx-q8",
    "planner_model": "qwen3.5-9b-mlx-8bit",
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
}
LIBRARY_MARKERS = ("jobs.json", "elements.json", "uploads")


def is_existing_install(folder):
    """True when Backlot's folder already holds a Library from before the config existed."""
    return any((Path(folder) / m).exists() for m in LIBRARY_MARKERS)


def load(path, migrate=True, write=True):
    """Read the config at path, writing it first if missing. Returns every key as an absolute Path.

    migrate=False always writes the plain defaults (test mode uses this so it never points at real data).
    write=False works out the same locations without writing anything (setup's dry run uses this)."""
    path = Path(path)
    base = path.parent
    if path.exists():
        raw = json.loads(path.read_text())
    else:
        raw = dict(LEGACY if migrate and is_existing_install(base) else DEFAULTS)
        if write:
            base.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(raw, indent=2) + "\n")
            tmp.replace(path)
    cfg = {}
    for key, default in DEFAULTS.items():  # a key missing from an older or hand-edited file takes its default
        p = Path(str(raw.get(key) or default)).expanduser()
        cfg[key] = p if p.is_absolute() else (base / p)
    for key in ("ltx_model", "planner_model"):
        p = Path(str(raw.get(key) or DEFAULTS[key])).expanduser()
        cfg[key] = p if p.is_absolute() else (cfg["models"] / p)
    return {k: Path(v).resolve() for k, v in cfg.items()}
