"""A pose a picture request may ask for: a picture of a person standing, sitting or moving the way the new picture's
person should. Only the pose is taken: ComfyUI finds the skeleton in that picture (body, hands and face, as coloured
sticks on black) and a person is drawn, from the words, onto it. Nothing of who is in the pose picture reaches the
new one.

It is drawn in two passes. Plain Krea 2 Turbo, the model the pose LoRA was trained on, draws the person in the pose;
the request's own Model (FinePorn) then repaints that picture lightly in its own look. Plain Krea 2 Turbo is not an
adult model: what it will not draw, the repaint does not add.

A first cut: it is taken by a Krea 2 image Model (FinePorn) on a picture made from text, with or without a LoRA, and
not together with reference images yet. It needs two files and an add-on that setup does not install
(model_files.POSE_UNET, POSE_LORA and POSE_READER, and the Krea 2 Ostris edit nodes): setup/add_pose.sh gets them.

The adults-only rule is not this file's and is not changed by it."""
from model_files import POSE_LORA, POSE_READER, POSE_UNET

from . import comfy, lora, models
from .errors import Refused

ADDON = "comfyui-krea2-ostris-edit"  # ostris/ComfyUI-Krea2-Ostris-Edit: how the pose LoRA was trained to be given its drawing
STRENGTH = (0.0, 2.0)  # above the first, at most the second; 1.0 when the request names none


def ready():
    """Whether the files and the add-on a pose needs are where ComfyUI runs."""
    return (comfy.has_file("loras", POSE_LORA) and comfy.has_file("checkpoints", POSE_READER)
            and comfy.has_file("diffusion_models", POSE_UNET) and comfy.has_addon(ADDON))


def takers():
    """The image Models that can be given a pose on this Mac right now."""
    return lora.takers() if ready() else []


def check(params):
    """Refuse a pose that cannot be used (HTTP 400, a plain sentence), and leave params saying exactly what will run:
    "pose" and "pose_strength" when one was asked for, neither when none was. Whether the picture is there is the
    caller's check, as for every picture a request names."""
    if not params.get("pose"):
        for k in ("pose", "pose_strength", "pose_try"):
            params.pop(k, None)
        return
    model = params.get("model") or models.DEFAULT["image"]
    if model not in lora.takers():
        raise Refused(400, f"{models.MODELS[model]['name']} is not given a pose yet. "
                           f"{' and '.join(models.MODELS[k]['name'] for k in lora.takers())} can be, on a picture made from text.")
    if params.get("refs") or params.get("edit_of") or params.get("over") or params.get("mask"):
        raise Refused(400, "A pose is used on a picture made from text only, for now. Remove the reference images.")
    if not ready():
        raise Refused(400, f"A pose needs {POSE_UNET} in model storage's diffusion_models folder, {POSE_LORA} in its loras folder, {POSE_READER} in its checkpoints folder "
                           "and the Krea 2 Ostris edit add-on in ComfyUI. To get them, run setup/add_pose.sh.")
    strength = params.get("pose_strength")
    strength = 1.0 if strength is None else float(strength)
    if not STRENGTH[0] < strength <= STRENGTH[1]:
        raise Refused(400, f"A pose's strength is above {STRENGTH[0]:g} and at most {STRENGTH[1]:g}.")
    params["pose_strength"] = strength
    if not params.get("pose_try"):
        params.pop("pose_try", None)
