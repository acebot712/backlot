"""Animate: motion transfer. A picture of a character and a video of movement give a clip of the character making that
movement (Wan Animate 2, through Backlot's own headless ComfyUI). The result is a new clip; the picture and the video
are not changed.

Only the movement is taken from the video: its face, body and hands as they move. Who is in the clip comes from the
picture, and the place and the light from the words. The model has no way to put a face onto the video's own footage,
and the older node that could is not wired here.

It works at 16 frames a second on a 4k+1 frame grid, up to 81 frames (5 s) a run. The video is cut to the part asked
for, fitted to the clip's size and set to 16 frames a second with ffmpeg before ComfyUI sees it, so a frame of the
clip answers a frame of the movement. The clip itself is silent: it is given the sound of the part of the video it
followed, so a dance stays on its beat, or a silent track when that is not wanted.

Run twice on the real model (2026-12-27, a 48 GB M5 Pro), the same 2 s clip at 320x576 from two drawn pictures. The
character, her clothes and the place in the words held both times, and the movement was followed closely. The first
run took 1580 s, about 130 s for each of the ten steps, with the Mac at 32 GB of swap: another App's 10 GB chat model
and an 8 GB virtual machine were loaded beside ComfyUI. With that chat model unloaded the second took 943 s: about
25 s a step, and 11 minutes of loading while the Mac was still coming out of swap. So the steps are quick when the
model fits in memory and five times slower when it does not; a clean load has not been timed.
"""
import subprocess

from model_files import ANIMATE_FILES, FOLLOW_FILES, FOLLOW_VACE_FILES, WAN_LORA_ENDS

from . import comfy, media, models, pictures
from .errors import Refused
from .jobs import app_of, update
from .presets import PROMPT_MAX, VIDEO_SIZES, video_dims
from .settings import VIDEO_DIR
from .wan import WAN_NEGATIVE, saved_video

KEY = "animate"  # its files in model storage (model_files.FILES) and what the queue compares
NAME = "Wan Animate 2"
ADULTS_ONLY = {"name": NAME, "words": ("prompt", "motion")}  # every Job's words are held to the adults-only rule (kinds.add)
FPS = 16
MAX_SECONDS = 60  # a minute: a run of the model is 81 frames, and a longer clip is made run after run, each carrying on
RUN = 81  # frames in one run of the model
CARRIED = 1  # frames of the run before that the next one starts on (WanAnimate2ToVideo.CONTINUE_MOTION_FRAMES)
SIZES = ("320p", "480p", "720p")
STRENGTH = (0.0, 4.0)  # how firmly the movement is followed: above the first, at most the second; 1.0 when a request names none
STEPS = 10  # the distilled model's own count, without guidance
# What is taken from the video. "pose": the movement of one person, their skeleton and face (Wan Animate 2). "outlines":
# every frame's outlines, so what touches the character is followed too, a strap lifted off the skin or a finger
# pressing a lip (Wan 2.2 Fun Control). The pose guide knows where a hand is and not what it does to what it touches:
# a transfer of a clip where a hand pulled a strap and pressed the lips brought the hand and neither effect (2026-12-30).
# "outlines_vace": the same outlines, followed by Wan 2.2 Fun VACE, which is made from the text-to-video model a
# likeness LoRA is trained on: on Fun Control such a LoRA moved the face only a little (2026-12-30).
GUIDES = ("pose", "outlines", "outlines_vace")
FOLLOW = "follow"  # the outline guide's files in model storage
FOLLOWS = {"outlines": FOLLOW, "outlines_vace": "follow_vace"}  # each outline guide's files in model storage
FOLLOW_NAME = "Wan 2.2 Fun Control"
FOLLOW_SECONDS = 5  # one run of that model: nothing carries a second run on from the first yet
LEAD = 9  # the frames a clip that carries on from another is handed as finished pictures: that clip's last ones, three steps of the model's own frame grid
EDGES = (0.1, 0.3)  # the Canny thresholds the outlines are read with: low enough to keep a thin strap and the lips


def loads(p):
    """What a Job loads: the outline guide's model, or Wan Animate 2."""
    return (FOLLOWS.get((p or {}).get("guide"), KEY),)


