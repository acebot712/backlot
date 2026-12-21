"""Backlot: one local page for FLUX 3 Klein images (via ComfyUI) and LTX-2.5 video (via ltx-2-mlx).

Start it with `backlot` (see backlot.py), which runs this file and serves http://127.0.0.1:8765.
"""
import atexit
import base64
import json
import math
import os
import random
import re
import shutil
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from websockets.sync.client import connect as ws_connect

import comfyui
import config

APP_DIR = Path(__file__).resolve().parent  # this repo (Backlot's folder); config.json lives here
# STUDIO_TEST=1: a separate test server (port 8766 or STUDIO_TEST_PORT, state in .test/) where FLUX and LTX are replaced by
# instant ffmpeg stand-ins, for checking code paths without loading the real models. It has its own config in .test/
# with every location under .test/, so it never reads or writes the real Library or outputs.
TEST_MODE = os.environ.get("STUDIO_TEST") == "1"
NAME = "Backlot"
PORT = int(os.environ.get("STUDIO_TEST_PORT", "8766")) if TEST_MODE else int(os.environ.get("BACKLOT_PORT", "8765"))
TEST_DIR = APP_DIR / ".test"
CONFIG_FILE = (TEST_DIR if TEST_MODE else APP_DIR) / "config.json"
CFG = config.load(CONFIG_FILE, migrate=not TEST_MODE)
LIBRARY_DIR = CFG["library"]
IMAGE_DIR = CFG["images"]
VIDEO_DIR = CFG["videos"]
UPLOAD_DIR = LIBRARY_DIR / "uploads"
LTX_DIR = CFG["ltx_runner"]
LTX_MODEL = CFG["ltx_model"]
PLANNER_MODEL = CFG["planner_model"]
STATE_FILE = LIBRARY_DIR / "jobs.json"
ELEMENTS_FILE = LIBRARY_DIR / "elements.json"
SCENES_FILE = STATE_FILE.with_name("scenes.json")  # Scenes live alongside jobs
STATIC = Path(__file__).parent / "static"
# Backlot's own headless ComfyUI (images), on its own port with its state in the Library. Test mode never starts it.
COMFYUI = comfyui.ComfyUI(CFG, LIBRARY_DIR / ".comfyui", enabled=not TEST_MODE)
atexit.register(COMFYUI.stop)  # also when the server is stopped with a signal rather than Quit

for d in (LIBRARY_DIR, VIDEO_DIR, UPLOAD_DIR, IMAGE_DIR):
    d.mkdir(parents=True, exist_ok=True)

# FLUX 3 Klein sizes, about 1 megapixel, multiples of 16. The old names stay for jobs saved before aspect ratios.
IMAGE_SIZES = {
    "16:9": (1344, 768), "9:16": (768, 1344), "1:1": (1024, 1024),
    "4:3": (1152, 864), "3:4": (864, 1152), "21:9": (1536, 640),
    "square": (1024, 1024), "landscape": (1344, 768), "portrait": (768, 1344),
    "photo": (1152, 896), "photo-portrait": (896, 1152),
}
ASPECTS = ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]
# LTX-2.5 sizes, multiples of 32
VIDEO_SIZES = {
    "480p": {"16:9": (864, 480), "9:16": (480, 864), "1:1": (512, 512), "4:3": (640, 480), "3:4": (480, 640), "21:9": (1120, 480)},
    "720p": {"16:9": (1280, 704), "9:16": (704, 1280), "1:1": (960, 960), "4:3": (960, 736), "3:4": (736, 960), "21:9": (1664, 704)},
    "1080p": {"16:9": (1920, 1088), "9:16": (1088, 1920), "1:1": (1440, 1440), "4:3": (1440, 1088), "3:4": (1088, 1440), "21:9": (2528, 1088)},
}
LEGACY_VIDEO = {"landscape": "16:9", "portrait": "9:16", "square": "1:1"}

# Prompt presets (the Style / Genre / Color, Tempo / Frame rate and Language pickers)
STYLES = {
    "cinematic": "cinematic film still, photorealistic, natural film lighting",
    "modern-anime": "modern TV anime style, clean cel shading, crisp line art, vivid backgrounds",
    "retro-cel": "1990s retro cel anime style, hand-painted backgrounds, soft film grain",
    "shoujo": "shoujo anime style, soft sparkling highlights, delicate expressive features, floral accents",
    "shounen": "shounen action anime style, dynamic poses, bold speed lines, dramatic impact frames",
    "dark-sakuga": "dark sakuga anime style, intense high-contrast lighting, fluid dramatic animation",
    "dark-fantasy": "dark fantasy anime style, gothic architecture, moody atmospheric lighting",
    "3d-animation": "3D animated feature film style, soft global illumination, stylized characters",
    "watercolor": "watercolor painting, soft washes, visible paper texture",
    "oil-painting": "oil painting, visible brushstrokes, rich texture",
    "comic": "western comic book style, bold ink outlines, halftone shading",
    "pixel-art": "pixel art, limited palette, crisp pixels",
}
GENRES = ["action", "romance", "family", "thriller", "horror", "fantasy", "sci-fi", "comedy", "sports", "supernatural", "drama"]
COLORS = {
    "vibrant": "vibrant saturated colors", "pastel": "soft pastel color palette", "muted": "muted desaturated colors",
    "monochrome": "black and white monochrome", "duotone": "two-tone duotone color palette",
    "warm": "warm golden color palette", "cool": "cool blue and teal color palette", "neon": "neon glowing colors on dark tones",
}
TEMPOS = {
    "slow": "slow, calm pacing with gentle, steady camera movement",
    "moderate": "natural, moderate pacing",
    "fast": "fast-paced, energetic action with quick camera moves",
    "slowmo": "shot in slow motion, every movement stretched and graceful",
    "speed-ramp": "speed ramp: real-time action that slows into slow motion at the key moment, then snaps back",
    "timelapse": "timelapse, time visibly compressed, light and crowds moving fast",
}
# Camera moves for video (Higgsfield-style presets): appended to the prompt as one clear instruction
CAMERAS = {
    "static": "static locked-off camera, no camera movement",
    "push-in": "slow dolly push-in toward the subject",
    "pull-out": "slow dolly pull-back that reveals the surroundings",
    "pan-left": "smooth pan to the left across the scene",
    "pan-right": "smooth pan to the right across the scene",
    "tilt-up": "camera tilts up from the ground to the subject and sky",
    "crane-up": "crane shot rising up and over the scene",
    "orbit": "camera orbits around the subject in a smooth arc",
    "tracking": "tracking shot moving alongside the subject as it moves",
    "handheld": "handheld camera with natural, subtle shake",
    "crash-zoom": "sudden fast crash zoom into the subject",
    "dolly-zoom": "dolly zoom, vertigo effect: the background stretches while the subject stays the same size",
    "fpv": "FPV drone shot flying fast and low through the scene",
    "bullet-time": "bullet time: the action freezes while the camera sweeps around the subject",
}
LANGUAGES = ["English", "Japanese", "Spanish", "French", "German", "Hindi", "Korean", "Mandarin Chinese", "Portuguese", "Italian"]


def preset_text(p, kind):
    """Turn the chosen presets into prompt text appended after the user's prompt."""
    parts = []
    if p.get("style") in STYLES:
        parts.append(STYLES[p["style"]])
    if p.get("genre") in GENRES:
        parts.append(f"staged with the mood and drama of a {p['genre']} story")
    if p.get("color") in COLORS:
        parts.append(COLORS[p["color"]])
    if kind == "video" and p.get("tempo") in TEMPOS:
        parts.append(TEMPOS[p["tempo"]])
    s = ". ".join(x[0].upper() + x[1:] for x in parts)
    if s:
        s = " Style: " + s + "."
    if kind == "video" and p.get("camera") in CAMERAS:
        s += f" Camera: {CAMERAS[p['camera']]}."
    if kind == "video" and p.get("language") in LANGUAGES:
        s += f" Any spoken dialogue is in {p['language']}."
    return s


# ---------------------------------------------------------------- elements (@Name library)

elements: list[dict] = json.loads(ELEMENTS_FILE.read_text()) if ELEMENTS_FILE.exists() else []
MENTION_RE = re.compile(r"@([A-Za-z0-9_]+)")


def save_elements():
    tmp = ELEMENTS_FILE.with_name("elements.tmp")
    tmp.write_text(json.dumps(elements, indent=1))
    tmp.replace(ELEMENTS_FILE)


def mentioned(prompt):
    names = {e["name"].lower(): e for e in elements}
    out = []
    for m in MENTION_RE.finditer(prompt):
        e = names.get(m.group(1).lower())
        if e and e not in out:
            out.append(e)
    return out


def resolve(kind, p):
    """Work out what actually runs: the prompt with @mentions and presets applied, plus the images to use."""
    prompt = p["prompt"].strip()
    if prompt and prompt[-1] not in ".!?" and preset_text(p, kind):
        prompt += "."
    mention = mentioned(prompt)
    if kind == "image":
        refs = list(p.get("refs") or [])
        for e in mention:
            if e["image"] not in refs:
                refs.append(e["image"])
            k = refs.index(e["image"])
            prompt = re.sub(rf"@{re.escape(e['name'])}\b", f"{e['name']} (the {e['kind']} shown in <ref_image_{k}>)", prompt, flags=re.I)
        if len(refs) > 10:
            raise HTTPException(400, "Too many reference images: references plus @elements must be 10 or fewer.")
        return {"prompt": prompt + preset_text(p, kind), "refs": refs}
    guides = [p["look_image"]] if p.get("look_image") else []
    for e in mention:
        if e["image"] not in guides:
            guides.append(e["image"])
        prompt = re.sub(rf"@{re.escape(e['name'])}\b", e["name"], prompt, flags=re.I)
    return {"prompt": prompt + preset_text(p, kind), "guides": guides}

# ---------------------------------------------------------------- job store

lock = threading.Lock()
jobs: dict[str, dict] = {}
queue: list[str] = []
wake = threading.Event()
current = {"id": None, "proc": None}


save_lock = threading.Lock()


def save_state():
    with lock:
        data = json.dumps(list(jobs.values()), indent=1)
    with save_lock:  # the worker and request threads both save; take turns
        tmp = STATE_FILE.with_name(f"jobs.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(data)
        tmp.replace(STATE_FILE)


def load_state():
    if not STATE_FILE.exists():
        return
    for j in json.loads(STATE_FILE.read_text()):
        if j["status"] in ("queued", "running"):
            j["status"] = "failed"
            j["error"] = "Interrupted: the studio was restarted."
        jobs[j["id"]] = j


def update(job_id, **kw):
    with lock:
        jobs[job_id].update(kw)
    save_state()


# Scenes: {id: {"id", "name", "created", "updated", "settings", "entries", "assemblies"}}. See the Scene section below.
scenes: dict[str, dict] = {}


def save_scenes():
    with lock:
        data = json.dumps(list(scenes.values()), indent=1)
    with save_lock:
        tmp = SCENES_FILE.with_name(f"scenes.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(data)
        tmp.replace(SCENES_FILE)


def load_scenes():
    if SCENES_FILE.exists():
        for sc in json.loads(SCENES_FILE.read_text()):
            scenes[sc["id"]] = sc


# ---------------------------------------------------------------- ComfyUI (images)


def comfy(path, body=None):
    return COMFYUI.call(path, body)


def comfy_up():
    return COMFYUI.up()


def comfy_free():
    try:
        comfy("/free", {"unload_models": True, "free_memory": True})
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


def image_size(path):
    """(width, height) of an image file, via macOS sips."""
    out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)], capture_output=True, text=True).stdout
    w = re.search(r"pixelWidth: (\d+)", out)
    h = re.search(r"pixelHeight: (\d+)", out)
    if not (w and h):
        raise RuntimeError(f"Could not read the size of {Path(path).name}.")
    return int(w.group(1)), int(h.group(1))


