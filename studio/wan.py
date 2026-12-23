"""A second video runner: Wan 2.2 image-to-video (14B) through Backlot's own headless ComfyUI.

Wan 2.2 animates a start frame, optionally toward an end frame. It works at 16 frames a second on a 4k+1 frame grid,
up to 81 frames (5 s), and has no sound, so a silent track is added to keep its clips joinable with LTX's.
The smaller 5B model was tried and removed: with no speed LoRA it was slower than the 14B at the Draft size, and looser.
"""
import subprocess

import comfyui

from . import media
from .flux import COMFYUI, comfy_upload, comfy_wait, ensure_comfy
from .jobs import update
from .presets import job_run, video_dims
from .settings import VIDEO_DIR

WAN_FPS = 16
WAN_MAX_SECONDS = 5
WAN_FILES = {
    "high": ("diffusion_models", "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"),
    "low": ("diffusion_models", "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"),
    "high_lora": ("loras", "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"),
    "low_lora": ("loras", "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"),
    "text": ("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
    "vae": ("vae", "wan_2.1_vae.safetensors"),
}
# an unfiltered model: characters are always adults
WAN_NEGATIVE = ("blurry, low quality, worst quality, jpeg artifacts, still picture, static, overexposed, subtitles, watermark, text, "
                "deformed, disfigured, extra limbs, extra fingers, fused fingers, messy background, child, minor")


def installed():
    """Whether every Wan 2.2 file is in model storage."""
    return all(any((COMFYUI.models / folder / name).is_file() for folder in comfyui.MODEL_FOLDERS[kind])
               for kind, name in WAN_FILES.values())


def wan_frames(seconds):
    """Frame count on Wan's 4k+1 grid at 16 frames a second; auto is the longest clip it was trained on."""
    if seconds == "auto":
        return WAN_MAX_SECONDS * WAN_FPS + 1
    return max(round(float(seconds) * WAN_FPS / 4), 1) * 4 + 1


def wan_graph(p, seed, prompt, start_name, end_name=None, prefix="wan/studio"):
    """Two experts in turn: the high-noise model lays out the motion, the low-noise model finishes the detail.
    Preview uses the 4-step LoRAs (2 + 2 steps, no guidance); Final runs both models in full (10 + 10 steps)."""
    W, H = video_dims(p)
    fast = p["quality"] != "final"
    steps, cfg = (4, 1.0) if fast else (20, 3.5)
    f = {k: name for k, (_, name) in WAN_FILES.items()}
    g = {
        "uh": {"class_type": "UNETLoader", "inputs": {"unet_name": f["high"], "weight_dtype": "default"}},
        "ul": {"class_type": "UNETLoader", "inputs": {"unet_name": f["low"], "weight_dtype": "default"}},
        "sh": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["uh", 0], "shift": 5.0 if fast else 8.0}},
        "sl": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["ul", 0], "shift": 5.0 if fast else 8.0}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": f["text"], "type": "wan", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": f["vae"]}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": prompt}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": WAN_NEGATIVE}},
        "start": {"class_type": "LoadImage", "inputs": {"image": start_name}},
        "i2v": {"class_type": "WanFirstLastFrameToVideo" if end_name else "WanImageToVideo", "inputs": {
            "positive": ["pos", 0], "negative": ["neg", 0], "vae": ["vae", 0], "width": W, "height": H,
            "length": wan_frames(p["seconds"]), "batch_size": 1, "start_image": ["start", 0]}},
        "h": {"class_type": "KSamplerAdvanced", "inputs": {
            "model": ["sh", 0], "positive": ["i2v", 0], "negative": ["i2v", 1], "latent_image": ["i2v", 2],
            "add_noise": "enable", "noise_seed": seed, "steps": steps, "cfg": cfg, "sampler_name": "euler", "scheduler": "simple",
            "start_at_step": 0, "end_at_step": steps // 2, "return_with_leftover_noise": "enable"}},
        "l": {"class_type": "KSamplerAdvanced", "inputs": {
            "model": ["sl", 0], "positive": ["i2v", 0], "negative": ["i2v", 1], "latent_image": ["h", 0],
            "add_noise": "disable", "noise_seed": seed, "steps": steps, "cfg": cfg, "sampler_name": "euler", "scheduler": "simple",
            "start_at_step": steps // 2, "end_at_step": 10000, "return_with_leftover_noise": "disable"}},
        "dec": {"class_type": "VAEDecode", "inputs": {"samples": ["l", 0], "vae": ["vae", 0]}},
        "vid": {"class_type": "CreateVideo", "inputs": {"images": ["dec", 0], "fps": float(WAN_FPS)}},
        "save": {"class_type": "SaveVideo", "inputs": {"video": ["vid", 0], "filename_prefix": prefix, "format": "mp4", "format.codec": "h264"}},
    }
    if end_name:
        g["end"] = {"class_type": "LoadImage", "inputs": {"image": end_name}}
        g["i2v"]["inputs"]["end_image"] = ["end", 0]
    if fast:
        g["lh"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["uh", 0], "lora_name": f["high_lora"], "strength_model": 1.0}}
        g["ll"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["ul", 0], "lora_name": f["low_lora"], "strength_model": 1.0}}
        g["sh"]["inputs"]["model"], g["sl"]["inputs"]["model"] = ["lh", 0], ["ll", 0]
    return g


def saved_video(history):
    """The file SaveVideo wrote, from a finished prompt's history entry: its path under ComfyUI's output folder."""
    for out in history["outputs"].values():
        for items in out.values():
            for it in items if isinstance(items, list) else []:
                if isinstance(it, dict) and str(it.get("filename", "")).endswith(".mp4"):
                    return COMFYUI.images / it.get("subfolder", "") / it["filename"]
    raise RuntimeError("ComfyUI finished without a video.")


def run_video(job, p=None, run=None, label="", span=(0.0, 1.0)):
    """Render one Wan 2.2 clip from the start frame (and end frame, when given)."""
    p = p or job["params"]
    ensure_comfy(job)
    lo, hi = span
    run = run or job_run(job, p, "video")
    update(job["id"], stage=f"{label}Uploading the start frame")
    start = comfy_upload(p["image"])
    end = comfy_upload(p["end_image"]) if p.get("end_image") else None

    def progress(node, value, top):
        if node in ("h", "l"):  # each expert is about 45% of the time, decoding the rest
            frac = (0.45 if node == "l" else 0.0) + 0.45 * value / top
            name = "Motion" if node == "h" else "Detail"
            update(job["id"], progress=lo + (hi - lo) * frac, stage=f"{label}{name}, step {value}/{top}")

    h = comfy_wait(job, wan_graph(p, job["seed"], run["prompt"], start, end, f"wan/studio_{job['id'][:6]}"), progress, label)
    raw = saved_video(h)
    name = media.stamped("studio", job, "mp4")
    update(job["id"], stage=label + "Saving")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                    "-c:v", "copy", "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(VIDEO_DIR / name)], check=True)
    raw.unlink()  # ComfyUI's own copy, in its output folder
    update(job["id"], progress=hi, stage=label + "Saved")
    return media.video_result(name)
