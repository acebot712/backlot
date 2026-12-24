"""The files-on-disk answer to "is this Model on this Mac", which models.py asks through its probe.

Reads the folders only. Test mode needs no models, so there everything is here. FLUX Klein, LTX-2.5 and the planner are
the ones setup installs; the optional Models' files are named by their runners (flux.py, wan.py).
"""
import os
from pathlib import Path

import comfyui
from model_files import FLUX_BASE_UNET, FLUX_TEXT_ENCODER, FLUX_UNET, FLUX_VAE

from . import models as model_facts  # not `models`: present() takes the model storage folder by that name
from .settings import CFG, LTX_MODEL, PLANNER_MODEL, TEST_MODE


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


def here(key):
    """The probe models.py asks: test mode has everything, the server looks at the files."""
    return TEST_MODE or present(key)


model_facts.use(here)