def ensure_comfy(job):
    """Start Backlot's own ComfyUI if it is not answering yet; the job shows "Starting ComfyUI" meanwhile."""
    COMFYUI.ensure(on_stage=lambda stage: update(job["id"], stage=stage))


def record_inputs(job, label, inputs):
    """Test mode: keep on the job what the real runner would have received, one entry per phase.

    job["runner_inputs"] = {phase: {"prompt", "start_image", "end_image", "refs", ...}}, where phase is the stage label
    in snake case ("start_frame", "final_frame", "video") or the job type for a single-runner job ("image", "video",
    "plan", "enhance", "assemble"). An assemble record adds files, width, height and fps. Video phases add seconds, frames, fps, width and height; an Extend adds extend_source and
    extend_seconds to the same record."""
    phase = label.strip().rstrip(":").strip().lower().replace(" ", "_") or job["type"]
    with lock:
        job.setdefault("runner_inputs", {})[phase] = inputs
    save_state()


def fake_image(job, p, run, label, span):
    """Test mode: a flat 256 px image at the requested aspect, made instantly with ffmpeg."""
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    record_inputs(job, label, {"prompt": run["prompt"], "start_image": None, "end_image": None, "refs": list(run["refs"]),
                               "mask": p.get("mask"), "size": p["size"]})
    name = f"test_{job['id'][:6]}_{uuid.uuid4().hex[:4]}.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x{job['seed'] % 0xFFFFFF:06x}:s={W // 4}x{H // 4}",
                    "-frames:v", "1", str(IMAGE_DIR / name)], check=True)
    update(job["id"], progress=span[1], stage=label + "Test image")
    return {"kind": "image", "file": name, "url": f"/files/images/{name}"}


def fake_video(job, p, run, label, span):
    """Test mode: a tiny clip of the requested length (the start image if given, else a test pattern) with a tone."""
    secs = 2 if p["seconds"] == "auto" else float(p["seconds"])
    W, H = video_dims(p)
    fps = int(p.get("fps") or 24)
    record_inputs(job, label, {"prompt": run["prompt"], "start_image": p.get("image"), "end_image": p.get("end_image"),
                               "refs": list(run["guides"]), "seconds": p["seconds"], "frames": video_frames(p["seconds"], fps),
                               "fps": fps, "width": W, "height": H})
    name = f"test_{job['id'][:6]}.mp4"
    src = ["-loop", "1", "-i", p["image"]] if p.get("image") else ["-f", "lavfi", "-i", "testsrc=s=160x96"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *src, "-f", "lavfi", "-i", "sine=f=440", "-t", str(secs),
                    "-vf", "scale=160:-2", "-pix_fmt", "yuv420p", "-shortest", str(VIDEO_DIR / name)], check=True)
    update(job["id"], progress=span[1], stage=label + "Test video")
    return {"kind": "video", "file": name, "url": f"/files/videos/{name}"}


def run_image(job, p=None, run=None, label="", span=(0.0, 1.0)):
    """Render one FLUX image. Director jobs pass their own params, prompt, stage label and progress span."""
    p = p or job["params"]
    if TEST_MODE:
        run = run or job.get("run") or {"prompt": p["prompt"], "refs": p.get("refs") or []}
        return fake_image(job, p, run, label, span)
    ensure_comfy(job)
    lo, hi = span
    client = uuid.uuid4().hex
    with ws_connect(f"{COMFYUI.ws_url}?clientId={client}", open_timeout=10) as ws:
        run = run or job.get("run") or {"prompt": p["prompt"], "refs": p.get("refs") or []}
        refs = run["refs"]
        if refs:
            update(job["id"], stage=f"{label}Uploading {len(refs)} reference image(s)")
        ref_names = [comfy_upload(r) for r in refs]
        mask_name = orig_size = None
        if p.get("mask") and refs:  # area edit: the mask matches the original (ref 0) pixel for pixel
            mask_name, orig_size = comfy_upload(p["mask"]), image_size(refs[0])
        res = comfy("/prompt", {"prompt": image_graph(p, job["seed"], ref_names, run["prompt"], mask_name, orig_size),
                                "client_id": client})
        pid = res["prompt_id"]
        update(job["id"], comfy_prompt_id=pid, stage=f"{label}Loading models")
        while True:
            try:
                msg = ws.recv(timeout=5)
            except TimeoutError:
                msg = None
            if job.get("cancel"):
                raise RuntimeError("Cancelled")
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
            return {"kind": "image", "file": im["filename"], "url": f"/files/images/{im['filename']}"}
    raise RuntimeError("ComfyUI finished without an image.")


# ---------------------------------------------------------------- LTX (video)

STEP_RE = re.compile(r"(\d+)/(\d+) \[")
SECTION_RE = re.compile(r"^\[([^\]]+)\] \.\.\.")


def video_frames(seconds, fps=24):
    """Frame count on LTX's 8k+1 grid for a length in seconds (None = let the model choose)."""
    if seconds == "auto":
        return None
    n = round(float(seconds) * fps / 8)
    return max(n, 1) * 8 + 1


def video_dims(p):
    aspect = LEGACY_VIDEO.get(p["size"], p["size"])
    return VIDEO_SIZES[p.get("res") or "720p"][aspect]


def run_video(job, p=None, run=None, label="", span=(0.0, 1.0)):
    p = p or job["params"]
    if TEST_MODE:
        run = run or job.get("run") or {"prompt": p["prompt"], "guides": [p["look_image"]] if p.get("look_image") else []}
        return fake_video(job, p, run, label, span)
    comfy_free()  # give LTX the memory ComfyUI was holding
    W, H = video_dims(p)
    fps = int(p.get("fps") or 24)
    run = run or job.get("run") or {"prompt": p["prompt"], "guides": [p["look_image"]] if p.get("look_image") else []}
    name = f"studio_{time.strftime('%Y%m%d_%H%M%S')}_{job['id'][:6]}.mp4"
    cmd = ["uv", "run", "ltx-2-mlx", "generate", "--model", str(LTX_MODEL),
           "--two-stage" if p["quality"] == "final" else "--distilled",
           "-p", run["prompt"], "-H", str(H), "-W", str(W), "--frame-rate", str(fps),
           "--seed", str(job["seed"]), "-o", str(VIDEO_DIR / name)]
    frames = video_frames(p["seconds"], fps)
    if frames:
        cmd += ["-f", str(frames)]
    if p.get("res") == "1080p" or (p["seconds"] != "auto" and float(p["seconds"]) > 8):
        cmd += ["--tile-spatial", "2"]  # upstream advice for 1080p or clips over 8 s
    if p.get("image"):
        cmd += ["--image", p["image"], "0", "1.0"]
    if p.get("end_image"):
        cmd += ["--image", p["end_image"], "last", "1.0", "guide"]
    for i, g in enumerate(run["guides"]):  # look reference and @elements: stills just before the shot
        cmd += ["--image", g, str(-1 - i), "1.0", "guide"]
    return run_ltx(job, cmd, name, label, span)


def run_ltx(job, cmd, name, label, span):
    """Run one ltx-2-mlx command in LTX_DIR, turning its log into stage and progress updates; returns the video result."""
    lo, hi = span
    out = VIDEO_DIR / name
    log_path = VIDEO_DIR / (name + ".log")
    proc = subprocess.Popen(cmd, cwd=LTX_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=True)
    current["proc"] = proc
    stage, passes, buf = "Starting", 0, b""
    with open(log_path, "wb") as log:
        while True:
            ch = proc.stdout.read(1)
            if not ch:
                break
            log.write(ch)
            if ch not in (b"\r", b"\n"):
                buf += ch
                continue
            line = buf.decode(errors="replace").strip()
            buf = b""
            if not line:
                continue
            sm = SECTION_RE.match(line)
            if sm:
                stage = sm.group(1)
                update(job["id"], stage=label + stage)
            m = STEP_RE.search(line)
            if m and "Denoising" in line:
                a, b = int(m.group(1)), int(m.group(2))
                if a == 0:
                    passes += 1
                stage_name = "Stage 1 (half resolution)" if passes <= 1 else "Stage 2 (full resolution)"
                # stage 1 ~ 60% of the time, stage 2 ~ 35%, decode ~ 5%
                frac = (a / b) * 0.6 if passes <= 1 else 0.6 + (a / b) * 0.35
                update(job["id"], progress=lo + (hi - lo) * frac, stage=f"{label}{stage_name}, step {a}/{b}")
            elif line.startswith("Saved to:"):
                update(job["id"], progress=hi, stage=label + "Saved")
    code = proc.wait()
    current["proc"] = None
    if job.get("cancel"):
        raise RuntimeError("Cancelled")
    if code != 0 or not out.exists():
        tail = log_path.read_text(errors="replace")[-600:]
        raise RuntimeError(f"Video generation failed (exit {code}). Log: {log_path}\n{tail}")
    return {"kind": "video", "file": name, "url": f"/files/videos/{name}"}


# ---------------------------------------------------------------- Extend (a finished video, longer from its last moment)

EXTEND_FROM = ("video", "director", "extend")  # job types whose result is one video file
EXTEND_CARRY = 25  # pixel frames of the source that LTX pins at the start of the new window


def extend_frames(seconds, fps):
    """Latent frames to add for a length in seconds: LTX appends 8 pixel frames per latent frame."""
    return max(1, round(float(seconds) * fps / 8))


def extend_estimate(p):
    """Distilled extend denoises only the new window (the source's last 25 frames plus the added ones), so it costs
    about what a draft clip of that window costs, with the same measured numbers as estimate()."""
    W, H = video_dims(p)
    fps = int(p.get("fps") or 24)
    window = EXTEND_CARRY + 8 * extend_frames(p["extend_seconds"], fps)
    video = 30 + 192 * (W * H * window) / (1280 * 704 * 97)
    if p.get("res") == "1080p":
        video *= 1.15
    return {"frames": 0, "video": round(video), "total": round(video)}


def extend_inputs(job, p):
    """What the extend runner receives, recorded in test mode in the video record shape plus the extend fields."""
    W, H = video_dims(p)
    fps = int(p.get("fps") or 24)
    k = extend_frames(p["extend_seconds"], fps)
    return {"prompt": p["prompt"], "start_image": None, "end_image": None, "refs": [], "seconds": str(p["extend_seconds"]),
            "frames": 8 * k, "fps": fps, "width": W, "height": H,
            "extend_source": p["extend_source"], "extend_seconds": p["extend_seconds"]}


def fake_extend(job, p):
    """Test mode: the source clip unchanged, then the added seconds of test pattern and tone, joined with ffmpeg."""
    record_inputs(job, "", extend_inputs(job, p))
    src = p["extend_source"]
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration",
                            "-of", "json", src], capture_output=True, text=True, check=True).stdout
    info = json.loads(probe)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    secs = str(p["extend_seconds"])
    name = f"test_{job['id'][:6]}_ext.mp4"
    inputs = ["-i", src, "-f", "lavfi", "-i", f"testsrc=s={v['width']}x{v['height']}:r={v['r_frame_rate']}:d={secs}",
              "-f", "lavfi", "-i", f"sine=f=660:d={secs}"]
    if any(s["codec_type"] == "audio" for s in info["streams"]):
        a0 = "[0:a]"
    else:  # a silent source gets silence of its own length, so the tone still starts where the new seconds do
        inputs += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono"]
        a0 = f"[3:a]atrim=0:{info['format']['duration']},"
    graph = (f"[0:v]format=yuv420p,setsar=1[v0];{a0}aresample=44100,aformat=channel_layouts=mono[a0];"
             f"[1:v]format=yuv420p,setsar=1[nv];[2:a]aresample=44100,aformat=channel_layouts=mono[na];"
             f"[v0][a0][nv][na]concat=n=2:v=1:a=1[v][a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                    "-pix_fmt", "yuv420p", str(VIDEO_DIR / name)], check=True)
    update(job["id"], progress=1.0, stage="Test extend")
    return {"kind": "video", "file": name, "url": f"/files/videos/{name}"}


def run_extend(job):
    """An Extend; for the last Shot of a Scene it also saves the new last frame, so a Continue can follow it."""
    result = run_extend_video(job)
    if job["params"].get("scene_extend"):
        result["final"] = last_frame(VIDEO_DIR / result["file"], job)
    return result


def last_frame(video, job):
    """Save the last frame of a video as a PNG in the images folder: {"file", "url"} like a Director final frame."""
    name = f"lastframe_{time.strftime('%Y%m%d_%H%M%S')}_{job['id'][:6]}.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.5", "-i", str(video), "-update", "1",
                    str(IMAGE_DIR / name)], check=True)
    return {"file": name, "url": f"/files/images/{name}"}


