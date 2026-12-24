"""The image runner: FLUX 3 Klein, or one of the optional models (SDXL checkpoints, the Anima family), through Backlot's
own headless ComfyUI."""
import atexit
import json
import math
import re
import urllib.request
import uuid
from pathlib import Path

from websockets.sync.client import connect as ws_connect

import comfyui

from . import media
from .jobs import check_cancel, update
from .presets import IMAGE_MODELS, IMAGE_SIZES, job_run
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


NOOBAI_FILE = "NoobAI-XL-v1.1.safetensors"
# NoobAI-XL's own recommended tags (its model card), without "safe" and "nsfw" so the prompt decides the content
NOOBAI_QUALITY = "masterpiece, best quality, newest, absurdres, highres, "
NOOBAI_NEGATIVE = ("worst quality, old, early, low quality, lowres, signature, username, logo, bad hands, mutated hands, "
                   "mammal, anthro, furry, ambiguous form, feral, semi-anthro, "
                   "loli, shota, child, toddler, aged down")  # an unfiltered model: characters are always adults


# RealVisXL V5.0: an SDXL checkpoint for photorealistic pictures, unfiltered. People in its pictures are always adults.
REALVIS_FILE = "RealVisXL_V5.0_fp16.safetensors"
REALVIS_NEGATIVE = ("worst quality, low quality, blurry, jpeg artifacts, illustration, painting, drawing, cartoon, anime, 3d render, "
                    "cgi, bad anatomy, bad hands, extra fingers, deformed, disfigured, watermark, text, signature, "
                    "child, minor, underage")
# WAI-illustrious-SDXL v17: an Illustrious (SDXL) anime checkpoint, unfiltered. Its page asks for few quality tags and a
# short negative prompt. Characters are always adults.
WAI_FILE = "WAI-Nsfw-Illustrious-17.safetensors"
WAI_QUALITY = "masterpiece, best quality, amazing quality, "
WAI_NEGATIVE = "bad quality, worst quality, worst detail, sketch, censor, loli, shota, child, toddler, aged down"
# the image models that are one SDXL checkpoint, text only
SDXL_FILES = {"noobai": NOOBAI_FILE, "realvis": REALVIS_FILE, "wai": WAI_FILE}

# Photorealistic models that are a diffusion model file plus a text encoder and a VAE they share with other models,
# unfiltered and text only. A Krea 2 model reads FLUX Klein's text encoder (Qwen3-VL 4B) and the Anima family's VAE.
#   clip: the text encoder file and its CLIPLoader type; latent: the node that makes the empty latent
#   steps by quality, cfg, sampler, scheduler: the model's own page
KREA2 = {"clip": ("qwen3vl_4b_bf16.safetensors", "krea2"), "vae": "qwen_image_vae.safetensors", "latent": "EmptyLatentImage"}
SPLIT_MODELS = {
    "fineporn": {**KREA2, "unet": "FinePorn_V7_FP8.safetensors", "steps": {"draft": 8, "fast": 12, "max": 16}, "cfg": 1.0,
                 "sampler": "euler", "scheduler": "beta"},  # its page: euler, beta, cfg 1, 12 steps
}

# The Anima family: anime models, unfiltered, text only. Each is one diffusion model file; all share Anima's text encoder
# and VAE (circlestone-labs/Anima on Hugging Face). "obsession" is One obsession, a fine-tune of Anima 2.9B.
ANIMA_UNETS = {"obsession": "One obsession_anima29B_v2.safetensors"}
ANIMA_SHARED = {"text_encoders": "qwen_3_06b_base.safetensors", "vae": "qwen_image_vae.safetensors"}
# steps by quality, cfg, sampler: the Anima base model's card, since One obsession's page gives none
ANIMA_SETTINGS = {"obsession": ({"draft": 20, "fast": 30, "max": 40}, 4.0, "er_sde")}
# Its model card's quality tags, without "safe" and the score tags, so the prompt decides the content
ANIMA_QUALITY = "masterpiece, best quality, "
# At cfg 1 ComfyUI does not read the negative prompt, so it cannot keep characters adult there (FinePorn runs at cfg 1).
# What keeps characters adult whatever the cfg is ANIMA_REFUSED, checked before a Job is queued.
ANIMA_NEGATIVE = ("worst quality, low quality, score_1, score_2, score_3, artist name, blurry, jpeg artifacts, chromatic aberration, "
                  "loli, shota, child, toddler, aged down")
