"""Which of the models setup installs are on this Mac, so a request that needs a missing one is refused in plain
words before it is queued, instead of failing later with the runner's own error.

Covers FLUX Klein (images, edits, Director frames), LTX-2.5 (video, Extend, Director video) and the Director's planner
(plans, Enhance). The optional models (NoobAI-XL, RealVisXL, Anima, Wan 2.2) are checked where they are chosen, in api.py.
Reads the folders only; test mode needs no models, so check() passes there.
"""
import os
import shlex
from pathlib import Path

import comfyui
from model_files import FLUX_BASE_UNET, FLUX_TEXT_ENCODER, FLUX_UNET, FLUX_VAE

from .errors import Refused
from .settings import APP_DIR, CFG, LTX_MODEL, PLANNER_MODEL, TEST_MODE

NAMES = {"flux": "The image model (FLUX Klein)", "flux_base": "The Best detail image model (FLUX Klein base)",
         "ltx": "The video model (LTX-2.5)", "planner": "The planner model"}
# what each kind of Job runs; "director" renders two FLUX frames and the LTX video between them
NEEDS = {"image": ("flux",), "video": ("ltx",), "extend": ("ltx",), "director": ("flux", "ltx"), "plan": ("planner",),
         "enhance": ("planner",)}


def _comfy_file(models, kind, name):
    return any((Path(models) / folder / name).is_file() for folder in comfyui.MODEL_FOLDERS[kind])


def _folder(path):
    path = Path(path)
    return path.is_dir() and any(path.iterdir())


def present(key, models=None, ltx=None, planner=None):
    """Whether one model's files are in place. The folders default to this install's (config.json)."""
    models = CFG["models"] if models is None else models
    if key == "flux":
        return (_comfy_file(models, "diffusion_models", FLUX_UNET) and _comfy_file(models, "text_encoders", FLUX_TEXT_ENCODER)
                and _comfy_file(models, "vae", FLUX_VAE))
    if key == "flux_base":
        return _comfy_file(models, "diffusion_models", FLUX_BASE_UNET)
    if key == "ltx":
        return _folder(LTX_MODEL if ltx is None else ltx)
    if key == "planner":  # STUDIO_PLANNER_MODEL points the planner at another model (see llm.py)
        return bool(os.environ.get("STUDIO_PLANNER_MODEL")) or _folder(PLANNER_MODEL if planner is None else planner)
    return True


def needs(kind, params):
    """The models a Job of this kind runs, in the order it loads them."""
    params = params or {}
    if kind == "image":
        if params.get("model", "flux") != "flux":
            return ()
        return ("flux", "flux_base") if params.get("quality") == "max" else ("flux",)
    if kind == "video":
        return ("ltx",) if params.get("model", "ltx") == "ltx" else ()
    return NEEDS.get(kind, ())


def setup_command(profile=None):
    """The command that gets the models, written so it works even when `backlot` is not on PATH yet."""
    return f"{shlex.quote(str(APP_DIR / 'bin' / 'backlot'))} setup" + (f" --profile {profile}" if profile else "")


def message(key):
    """One plain sentence: what is missing and the command that gets it."""
    if key == "flux_base":
        return (f"{NAMES[key]} is not installed on this Mac, and setup does not install it. "
                "Choose Quick or Draft quality instead.")
    return (f"{NAMES[key]} is not installed on this Mac yet. To get it, open Terminal and run: "
            f"{setup_command('full' if key in ('ltx', 'planner') else None)}")


def missing(kind, params, **folders):
    """The first model this Job needs that is not installed, or None."""
    return next((key for key in needs(kind, params) if not present(key, **folders)), None)


def check(kind, params):
    """Refuse a Job whose model is not installed (HTTP 400, with message() as the detail)."""
    if TEST_MODE:
        return
    key = missing(kind, params)
    if key:
        raise Refused(400, message(key))


def status():
    """What the page needs to say before the Creator tries: which models are here, and the command for the rest."""
    here = {key: TEST_MODE or present(key) for key in ("flux", "ltx", "planner")}
    return {"image": here["flux"], "video": here["ltx"], "director": all(here.values()),
            "best_detail": TEST_MODE or present("flux_base"),
            "messages": {"image": None if here["flux"] else message("flux"),
                         "video": None if here["ltx"] else message("ltx"),
                         "director": next((message(k) for k in ("flux", "ltx", "planner") if not here[k]), None),
                         "film": next((message(k) for k in ("flux", "ltx", "planner") if not here[k]), None)}}