def run_extend_video(job):
    """LTX extend in distilled mode: the source is kept as it is and only the new window is generated."""
    p = job["params"]
    if TEST_MODE:
        return fake_extend(job, p)
    comfy_free()  # give LTX the memory ComfyUI was holding
    fps = int(p.get("fps") or 24)
    name = f"studio_{time.strftime('%Y%m%d_%H%M%S')}_{job['id'][:6]}.mp4"
    cmd = ["uv", "run", "ltx-2-mlx", "extend", "--model", str(LTX_MODEL), "--distilled",
           "-p", p["prompt"], "--video", p["extend_source"], "--extend-frames", str(extend_frames(p["extend_seconds"], fps)),
           "--seed", str(job["seed"]), "-o", str(VIDEO_DIR / name)]
    return run_ltx(job, cmd, name, "", (0.0, 1.0))


# ---------------------------------------------------------------- Director (plan a shot, then frames + video)

STUDIO_DIR = APP_DIR
PLANNER = STUDIO_DIR / "planner.py"
DIRECTOR_SYSTEM = STUDIO_DIR / "director_system.txt"
PLAN_KEYS = ["title", "camera_move", "start_frame", "final_frame", "motion", "why"]


def planner_env():
    """The planner reads its model from STUDIO_PLANNER_MODEL; an explicit override (a tiny test model) wins over the config."""
    return dict(os.environ, STUDIO_PLANNER_MODEL=os.environ.get("STUDIO_PLANNER_MODEL") or str(PLANNER_MODEL))


def plain_names(text):
    """@Mika -> Mika for text that goes to the planner (the element images are added later)."""
    return MENTION_RE.sub(lambda m: m.group(1), text)


def is_continue(p):
    """A Scene Shot joined to the previous Shot by a Continue: it starts on that Shot's final frame."""
    return (p.get("scene") or {}).get("join") == "continue"


def director_brief(p):
    parts = [f"WHO: {plain_names(p['who'])}", f"WHERE: {plain_names(p['where'])}", f"WHAT: {plain_names(p['what'])}"]
    named = " ".join([p.get("who", ""), p.get("where", ""), p.get("what", "")]).lower()
    extra = [n for n in p.get("elements") or [] if n.lower() not in named]
    if extra:  # Scene Elements the Creator did not name again in this Shot
        parts.append("ALSO IN THE SCENE: " + ", ".join(extra))
    if p.get("style") in STYLES:
        parts.append(f"STYLE: {STYLES[p['style']]}")
    if p.get("genre") in GENRES:
        parts.append(f"GENRE: {p['genre']}")
    if p.get("color") in COLORS:
        parts.append(f"COLOR: {COLORS[p['color']]}")
    if p.get("tempo") in TEMPOS:
        parts.append(f"TEMPO: {TEMPOS[p['tempo']]}")
    if p.get("language") in LANGUAGES:
        parts.append(f"DIALOGUE LANGUAGE: {p['language']}")
    if p.get("camera") in CAMERAS:
        parts.append(f"CAMERA MOVE (requested, use it): {CAMERAS[p['camera']]}")
    parts.append(f"ASPECT RATIO: {p['size']}")
    parts.append("LENGTH: " + ("about 5 seconds" if p["seconds"] == "auto" else f"{p['seconds']} seconds"))
    prev = p.get("previous")
    if prev:  # a Scene Shot: what the previous Shot ended on, so continuity is planned
        parts.append(f"PREVIOUS SHOT, LAST FRAME: {plain_names(prev['final_frame'])}")
        parts.append(f"PREVIOUS SHOT, MOTION: {plain_names(prev['motion'])}")
        if is_continue(p):
            parts.append("JOIN: Continue. This shot starts exactly on the previous shot's last frame, which already exists: "
                         "start_frame must describe that frame as it is.")
        else:
            parts.append("JOIN: Cut. A new angle on the same characters, place and look, with no shared frame.")
    return "\n".join(parts)


def director_elements(p):
    """Elements named with @ in Who / Where / What, in order of first mention, then a Scene's Elements (p["elements"],
    names) that this Shot did not mention, so a Shot added to a Scene keeps the Scene's Elements."""
    scene_names = " ".join("@" + n for n in p.get("elements") or [])
    return mentioned(" ".join([p.get("who", ""), p.get("where", ""), p.get("what", ""), scene_names]))


def frame_prompt(caption, ents, offset):
    """Point each element's name in a frame caption at its reference image."""
    caption = plain_names(caption)
    for k, e in enumerate(ents):
        tag = f"{e['name']} (the {e['kind']} shown in <ref_image_{k + offset}>)"
        pat = re.compile(rf"\b{re.escape(e['name'])}\b", re.I)
        if pat.search(caption):
            caption = pat.sub(tag, caption, count=1)
        else:
            caption = caption.rstrip(" .") + f". Featuring {tag}."
    return caption


def estimate(p):
    """Rough render time in seconds from measured runs: FLUX ~75 s per frame, LTX 720p 4 s draft 192 s, final 1260 s."""
    W, H = video_dims(p)
    fps = int(p.get("fps") or 24)
    frames = video_frames(5 if p["seconds"] == "auto" else p["seconds"], fps)
    scale = (W * H * frames) / (1280 * 704 * 97)
    video = 30 + (1260 if p["quality"] == "final" else 192) * scale
    if p.get("res") == "1080p" or (p["seconds"] != "auto" and float(p["seconds"]) > 8):
        video *= 1.15  # spatial tiling overhead
    frames_s = (1 if is_continue(p) else 2) * 75  # a Continue reuses the previous final frame as its start
    return {"frames": round(frames_s), "video": round(video), "total": round(frames_s + video)}


def anchor_start(plan, p):
    """A Continue Shot's start frame is the previous Shot's final frame, which already exists: its caption is that frame's."""
    if is_continue(p) and p.get("previous"):
        plan["start_frame"] = p["previous"]["final_frame"]


def run_plan(job):
    p = job["params"]
    if TEST_MODE and not os.environ.get("STUDIO_PLANNER_MODEL"):  # wiring tests: no LLM at all
        ents = director_elements(p)
        who = plain_names(p["who"]).split(",")[0]
        plan = {"title": "Test plan", "camera_move": "slow push-in",
                "start_frame": f"Medium shot of {who} before the action. " + plain_names(p["where"]),
                "final_frame": f"Close-up of {who} after: {plain_names(p['what'])}. " + plain_names(p["where"]),
                "motion": "SOUND. Room tone. ACTION. 0-1s " + plain_names(p["what"]) + " TALK. No dialogue.",
                "why": f"Canned test plan ({len(ents)} element(s) mentioned)."}
        anchor_start(plan, p)
        record_inputs(job, "", {"prompt": director_brief(p), "start_image": None, "end_image": None, "refs": []})
        update(job["id"], progress=1.0, stage="Test plan")
        return {"kind": "plan", "plan": plan, "brief": director_brief(p), "seconds": 0, "estimate": estimate(p)}
    comfy_free()  # the planner needs GPU memory too
    update(job["id"], stage="Planning the shot (Qwen 3.5 9B)", progress=0.1)
    req = {"system": DIRECTOR_SYSTEM.read_text(), "brief": director_brief(p), "seed": job["seed"]}
    proc = subprocess.Popen(["uv", "run", "python", str(PLANNER)], cwd=LTX_DIR, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, env=planner_env())
    current["proc"] = proc
    out, err = proc.communicate(json.dumps(req))
    current["proc"] = None
    if job.get("cancel"):
        raise RuntimeError("Cancelled")
    line = next((l for l in reversed(out.splitlines()) if l.startswith("{")), None)
    if proc.returncode != 0 or not line:
        raise RuntimeError(f"Planner failed (exit {proc.returncode}).\n{err[-800:]}")
    res = json.loads(line)
    plan = res["plan"]
    if not plan:  # keep the raw reply so the user can still edit it into a plan
        plan = {k: "" for k in PLAN_KEYS}
        plan.update(title="Unparsed plan", motion=res["raw"].strip()[:2000],
                    why="The planner did not return valid JSON. Edit the fields by hand.")
    anchor_start(plan, p)
    return {"kind": "plan", "plan": plan, "brief": req["brief"], "seconds": res["seconds"],
            "estimate": estimate(p)}


def run_director(job):
    p = job["params"]
    plan = p["plan"]
    ents = director_elements(p)
    imgs = [e["image"] for e in ents]
    img_p = {"size": LEGACY_VIDEO.get(p["size"], p["size"]), "quality": "fast"}
    style = preset_text(p, "image")
    if is_continue(p):  # starts exactly on the previous Shot's final frame: reuse that file, render no start frame
        start = dict(p["previous"]["final"])
        start_path = str(IMAGE_DIR / start["file"])
        if not Path(start_path).is_file():
            raise RuntimeError(f"The previous Shot's final frame is missing: {start['file']}")
    else:
        start = run_image(job, img_p, {"prompt": frame_prompt(plan["start_frame"], ents, 0) + style, "refs": imgs},
                          "Start frame: ", (0.0, 0.08))
        start_path = str(IMAGE_DIR / start["file"])
    update(job["id"], partial={"start": start})
    # The final frame gets identity from the Element images only. Passing the start frame as a reference made
    # FLUX Klein copy its pose and composition (verified with a real render), so the payoff never appeared.
    final_prompt = frame_prompt(plan["final_frame"], ents, 0) + style
    final = run_image(job, img_p, {"prompt": final_prompt, "refs": imgs}, "Final frame: ", (0.08, 0.16))
    update(job["id"], partial={"start": start, "final": final})
    vp = dict(p, image=start_path, end_image=str(IMAGE_DIR / final["file"]), look_image=None)
    motion = plan["motion"].strip()
    if plan.get("camera_move") and plan["camera_move"].lower() not in motion.lower():
        motion = f"Camera: {plan['camera_move']}. " + motion
    if motion and motion[-1] not in ".!?":
        motion += "."
    # the plan already carries the camera move, so the camera preset is not repeated here
    video = run_video(job, vp, {"prompt": plain_names(motion) + preset_text(dict(p, camera="auto"), "video"), "guides": []},
                      "Video: ", (0.16, 1.0))
    return dict(video, kind="director", start=start, final=final)


# ---------------------------------------------------------------- Enhance prompt (same local LLM as the planner)