def frames_for(seconds):
    """Frame count on the 4k+1 grid at 16 frames a second, at most a minute's."""
    return min(max(round(float(seconds) * FPS / 4), 1), MAX_SECONDS * FPS // 4) * 4 + 1


def runs_for(frames):
    """The frames of each run of the model that makes a clip this long: 81, then as many more as are left, each run
    giving 80 new frames after the one it starts on. Made as separate five second clips and joined, a long transfer
    jumped at every join: each clip placed the character a little differently (2026-12-28). Carried on, it is one clip."""
    runs, left = [min(frames, RUN)], frames - min(frames, RUN)
    while left > 0:
        runs.append(min(left, RUN - CARRIED) + CARRIED)
        left -= min(left, RUN - CARRIED)
    return runs


def guess(p):
    """A starting guess in seconds, until this Mac has finished some: loading, then ten steps over the frames, scaled
    from the real run that had the memory it needs (see above). Finished runs correct it (learns)."""
    try:
        w, h = video_dims(p)
        n = frames_for(p.get("seconds") or MAX_SECONDS)
    except (KeyError, TypeError, ValueError):
        w, h, n = 480, 864, 81
    return 300 + 250 * (w * h * n) / (320 * 576 * 33)


def unavailable():
    """Why a motion transfer cannot be asked for on this Mac, in a few words, or None when it can."""
    return None if models.here(KEY) else models.needs_said(KEY)


LORA_STRENGTH = (0.0, 2.0)  # above the first, at most the second; 1.0 when the request names none


def lora_files(p):
    """The two files of the likeness a Job names, for the first expert and the second; none when it names none."""
    return [p["lora"] + end for end in WAN_LORA_ENDS] if (p or {}).get("lora") else []


def likeness(r, guide):
    """The likeness a request names for the outline guide: a pair of files in model storage's loras folder, trained
    for the video model, named by what comes before _high_noise and _low_noise. Refused in a plain sentence."""
    name = str(r.get("lora") or "").strip()
    if not name:
        return {}
    if guide not in FOLLOWS:
        raise Refused(400, 'A LoRA is used with an outline guide only: add "guide": "outlines" or "outlines_vace".')
    if "/" in name or "\\" in name or name.startswith(".") or name.endswith(".safetensors"):
        raise Refused(400, "Name the LoRA by what comes before _high_noise.safetensors and _low_noise.safetensors in model storage's loras folder: a name, not a path.")
    try:
        strength = 1.0 if r.get("lora_strength") is None else float(r["lora_strength"])
    except (TypeError, ValueError):
        raise Refused(400, "A LoRA's strength is a number.")
    if not LORA_STRENGTH[0] < strength <= LORA_STRENGTH[1]:
        raise Refused(400, f"A LoRA's strength is above {LORA_STRENGTH[0]:g} and at most {LORA_STRENGTH[1]:g}.")
    for f in lora_files({"lora": name}):
        if not comfy.has_file("loras", f):
            raise Refused(400, f"There is no LoRA named {f} in model storage's loras folder.")
    return {"lora": name, "lora_strength": strength}


def carried(r, guide, frames):
    """The clip a request carries on from ("after"): a video Backlot made or was given, whose last frames open the new
    clip so the two play as one shot. Only Wan 2.2 Fun VACE can be handed finished frames. Refused in a plain sentence."""
    name = r.get("after")
    if not name:
        return {}
    if guide != "outlines_vace":
        raise Refused(400, 'A clip carries on from another with "guide": "outlines_vace" only.')
    if not pictures.is_name(name) or not pictures.find_video(name):
        raise Refused(400, "The clip to carry on from was not found: name it job:<id> or upload:<id>.")
    try:
        length = media.media_info(pictures.find_video(name))[0]
    except (subprocess.CalledProcessError, ValueError):
        raise Refused(400, "The clip to carry on from cannot be read.")
    if length * FPS < LEAD or frames <= LEAD + 4:
        raise Refused(400, f"A clip that carries on from another opens with that clip's last {LEAD} frames: both must be longer than that.")
    return {"after": name}


def animate_params(r):
    """Check a motion transfer request and build its Job's settings. The picture and the video are named by what made
    them (pictures.py) and stay names in the Job; the words are used as written."""
    prompt, motion = (r.get("prompt") or "").strip(), (r.get("motion") or "").strip()
    if not prompt:
        raise Refused(400, "Prompt is empty: say what the character looks like and where they are.")
    if len(prompt) > PROMPT_MAX or len(motion) > PROMPT_MAX:
        raise Refused(400, "That description is too long.")
    for key, label, find in (("image", "The picture of the character", pictures.find), ("video", "The video of the movement", pictures.find_video)):
        if not pictures.is_name(r.get(key)):
            raise Refused(400, pictures.HOW if r.get(key) else f"{label} is missing.")
        if not find(r[key]):
            raise Refused(400, f"{label} was not found.")
    res, size = r.get("res") or "480p", r.get("size") or "9:16"
    if res not in SIZES or size not in VIDEO_SIZES[res]:
        raise Refused(400, f"Unknown size. A motion transfer is made at {', '.join(SIZES[:-1])} or {SIZES[-1]}.")
    try:
        start = float(r.get("start") or 0)
        asked = None if r.get("seconds") in (None, "", "auto") else float(r["seconds"])
    except (TypeError, ValueError):
        raise Refused(400, "Seconds and start are numbers.")
    try:
        strength = 1.0 if r.get("strength") is None else float(r["strength"])
    except (TypeError, ValueError):
        raise Refused(400, "A movement's strength is a number.")
    if not STRENGTH[0] < strength <= STRENGTH[1]:
        raise Refused(400, f"A movement's strength is above {STRENGTH[0]:g} and at most {STRENGTH[1]:g}.")
    try:
        length = media.media_info(pictures.find_video(r["video"]))[0]
    except (subprocess.CalledProcessError, ValueError):
        raise Refused(400, "The video of the movement cannot be read.")
    left = length - start
    if start < 0 or left < 1:
        raise Refused(400, f"The video of the movement is {length:.1f} s long, so there is not a second of it from {start:g} s on.")
    if asked is None:
        asked = min(MAX_SECONDS, left)
    if not 1 <= asked <= MAX_SECONDS:
        raise Refused(400, f"A motion transfer is 1 to {MAX_SECONDS} seconds long.")
    if asked > left + 0.05:
        raise Refused(400, f"The video of the movement has {left:.1f} s from {start:g} s on: ask for that or less.")
    guide = r.get("guide") or "pose"
    if guide not in GUIDES:
        raise Refused(400, 'A guide is "pose" (the movement of one person), "outlines" (every frame\'s outlines) or "outlines_vace" (the same, by the model a LoRA fits best).')
    if guide in FOLLOWS and asked > FOLLOW_SECONDS + 0.05:
        raise Refused(400, f"A clip that follows outlines is at most {FOLLOW_SECONDS} seconds long: ask for a part with start and seconds.")
    seconds = (frames_for(asked) - 1) / FPS
    return {**({"guide": guide} if guide != "pose" else {}), **likeness(r, guide), **carried(r, guide, frames_for(asked)), "prompt": prompt, "motion": motion, "image": r["image"], "video": r["video"], "size": size, "res": res, "fps": FPS,
            "seconds": int(seconds) if float(seconds).is_integer() else seconds, "start": start, "sound": bool(r.get("sound", True)), "strength": strength,
            **({"place": r["place"]} if r.get("place") else {})}


def animate_graph(p, seed, ref_name, drive_name, frames, prefix="animate/studio"):
    """Comfy-Org's distilled Wan Animate 2 workflow as one graph: the picture and the video's frames go to
    WanAnimate2ToVideo, with a CLIP vision reading of the picture and of the video's first frame, and the model runs
    ten steps without guidance. The video's own run of the model is kept between steps (WanAnimate2Cache), in memory
    rather than on the graphics card, as its authors advise where the two are tight."""
    W, H = video_dims(p)
    runs = runs_for(frames)
    f = {k: name for k, (_, name) in ANIMATE_FILES.items()}
    g = {
        "u": {"class_type": "UNETLoader", "inputs": {"unet_name": f["model"], "weight_dtype": "default"}},
        "cache": {"class_type": "WanAnimate2Cache", "inputs": {"model": ["u", 0], "device": "cpu", "dtype": "int8"}},
        "s": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["cache", 0], "shift": 5.0}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": f["text"], "type": "wan", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": f["vae"]}},
        "cv": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": f["vision"]}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": p["prompt"]}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": WAN_NEGATIVE}},
        "ref": {"class_type": "LoadImage", "inputs": {"image": ref_name}},
        "drive": {"class_type": "LoadVideo", "inputs": {"file": drive_name}},
        "moves": {"class_type": "GetVideoComponents", "inputs": {"video": ["drive", 0]}},
        "first": {"class_type": "ImageFromBatch", "inputs": {"image": ["moves", 0], "batch_index": 0, "length": 1}},
        "cvref": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["cv", 0], "image": ["ref", 0], "crop": "none"}},
        "cvpose": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["cv", 0], "image": ["first", 0], "crop": "none"}},
        "a2v": {"class_type": "WanAnimate2ToVideo", "inputs": {
            "positive": ["pos", 0], "negative": ["neg", 0], "vae": ["vae", 0], "width": W, "height": H, "length": runs[0],
            "batch_size": 1, "reference_image": ["ref", 0], "pose_video": ["moves", 0], "clip_vision_output": ["cvref", 0],
            "clip_vision_output_pose": ["cvpose", 0], "video_frame_offset": 0, "pose_strength": float(p.get("strength") or 1.0),
            "pose_start_percent": 0.0, "pose_end_percent": 1.0, "reference_image_strength": 1.0}},
        "sampler": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "lcm"}},
        "sigmas": {"class_type": "BasicScheduler", "inputs": {"model": ["cache", 0], "scheduler": "simple", "steps": STEPS, "denoise": 1.0}},
        "k": {"class_type": "SamplerCustom", "inputs": {
            "model": ["s", 0], "add_noise": True, "noise_seed": seed, "cfg": 1.0, "positive": ["a2v", 0], "negative": ["a2v", 1],
            "sampler": ["sampler", 0], "sigmas": ["sigmas", 0], "latent_image": ["a2v", 2]}},
        "trim": {"class_type": "TrimVideoLatent", "inputs": {"samples": ["k", 0], "trim_amount": ["a2v", 3]}},
        "dec": {"class_type": "VAEDecode", "inputs": {"samples": ["trim", 0], "vae": ["vae", 0]}},
    }
    # Each run is saved as a clip of its own and the clips are put end to end on this Mac (render). Gathered into one
    # batch in the graph, a 47 second transfer at 720p held every frame many times over, once for each run's growing
    # batch, and the rented machine ran out of memory at the last step (2026-12-28); at 480p it had just fitted.
    pieces = {"": ["dec", 0]}
    for n, length in enumerate(runs[1:], 1):  # each further run starts on the frames the one before ended on, and seeks on in the video
        was = "" if n == 1 else str(n - 1)
        g[f"a2v{n}"] = {"class_type": "WanAnimate2ToVideo", "inputs": dict(
            g["a2v"]["inputs"], length=length, continue_motion=[f"dec{was}", 0], video_frame_offset=[f"a2v{was}", 5])}
        g[f"k{n}"] = {"class_type": "SamplerCustom", "inputs": dict(
            g["k"]["inputs"], noise_seed=seed + n, positive=[f"a2v{n}", 0], negative=[f"a2v{n}", 1], latent_image=[f"a2v{n}", 2])}
        g[f"trim{n}"] = {"class_type": "TrimVideoLatent", "inputs": {"samples": [f"k{n}", 0], "trim_amount": [f"a2v{n}", 3]}}
        g[f"dec{n}"] = {"class_type": "VAEDecode", "inputs": {"samples": [f"trim{n}", 0], "vae": ["vae", 0]}}
        # without the frames it shares with the run before
        g[f"new{n}"] = {"class_type": "ImageFromBatch", "inputs": {"image": [f"dec{n}", 0], "batch_index": [f"a2v{n}", 4], "length": 4096}}
        pieces[str(n)] = [f"new{n}", 0]
    for n, frames in pieces.items():
        g[f"vid{n}"] = {"class_type": "CreateVideo", "inputs": {"images": frames, "fps": float(FPS)}}
        g[f"save{n}"] = {"class_type": "SaveVideo", "inputs": {"video": [f"vid{n}", 0], "filename_prefix": f"{prefix}_{int(n or 0):02d}",
                                                              "format": "mp4", "format.codec": "h264"}}
    if p.get("motion"):  # the movement in words, for the video's own run of the model; without it the main prompt is read there too
        g["posm"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": p["motion"]}}
        g["a2v"]["inputs"]["positive_pose"] = ["posm", 0]
    return g


def follow_graph(p, seed, ref_name, drive_name, frames, prefix="animate/studio"):
    """Wan 2.2 Fun Control as one graph: the video's frames are turned to outlines (Canny) and given as the control
    video, the picture says who is drawn, and the two experts run with the 4-step LoRAs, two steps each without
    guidance, as Wan 2.2's Preview does."""
    W, H = video_dims(p)
    vace = p.get("guide") == "outlines_vace"
    f = {k: name for k, (_, name) in (FOLLOW_VACE_FILES if vace else FOLLOW_FILES).items()}
    g = {
        "uh": {"class_type": "UNETLoader", "inputs": {"unet_name": f["high"], "weight_dtype": "default"}},
        "ul": {"class_type": "UNETLoader", "inputs": {"unet_name": f["low"], "weight_dtype": "default"}},
        "lh": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["uh", 0], "lora_name": f["high_lora"], "strength_model": 1.0}},
        "ll": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["ul", 0], "lora_name": f["low_lora"], "strength_model": 1.0}},
        "sh": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["lh", 0], "shift": 5.0}},
        "sl": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["ll", 0], "shift": 5.0}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": f["text"], "type": "wan", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": f["vae"]}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": p["prompt"]}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": WAN_NEGATIVE}},
        "ref": {"class_type": "LoadImage", "inputs": {"image": ref_name}},
        "drive": {"class_type": "LoadVideo", "inputs": {"file": drive_name}},
        "moves": {"class_type": "GetVideoComponents", "inputs": {"video": ["drive", 0]}},
        "edges": {"class_type": "Canny", "inputs": {"image": ["moves", 0], "low_threshold": EDGES[0], "high_threshold": EDGES[1]}},
        "c2v": {"class_type": "Wan22FunControlToVideo", "inputs": {
            "positive": ["pos", 0], "negative": ["neg", 0], "vae": ["vae", 0], "width": W, "height": H, "length": frames,
            "batch_size": 1, "ref_image": ["ref", 0], "control_video": ["edges", 0]}},
        "h": {"class_type": "KSamplerAdvanced", "inputs": {
            "model": ["sh", 0], "positive": ["c2v", 0], "negative": ["c2v", 1], "latent_image": ["c2v", 2],
            "add_noise": "enable", "noise_seed": seed, "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple",
            "start_at_step": 0, "end_at_step": 2, "return_with_leftover_noise": "enable"}},
        "l": {"class_type": "KSamplerAdvanced", "inputs": {
            "model": ["sl", 0], "positive": ["c2v", 0], "negative": ["c2v", 1], "latent_image": ["h", 0],
            "add_noise": "disable", "noise_seed": seed, "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple",
            "start_at_step": 2, "end_at_step": 10000, "return_with_leftover_noise": "disable"}},
        "dec": {"class_type": "VAEDecode", "inputs": {"samples": ["l", 0], "vae": ["vae", 0]}},
        "vid": {"class_type": "CreateVideo", "inputs": {"images": ["dec", 0], "fps": float(FPS)}},
        "save": {"class_type": "SaveVideo", "inputs": {"video": ["vid", 0], "filename_prefix": f"{prefix}_00", "format": "mp4", "format.codec": "h264"}},
    }
    if vace:  # the same graph with VACE's own node: the picture is put before the frames, and taken off again before decoding
        g["c2v"] = {"class_type": "WanVaceToVideo", "inputs": {
            "positive": ["pos", 0], "negative": ["neg", 0], "vae": ["vae", 0], "width": W, "height": H, "length": frames,
            "batch_size": 1, "strength": 1.0, "control_video": ["edges", 0], "reference_image": ["ref", 0]}}
        g["trim"] = {"class_type": "TrimVideoLatent", "inputs": {"samples": ["l", 0], "trim_amount": ["c2v", 3]}}
        g["dec"]["inputs"]["samples"] = ["trim", 0]
        if p.get("after"):  # the first frames are the clip before's own, kept as they are (mask 0); the rest are outlines to follow (mask 1)
            g["lead"] = {"class_type": "ImageFromBatch", "inputs": {"image": ["moves", 0], "batch_index": 0, "length": LEAD}}
            g["rest"] = {"class_type": "ImageFromBatch", "inputs": {"image": ["moves", 0], "batch_index": LEAD, "length": frames - LEAD}}
            g["edges"]["inputs"]["image"] = ["rest", 0]
            g["ctl"] = {"class_type": "ImageBatch", "inputs": {"image1": ["lead", 0], "image2": ["edges", 0]}}
            g["m0"] = {"class_type": "EmptyImage", "inputs": {"width": W, "height": H, "batch_size": LEAD, "color": 0}}
            g["m1"] = {"class_type": "EmptyImage", "inputs": {"width": W, "height": H, "batch_size": frames - LEAD, "color": 0xFFFFFF}}
            g["mb"] = {"class_type": "ImageBatch", "inputs": {"image1": ["m0", 0], "image2": ["m1", 0]}}
            g["mask"] = {"class_type": "ImageToMask", "inputs": {"image": ["mb", 0], "channel": "red"}}
            g["c2v"]["inputs"].update(control_video=["ctl", 0], control_masks=["mask", 0])
    for at, expert, name in zip(("sh", "sl"), ("lh", "ll"), lora_files(p)):  # the likeness, after the 4-step LoRA
        g["c" + expert[1]] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": [expert, 0], "lora_name": name, "strength_model": float(p.get("lora_strength", 1.0))}}
        g[at]["inputs"]["model"] = ["c" + expert[1], 0]
    return g


