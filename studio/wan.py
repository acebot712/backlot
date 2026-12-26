"""A second video runner: Wan 2.2 through Backlot's own headless ComfyUI, in two sizes.

Wan 2.2 (the 14B) animates a start frame, optionally toward an end frame; Wan 2.2 DaSiWa is a fine-tune of it that runs
in the same graph. It works at 16 frames a second on a 4k+1 frame
grid, up to 81 frames (5 s). Wan 2.2 5B is the quick-test model: one small model from text or a start frame, 24 frames a
second, up to 121 frames (5 s); its Preview runs the FastWan speed LoRA in 4 steps. (Without that LoRA it was tried and
removed once: slower than the 14B at the Draft size, and looser.) Neither has sound, so a silent track is added to keep
their clips joinable with LTX's.
"""
import subprocess

from model_files import DASIWA_FILES, WAN5B_FILES, WAN_FILES

from . import media
from .flux import COMFYUI, comfy_make_room, comfy_upload, comfy_wait, ensure_comfy
from .jobs import update
from .presets import job_run, video_dims
from .settings import VIDEO_DIR

WAN_FPS = 16
WAN_MAX_SECONDS = 5
WAN5B_FPS = 24
# an unfiltered model: characters are always adults
WAN_NEGATIVE = ("blurry, low quality, worst quality, jpeg artifacts, still picture, static, overexposed, subtitles, watermark, text, "
                "deformed, disfigured, extra limbs, extra fingers, fused fingers, messy background, child, minor")


def wan_frames(seconds):
    """Frame count on Wan's 4k+1 grid at 16 frames a second; auto is the longest clip it was trained on."""
    if seconds == "auto":
        return WAN_MAX_SECONDS * WAN_FPS + 1
    return max(round(float(seconds) * WAN_FPS / 4), 1) * 4 + 1


def wan5b_frames(seconds):
    """Frame count for the 5B: the same 4k+1 grid, at 24 frames a second."""
    if seconds == "auto":
        return WAN_MAX_SECONDS * WAN5B_FPS + 1
    return max(round(float(seconds) * WAN5B_FPS / 4), 1) * 4 + 1


def wan5b_graph(p, seed, prompt, start_name=None, prefix="wan/studio"):
    """One model, one pass, from text or a start frame. Preview uses the FastWan LoRA (4 steps, no guidance);
    Final runs the model in full (20 steps)."""
    W, H = video_dims(p)
    fast = p["quality"] != "final"
    f = {k: name for k, (_, name) in WAN5B_FILES.items()}
    g = {
        "u": {"class_type": "UNETLoader", "inputs": {"unet_name": f["model"], "weight_dtype": "default"}},
        "s": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["u", 0], "shift": 8.0}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": f["text"], "type": "wan", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": f["vae"]}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": prompt}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": WAN_NEGATIVE}},
        "lat": {"class_type": "Wan22ImageToVideoLatent", "inputs": {
            "vae": ["vae", 0], "width": W, "height": H, "length": wan5b_frames(p["seconds"]), "batch_size": 1}},
        "k": {"class_type": "KSampler", "inputs": {
            "model": ["s", 0], "positive": ["pos", 0], "negative": ["neg", 0], "latent_image": ["lat", 0], "seed": seed,
            "steps": 4 if fast else 20, "cfg": 1.0 if fast else 5.0, "sampler_name": "euler" if fast else "uni_pc",
            "scheduler": "simple", "denoise": 1.0}},
        "dec": {"class_type": "VAEDecode", "inputs": {"samples": ["k", 0], "vae": ["vae", 0]}},
        "vid": {"class_type": "CreateVideo", "inputs": {"images": ["dec", 0], "fps": float(WAN5B_FPS)}},
        "save": {"class_type": "SaveVideo", "inputs": {"video": ["vid", 0], "filename_prefix": prefix, "format": "mp4", "format.codec": "h264"}},
    }
    if start_name:
        g["start"] = {"class_type": "LoadImage", "inputs": {"image": start_name}}
        g["lat"]["inputs"]["start_image"] = ["start", 0]
    if fast:
        g["l"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["u", 0], "lora_name": f["lora"], "strength_model": 1.0}}
        g["s"]["inputs"]["model"] = ["l", 0]
    return g