ENHANCE_SYSTEM = {
    "image": ("You rewrite a short image idea into one vivid, specific prompt for an image model. Describe the subject, setting, "
              "composition and framing, lighting, lens or medium, and mood, in 40 to 90 words of plain prose. Keep every subject, "
              "detail, quoted text and style the user gave. Keep tokens like @Name and <ref_image_0> exactly as written. "
              "Reply with the prompt only: no preamble, no quotes, no Markdown."),
    "video": ("You rewrite a short video idea into one prompt for a text-to-video model with sound. In 50 to 110 words of plain prose, "
              "in time order: the setting and light, the subject and what it does, one clear camera move, and the sounds (ambience, "
              "effects, any short dialogue in quotes). Keep every subject and detail the user gave. Keep tokens like @Name exactly "
              "as written. Reply with the prompt only: no preamble, no quotes, no Markdown."),
}


def clean_text(raw):
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
    text = re.sub(r"^```\w*|```$", "", text, flags=re.M).strip()
    text = re.sub(r"^(here is|here's|prompt:|rewritten prompt:)[^\n]*\n", "", text, flags=re.I).strip()
    return text.strip('"').strip()


def run_enhance(job):
    p = job["params"]
    if TEST_MODE and not os.environ.get("STUDIO_PLANNER_MODEL"):  # wiring tests: no LLM at all
        record_inputs(job, "", {"prompt": p["prompt"], "start_image": None, "end_image": None, "refs": [], "kind": p["kind"]})
        update(job["id"], progress=1.0, stage="Test enhance")
        return {"kind": "text", "text": p["prompt"].strip() + ", enhanced with more detail (test)"}
    comfy_free()  # the LLM needs GPU memory too
    update(job["id"], stage="Enhancing the prompt (Qwen 3.5 9B)", progress=0.2)
    req = {"system": ENHANCE_SYSTEM[p["kind"]], "brief": p["prompt"], "seed": job["seed"], "raw": True, "max_tokens": 400}
    proc = subprocess.Popen(["uv", "run", "python", str(PLANNER)], cwd=LTX_DIR, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, env=planner_env())
    current["proc"] = proc
    out, err = proc.communicate(json.dumps(req))
    current["proc"] = None
    if job.get("cancel"):
        raise RuntimeError("Cancelled")
    line = next((l for l in reversed(out.splitlines()) if l.startswith("{")), None)
    if proc.returncode != 0 or not line:
        raise RuntimeError(f"Enhance failed (exit {proc.returncode}).\n{err[-800:]}")
    text = clean_text(json.loads(line)["raw"])
    if not text:
        raise RuntimeError("The model returned an empty prompt. Try again.")
    return {"kind": "text", "text": text}


# ---------------------------------------------------------------- Scenes (ordered Director Shots joined by Cuts or Continues, assembled)
#
# A Scene record: {"id", "name", "created", "updated",
#   "settings": {"who", "where", "elements": [Element names], "style", "genre", "color", "tempo", "language",
#                "size", "res", "fps", "quality", "seconds"},   taken from the first Shot, shared by every Shot
#   "entries": [{"shot": director job id, "join": None for the first entry, else a JOINS value}],
#   "assemblies": [assemble job ids, oldest first], "collections": [Collection names] (absent until set)}
# Editing (rename, reorder, remove, replace, Extend of the last Shot, delete) is in the Scene editing section below. An
# entry's "shot" is usually a director job; after an Extend of the last Shot it is that extend job (params["scene_extend"]).
# A Shot is added in two steps like any Director Shot: a plan job (params["scene"] = {"id", "join", "after"}) that the
# Creator reviews, then the director job rendered from it, which joins the Scene's entries when it finishes. Both jobs
# also carry params["previous"] = {"shot", "final_frame", "motion", "final"}: the previous Shot's Plan final frame caption
# and motion (for the brief) and its final frame result (a Continue reuses that file as its start frame).

JOINS = ("cut", "continue")
SCENE_KEYS = ("who", "where", "style", "genre", "color", "tempo", "language", "size", "res", "fps", "quality", "seconds")


def scene_settings(p):
    """The settings a Scene takes from its first Shot's params."""
    st = {k: p.get(k) for k in SCENE_KEYS}
    st["elements"] = [e["name"] for e in director_elements(p)]
    return st


def link_shot(job):
    """A finished director job rendered from a Scene plan becomes the Scene's next entry."""
    sc_ref = job["params"].get("scene") or {}
    with lock:
        sc = scenes.get(sc_ref.get("id"))
        if not sc or any(e["shot"] == job["id"] for e in sc["entries"]):
            return
        sc["entries"].append({"shot": job["id"], "join": sc_ref.get("join")})
        sc["updated"] = time.time()
    save_scenes()


def link_extend(job):
    """A finished Extend of a Scene's Shot takes that Shot's place (same position, same Join): the extended video starts
    with the original, so keeping both would show the original twice. The original stays a Generation."""
    ref = job["params"]["scene_extend"]
    with lock:
        sc = scenes.get(ref["scene"])
        e = next((e for e in sc["entries"] if e["shot"] == ref["shot"]), None) if sc else None
        if not e:
            return
        e["shot"] = job["id"]
        sc["updated"] = time.time()
    save_scenes()


def normalize_joins(sc):
    """After a reorder, removal or replacement: the first entry has no Join, and any other entry without one is a Cut."""
    for i, e in enumerate(sc["entries"]):
        if i == 0:
            e["join"] = None
        elif e["join"] is None:
            e["join"] = "cut"
    sc["updated"] = time.time()


def started_after(job):
    """The Shot this one was planned after (params["previous"]["shot"]); an Extend answers for the Shot it extends."""
    seen = set()
    while job and job["type"] == "extend" and job["id"] not in seen:
        seen.add(job["id"])
        job = jobs.get(job["params"].get("extend_of"))
    return ((job or {}).get("params", {}).get("previous") or {}).get("shot")


def shot_previous(shot_id):
    """What a new Shot needs from the Shot before it: {"shot", "final_frame", "motion", "final"}, or None when that Shot
    has no finished final frame. A Director Shot gives its Plan's captions; a Scene Extend gives its source's captions
    plus what was added, and the last frame saved when it finished."""
    prev = jobs.get(shot_id)
    if not prev or prev["status"] != "done" or not (prev.get("result") or {}).get("final"):
        return None
    if prev["type"] == "director" and prev["params"].get("plan"):
        plan = prev["params"]["plan"]
        return {"shot": shot_id, "final_frame": plan["final_frame"], "motion": plan["motion"], "final": prev["result"]["final"]}
    ext = prev["params"].get("scene_extend")
    if prev["type"] == "extend" and ext:
        return {"shot": shot_id, "final_frame": ext["final_frame"], "motion": ext["motion"], "final": prev["result"]["final"]}
    return None