ANIMA_REFUSED = ("loli", "lolicon", "shota", "shotacon", "child", "children", "toddler", "aged down", "kid", "kids", "minor",
                 "underage", "preteen", "young girl", "young boy", "little girl", "little boy", "schoolgirl", "schoolboy",
                 "elementary school", "middle school", "kindergarten", "infant")


def anima_refusal(prompt):
    """The word in a prompt that the Anima family is not given, or None. Unfiltered models: characters are always adults."""
    text = " " + re.sub(r"[^a-z0-9]+", " ", prompt.lower()) + " "
    return next((w for w in ANIMA_REFUSED if f" {w} " in text), None)


def prompt_refusal(model, prompt):
    """Why this image model is not given this prompt, as one sentence for the Creator, or None when it is."""
    # every model here that can run at cfg 1, where its negative prompt cannot keep characters adult
    word = anima_refusal(prompt) if model in ANIMA_UNETS or model in SPLIT_MODELS else None
    return (f"{IMAGE_MODELS[model]} draws adult characters only, so it is not given the word \"{word}\". "
            "Take it out of the prompt.") if word else None


def model_installed(model):
    """Whether the files of an image model are in model storage. FLUX Klein is the model Backlot is set up with."""
    if model in ANIMA_UNETS:
        return all(any((COMFYUI.models / folder / name).is_file() for folder in comfyui.MODEL_FOLDERS[kind])
                   for kind, name in {"diffusion_models": ANIMA_UNETS[model], **ANIMA_SHARED}.items())
    if model in SPLIT_MODELS:
        m = SPLIT_MODELS[model]
        return all(any((COMFYUI.models / folder / name).is_file() for folder in comfyui.MODEL_FOLDERS[kind])
                   for kind, name in (("diffusion_models", m["unet"]), ("text_encoders", m["clip"][0]), ("vae", m["vae"])))
    if model not in SDXL_FILES:
        return True
    return any((COMFYUI.models / folder / SDXL_FILES[model]).is_file() for folder in comfyui.MODEL_FOLDERS["checkpoints"])