def wan_graph(p, seed, prompt, start_name, end_name=None, prefix="wan/studio"):
    """Two experts in turn: the high-noise model lays out the motion, the low-noise model finishes the detail.
    Preview uses the 4-step LoRAs (2 + 2 steps, no guidance); Final runs both models in full (10 + 10 steps).
    Wan 2.2 DaSiWa has the 4-step speed-up built in: it never takes the LoRAs or guidance, Preview is 2 + 2 steps and
    Final is 4 + 4."""
    W, H = video_dims(p)
    built_in = p.get("model") == "dasiwa"  # the speed-up is in the model itself
    fast = built_in or p["quality"] != "final"
    steps, cfg = (8 if built_in and p["quality"] == "final" else 4, 1.0) if fast else (20, 3.5)
    f = {k: name for k, (_, name) in (DASIWA_FILES if built_in else WAN_FILES).items()}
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
    if fast and not built_in:
        g["lh"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["uh", 0], "lora_name": f["high_lora"], "strength_model": 1.0}}
        g["ll"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["ul", 0], "lora_name": f["low_lora"], "strength_model": 1.0}}
        g["sh"]["inputs"]["model"], g["sl"]["inputs"]["model"] = ["lh", 0], ["ll", 0]
    return g


def wan_chain_graph(p, seed, prompts, start_name, end_names, prefix="wan/studio"):
    """A chained clip in one graph: the first part as wan_graph makes it, then each further part starting on the last
    frame of the part before and, where it has one, arriving at its own end frame. Joined in the graph, so the frame a
    part starts on appears once. prompts and end_names run in step, one for each part (an end name may be None).

    Tried on DaSiWa at the Draft size, three parts of five seconds (2026-12-26): each beat was followed, the change at
    a join was smaller than the motion around it, and face and colour held. Stable Video Infinity's add-ons, meant for
    this, were tried the same day and left out: on DaSiWa they burned the colour in and froze the pose."""
    g = wan_graph(p, seed, prompts[0], start_name, end_names[0], prefix)
    length = g["i2v"]["inputs"]["length"]
    whole = ["dec", 0]
    for i in range(1, len(prompts)):
        g[f"tail{i}"] = {"class_type": "ImageFromBatch", "inputs": {"image": ["dec" if i == 1 else f"dec{i - 1}", 0], "batch_index": length - 1, "length": 1}}
        g[f"pos{i}"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": prompts[i]}}
        g[f"i2v{i}"] = {"class_type": "WanFirstLastFrameToVideo" if end_names[i] else "WanImageToVideo", "inputs": {
            **g["i2v"]["inputs"], "positive": [f"pos{i}", 0], "start_image": [f"tail{i}", 0]}}
        g[f"i2v{i}"]["inputs"].pop("end_image", None)
        if end_names[i]:
            g[f"end{i}"] = {"class_type": "LoadImage", "inputs": {"image": end_names[i]}}
            g[f"i2v{i}"]["inputs"]["end_image"] = [f"end{i}", 0]
        g[f"h{i}"] = {"class_type": "KSamplerAdvanced", "inputs": {
            **g["h"]["inputs"], "positive": [f"i2v{i}", 0], "negative": [f"i2v{i}", 1], "latent_image": [f"i2v{i}", 2], "noise_seed": seed + i}}
        g[f"l{i}"] = {"class_type": "KSamplerAdvanced", "inputs": {
            **g["l"]["inputs"], "positive": [f"i2v{i}", 0], "negative": [f"i2v{i}", 1], "latent_image": [f"h{i}", 0], "noise_seed": seed + i}}
        g[f"dec{i}"] = {"class_type": "VAEDecode", "inputs": {"samples": [f"l{i}", 0], "vae": ["vae", 0]}}
        g[f"new{i}"] = {"class_type": "ImageFromBatch", "inputs": {"image": [f"dec{i}", 0], "batch_index": 1, "length": length - 1}}
        g[f"join{i}"] = {"class_type": "ImageBatch", "inputs": {"image1": whole, "image2": [f"new{i}", 0]}}
        whole = [f"join{i}", 0]
    g["vid"]["inputs"]["images"] = whole
    return g


def chain_progress(node, value, top, parts):
    """Where a chained clip is, from the sampler that is running: (fraction of the whole, part number, "Motion" or
    "Detail"), or None for another node. Each part is 45% motion, 45% detail, and the rest decoding."""
    if node[:1] not in ("h", "l") or (node[1:] and not node[1:].isdigit()):
        return None
    part = int(node[1:] or 0)
    return (part + (0.45 if node[0] == "l" else 0.0) + 0.45 * value / top) / parts, part + 1, "Motion" if node[0] == "h" else "Detail"


def saved_video(history):
    """The file SaveVideo wrote, from a finished prompt's history entry: its path under ComfyUI's output folder."""
    for out in history["outputs"].values():
        for items in out.values():
            for it in items if isinstance(items, list) else []:
                if isinstance(it, dict) and str(it.get("filename", "")).endswith(".mp4"):
                    return COMFYUI.images / it.get("subfolder", "") / it["filename"]
    raise RuntimeError("ComfyUI finished without a video.")


def run_video(job, p=None, run=None, label="", span=(0.0, 1.0)):
    """Render one Wan 2.2 clip: the 14B from the start frame (and end frame, when given), the 5B from text or a start frame."""
    p = p or job["params"]
    ensure_comfy(job)
    comfy_make_room(p.get("model") or "wan")
    lo, hi = span
    run = run or job_run(job, p, "video")
    if p.get("image"):
        update(job["id"], stage=f"{label}Uploading the start frame")
    start = comfy_upload(p["image"]) if p.get("image") else None
    end = comfy_upload(p["end_image"]) if p.get("end_image") else None
    beats = p.get("beats") or []
    beat_ends = [comfy_upload(b["end_image"]) if b.get("end_image") else None for b in beats]

    def progress(node, value, top):
        if beats:  # a chained clip: the same two experts for each part in turn
            at = chain_progress(node, value, top, 1 + len(beats))
            if at:
                update(job["id"], progress=lo + (hi - lo) * at[0], stage=f"{label}Part {at[1]} of {1 + len(beats)}: {at[2]}, step {value}/{top}")
            return
        if node in ("h", "l"):  # the 14B: each expert is about 45% of the time, decoding the rest
            frac = (0.45 if node == "l" else 0.0) + 0.45 * value / top
            name = "Motion" if node == "h" else "Detail"
            update(job["id"], progress=lo + (hi - lo) * frac, stage=f"{label}{name}, step {value}/{top}")
        elif node == "k":  # the 5B: one pass, then decoding
            update(job["id"], progress=lo + (hi - lo) * 0.8 * value / top, stage=f"{label}Generating, step {value}/{top}")

    prefix = f"wan/studio_{job['id'][:6]}"
    if p.get("model") == "wan5b":
        graph = wan5b_graph(p, job["seed"], run["prompt"], start, prefix)
    elif beats:
        graph = wan_chain_graph(p, job["seed"], [run["prompt"]] + [b["prompt"] for b in beats], start, [end] + beat_ends, prefix)
    else:
        graph = wan_graph(p, job["seed"], run["prompt"], start, end, prefix)
    h = comfy_wait(job, graph, progress, label)
    raw = saved_video(h)
    name = media.stamped("studio", job, "mp4")
    update(job["id"], stage=label + "Saving")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                    "-c:v", "copy", "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(VIDEO_DIR / name)], check=True)
    raw.unlink()  # ComfyUI's own copy, in its output folder
    update(job["id"], progress=hi, stage=label + "Saved")
    return media.video_result(name)