def media_info(path):
    """Duration of the video stream (format duration as a fallback) and whether the file has sound."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,duration", "-of", "json",
                          str(path)], capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    streams = data.get("streams", [])
    v = next((x for x in streams if x.get("codec_type") == "video"), {})
    dur = float(v.get("duration") or data.get("format", {}).get("duration") or 0)
    return dur, any(x.get("codec_type") == "audio" for x in streams)


def run_assemble(job):
    """Concatenate the Scene's Shot videos in order with their sound, re-encoded to the Scene's size and frame rate.

    Plain ffmpeg in real and test mode alike. Each Shot is letterboxed to the common size, and its sound is padded or trimmed
    to its picture (silence for a Shot without sound), so the result lasts exactly the sum of the Shots."""
    p = job["params"]
    W, H = video_dims(p)
    fps = int(p.get("fps") or 24)
    files = p["files"]
    for f in files:
        if not Path(f).is_file():
            raise RuntimeError(f"A Shot's video is missing: {f}")
    if TEST_MODE:
        record_inputs(job, "", {"prompt": p["prompt"], "start_image": None, "end_image": None, "refs": [], "files": list(files),
                                "width": W, "height": H, "fps": fps})
    update(job["id"], stage="Joining the Shots", progress=0.1)
    inputs, chains, pads, total, n = [], [], [], 0.0, 0  # n = ffmpeg input index
    for i, f in enumerate(files):
        dur, has_audio = media_info(f)
        total += dur
        vi = ai = n
        inputs += ["-i", f]
        n += 1
        if not has_audio:  # silence as long as the picture, so the concat stays in step
            ai = n
            inputs += ["-f", "lavfi", "-t", f"{dur:.6f}", "-i", "anullsrc=r=48000:cl=stereo"]
            n += 1
        chains.append(f"[{vi}:v:0]trim=duration={dur:.6f},setpts=PTS-STARTPTS,scale={W}:{H}:force_original_aspect_ratio=decrease,"
                      f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[v{i}]")
        chains.append(f"[{ai}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,"
                      f"atrim=duration={dur:.6f},asetpts=PTS-STARTPTS[a{i}]")
        pads.append(f"[v{i}][a{i}]")
    graph = ";".join(chains) + ";" + "".join(pads) + f"concat=n={len(files)}:v=1:a=1[v][a]"
    name = f"scene_{time.strftime('%Y%m%d_%H%M%S')}_{job['id'][:6]}.mp4"
    out = VIDEO_DIR / name
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "veryfast" if TEST_MODE else "medium", "-crf", "18", "-r", str(fps),
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, start_new_session=True)
    current["proc"] = proc
    _, err = proc.communicate()
    current["proc"] = None
    if job.get("cancel"):
        out.unlink(missing_ok=True)
        raise RuntimeError("Cancelled")
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"Assembling the Scene failed (exit {proc.returncode}).\n{err[-800:]}")
    update(job["id"], progress=1.0, stage="Assembled")
    return {"kind": "video", "file": name, "url": f"/files/videos/{name}", "scene": p["scene_id"], "seconds": round(total, 3)}


# ---------------------------------------------------------------- worker


def worker():
    while True:
        wake.wait()
        with lock:
            job_id = queue.pop(0) if queue else None
            if not queue:
                wake.clear()
        if not job_id:
            continue
        job = jobs[job_id]
        if job.get("cancel"):
            continue
        current["id"] = job_id
        update(job_id, status="running", started=time.time(), stage="Starting", progress=0.0)
        try:
            runner = {"image": run_image, "video": run_video, "plan": run_plan, "director": run_director,
                      "enhance": run_enhance, "extend": run_extend, "assemble": run_assemble}[job["type"]]
            result = runner(job)
            update(job_id, status="done", finished=time.time(), result=result, progress=1.0, stage="Done")
            if job["type"] == "director" and job["params"].get("scene"):
                link_shot(job)
            if job["type"] == "extend" and job["params"].get("scene_extend"):
                link_extend(job)
            root_id = job["params"].get("edit_of")
            if root_id and root_id in jobs:
                with lock:
                    root = jobs[root_id]
                    if "versions" not in root:
                        root["versions"] = [dict(root["result"], instruction=None)]
                        root["vidx"] = 0
                    # a new edit after an undo replaces the redo branch (its files stay on disk)
                    del root["versions"][root["vidx"] + 1:]
                    version = dict(result, instruction=job["params"]["instruction"])
                    if "runner_inputs" in job:  # test mode: keep what the runner received once the edit job is gone
                        version["runner_inputs"] = job["runner_inputs"]
                    root["versions"].append(version)
                    set_version(root, len(root["versions"]) - 1)
                    jobs.pop(job_id)  # the edit lives on as a version of its root card
                save_state()
        except Exception as e:  # noqa: BLE001 - every failure is shown to the user
            update(job_id, status="cancelled" if job.get("cancel") else "failed",
                   finished=time.time(), error=str(e)[:2000])
        finally:
            current["id"] = None


# ---------------------------------------------------------------- API

app = FastAPI(title=NAME)


class Presets(BaseModel):
    style: str = "auto"
    genre: str = "auto"
    color: str = "auto"
    tempo: str = "auto"
    language: str = "auto"
    camera: str = "auto"  # a CAMERAS key, video only


class ImageReq(Presets):
    prompt: str
    size: str = "1:1"  # an aspect ratio, or "ref": match the first reference image
    count: int = 1
    quality: str = "fast"  # fast = distilled, max = base
    seed: int = -1
    refs: list[str] = []  # absolute paths of reference images, up to 10
    edit_of: str | None = None  # job id of the image being edited (its current version is ref 0)


class VideoReq(Presets):
    prompt: str
    size: str = "16:9"  # aspect ratio
    res: str = "720p"
    fps: int = 24
    count: int = 1
    quality: str = "draft"  # draft = distilled, final = two-stage
    seconds: str = "4"  # 1 to 20, or "auto"
    seed: int = -1
    image: str | None = None  # absolute path of a start image (first frame)
    end_image: str | None = None  # last frame the video should arrive at
    look_image: str | None = None  # look/identity reference, guides without being shown


def enqueue(kind, params, seed, run=None, front=False):
    job_id = uuid.uuid4().hex
    job = {"id": job_id, "type": kind, "params": params, "status": "queued", "created": time.time(),
           "seed": seed if seed >= 0 else random.randint(0, 2**31 - 1), "progress": 0.0, "stage": "Queued"}
    if run:
        job["run"] = run
    with lock:
        jobs[job_id] = job
        if front:  # runs next, after the job in progress (never at the same time)
            queue.insert(0, job_id)
        else:
            queue.append(job_id)
        wake.set()
    save_state()
    return job


@app.post("/api/image")
def new_image(r: ImageReq):
    if not r.prompt.strip():
        raise HTTPException(400, "Prompt is empty.")
    if (r.size not in IMAGE_SIZES and r.size != "ref") or r.quality not in ("fast", "max"):
        raise HTTPException(400, "Unknown size or quality.")
    if r.size == "ref" and not r.refs:
        raise HTTPException(400, "\"Match first reference\" needs at least one reference image.")
    if len(r.refs) > 10:
        raise HTTPException(400, "Use at most 10 reference images.")
    for f in r.refs:
        if not Path(f).is_file():
            raise HTTPException(400, f"Reference image not found: {f}")
    if not 1 <= r.count <= 4:
        raise HTTPException(400, "Count must be 1 to 4.")
    params = r.model_dump(exclude={"count"})
    run = resolve("image", params)
    return [enqueue("image", params, r.seed + i if r.seed >= 0 else -1, run) for i in range(r.count)]


@app.post("/api/video")
def new_video(r: VideoReq):
    if not r.prompt.strip():
        raise HTTPException(400, "Prompt is empty.")
    check_video_settings(r)
    if not 1 <= r.count <= 4:
        raise HTTPException(400, "Count must be 1 to 4.")
    for f, label in ((r.image, "Start image"), (r.end_image, "End frame"), (r.look_image, "Look reference")):
        if f and not Path(f).is_file():
            raise HTTPException(400, f"{label} not found.")
    params = r.model_dump(exclude={"count"})
    run = resolve("video", params)
    return [enqueue("video", params, r.seed + i if r.seed >= 0 else -1, run) for i in range(r.count)]


class DirectorReq(Presets):
    who: str
    where: str
    what: str
    size: str = "16:9"
    res: str = "720p"
    fps: int = 24
    quality: str = "draft"
    seconds: str = "5"
    seed: int = -1


def check_video_settings(r):
    if LEGACY_VIDEO.get(r.size, r.size) not in ASPECTS or r.res not in VIDEO_SIZES or r.quality not in ("draft", "final"):
        raise HTTPException(400, "Unknown aspect ratio, resolution or quality.")
    if r.fps not in (24, 25, 30):
        raise HTTPException(400, "Frame rate must be 24, 25 or 30.")
    if r.seconds != "auto":
        try:
            s = float(r.seconds)
        except ValueError:
            raise HTTPException(400, "Length must be a number of seconds or auto.")
        if not 1 <= s <= 20:
            raise HTTPException(400, "Length must be 1 to 20 seconds.")


@app.post("/api/director/plan")
def director_plan(r: DirectorReq):
    """Queue a shot plan. It goes to the front of the queue so the plan is ready for review quickly."""
    if not (r.who.strip() and r.where.strip() and r.what.strip()):
        raise HTTPException(400, "Fill in Who, Where and What.")
    check_video_settings(r)
    params = r.model_dump()
    params["prompt"] = f"{r.who.strip()} / {r.where.strip()} / {r.what.strip()}"
    return enqueue("plan", params, r.seed, front=True)


@app.post("/api/director/estimate")
def director_estimate(r: DirectorReq):
    check_video_settings(r)
    return estimate(r.model_dump())


class RenderReq(DirectorReq):
    plan_id: str | None = None
    plan: dict


@app.post("/api/director/render")
def director_render(r: RenderReq):
    """Render an approved (and possibly edited) plan: start frame, final frame, then the video."""
    check_video_settings(r)
    plan = {k: str(r.plan.get(k, "")).strip() for k in PLAN_KEYS}
    for k, label in (("start_frame", "Start frame"), ("final_frame", "Final frame"), ("motion", "Motion")):
        if not plan[k]:
            raise HTTPException(400, f"{label} is empty.")
    params = r.model_dump(exclude={"plan"})
    plan_job = jobs.get(r.plan_id) if r.plan_id else None
    sc_ref = (plan_job or {}).get("params", {}).get("scene")
    if sc_ref:  # a Scene Shot: the Scene's shared settings win over whatever the page sent back
        sc = scenes.get(sc_ref["id"])
        if not sc:
            raise HTTPException(404, "This plan's Scene no longer exists.")
        params.update({k: v for k, v in sc["settings"].items() if k != "seconds"})
        params["scene"] = sc_ref
        params["previous"] = plan_job["params"].get("previous")
        if sc_ref.get("join") == "continue":
            if not params["previous"]:
                raise HTTPException(400, "A Continue Shot needs the previous Shot's final frame.")
            anchor_start(plan, params)  # the start frame is the existing one, whatever the page sent back
    params["plan"] = plan
    params["prompt"] = plan["title"] or plan["motion"][:80]
    job = enqueue("director", params, r.seed)
    if r.plan_id and r.plan_id in jobs:
        update(r.plan_id, rendered=job["id"])
    return job


# ---------------------------------------------------------------- Recipes (copy a Generation as text, paste it back)
# A Recipe is plain text: a header line, then "Field: value" lines. A value that runs over several lines continues on
# lines indented by two spaces. Elements appear by @name only; images the Creator supplied appear as "(your image)";
# no file path ever appears. Pasting only returns the request the page would send; nothing is queued.

RECIPE_VERSION = 1
RECIPE_HEADER_RE = re.compile(r"Backlot Recipe v(\S+)", re.I)
YOUR_IMAGE = "(your image)"
RECIPE_KINDS = {"image": "image", "video": "video", "director": "director shot"}
IMAGE_PRESETS = ["style", "genre", "color"]
VIDEO_PRESETS = ["style", "genre", "color", "tempo", "camera", "language"]
PLAN_LABELS = {"title": "Plan title", "camera_move": "Plan camera move", "start_frame": "Plan start frame",
               "final_frame": "Plan final frame", "motion": "Plan motion", "why": "Plan why"}
PRESET_CHOICES = {"style": list(STYLES), "genre": GENRES, "color": list(COLORS), "tempo": list(TEMPOS),
                  "camera": list(CAMERAS), "language": LANGUAGES}
# field label -> request key, per kind, in the order they are written
RECIPE_FIELDS = {
    "image": [("Prompt", "prompt"), ("Aspect ratio", "size"), ("Quality", "quality"), ("Seed", "seed"),
              *((k.capitalize(), k) for k in IMAGE_PRESETS), ("References", "refs"), ("Painted area", "mask"), ("Elements", "elements")],
    "video": [("Prompt", "prompt"), ("Aspect ratio", "size"), ("Resolution", "res"), ("Frame rate", "fps"), ("Seconds", "seconds"),
              ("Quality", "quality"), ("Seed", "seed"), *((k.capitalize(), k) for k in VIDEO_PRESETS),
              ("Start image", "image"), ("End image", "end_image"), ("Look image", "look_image"), ("Elements", "elements")],
    "director": [("Who", "who"), ("Where", "where"), ("What", "what"), ("Aspect ratio", "size"), ("Resolution", "res"),
                 ("Frame rate", "fps"), ("Seconds", "seconds"), ("Quality", "quality"), ("Seed", "seed"),
                 *((k.capitalize(), k) for k in VIDEO_PRESETS), ("Elements", "elements"),
                 *((label, "plan." + k) for k, label in PLAN_LABELS.items())],
}
IMAGE_SLOTS = {"image": "Start image", "end_image": "End image", "look_image": "Look image"}


def recipe_elements(texts):
    """Element names written with @ in the given texts, first mention first, as typed."""
    seen, out = set(), []
    for t in texts:
        for m in MENTION_RE.finditer(t or ""):
            if m.group(1).lower() not in seen:
                seen.add(m.group(1).lower())
                out.append(m.group(1))
    return out


def recipe_text(job):
    """The Recipe of a finished Generation, built from its stored params and seed."""
    kind, p = job["type"], job["params"]
    vals = dict(p, seed=job["seed"])
    if kind == "director":
        vals.update({"plan." + k: (p.get("plan") or {}).get(k, "") for k in PLAN_KEYS})
        names = recipe_elements([p.get("who"), p.get("where"), p.get("what")])
    else:
        names = recipe_elements([p.get("prompt")])
    lines = [f"Backlot Recipe v{RECIPE_VERSION}", f"Kind: {RECIPE_KINDS[kind]}"]
    for label, key in RECIPE_FIELDS[kind]:
        v = vals.get(key)
        if key == "elements":
            v = ", ".join("@" + n for n in names) or "none"
        elif key == "refs":
            v = ", ".join(YOUR_IMAGE for _ in v or []) or "none"
        elif key == "mask":
            if not v:
                continue
            v = YOUR_IMAGE
        elif key in IMAGE_SLOTS:
            v = YOUR_IMAGE if v else "none"
        elif key == "size" and v == "ref":
            v = "match first reference"
        elif key == "size":
            v = LEGACY_VIDEO.get(v, v) if kind != "image" else v
        elif key in PRESET_CHOICES and v in (None, ""):
            v = "auto"
        v = "" if v is None else str(v)
        lines.append(f"{label}: " + "\n  ".join(v.splitlines() or [""]))
    return "\n".join(lines) + "\n"


def recipe_fail(reason):
    raise HTTPException(400, "Not loaded: " + reason)


def recipe_fields(text):
    """Split pasted text into (version, {lowercase field label: (label, value)}), or fail with a plain reason."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    m = RECIPE_HEADER_RE.fullmatch(lines[i].strip()) if i < len(lines) else None
    if not m:
        recipe_fail(f"this is not a Backlot Recipe. A Recipe starts with the line \"Backlot Recipe v{RECIPE_VERSION}\".")
    if m.group(1) != str(RECIPE_VERSION):
        recipe_fail(f"this Recipe is version {m.group(1)}, and this Backlot reads Recipe version {RECIPE_VERSION} only.")
    fields, key, blanks = {}, None, 0
    for n, line in enumerate(lines[i + 1:], start=i + 2):
        if not line.strip():
            blanks += 1
            continue
        if line.startswith((" ", "\t")):
            if key is None:
                recipe_fail(f"line {n} is indented but no field comes before it.")
            label, val = fields[key]
            fields[key] = (label, val + "\n" * (blanks + 1) + (line[2:] if line.startswith("  ") else line.lstrip()))
            blanks = 0
            continue
        blanks = 0
        label, sep, val = line.partition(":")
        if not sep or not label.strip():
            recipe_fail(f"line {n} should look like \"Field: value\" but reads \"{line.strip()[:60]}\".")
        key = label.strip().lower()
        if key in fields:
            recipe_fail(f"the field \"{label.strip()}\" appears twice.")
        fields[key] = (label.strip(), val.strip())
    return int(m.group(1)), fields


