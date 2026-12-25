"""A third video runner: MiniMax H3 through Backlot's own headless ComfyUI.

MiniMax H3 makes a clip and its sound together, at 24 frames a second on a 17k+5 frame grid (124 frames is about 5 s).
Backlot runs a reference-to-video fine-tune of it: the clip is made from the prompt, and from one reference picture
when the Creator gives a look reference, which the prompt names <Picture 1>. The fine-tune has the speed-up built in, so
it runs without guidance: there is no negative prompt, and Preview is 4 steps, Final 8.
"""
import subprocess

from model_files import H3_FILES

from . import media
from .flux import comfy_make_room, comfy_upload, comfy_wait, ensure_comfy
from .jobs import update
from .presets import job_run, video_dims
from .settings import VIDEO_DIR
from .wan import saved_video

H3_FPS = 24
H3_AUTO_FRAMES = 124  # about 5 s, the shortest clip it was trained on


def h3_frames(seconds):
    """Frame count on MiniMax H3's 17k+5 grid at 24 frames a second, rounded up; auto is about 5 s."""
    if seconds == "auto":
        return H3_AUTO_FRAMES
    n = max(5, round(float(seconds) * H3_FPS))
    return n + (5 - n % 17) % 17


def h3_prompt(prompt, has_reference):
    """The prompt as the model reads it: a reference picture is named <Picture 1>, so say what it is for when the
    Creator's own words do not."""
    if has_reference and "<Picture" not in prompt:
        return "Use <Picture 1> as the reference for who and what is in the video. " + prompt
    return prompt


def h3_graph(p, seed, prompt, ref_name=None, prefix="h3/studio"):
    """One model, one pass, video and sound together, from text and an optional reference picture."""
    W, H = video_dims(p)
    f = {k: name for k, (_, name) in H3_FILES.items()}
    g = {
        "u": {"class_type": "UNETLoader", "inputs": {"unet_name": f["model"], "weight_dtype": "default"}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": f["text"], "type": "minimax", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": f["vae"]}},
        "avae": {"class_type": "VAELoader", "inputs": {"vae_name": f["audio_vae"]}},
        "r2v": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {
            "clip": ["clip", 0], "vae": ["vae", 0], "audio_vae": ["avae", 0], "prompt": h3_prompt(prompt, bool(ref_name)),
            "width": W, "height": H, "length": h3_frames(p["seconds"]), "ref_image_size": "match"}},
        "noise": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "sampler": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "sigmas": {"class_type": "BasicScheduler", "inputs": {
            "model": ["u", 0], "scheduler": "simple", "steps": 8 if p["quality"] == "final" else 4, "denoise": 1.0}},
        "guide": {"class_type": "BasicGuider", "inputs": {"model": ["u", 0], "conditioning": ["r2v", 0]}},
        "k": {"class_type": "SamplerCustomAdvanced", "inputs": {
            "noise": ["noise", 0], "guider": ["guide", 0], "sampler": ["sampler", 0], "sigmas": ["sigmas", 0],
            "latent_image": ["r2v", 1]}},
        "dec": {"class_type": "VAEDecode", "inputs": {"samples": ["k", 0], "vae": ["vae", 0]}},
        "adec": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["k", 0], "vae": ["avae", 0]}},
        "vid": {"class_type": "CreateVideo", "inputs": {"images": ["dec", 0], "audio": ["adec", 0], "fps": float(H3_FPS)}},
        "save": {"class_type": "SaveVideo", "inputs": {"video": ["vid", 0], "filename_prefix": prefix, "format": "mp4", "format.codec": "h264"}},
    }
    if ref_name:
        g["ref"] = {"class_type": "LoadImage", "inputs": {"image": ref_name}}
        g["r2v"]["inputs"]["ref_images.ref_image_0"] = ["ref", 0]
    return g


def run_video(job, p=None, run=None, label="", span=(0.0, 1.0)):
    """Render one MiniMax H3 clip, with its sound, from the prompt and the look reference when there is one."""
    p = p or job["params"]
    ensure_comfy(job)
    comfy_make_room("h3")
    lo, hi = span
    run = run or job_run(job, p, "video")
    if p.get("look_image"):
        update(job["id"], stage=f"{label}Uploading the reference picture")
    ref = comfy_upload(p["look_image"]) if p.get("look_image") else None

    def progress(node, value, top):
        if node == "k":  # one pass, then decoding the picture and the sound
            update(job["id"], progress=lo + (hi - lo) * 0.85 * value / top, stage=f"{label}Generating, step {value}/{top}")

    graph = h3_graph(p, job["seed"], run["prompt"], ref, f"h3/studio_{job['id'][:6]}")
    raw = saved_video(comfy_wait(job, graph, progress, label))
    name = media.stamped("studio", job, "mp4")
    update(job["id"], stage=label + "Saving")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart",
                    str(VIDEO_DIR / name)], check=True)
    raw.unlink()  # ComfyUI's own copy, in its output folder
    update(job["id"], progress=hi, stage=label + "Saved")
    return media.video_result(name)