def sdxl_graph(p, seed, text, file, negative, steps, cfg, sampler, scheduler):
    """One SDXL checkpoint, from text only."""
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    return {
        "101": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": file}},
        "104": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["101", 1], "text": text}},
        "105": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["101", 1], "text": negative}},
        "106": {"class_type": "EmptyLatentImage", "inputs": {"width": W, "height": H, "batch_size": 1}},
        "107": {"class_type": "KSampler", "inputs": {
            "model": ["101", 0], "positive": ["104", 0], "negative": ["105", 0], "latent_image": ["106", 0],
            "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler, "scheduler": scheduler, "denoise": 1.0}},
        "108": {"class_type": "VAEDecode", "inputs": {"samples": ["107", 0], "vae": ["101", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["108", 0], "filename_prefix": "studio"}},
    }


def noobai_graph(p, seed, prompt=None):
    """NoobAI-XL: Euler a at cfg 5.5 as its model card recommends, with its quality tags in front."""
    text = prompt or p["prompt"]
    if "masterpiece" not in text.lower():
        text = NOOBAI_QUALITY + text
    return sdxl_graph(p, seed, text, NOOBAI_FILE, NOOBAI_NEGATIVE, {"draft": 18, "max": 40}.get(p["quality"], 28), 5.5,
                      "euler_ancestral", "normal")


def realvis_graph(p, seed, prompt=None):
    """RealVisXL: DPM++ 2M Karras at cfg 5, the settings its model card suggests; the prompt is used as written."""
    return sdxl_graph(p, seed, prompt or p["prompt"], REALVIS_FILE, REALVIS_NEGATIVE, {"draft": 20, "max": 40}.get(p["quality"], 30),
                      5.0, "dpmpp_2m", "karras")


def wai_graph(p, seed, prompt=None):
    """WAI-illustrious: Euler a at cfg 6, with a few quality tags in front (its page asks for few)."""
    text = prompt or p["prompt"]
    if "masterpiece" not in text.lower():
        text = WAI_QUALITY + text
    return sdxl_graph(p, seed, text, WAI_FILE, WAI_NEGATIVE, {"draft": 18, "max": 40}.get(p["quality"], 28), 6.0,
                      "euler_ancestral", "normal")


def split_graph(p, seed, prompt=None):
    """A model in SPLIT_MODELS: its diffusion model, the shared text encoder and VAE, and its own steps, cfg and sampler.
    The prompt is used as written."""
    m = SPLIT_MODELS[p["model"]]
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    return {
        "101": {"class_type": "UNETLoader", "inputs": {"unet_name": m["unet"], "weight_dtype": "default"}},
        "102": {"class_type": "CLIPLoader", "inputs": {"clip_name": m["clip"][0], "type": m["clip"][1], "device": "default"}},
        "103": {"class_type": "VAELoader", "inputs": {"vae_name": m["vae"]}},
        "104": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["102", 0], "text": prompt or p["prompt"]}},
        "105": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["102", 0], "text": REALVIS_NEGATIVE}},
        "106": {"class_type": m["latent"], "inputs": {"width": W, "height": H, "batch_size": 1}},
        "107": {"class_type": "KSampler", "inputs": {
            "model": ["101", 0], "positive": ["104", 0], "negative": ["105", 0], "latent_image": ["106", 0],
            "seed": seed, "steps": m["steps"].get(p["quality"], m["steps"]["fast"]), "cfg": m["cfg"],
            "sampler_name": m["sampler"], "scheduler": m["scheduler"], "denoise": 1.0}},
        "108": {"class_type": "VAEDecode", "inputs": {"samples": ["107", 0], "vae": ["103", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["108", 0], "filename_prefix": "studio"}},
    }


def anima_graph(p, seed, prompt=None):
    """An Anima-family model with its own steps, cfg and sampler (ANIMA_SETTINGS), and the quality tags in front."""
    model = p["model"]
    steps, cfg, sampler = ANIMA_SETTINGS[model]
    text = prompt or p["prompt"]
    if "masterpiece" not in text.lower():
        text = ANIMA_QUALITY + text
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    return {
        "101": {"class_type": "UNETLoader", "inputs": {"unet_name": ANIMA_UNETS[model], "weight_dtype": "default"}},
        # ComfyUI picks Anima's text encoder from the file itself (Qwen3 0.6B), whatever the type says
        "102": {"class_type": "CLIPLoader", "inputs": {"clip_name": ANIMA_SHARED["text_encoders"], "type": "stable_diffusion",
                                                       "device": "default"}},
        "103": {"class_type": "VAELoader", "inputs": {"vae_name": ANIMA_SHARED["vae"]}},
        "104": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["102", 0], "text": text}},
        "105": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["102", 0], "text": ANIMA_NEGATIVE}},
        "106": {"class_type": "EmptyLatentImage", "inputs": {"width": W, "height": H, "batch_size": 1}},
        "107": {"class_type": "KSampler", "inputs": {
            "model": ["101", 0], "positive": ["104", 0], "negative": ["105", 0], "latent_image": ["106", 0],
            "seed": seed, "steps": steps.get(p["quality"], steps["fast"]), "cfg": cfg,
            "sampler_name": sampler, "scheduler": "simple", "denoise": 1.0}},
        "108": {"class_type": "VAEDecode", "inputs": {"samples": ["107", 0], "vae": ["103", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["108", 0], "filename_prefix": "studio"}},
    }


# The graph of every image model that reads text only, by model id. FLUX Klein's graph is image_graph itself.
TEXT_GRAPHS = {"noobai": noobai_graph, "realvis": realvis_graph, "wai": wai_graph,
               **{model: anima_graph for model in ANIMA_UNETS}, **{model: split_graph for model in SPLIT_MODELS}}