def graph_for(p, seed, ref_name, drive_name, frames, prefix="animate/studio"):
    """The graph a Job's guide asks for."""
    return (follow_graph if p.get("guide") in FOLLOWS else animate_graph)(p, seed, ref_name, drive_name, frames, prefix)


def prepare(job, p, picture, video, frames):
    """The picture and the part of the video asked for, each fitted to the clip's size (filled and cut at the centre),
    the video at 16 frames a second and exactly as many frames as the clip: (the picture, the video), beside the videos,
    for the caller to remove."""
    W, H = video_dims(p)
    fit = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    ref, drive = VIDEO_DIR / f".animate_{job['id'][:6]}_ref.png", VIDEO_DIR / f".animate_{job['id'][:6]}_moves.mp4"
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(picture), "-vf", fit, "-frames:v", "1", "-update", "1", str(ref)], check=True)
        # a video that ends a frame short holds its last frame, so the count is always the clip's
        before = pictures.find_video(p["after"], app_of(job)) if p.get("after") else None
        if p.get("after") and not before:
            raise RuntimeError(f"The clip this was to carry on from is no longer there: {p['after']}")
        if before:  # that clip's last frames first, as they are, then the video from where the new frames begin
            last = round(media.media_info(before)[0] * FPS) - LEAD
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(before), "-ss", f"{p.get('start') or 0:g}", "-i", str(video), "-an", "-filter_complex",
                            f"[0:v]fps={FPS},{fit},select='gte(n,{last})',setpts=N/{FPS}/TB[a];[1:v]fps={FPS},{fit},tpad=stop_mode=clone:stop_duration=1,setpts=PTS-STARTPTS[b];[a][b]concat=n=2:v=1[v]",
                            "-map", "[v]", "-r", str(FPS), "-frames:v", str(frames), "-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p", str(drive)], check=True)
        else:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{p.get('start') or 0:g}", "-i", str(video), "-an",
                            "-vf", f"fps={FPS},{fit},tpad=stop_mode=clone:stop_duration=1", "-frames:v", str(frames),
                            "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(drive)], check=True)
    except subprocess.CalledProcessError as e:
        ref.unlink(missing_ok=True)
        drive.unlink(missing_ok=True)
        raise RuntimeError("The picture or the video of the movement could not be read.") from e
    return ref, drive


