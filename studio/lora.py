"""One LoRA a request may name for a picture: a file in model storage's loras folder, and how strongly it is applied.

A first cut, to find out whether a LoRA trained for the Krea 2 family carries over to FinePorn: it is taken by a Krea 2
image Model (FinePorn) on a picture made from text, and nowhere else yet. Not on an Edit, not with reference images,
not on a video. It is named by its file name, never by a path, and a name that is not in the folder is refused.

The adults-only rule is not this file's and is not changed by it: it is made on the words where every Job is queued,
whatever is loaded."""
from pathlib import Path

from . import comfy, flux, models
from .errors import Refused
from .settings import CFG

STRENGTH = (0.0, 2.0)  # above the first, at most the second; 1.0 when the request names none
HOW = "Name a LoRA by its file name in model storage's loras folder, such as my_lora.safetensors: a name, not a path."


def takers():
    """The image Models that can be given a LoRA."""
    return [k for k, m in flux.SPLIT_MODELS.items() if m.get("clip", ("", ""))[1] == "krea2"]


def names():
    """The LoRAs a request can name: the files in model storage's loras folder, without the one Backlot loads itself
    to read reference pictures. Names only, in order."""
    folder = Path(CFG["models"]) / "loras"
    found = sorted(f.name for f in folder.glob("*.safetensors") if not f.name.startswith(".")) if folder.is_dir() else []
    return [n for n in found if n != models.KREA2_EDIT_LORA and comfy.has_file("loras", n)]


def check(params):
    """Refuse a LoRA that cannot be used (HTTP 400, a plain sentence), and leave params saying exactly what will run:
    "lora" and "lora_strength" when one was asked for, neither when none was."""
    name = str(params.get("lora") or "").strip()
    if not name:
        params.pop("lora", None)
        params.pop("lora_strength", None)
        return
    if "/" in name or "\\" in name or name.startswith(".") or not name.endswith(".safetensors"):
        raise Refused(400, HOW)
    model = params.get("model") or models.DEFAULT["image"]
    if model not in takers():
        raise Refused(400, f"{models.MODELS[model]['name']} is not given a LoRA yet. "
                           f"{' and '.join(models.MODELS[k]['name'] for k in takers())} can be, on a picture made from text.")
    if params.get("refs") or params.get("edit_of") or params.get("over") or params.get("mask"):
        raise Refused(400, "A LoRA is used on a picture made from text only, for now. Remove the reference images.")
    strength = params.get("lora_strength")
    strength = 1.0 if strength is None else float(strength)
    if not STRENGTH[0] < strength <= STRENGTH[1]:
        raise Refused(400, f"A LoRA's strength is above {STRENGTH[0]:g} and at most {STRENGTH[1]:g}.")
    if not comfy.has_file("loras", name):
        raise Refused(400, f"There is no LoRA named {name} in model storage's loras folder.")
    params["lora"], params["lora_strength"] = name, strength