def recipe_parse(text):
    """Turn pasted Recipe text into the request the page would send to make the Generation again."""
    _, fields = recipe_fields(text)
    kind_label = fields.pop("kind", (None, ""))[1].lower()
    kind = next((k for k, v in RECIPE_KINDS.items() if v == kind_label or k == kind_label), None)
    if not kind:
        recipe_fail("the Kind must be " + ", ".join(f"\"{v}\"" for v in RECIPE_KINDS.values()) + ".")
    known = {label.lower(): key for label, key in RECIPE_FIELDS[kind]}
    for k, (label, _) in fields.items():
        if k not in known:
            recipe_fail(f"\"{label}\" is not a field of a {RECIPE_KINDS[kind]} Recipe.")
    vals = {known[k]: v for k, (_, v) in fields.items()}
    warnings, reattach = [], []

    if kind == "image":
        req = {"prompt": "", "size": "1:1", "quality": "fast", "seed": -1, "refs": []}
        presets = IMAGE_PRESETS
    else:
        req = {"size": "16:9", "res": "720p", "fps": 24, "quality": "draft", "seconds": "5" if kind == "director" else "4", "seed": -1}
        req.update({"who": "", "where": "", "what": ""} if kind == "director" else
                   {"prompt": "", "image": None, "end_image": None, "look_image": None})
        presets = VIDEO_PRESETS
    req.update({k: "auto" for k in presets})

    for key in ("prompt", "who", "where", "what"):
        if key in req:
            req[key] = vals.get(key, "")
            if not req[key].strip():
                recipe_fail(f"the {key.capitalize()} is empty.")
    if "size" in vals:
        req["size"] = "ref" if vals["size"].lower() == "match first reference" else vals["size"]
    if "quality" in vals:
        req["quality"] = vals["quality"].lower()
    if "res" in vals:
        req["res"] = vals["res"].lower()
    if "seconds" in vals:
        req["seconds"] = vals["seconds"].lower().removesuffix("seconds").removesuffix("s").strip()
    if "fps" in vals:
        try:
            req["fps"] = int(vals["fps"].lower().removesuffix("fps").strip())
        except ValueError:
            recipe_fail(f"the Frame rate \"{vals['fps']}\" is not a number.")
    if "seed" in vals:
        s = vals["seed"].lower()
        if s in ("random", "auto", "-1"):
            req["seed"] = -1
        elif s.isdigit():
            req["seed"] = int(s)
        else:
            recipe_fail(f"the Seed \"{vals['seed']}\" is not a whole number.")
    for k in presets:
        v = vals.get(k, "auto").strip()
        match = next((c for c in PRESET_CHOICES[k] if c.lower() == v.lower()), None)
        if v.lower() in ("auto", "none", ""):
            continue
        if match is None:
            warnings.append(f"{k.capitalize()} \"{v}\" is not one this Backlot knows, so it is set to auto.")
        else:
            req[k] = match

    # settings must be ones the studio accepts, same rules as making the Generation
    if kind == "image":
        if (req["size"] not in IMAGE_SIZES and req["size"] != "ref") or req["quality"] not in ("fast", "max"):
            recipe_fail("the Aspect ratio or Quality is not one Backlot knows.")
    else:
        try:
            check_video_settings(VideoReq(prompt="x", size=req["size"], res=req["res"], fps=req["fps"],
                                          quality=req["quality"], seconds=req["seconds"]))
        except HTTPException as e:
            recipe_fail(e.detail[0].lower() + e.detail[1:])

    # images the Creator supplied are never in a Recipe: list each one to attach again
    if kind == "image":
        refs = [x.strip() for x in vals.get("refs", "none").split(",") if x.strip() and x.strip().lower() != "none"]
        if refs:
            reattach.append({"field": "refs", "label": "Reference image", "count": len(refs)})
            warnings.append(f"This Recipe used {len(refs)} reference image{'s' if len(refs) > 1 else ''} of yours. "
                            "Attach them again for the same result.")
        if vals.get("mask", "none").lower() != "none":
            reattach.append({"field": "mask", "label": "Painted area", "count": 1})
            warnings.append("This Recipe was an area edit. Paint the area again for the same result.")
    elif kind == "video":
        for key, label in IMAGE_SLOTS.items():
            if vals.get(key, "none").lower() != "none":
                reattach.append({"field": key, "label": label, "count": 1})
                warnings.append(f"This Recipe used your own {label.lower()}. Attach it again for the same result.")
    else:
        plan = {k: vals.get("plan." + k, "") for k in PLAN_KEYS}
        for k in ("start_frame", "final_frame", "motion"):
            if not plan[k].strip():
                recipe_fail(f"the {PLAN_LABELS[k]} is empty.")
        req["plan"] = plan

    # Elements are named, never carried: say which ones the Creator does not have
    texts = [req[k] for k in ("prompt", "who", "where", "what") if k in req]
    listed = [x.strip().lstrip("@") for x in vals.get("elements", "none").split(",")]
    names = recipe_elements(texts + [" ".join("@" + x for x in listed if x and x.lower() != "none")])
    have = {e["name"].lower() for e in elements}
    missing = [n for n in names if n.lower() not in have]
    for n in missing:
        warnings.append(f"@{n} is not one of your Elements. Add an Element named {n}, or the result will differ.")
    endpoint = {"image": "/api/image", "video": "/api/video", "director": "/api/director/render"}[kind]
    return {"version": RECIPE_VERSION, "kind": kind, "endpoint": endpoint, "request": req, "elements": names,
            "missing_elements": missing, "reattach": reattach, "warnings": warnings}


@app.get("/api/jobs/{job_id}/recipe")
def get_recipe(job_id: str):
    """The Recipe of a finished image, video or Director Shot, as plain text."""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "No such Generation.")
    if job["type"] not in RECIPE_KINDS or job["status"] != "done":
        raise HTTPException(400, "Only finished images, videos and Director Shots have a Recipe.")
    return {"recipe": recipe_text(job), "kind": job["type"]}


class RecipeReq(BaseModel):
    text: str


@app.post("/api/recipe/parse")
def parse_recipe(r: RecipeReq):
    """Read pasted Recipe text. Returns the filled request plus warnings; changes nothing and queues nothing."""
    if len(r.text) > 100_000:
        recipe_fail("the text is too long to be a Recipe.")
    return recipe_parse(r.text)
class SceneReq(BaseModel):
    from_job: str  # a finished director job: the Scene's first Shot
    name: str = ""


class SceneShotReq(BaseModel):
    what: str  # what happens next; who, where, Elements and Presets come from the Scene
    join: str = "cut"
    seconds: str | None = None  # this Shot's length; the Scene's (the first Shot's) by default
    camera: str = "auto"  # a CAMERAS key for this Shot only
    seed: int = -1


def scene_or_404(scene_id):
    sc = scenes.get(scene_id)
    if not sc:
        raise HTTPException(404, "Scene not found.")
    return sc


def scene_view(sc):
    """A Scene as the page shows it: the stored record, with each entry describing its Shot (and "broken" on a Continue
    whose previous Shot is no longer the one it starts from), "collections", and "pending": Shots added but not yet in
    its entries (a plan to review, a render or an Extend in progress)."""
    pending, entries = [], []
    with lock:
        for j in sorted(jobs.values(), key=lambda j: j["created"]):
            ref = j["params"].get("scene") or {}
            ext = j["params"].get("scene_extend") or {}
            if ext.get("scene") == sc["id"] and j["status"] in ("queued", "running"):
                pending.append({"job": j["id"], "type": "extend", "status": j["status"], "join": None, "extends": ext["shot"]})
            if ref.get("id") != sc["id"]:
                continue
            waiting = j["status"] in ("queued", "running") or (j["type"] == "plan" and j["status"] == "done" and not j.get("rendered"))
            if waiting:
                pending.append({"job": j["id"], "type": j["type"], "status": j["status"], "join": ref.get("join")})
        for i, e in enumerate(sc["entries"]):
            j = jobs.get(e["shot"])
            r = (j or {}).get("result") or {}
            p = (j or {}).get("params") or {}
            src = jobs.get(p.get("extend_of")) if j and j["type"] == "extend" else j
            sp = (src or {}).get("params") or {}
            entries.append(dict(e, type=(j or {}).get("type"), status=(j or {}).get("status", "missing"),
                                title=((src or {}).get("result") or {}).get("title") or (sp.get("plan") or {}).get("title", ""),
                                what=sp.get("what", ""), prompt=p.get("prompt", ""), url=r.get("url"),
                                final=(r.get("final") or {}).get("url"),
                                broken=bool(i and e["join"] == "continue" and j and started_after(j) != sc["entries"][i - 1]["shot"])))
    return dict(sc, entries=entries, collections=sc.get("collections", []), pending=pending)


@app.post("/api/scenes")
def create_scene(r: SceneReq):
    """Start a Scene from a finished Director Shot."""
    job = jobs.get(r.from_job)
    if not job or job["type"] != "director" or job["status"] != "done":
        raise HTTPException(400, "A Scene starts from a finished Director Shot.")
    now = time.time()
    name = r.name.strip() or job["result"].get("title") or job["params"].get("prompt") or "Untitled Scene"
    sc = {"id": uuid.uuid4().hex, "name": name[:120], "created": now, "updated": now, "settings": scene_settings(job["params"]),
          "entries": [{"shot": job["id"], "join": None}], "assemblies": []}
    with lock:
        scenes[sc["id"]] = sc
    save_scenes()
    return scene_view(sc)


@app.get("/api/scenes")
def list_scenes(q: str = "", collection: str = ""):
    """Scenes, most recently updated first. Optional filters: q (words that must all appear in the Scene's name or its
    Shots' prompts, titles and what-happens text) and collection (a Collection name). The page can also filter the
    full list itself: each Scene carries its name, collections and, per entry, title, what and prompt."""
    with lock:
        data = sorted(scenes.values(), key=lambda s: s["updated"], reverse=True)
    views = [scene_view(sc) for sc in data]
    if collection.strip():
        views = [v for v in views if collection.strip().lower() in (c.lower() for c in v["collections"])]
    words = q.lower().split()
    if words:
        def text(v):
            return " ".join([v["name"]] + [" ".join([e["title"], e["what"], e["prompt"]]) for e in v["entries"]]).lower()
        views = [v for v in views if all(w in text(v) for w in words)]
    return {"scenes": views}


@app.get("/api/scenes/{scene_id}")
def get_scene(scene_id: str):
    return scene_view(scene_or_404(scene_id))


@app.post("/api/scenes/{scene_id}/shots")
def add_scene_shot(scene_id: str, r: SceneShotReq):
    """Queue the Plan for the Scene's next Shot. The Creator reviews it, then renders it with /api/director/render
    (plan_id = this job), and the finished Shot joins the Scene."""
    sc = scene_or_404(scene_id)
    if not r.what.strip():
        raise HTTPException(400, "Say what happens next.")
    if r.join not in JOINS:
        raise HTTPException(400, "Join must be one of: " + ", ".join(JOINS) + ".")
    if r.camera != "auto" and r.camera not in CAMERAS:
        raise HTTPException(400, "Unknown camera move.")
    st = sc["settings"]
    req = DirectorReq(**{k: v for k, v in st.items() if k != "elements" and v is not None}, what=r.what,
                      camera=r.camera, seed=r.seed)
    if r.seconds:
        req.seconds = r.seconds
    check_video_settings(req)
    params = req.model_dump()
    params["elements"] = list(st["elements"])
    after = sc["entries"][-1]["shot"]
    params["scene"] = {"id": sc["id"], "join": r.join, "after": after}
    prev = shot_previous(after)
    if prev:  # what the previous Shot ended on: its final frame and motion for the brief, its final frame file for a Continue
        params["previous"] = prev
    elif r.join == "continue":
        raise HTTPException(400, "A Continue needs the previous Shot's final frame, and it is not available.")
    params["prompt"] = f"{req.who.strip()} / {req.where.strip()} / {req.what.strip()}"
    return enqueue("plan", params, r.seed, front=True)