def finish(job, p, raw, video, frames):
    """The clip as ComfyUI made it, under a name of Backlot's own, with the sound of the part of the video it followed
    (when asked for and the video has sound) or a silent track, so it joins with any other clip."""
    name, seconds = media.stamped("studio", job, "mp4"), frames / FPS
    if p.get("sound") and media.media_info(video)[1]:
        sound = ["-ss", f"{p.get('start') or 0:g}", "-t", f"{seconds:.3f}", "-i", str(video)]
        track = ["-map", "0:v:0", "-map", "1:a:0", "-af", f"apad=whole_dur={seconds:.3f}"]
    else:
        sound, track = ["-f", "lavfi", "-t", f"{seconds:.3f}", "-i", "anullsrc=r=48000:cl=stereo"], ["-map", "0:v:0", "-map", "1:a:0"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), *sound, *track, "-c:v", "copy", "-c:a", "aac",
                    "-t", f"{seconds:.3f}", "-movflags", "+faststart", str(VIDEO_DIR / name)], check=True)
    return name


def render(job, p, ref, drive, frames):
    """The real run: both files go to ComfyUI over HTTP, the graph runs, and the clip comes back."""
    comfy.ensure(job)
    comfy.make_room(loads(p)[0])
    update(job["id"], stage="Uploading the picture and the movement")
    graph = graph_for(p, job["seed"], comfy.upload(ref), comfy.upload(drive), frames, f"animate/studio_{job['id'][:6]}")

    def progress(node, value, top):
        if node == "k":  # one pass, then decoding
            update(job["id"], progress=0.9 * value / top, stage=f"Generating, step {value}/{top}")
        elif node in ("h", "l"):  # the outline guide's two experts, half the steps each
            update(job["id"], progress=0.9 * (value + (2 if node == "l" else 0)) / 4, stage=f"{'Motion' if node == 'h' else 'Detail'}, step {value}/{top}")

    history = comfy.run(job, graph, progress)
    saves = sorted((k for k in graph if k.startswith("save")), key=lambda k: int(k[4:] or 0))
    if len(saves) == 1:
        return saved_video(job, history)
    update(job["id"], stage="Fetching the clip")
    parts = [comfy.save(history, VIDEO_DIR / f".animate_{job['id'][:6]}_part{i:02d}.mp4", node=k, keep=i < len(saves) - 1) for i, k in enumerate(saves)]
    return joined(job, parts)


