"""The image runner: FLUX 3 Klein through Backlot's own headless ComfyUI."""
import atexit
import json
import math
import urllib.request
import uuid
from pathlib import Path

from websockets.sync.client import connect as ws_connect

import comfyui

from . import media
from .jobs import check_cancel, update
from .presets import IMAGE_SIZES, job_run
from .settings import CFG, LIBRARY_DIR, TEST_MODE

# Backlot's own headless ComfyUI (images), on its own port with its state in the Library. Test mode never starts it.
COMFYUI = comfyui.ComfyUI(CFG, LIBRARY_DIR / ".comfyui", enabled=not TEST_MODE)
atexit.register(COMFYUI.stop)  # also when the server is stopped with a signal rather than Quit


def comfy(path, body=None):
    return COMFYUI.call(path, body)


def comfy_up():
    return COMFYUI.up()


def comfy_free():
    """Ask ComfyUI to unload its models, so LTX or the planner get the memory; quiet when ComfyUI is not there."""
    try:
        comfy("/free", {"unload_models": True, "free_memory": True})
    except Exception:
        pass


def interrupt():
    """Stop the image ComfyUI is generating, if any; quiet when ComfyUI is not there."""
    try:
        comfy("/interrupt", {})
    except Exception:
        pass


def comfy_upload(path: str) -> str:
    """Upload an image into ComfyUI's input folder through its API; returns the name LoadImage uses."""
    data = Path(path).read_bytes()
    boundary = uuid.uuid4().hex
    name = f"studio_ref_{uuid.uuid4().hex[:8]}{Path(path).suffix.lower()}"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + \
           f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(COMFYUI.url + "/upload/image", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.loads(r.read())
    return f"{res['subfolder']}/{res['name']}" if res.get("subfolder") else res["name"]


def image_graph(p, seed, ref_names=(), prompt=None, mask_name=None, orig_size=None):
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    base = p["quality"] == "max"
    shift = math.log(16.0)
    g = {
        "101": {"class_type": "UNETLoader", "inputs": {
            "unet_name": "flux3-image-klein-base-bf16.safetensors" if base else "flux3-image-klein-bf16.safetensors",
            "weight_dtype": "default"}},
        "102": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_4b_bf16.safetensors", "type": "flux3", "device": "default"}},
        "103": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae.safetensors"}},
        "132": {"class_type": "ModelSamplingFlux", "inputs": {"model": ["101", 0], "max_shift": shift, "base_shift": shift, "width": W, "height": H}},
        "104": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["102", 0], "text": prompt or p["prompt"]}},
        "105": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["102", 0], "text": ""}},
        "106": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": W, "height": H, "batch_size": 1}},
        "107": {"class_type": "KSampler", "inputs": {
            "model": ["132", 0], "positive": ["104", 0], "negative": ["105", 0], "latent_image": ["106", 0],
            "seed": seed, "steps": 50 if base else 16, "cfg": 4.0 if base else 1.0,
            "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "108": {"class_type": "VAEDecode", "inputs": {"samples": ["107", 0], "vae": ["103", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["108", 0], "filename_prefix": "studio"}},
    }
    if ref_names:
        # FLUX 3 Klein references: the prompt can name them <ref_image_0>, <ref_image_1>, ...
        ref = {"positive": ["104", 0], "negative": ["105", 0], "vae": ["103", 0],
               "resolution": "resize", "resolution.megapixels": 1.0}
        for i, name in enumerate(ref_names):
            g[f"r{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
            ref[f"images.image{i}"] = [f"r{i}", 0]
        g["17"] = {"class_type": "ReferenceMultiLatent", "inputs": ref}
        ks = g["107"]["inputs"]
        ks["positive"], ks["negative"] = ["17", 0], ["17", 1]
        if p["size"] == "ref":  # output takes the first reference's size
            ks["latent_image"] = ["17", 2]
        if mask_name and orig_size:
            # area edit: paste the edited pixels back onto the original only where the mask is white
            g["m1"] = {"class_type": "LoadImageMask", "inputs": {"image": mask_name, "channel": "red"}}
            g["m2"] = {"class_type": "ImageScale", "inputs": {"image": ["108", 0], "upscale_method": "lanczos",
                                                              "width": orig_size[0], "height": orig_size[1], "crop": "disabled"}}
            g["m3"] = {"class_type": "ImageCompositeMasked", "inputs": {"destination": ["r0", 0], "source": ["m2", 0],
                                                                        "x": 0, "y": 0, "resize_source": False, "mask": ["m1", 0]}}
            g["9"]["inputs"]["images"] = ["m3", 0]
    return g



def ensure_comfy(job):
    """Start Backlot's own ComfyUI if it is not answering yet; the job shows "Starting ComfyUI" meanwhile."""
    COMFYUI.ensure(on_stage=lambda stage: update(job["id"], stage=stage))


def run_image(job, p=None, run=None, label="", span=(0.0, 1.0)):
    """Render one FLUX image. Director jobs pass their own params, prompt, stage label and progress span."""
    p = p or job["params"]
    ensure_comfy(job)
    lo, hi = span
    client = uuid.uuid4().hex
    with ws_connect(f"{COMFYUI.ws_url}?clientId={client}", open_timeout=10) as ws:
        run = run or job_run(job, p, "image")
        refs = run["refs"]
        if refs:
            update(job["id"], stage=f"{label}Uploading {len(refs)} reference image(s)")
        ref_names = [comfy_upload(r) for r in refs]
        mask_name = orig_size = None
        if p.get("mask") and refs:  # area edit: the mask matches the original (ref 0) pixel for pixel
            mask_name, orig_size = comfy_upload(p["mask"]), media.image_size(refs[0])
        res = comfy("/prompt", {"prompt": image_graph(p, job["seed"], ref_names, run["prompt"], mask_name, orig_size),
                                "client_id": client})
        pid = res["prompt_id"]
        update(job["id"], comfy_prompt_id=pid, stage=f"{label}Loading models")
        while True:
            try:
                msg = ws.recv(timeout=5)
            except TimeoutError:
                msg = None
            check_cancel(job)
            if isinstance(msg, str):
                m = json.loads(msg)
                d = m.get("data", {})
                if m["type"] == "progress" and d.get("prompt_id") == pid:
                    update(job["id"], progress=lo + (hi - lo) * d["value"] / d["max"],
                           stage=f"{label}Generating, step {d['value']}/{d['max']}")
                elif m["type"] == "execution_error" and d.get("prompt_id") == pid:
                    raise RuntimeError(d.get("exception_message", "ComfyUI error").strip())
                elif m["type"] == "executing" and d.get("prompt_id") == pid and d.get("node") is None:
                    break
            h = comfy(f"/history/{pid}")
            if pid in h and h[pid].get("status", {}).get("completed"):
                break
    h = comfy(f"/history/{pid}")[pid]
    if h.get("status", {}).get("status_str") == "error":
        raise RuntimeError("ComfyUI reported an error for this image.")
    for out in h["outputs"].values():
        for im in out.get("images", []):
            return media.image_result(im["filename"])
    raise RuntimeError("ComfyUI finished without an image.")