@app.post("/api/scenes/{scene_id}/assemble")
def assemble_scene(scene_id: str):
    """Queue one video of the Scene's Shots in order, with their sound. It becomes a new Generation (job type "assemble");
    the Shots are not changed."""
    sc = scene_or_404(scene_id)
    files, shots = [], []
    for e in sc["entries"]:
        j = jobs.get(e["shot"])
        if not j or j["status"] != "done" or not j.get("result"):
            raise HTTPException(400, "Every Shot in the Scene must be finished before assembling.")
        f = VIDEO_DIR / j["result"]["file"]
        if not f.is_file():
            raise HTTPException(400, f"A Shot's video is missing: {f.name}")
        files.append(str(f))
        shots.append(j["id"])
    st = sc["settings"]
    params = {"prompt": f"Scene: {sc['name']}", "scene_id": sc["id"], "shots": shots, "files": files,
              "size": st["size"], "res": st["res"], "fps": st["fps"], "seconds": "auto"}
    job = enqueue("assemble", params, -1)
    with lock:
        sc["assemblies"].append(job["id"])
        sc["updated"] = time.time()
    save_scenes()
    return job


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, "Use a PNG, JPG or WebP image.")
    dest = UPLOAD_DIR / f"{uuid.uuid4().hex[:10]}{ext}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"path": str(dest)}


class EditReq(BaseModel):
    instruction: str = ""  # empty with a mask is a Remove
    quality: str = "fast"
    mask: str | None = None  # data:image/png;base64 at the image's own size: white = change, black = keep


def save_mask(data_url):
    """Store a browser-painted mask PNG in uploads and return its path."""
    head, _, b64 = data_url.partition(",")
    if head != "data:image/png;base64" or not b64:
        raise HTTPException(400, "The area mask must be a PNG.")
    try:
        raw = base64.b64decode(b64, validate=True)
    except ValueError:
        raise HTTPException(400, "The area mask could not be read.")
    if len(raw) > 40_000_000 or not raw.startswith(b"\x89PNG"):
        raise HTTPException(400, "The area mask is not a valid PNG.")
    dest = UPLOAD_DIR / f"mask_{uuid.uuid4().hex[:10]}.png"
    dest.write_bytes(raw)
    return str(dest)


class EnhanceReq(BaseModel):
    prompt: str
    kind: str = "image"  # image or video


@app.post("/api/enhance")
def enhance(r: EnhanceReq):
    """Queue a prompt rewrite. It runs next (front of the queue); the UI reads result.text and then removes the job."""
    if not r.prompt.strip():
        raise HTTPException(400, "Write a prompt to enhance.")
    if r.kind not in ENHANCE_SYSTEM:
        raise HTTPException(400, "Kind must be image or video.")
    if len(r.prompt) > 4000:
        raise HTTPException(400, "That prompt is too long to enhance.")
    return enqueue("enhance", {"prompt": r.prompt.strip(), "kind": r.kind}, -1, front=True)


# Remove is a Region edit with no description: this fixed change fills the painted area
REMOVE_INSTRUCTION = ("remove what is in the painted area and fill it with what plausibly belongs behind it, "
                      "matching the surroundings")


def current_path(job):
    return str(IMAGE_DIR / job["result"]["file"])


@app.post("/api/jobs/{job_id}/edit")
def edit(job_id: str, r: EditReq):
    """Queue an AI edit of an image result. The result becomes the next version of the same card."""
    root = jobs.get(job_id)
    if not root or root["type"] != "image" or root["status"] != "done":
        raise HTTPException(400, "Only finished images can be edited.")
    instruction = r.instruction.strip()
    if not instruction and not r.mask:
        raise HTTPException(400, "Describe the edit, or paint over something to remove it.")
    if any(j.get("params", {}).get("edit_of") == job_id and j["status"] in ("queued", "running") for j in jobs.values()):
        raise HTTPException(400, "This image already has an edit in progress.")
    change = instruction.rstrip(".") if instruction else REMOVE_INSTRUCTION
    prompt = (f"In <ref_image_0>, {change}. "
              "Keep everything else in the image unchanged: composition, lighting, colors and all other details.")
    params = {"prompt": prompt, "size": "ref", "quality": r.quality, "seed": -1,
              "refs": [current_path(root)], "edit_of": job_id, "instruction": instruction or "Remove"}
    if r.mask:
        params["mask"] = save_mask(r.mask)
    return enqueue("image", params, -1, resolve("image", params))


class ExtendReq(BaseModel):
    seconds: float = 4  # seconds to add, 1 to 20
    prompt: str = ""  # what happens in the added seconds; empty keeps the source's own prompt
    seed: int = -1


def extend_params(job_id, r):
    """Check an Extend request against its source and build the new job's params."""
    src = jobs.get(job_id)
    if not src or src["type"] not in EXTEND_FROM or src["status"] != "done" or not src.get("result"):
        raise HTTPException(400, "Only finished videos can be extended.")
    path = VIDEO_DIR / src["result"]["file"]
    if not path.is_file():
        raise HTTPException(400, "The video file for this Generation is missing.")
    if not 1 <= r.seconds <= 20:
        raise HTTPException(400, "Add 1 to 20 seconds.")
    sp = src["params"]
    W, H = video_dims({"size": sp.get("size", "16:9"), "res": sp.get("res") or "720p"})
    if W % 64 or H % 64:  # LTX's distilled extend renders at the source size on its two-stage grid
        raise HTTPException(400, f"This video is {W}x{H}; Extend needs a size that is a multiple of 64 on both sides, "
                                 "such as 720p 16:9, 9:16 or 1:1, or 1080p 16:9.")
    desc = r.prompt.strip()
    if len(desc) > 4000:
        raise HTTPException(400, "That description is too long.")
    base = (src.get("run") or {}).get("prompt") or sp.get("prompt", "")
    seconds = int(r.seconds) if float(r.seconds).is_integer() else r.seconds
    return {"prompt": plain_names(desc) if desc else base, "description": desc, "extend_of": job_id,
            "extend_source": str(path), "extend_seconds": seconds,
            "size": sp.get("size", "16:9"), "res": sp.get("res") or "720p", "fps": int(sp.get("fps") or 24), "quality": "draft"}


@app.post("/api/jobs/{job_id}/extend/estimate")
def extend_estimate_api(job_id: str, r: ExtendReq):
    """Rough time for an Extend, shown before it runs. Same shape as /api/director/estimate."""
    return extend_estimate(extend_params(job_id, r))


@app.post("/api/jobs/{job_id}/extend")
def extend(job_id: str, r: ExtendReq):
    """Queue an Extend of a finished video. The result is a new Generation; the source is not changed."""
    return enqueue("extend", extend_params(job_id, r), r.seed)


def set_version(root, idx):
    root["vidx"] = idx
    root["result"] = dict(root["versions"][idx])


@app.post("/api/jobs/{job_id}/undo")
def undo(job_id: str):
    root = jobs.get(job_id)
    if not root or root.get("vidx", 0) <= 0:
        raise HTTPException(400, "Nothing to undo.")
    with lock:
        set_version(root, root["vidx"] - 1)
    save_state()
    return {"ok": True}


@app.post("/api/jobs/{job_id}/redo")
def redo(job_id: str):
    root = jobs.get(job_id)
    if not root or "versions" not in root or root["vidx"] >= len(root["versions"]) - 1:
        raise HTTPException(400, "Nothing to redo.")
    with lock:
        set_version(root, root["vidx"] + 1)
    save_state()
    return {"ok": True}


@app.get("/api/local-file")
def local_file(path: str):
    """Serve a thumbnail for a studio upload or generated image (only from those two folders)."""
    f = Path(path).resolve()
    if f.parent not in (UPLOAD_DIR.resolve(), IMAGE_DIR.resolve()) or not f.is_file():
        raise HTTPException(404)
    return FileResponse(f)


@app.post("/api/jobs/{job_id}/like")
def like(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404)
    update(job_id, liked=not job.get("liked"))
    return {"liked": jobs[job_id]["liked"]}


class CollectionsReq(BaseModel):
    names: list[str]


@app.post("/api/jobs/{job_id}/collections")
def set_collections(job_id: str, r: CollectionsReq):
    """Set the collections (folders) a result belongs to. Collections exist while any result is in them."""
    if job_id not in jobs:
        raise HTTPException(404)
    names = collection_names(r.names)
    update(job_id, collections=names)
    return {"collections": names}


def collection_names(raw):
    """Trimmed, at most 40 characters, no empty names, no duplicates ignoring case (the first spelling wins)."""
    names = []
    for n in raw:
        n = n.strip()[:40]
        if n and n.lower() not in (x.lower() for x in names):
            names.append(n)
    return names


# ---------------------------------------------------------------- Scene editing (rename, reorder, remove, replace, extend, collections, delete)

class SceneNameReq(BaseModel):
    name: str


class SceneOrderReq(BaseModel):
    shots: list[str]  # the Scene's Shot ids (its entries' "shot"), every one exactly once, in the new order


class SceneReplaceReq(BaseModel):
    take: str  # a finished director job: the new take
    confirm: bool = False  # proceed even though the Shot after this one is a Continue


@app.patch("/api/scenes/{scene_id}")
def rename_scene(scene_id: str, r: SceneNameReq):
    sc = scene_or_404(scene_id)
    name = r.name.strip()
    if not name:
        raise HTTPException(400, "Give the Scene a name.")
    with lock:
        sc["name"] = name[:120]
        sc["updated"] = time.time()
    save_scenes()
    return scene_view(sc)


@app.post("/api/scenes/{scene_id}/order")
def reorder_scene(scene_id: str, r: SceneOrderReq):
    """Put the Scene's Shots in a new order. Each Shot keeps its Join, except that the first has none and a Shot moved
    off the front becomes a Cut. A Continue whose previous Shot changed is marked "broken" in the response."""
    sc = scene_or_404(scene_id)
    with lock:
        by_shot = {e["shot"]: e for e in sc["entries"]}
        if sorted(r.shots) != sorted(by_shot) or len(set(r.shots)) != len(r.shots):
            raise HTTPException(400, "List every Shot of the Scene exactly once.")
        sc["entries"] = [by_shot[x] for x in r.shots]
        normalize_joins(sc)
    save_scenes()
    return scene_view(sc)


def entry_index(sc, shot_id):
    i = next((i for i, e in enumerate(sc["entries"]) if e["shot"] == shot_id), None)
    if i is None:
        raise HTTPException(404, "That Shot is not in this Scene.")
    return i


@app.delete("/api/scenes/{scene_id}/shots/{shot_id}")
def remove_scene_shot(scene_id: str, shot_id: str):
    """Take a Shot out of the Scene. The Shot stays a Generation in the Library."""
    sc = scene_or_404(scene_id)
    with lock:
        i = entry_index(sc, shot_id)
        if len(sc["entries"]) == 1:
            raise HTTPException(400, "This is the Scene's only Shot; delete the Scene instead.")
        sc["entries"].pop(i)
        normalize_joins(sc)
    save_scenes()
    return scene_view(sc)