def joined(job, parts):
    """The runs of a long transfer, each a clip of consecutive frames, put end to end as one clip: the frames are the
    model's own, in order, so there is no join to see. The parts are removed."""
    raw, names = VIDEO_DIR / f".comfy_{job['id'][:6]}.mp4", VIDEO_DIR / f".animate_{job['id'][:6]}_parts.txt"
    try:
        names.write_text("".join(f"file '{part.name}'\n" for part in parts))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(names), "-an",
                        "-vf", f"fps={FPS}", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(raw)], check=True)
    finally:
        for f in (*parts, names):
            f.unlink(missing_ok=True)
    return raw


def run_animate(job, render=render):
    """Run one motion transfer. render: what makes the clip from the fitted picture and video (the real run, or test
    mode's stand-in: runners.py)."""
    p, app = job["params"], app_of(job)
    picture, video = pictures.find(p["image"], app), pictures.find_video(p["video"], app)
    if not picture or not video:
        raise RuntimeError(f"{'The picture' if not picture else 'The video'} this was to start from is no longer there: {p['image' if not picture else 'video']}")
    frames = frames_for(p["seconds"])
    update(job["id"], stage="Fitting the picture and the movement")
    ref, drive = prepare(job, p, picture, video, frames)
    raw = None
    try:
        raw = render(job, p, ref, drive, frames)
        update(job["id"], stage="Saving")
        name = finish(job, p, raw, video, frames)
    finally:
        for f in (ref, drive, raw):
            if f:
                f.unlink(missing_ok=True)
    update(job["id"], progress=1.0, stage="Saved")
    return media.video_result(name)