def image_graph(p, seed, ref_names=(), prompt=None, mask_name=None, orig_size=None):
    if p.get("model", "flux") in TEXT_GRAPHS:
        return TEXT_GRAPHS[p["model"]](p, seed, prompt)
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    base = p["quality"] == "max"
    draft = p["quality"] == "draft"  # storyboard speed: two thirds the size, half the steps, half-size references
    if draft:
        W, H = (round(v * 2 / 3 / 16) * 16 for v in (W, H))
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
            "seed": seed, "steps": 50 if base else 8 if draft else 16, "cfg": 4.0 if base else 1.0,
            "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "108": {"class_type": "VAEDecode", "inputs": {"samples": ["107", 0], "vae": ["103", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["108", 0], "filename_prefix": "studio"}},
    }
    if ref_names:
        # FLUX 3 Klein references: the prompt can name them <ref_image_0>, <ref_image_1>, ...
        ref = {"positive": ["104", 0], "negative": ["105", 0], "vae": ["103", 0],
               "resolution": "resize", "resolution.megapixels": 0.5 if draft else 1.0}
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


def comfy_wait(job, graph, on_progress, label=""):
    """Queue a graph on Backlot's ComfyUI and wait for it to finish; returns its history entry.
    on_progress(node, value, top) is called for every sampler step."""
    client = uuid.uuid4().hex
    with ws_connect(f"{COMFYUI.ws_url}?clientId={client}", open_timeout=10) as ws:
        check_cancel(job)  # cancelled while ComfyUI was starting or a frame was uploading: queue nothing
        res = comfy("/prompt", {"prompt": graph, "client_id": client})
        pid = res["prompt_id"]
        update(job["id"], comfy_prompt_id=pid, stage=f"{label}Loading models")
        while True:
            try:
                msg = ws.recv(timeout=5)
            except TimeoutError:
                msg = None
            if job.get("cancel"):  # Cancel's own interrupt can land before the graph is queued: stop it here too,
                interrupt()        # so ComfyUI is never still rendering when the next Job starts
            check_cancel(job)
            if isinstance(msg, str):
                m = json.loads(msg)
                d = m.get("data", {})
                if m["type"] == "progress" and d.get("prompt_id") == pid:
                    on_progress(d.get("node"), d["value"], d["max"])
                elif m["type"] == "execution_error" and d.get("prompt_id") == pid:
                    raise RuntimeError(d.get("exception_message", "ComfyUI error").strip())
                elif m["type"] == "executing" and d.get("prompt_id") == pid and d.get("node") is None:
                    break
            h = comfy(f"/history/{pid}")
            if pid in h and h[pid].get("status", {}).get("completed"):
                break
    h = comfy(f"/history/{pid}")[pid]
    if h.get("status", {}).get("status_str") == "error":
        raise RuntimeError("ComfyUI reported an error for this Job.")
    return h


def run_image(job, p=None, run=None, label="", span=(0.0, 1.0)):
    """Render one image. Director jobs pass their own params, prompt, stage label and progress span."""
    p = p or job["params"]
    ensure_comfy(job)
    lo, hi = span
    run = run or job_run(job, p, "image")
    refs = run["refs"]
    if refs:
        update(job["id"], stage=f"{label}Uploading {len(refs)} reference image(s)")
    ref_names = [comfy_upload(r) for r in refs]
    mask_name = orig_size = None
    if p.get("mask") and refs:  # area edit: the mask matches the original (ref 0) pixel for pixel
        mask_name, orig_size = comfy_upload(p["mask"]), media.image_size(refs[0])
    h = comfy_wait(job, image_graph(p, job["seed"], ref_names, run["prompt"], mask_name, orig_size),
                   lambda node, value, top: update(job["id"], progress=lo + (hi - lo) * value / top,
                                                   stage=f"{label}Generating, step {value}/{top}"), label)
    for out in h["outputs"].values():
        for im in out.get("images", []):
            return media.image_result(im["filename"])
    raise RuntimeError("ComfyUI finished without an image.")