@app.post("/api/scenes/{scene_id}/shots/{shot_id}/replace")
def replace_scene_shot(scene_id: str, shot_id: str, r: SceneReplaceReq):
    """Put a new take (a finished Director Shot) in this Shot's place, with the same Join. The old take stays a Generation.
    If the next Shot is a Continue, it starts on the old take's final frame, so replacing would leave a visible jump:
    without confirm=true nothing changes and the answer is 409 with {"warning", "continue_shot"}. A take that is already
    in the Scene (for example rendered from a Scene plan and so appended) moves from its own place to this one."""
    sc = scene_or_404(scene_id)
    take = jobs.get(r.take)
    if not take or take["type"] != "director" or take["status"] != "done" or not take.get("result"):
        raise HTTPException(400, "A new take must be a finished Director Shot.")
    with lock:
        i = entry_index(sc, shot_id)
        if r.take == shot_id:
            raise HTTPException(400, "That take is already this Shot.")
        nxt = sc["entries"][i + 1] if i + 1 < len(sc["entries"]) else None
        if nxt and nxt["join"] == "continue" and not r.confirm:
            raise HTTPException(409, {"warning": "The next Shot continues from this Shot's final frame. Replacing this Shot "
                                                 "will leave a visible jump there unless you also replace the next Shot.",
                                      "continue_shot": nxt["shot"]})
        entry = sc["entries"][i]
        sc["entries"] = [e for e in sc["entries"] if e["shot"] != r.take]
        entry["shot"] = r.take
        normalize_joins(sc)
    save_scenes()
    return scene_view(sc)


@app.post("/api/scenes/{scene_id}/extend")
def extend_scene(scene_id: str, r: ExtendReq):
    """Extend the Scene's last Shot (the same Extend as /api/jobs/{id}/extend). When it finishes, the longer video takes
    that Shot's place in the Scene, keeping its Join, and its last frame is saved so a Continue can follow. The original
    Shot stays a Generation."""
    sc = scene_or_404(scene_id)
    last = sc["entries"][-1]["shot"]
    params = extend_params(last, r)
    prev = shot_previous(last)
    desc = params["description"]
    params["scene_extend"] = {"scene": sc["id"], "shot": last,
                              "final_frame": (prev or {}).get("final_frame") or params["prompt"],
                              "motion": " ".join(x for x in [(prev or {}).get("motion", ""),
                                                             f"Then it goes on: {desc}" if desc else ""] if x)}
    return enqueue("extend", params, r.seed)


@app.post("/api/scenes/{scene_id}/collections")
def set_scene_collections(scene_id: str, r: CollectionsReq):
    """Set the Collections a Scene is in (the same names as for Generations; a Scene can be in several)."""
    sc = scene_or_404(scene_id)
    names = collection_names(r.names)
    with lock:
        sc["collections"] = names
        sc["updated"] = time.time()
    save_scenes()
    return {"collections": names}


@app.delete("/api/scenes/{scene_id}")
def delete_scene(scene_id: str, trash_shots: bool = False, trash_assemblies: bool = False):
    """Delete a Scene. Its Shots and assembled videos stay Generations unless asked separately: trash_shots=true also
    deletes its Shots (and their files go to the Trash), trash_assemblies=true the same for its assembled videos. A Shot
    that another Scene still uses, or a job still queued or running, is kept and listed in "kept"."""
    sc = scene_or_404(scene_id)
    others = {e["shot"] for o in scenes.values() if o["id"] != scene_id for e in o["entries"]}
    targets = ([e["shot"] for e in sc["entries"]] if trash_shots else []) + (list(sc["assemblies"]) if trash_assemblies else [])
    trashed, kept = [], []
    for jid in targets:
        j = jobs.get(jid)
        if not j:
            continue
        if jid in others or j["status"] in ("queued", "running"):
            kept.append(jid)
            continue
        delete_job(jid, trash=True)
        trashed.append(jid)
    with lock:
        scenes.pop(scene_id, None)
    save_scenes()
    return {"ok": True, "trashed": trashed, "kept": kept}


@app.get("/api/uploads")
def list_uploads():
    files = sorted((f for f in UPLOAD_DIR.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
                    and not f.name.startswith(("mask_", "element_"))),  # area masks and element copies are internal
                   key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"path": str(f), "url": "/api/local-file?path=" + urllib.parse.quote(str(f))} for f in files]


@app.get("/api/elements")
def list_elements():
    return [dict(e, url="/api/local-file?path=" + urllib.parse.quote(e["image"])) for e in elements]


class ElementReq(BaseModel):
    name: str
    kind: str  # character, location, prop
    image: str  # absolute path of an upload or a generated image


@app.post("/api/elements")
def add_element(r: ElementReq):
    name = r.name.strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", name):
        raise HTTPException(400, "Names use letters, numbers and _ only (no spaces), up to 32 characters.")
    if r.kind not in ("character", "location", "prop"):
        raise HTTPException(400, "Type must be character, location or prop.")
    if any(e["name"].lower() == name.lower() for e in elements):
        raise HTTPException(400, f"@{name} already exists.")
    src = Path(r.image).resolve()
    if src.parent not in (UPLOAD_DIR.resolve(), IMAGE_DIR.resolve()) or not src.is_file():
        raise HTTPException(400, "Image not found.")
    dest = UPLOAD_DIR / f"element_{name.lower()}_{uuid.uuid4().hex[:6]}{src.suffix.lower()}"
    shutil.copy2(src, dest)  # keep a private copy so deleting the original result does not break the element
    e = {"id": uuid.uuid4().hex, "name": name, "kind": r.kind, "image": str(dest), "created": time.time()}
    elements.append(e)
    save_elements()
    return e


@app.delete("/api/elements/{eid}")
def delete_element(eid: str):
    for e in elements:
        if e["id"] == eid:
            elements.remove(e)
            save_elements()
            return {"ok": True}
    raise HTTPException(404)


@app.get("/api/health")
def health():
    """Who is answering: the backlot command uses this to tell a running Backlot apart and to find its process."""
    return {"name": NAME, "pid": os.getpid(), "port": PORT, "test": TEST_MODE}


@app.get("/api/options")
def options():
    return {"name": NAME, "styles": list(STYLES), "genres": GENRES, "colors": list(COLORS), "tempos": list(TEMPOS), "cameras": list(CAMERAS),
            "languages": LANGUAGES, "aspects": ASPECTS, "video_sizes": VIDEO_SIZES,
            "image_sizes": {a: IMAGE_SIZES[a] for a in ASPECTS}}


@app.get("/api/jobs")
def list_jobs():
    with lock:
        data = sorted(jobs.values(), key=lambda j: j["created"], reverse=True)
    return {"jobs": data, "comfy": comfy_up()}


@app.post("/api/jobs/{job_id}/cancel")
def cancel(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404)
    job["cancel"] = True
    if job["status"] == "queued":
        with lock:
            if job_id in queue:
                queue.remove(job_id)
        update(job_id, status="cancelled", stage="Cancelled")
    elif job["status"] == "running" and current["id"] == job_id:
        if job["type"] == "image":
            try:
                comfy("/interrupt", {})
            except Exception:
                pass
        elif current["proc"]:
            os.killpg(current["proc"].pid, signal.SIGTERM)
    return {"ok": True}


def move_to_trash(path: Path):
    """Move a file to the macOS Trash (recoverable), not a permanent delete. Test mode never uses Finder: it moves the
    file to .test/trash/ and refuses any file outside .test/."""
    if TEST_MODE:
        if not path.exists():
            return
        if not path.resolve().is_relative_to(TEST_DIR.resolve()):
            raise HTTPException(500, f"Test mode refuses to trash a file outside .test: {path}")
        (TEST_DIR / "trash").mkdir(exist_ok=True)
        path.replace(TEST_DIR / "trash" / f"{uuid.uuid4().hex[:6]}_{path.name}")
        return
    if path.exists():
        script = f'tell application "Finder" to delete (POSIX file "{path}" as alias)'
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if r.returncode != 0:
            raise HTTPException(500, f"Could not move {path.name} to the Trash: {r.stderr.strip()}")


@app.delete("/api/jobs/{job_id}")
def remove(job_id: str, trash: bool = False):
    """Remove a finished job from the list; with trash=true also move its file(s) to the Trash."""
    job = jobs.get(job_id)
    if not job or job["status"] in ("queued", "running"):
        raise HTTPException(400, "Only finished jobs can be deleted.")
    delete_job(job_id, trash)
    return {"ok": True}


def delete_job(job_id, trash):
    """Drop a finished job from the list; with trash, its files go to the Trash. A Continue Shot's start frame is the
    previous Shot's final frame, so it is left for that Shot."""
    job = jobs[job_id]
    if trash and job.get("result"):
        if job["type"] == "image":
            for f in {v["file"] for v in job.get("versions", [])} | {job["result"]["file"]}:
                move_to_trash(IMAGE_DIR / f)
        elif job["type"] == "director":
            if not is_continue(job["params"]):
                move_to_trash(IMAGE_DIR / job["result"]["start"]["file"])
            move_to_trash(IMAGE_DIR / job["result"]["final"]["file"])
            move_to_trash(VIDEO_DIR / job["result"]["file"])
            move_to_trash(VIDEO_DIR / (job["result"]["file"] + ".log"))
        elif job["type"] in ("plan", "enhance"):
            pass  # no files
        else:
            if job["result"].get("final"):  # a Scene Extend's saved last frame
                move_to_trash(IMAGE_DIR / job["result"]["final"]["file"])
            move_to_trash(VIDEO_DIR / job["result"]["file"])
            move_to_trash(VIDEO_DIR / (job["result"]["file"] + ".log"))
    with lock:
        jobs.pop(job_id, None)
    save_state()


@app.get("/files/images/{name}")
def image_file(name: str, download: bool = False):
    f = (IMAGE_DIR / name).resolve()
    if f.parent != IMAGE_DIR.resolve() or not f.is_file():
        raise HTTPException(404)
    return FileResponse(f, filename=name if download else None)


@app.get("/files/videos/{name}")
def video_file(name: str, download: bool = False):
    f = (VIDEO_DIR / name).resolve()
    if f.parent != VIDEO_DIR.resolve() or not f.is_file():
        raise HTTPException(404)
    return FileResponse(f, filename=name if download else None)


@app.post("/api/reveal/{job_id}")
def reveal(job_id: str):
    job = jobs.get(job_id)
    if not job or not job.get("result") or job["type"] == "plan":
        raise HTTPException(404)
    folder = IMAGE_DIR if job["type"] == "image" else VIDEO_DIR
    subprocess.Popen(["open", "-R", str(folder / job["result"]["file"])])
    return {"ok": True}


@app.get("/api/image-path/{job_id}")
def image_path(job_id: str):
    job = jobs.get(job_id)
    if not job or job["type"] != "image" or not job.get("result"):
        raise HTTPException(404)
    return {"path": str(IMAGE_DIR / job["result"]["file"])}


def shutdown():
    """Cancel queued and running work, stop Backlot's ComfyUI if Backlot started it, exit. Comfy Desktop is never touched."""
    with lock:
        for j in jobs.values():
            if j["status"] in ("queued", "running"):
                j["cancel"] = True
        queue.clear()
    if current["proc"]:
        try:
            os.killpg(current["proc"].pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    if not TEST_MODE:  # a test server never touches the real ComfyUI, which may be busy with the Creator's work
        try:
            comfy("/interrupt", {})
        except Exception:
            pass
        comfy_free()
    COMFYUI.stop()  # only if this Backlot started it; Comfy Desktop is never touched
    time.sleep(1)
    with lock:
        for j in jobs.values():
            if j["status"] in ("queued", "running"):
                j["status"], j["stage"] = "cancelled", "Cancelled (studio quit)"
    save_state()
    os._exit(0)


@app.post("/api/quit")
def quit_studio():
    threading.Thread(target=shutdown, daemon=True).start()
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")

if __name__ == "__main__":
    load_state()
    load_scenes()
    threading.Thread(target=worker, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT,
                log_level="warning")
