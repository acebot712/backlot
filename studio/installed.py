"""The files-on-disk answer to "is this Model on this Mac", for models.py, which the server uses outside test mode.

A request that needs a missing Model is refused in plain words before it is queued, instead of failing later with the
runner's own error. check() covers what setup installs: FLUX Klein (images, edits, Director frames), LTX-2.5 (video,
Extend, Director video) and the Director's planner (plans, Enhance). The optional models (NoobAI-XL, Wan 2.2) are
checked where they are chosen, in api.py. Reads the folders only; test mode needs no models, so everything is here.

needs, missing, check, status, message and setup_command are the old interface: they call models.py, and step 2 of
.scratch/model-capability moves their callers there.
"""
import os
from pathlib import Path

import comfyui
from model_files import FLUX_BASE_UNET, FLUX_TEXT_ENCODER, FLUX_UNET, FLUX_VAE

from . import models as model_facts  # not `models`: present() takes the model storage folder by that name
from .errors import Refused
from .models import message, setup_command  # noqa: F401 (the old names)
from .settings import CFG, LTX_MODEL, PLANNER_MODEL, TEST_MODE

NAMES = model_facts.SETUP_NAMES
# the kinds of Job check() looks at. An Outline also loads the planner (model_facts.loads) but was never checked here:
# step 3 of .scratch/model-capability checks it with the rest of a Film.
CHECKED = ("image", "video", "extend", "director", "plan", "enhance")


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
    if key in model_facts.MODELS:  # the optional models: their files are named where they are run
        from . import flux, wan  # here, not at the top: both import jobs, which imports this module
        return wan.installed(key) if model_facts.MODELS[key]["kind"] == "video" else flux.model_installed(key)
    return True


def needs(kind, params):
    """The models setup installs that a Job of this kind runs, in the order it loads them."""
    return tuple(key for key in model_facts.loads(kind, params) if key in NAMES) if kind in CHECKED else ()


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
    return model_facts.status()


def here(key):
    """The probe models.py asks: test mode has everything, the server looks at the files."""
    return TEST_MODE or present(key)


model_facts.use(here)
