"""The image runner: FLUX 3 Klein, or one of the optional models (SDXL checkpoints, the Anima family), through Backlot's
own headless ComfyUI."""
import math
from pathlib import Path

import comfyui
from model_files import KREA2_EDIT_LORA, LIKENESS_ADAPTER, LIKENESS_CONTROLNET, LIKENESS_ENCODER, LIKENESS_FILES, POSE_LORA, POSE_READER, POSE_UNET
from model_files import (ANIMA_TEXT_ENCODER, FINEPORN_UNET, KREA2_TEXT_ENCODER, NOOBAI_FILE, OBSESSION_UNET, QWEN_IMAGE_VAE, REALVIS_FILE,
                         WAI_FILE)

from . import comfy, media, models
from .jobs import update
from .presets import IMAGE_SIZES, job_run
from .settings import CFG, IMAGE_DIR

# NoobAI-XL's own recommended tags (its model card), without "safe" and "nsfw" so the prompt decides the content
NOOBAI_QUALITY = "masterpiece, best quality, newest, absurdres, highres, "
NOOBAI_NEGATIVE = ("worst quality, old, early, low quality, lowres, signature, username, logo, bad hands, mutated hands, "
                   "mammal, anthro, furry, ambiguous form, feral, semi-anthro, "
                   "loli, shota, child, toddler, aged down")  # an unfiltered model: characters are always adults


# RealVisXL V5.0: an SDXL checkpoint for photorealistic pictures, unfiltered. People in its pictures are always adults.
REALVIS_NEGATIVE = ("worst quality, low quality, blurry, jpeg artifacts, illustration, painting, drawing, cartoon, anime, 3d render, "
                    "cgi, bad anatomy, bad hands, extra fingers, deformed, disfigured, watermark, text, signature, "
                    "child, minor, underage")
# WAI-illustrious-SDXL v17: an Illustrious (SDXL) anime checkpoint, unfiltered. Its page asks for few quality tags and a
# short negative prompt. Characters are always adults.
WAI_QUALITY = "masterpiece, best quality, amazing quality, "
WAI_NEGATIVE = "bad quality, worst quality, worst detail, sketch, censor, loli, shota, child, toddler, aged down"
# the image models that are one SDXL checkpoint, text only (file names: model_files.py)
SDXL_FILES = {"noobai": NOOBAI_FILE, "realvis": REALVIS_FILE, "wai": WAI_FILE}

# Photorealistic models that are a diffusion model file plus a text encoder and a VAE they share with other models,
# unfiltered and text only. A Krea 2 model reads FLUX Klein's text encoder (Qwen3-VL 4B) and the Anima family's VAE.
#   clip: the text encoder file and its CLIPLoader type; latent: the node that makes the empty latent
#   steps by quality, cfg, sampler, scheduler: the model's own page
KREA2 = {"clip": (KREA2_TEXT_ENCODER, "krea2"), "vae": QWEN_IMAGE_VAE, "latent": "EmptyLatentImage"}
SPLIT_MODELS = {
    "fineporn": {**KREA2, "unet": FINEPORN_UNET, "steps": {"draft": 8, "fast": 12, "max": 16}, "cfg": 1.0,
                 "sampler": "euler", "scheduler": "beta"},  # its page: euler, beta, cfg 1, 12 steps
}

# The Anima family: anime models, unfiltered, text only. Each is one diffusion model file; all share Anima's text encoder
# and VAE (circlestone-labs/Anima on Hugging Face). "obsession" is One obsession, a fine-tune of Anima 2.9B.
ANIMA_UNETS = {"obsession": OBSESSION_UNET}
ANIMA_SHARED = {"text_encoders": ANIMA_TEXT_ENCODER, "vae": QWEN_IMAGE_VAE}
# steps by quality, cfg, sampler: the Anima base model's card, since One obsession's page gives none
ANIMA_SETTINGS = {"obsession": ({"draft": 20, "fast": 30, "max": 40}, 4.0, "er_sde")}
# Its model card's quality tags, without "safe" and the score tags, so the prompt decides the content
ANIMA_QUALITY = "masterpiece, best quality, "
# At cfg 1 ComfyUI does not read the negative prompt, so it cannot keep characters adult there (FinePorn runs at cfg 1).
# What keeps characters adult whatever the cfg is the adults-only rule in models.py, checked before a Job is queued.
ANIMA_NEGATIVE = ("worst quality, low quality, score_1, score_2, score_3, artist name, blurry, jpeg artifacts, chromatic aberration, "
                  "loli, shota, child, toddler, aged down")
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
    The prompt is used as written. A LoRA the request named is applied to the model."""
    m = SPLIT_MODELS[p["model"]]
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    g = {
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
    if p.get("lora"):  # the one LoRA a request named (lora.py): between the model and its sampler, on the model only
        g["lora"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["101", 0], "lora_name": p["lora"],
                                                                      "strength_model": float(p.get("lora_strength") or 1.0)}}
        g["107"]["inputs"]["model"] = ["lora", 0]
    return g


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


def over_graph(g, name, strength, size):
    """Turn a text-only Model's graph into a redraw: it starts from this picture instead of from noise and changes it by
    strength (0 keeps the picture, 1 ignores it). The picture is scaled to the Model's own size first. Every graph in
    TEXT_GRAPHS has the same shape: its latent is node 106, its sampler 107 and its decoder 108."""
    W, H = IMAGE_SIZES.get(size, IMAGE_SIZES["1:1"])
    g["o1"] = {"class_type": "LoadImage", "inputs": {"image": name}}
    g["o2"] = {"class_type": "ImageScale", "inputs": {"image": ["o1", 0], "upscale_method": "lanczos", "width": W, "height": H,
                                                      "crop": "center"}}
    g["o3"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["o2", 0], "vae": g["108"]["inputs"]["vae"]}}
    del g["106"]
    g["107"]["inputs"].update(latent_image=["o3", 0], denoise=max(0.05, min(1.0, float(strength))))
    return g


def reads_ready(model):
    """Whether this Model can draw from pictures of a place and a person: it is a Krea 2 model (the family the
    identity-edit LoRA is made for), the LoRA is in model storage and its add-on is in ComfyUI."""
    return ((SPLIT_MODELS.get(model) or {}).get("clip", ("", ""))[1] == "krea2" and comfy.has_file("loras", KREA2_EDIT_LORA)
            and comfy.has_addon("comfyui-krea2edit"))


# How hard the Model looks at the person's picture (the LoRA's card: 2 to 3 for a person put into a scene), and its
# own steps: 10 at cfg 1 for a turbo model, 8 for a storyboard picture.
READ_BOOST = 2.5


def reads_graph(p, seed, prompt, names):
    """A Krea 2 model drawing from one or two pictures (names, uploaded). One picture: the thing to keep, pinned onto
    the new picture's layout when p["read_as"] is "same" (the same view, changed) and placed freely when it is
    "person" (that person, restaged). Two pictures: the place first, pinned, then the person, placed freely in it,
    the order the LoRA was trained with. The words are read together with the pictures, as in its training."""
    m = SPLIT_MODELS[p["model"]]
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    draft = p.get("quality") == "draft"  # storyboard speed: two thirds the size and fewer steps, as for FLUX Klein
    if draft:
        W, H = (round(v * 2 / 3 / 16) * 16 for v in (W, H))
    two = len(names) > 1
    pinned, free = "aligned (trained)", "beside (right of target)"
    g = {
        "101": {"class_type": "UNETLoader", "inputs": {"unet_name": m["unet"], "weight_dtype": "default"}},
        "l": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["101", 0], "lora_name": KREA2_EDIT_LORA, "strength_model": 1.0}},
        "102": {"class_type": "CLIPLoader", "inputs": {"clip_name": m["clip"][0], "type": m["clip"][1], "device": "default"}},
        "103": {"class_type": "VAELoader", "inputs": {"vae_name": m["vae"]}},
        "r0": {"class_type": "LoadImage", "inputs": {"image": names[0]}},
        "e0": {"class_type": "VAEEncode", "inputs": {"pixels": ["r0", 0], "vae": ["103", 0]}},
        "106": {"class_type": "EmptySD3LatentImage", "inputs": {"width": W, "height": H, "batch_size": 1}},
        "p": {"class_type": "Krea2EditModelPatch", "inputs": {
            "model": ["l", 0], "source_latent": ["e0", 0], "vae": ["103", 0], "source_image": ["r0", 0], "target_latent": ["106", 0],
            "ref_boost": READ_BOOST if two or p.get("read_as") == "person" else 2.0, "ref_boost_a": 1.0, "fit_mode": "fit",
            "ref_position": free if two or p.get("read_as") == "person" else pinned, "ref_position_a": pinned}},
        "104": {"class_type": "Krea2EditGroundedEncode", "inputs": {"clip": ["102", 0], "prompt": prompt or p["prompt"], "image": ["r0", 0],
                                                                    "grounding_px": 768, "system_prompt": ""}},
        "105": {"class_type": "Krea2EditGroundedEncode", "inputs": {"clip": ["102", 0], "prompt": "", "image": ["r0", 0],
                                                                    "grounding_px": 768, "system_prompt": ""}},
        "107": {"class_type": "KSampler", "inputs": {
            "model": ["p", 0], "positive": ["104", 0], "negative": ["105", 0], "latent_image": ["106", 0],
            "seed": seed, "steps": 8 if draft else 10, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "108": {"class_type": "VAEDecode", "inputs": {"samples": ["107", 0], "vae": ["103", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["108", 0], "filename_prefix": "studio"}},
    }
    if two:
        g["r1"] = {"class_type": "LoadImage", "inputs": {"image": names[1]}}
        g["e1"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["r1", 0], "vae": ["103", 0]}}
        g["p"]["inputs"].update(source_latent_b=["e1", 0], source_image_b=["r1", 0])
        g["104"]["inputs"]["image_b"] = g["105"]["inputs"]["image_b"] = ["r1", 0]
    return g


# A pose is drawn by plain Krea 2 Turbo, the model its LoRA was trained on, and the request's own Model then repaints
# that picture by this much, in its own look. On FinePorn itself the pose LoRA followed the pose and covered every
# picture in black blotches, at any strength that held the pose and however the skeleton was drawn or given (sixteen
# real drafts, 2026-12-27).
POSE_FINISH = 0.4
POSE_STEPS = 10  # the pose LoRA's own example: euler, simple, cfg 1


def posed_graph(p, seed, prompt, pose_name, own=False):
    """Plain Krea 2 Turbo (or, with own, the request's own Model) drawing a person, from the words, in the pose of the
    person in a picture (pose_name, uploaded). The picture is fitted to the new one's shape, ComfyUI's SDPose nodes
    find the skeleton in it and draw it (body, hands and face on black), and the pose LoRA holds the model to that
    drawing. The drawing is given beside the words through the Krea 2 Ostris edit nodes, wired as the LoRA's own
    example wires them, with the model patch's kv_cache on: the LoRA was trained with the drawing's tokens seeing
    only each other, and read any other way the model draws the drawing's black ground into the picture as black
    shapes (twenty-four real drafts with it off, or read by ComfyUI's own Krea 2 model, which has no such way, on
    FinePorn and on plain Turbo alike). A LoRA the request named is applied under the pose.
    p["pose_try"]["skeleton"] makes the drawing itself the picture, to look at."""
    m = SPLIT_MODELS[p["model"]]
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    words = prompt or p["prompt"]
    g = {
        "101": {"class_type": "UNETLoader", "inputs": {"unet_name": m["unet"] if own else POSE_UNET, "weight_dtype": "default"}},
        "p": {"class_type": "Krea2OstrisEditModelPatch", "inputs": {"model": ["101", 0], "kv_cache": True}},
        "pl": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["p", 0], "lora_name": POSE_LORA,
                                                               "strength_model": float(p.get("pose_strength") or 1.0)}},
        "102": {"class_type": "CLIPLoader", "inputs": {"clip_name": m["clip"][0], "type": m["clip"][1], "device": "default"}},
        "103": {"class_type": "VAELoader", "inputs": {"vae_name": m["vae"]}},
        "ps": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": POSE_READER}},
        "pi": {"class_type": "LoadImage", "inputs": {"image": pose_name}},
        "pz": {"class_type": "ImageScale", "inputs": {"image": ["pi", 0], "upscale_method": "lanczos", "width": W, "height": H, "crop": "center"}},
        "pk": {"class_type": "SDPoseKeypointExtractor", "inputs": {"model": ["ps", 0], "vae": ["ps", 2], "image": ["pz", 0], "batch_size": 16}},
        "pd": {"class_type": "SDPoseDrawKeypoints", "inputs": {
            "keypoints": ["pk", 0], "draw_body": True, "draw_hands": True, "draw_face": True, "draw_feet": False, "stick_width": 4,
            "face_point_size": 3, "score_threshold": 0.3, "draw_head": True}},
        "104e": {"class_type": "TextEncodeKrea2OstrisEdit", "inputs": {"clip": ["102", 0], "prompt": words, "vae": ["103", 0], "image1": ["pd", 0]}},
        "105e": {"class_type": "TextEncodeKrea2OstrisEdit", "inputs": {"clip": ["102", 0], "prompt": "", "vae": ["103", 0], "image1": ["pd", 0]}},
        "104": {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["104e", 0], "reference_latents_method": "index_timestep_zero"}},
        "105": {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["105e", 0], "reference_latents_method": "index_timestep_zero"}},
        "106": {"class_type": m["latent"], "inputs": {"width": W, "height": H, "batch_size": 1}},
        "107": {"class_type": "KSampler", "inputs": {
            "model": ["pl", 0], "positive": ["104", 0], "negative": ["105", 0], "latent_image": ["106", 0],
            "seed": seed, "steps": m["steps"].get(p["quality"], m["steps"]["fast"]) if own else POSE_STEPS, "cfg": 1.0,
            "sampler_name": "euler", "scheduler": m["scheduler"] if own else "simple", "denoise": 1.0}},
        "108": {"class_type": "VAEDecode", "inputs": {"samples": ["107", 0], "vae": ["103", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["108", 0], "filename_prefix": "studio"}},
    }
    if p.get("lora"):  # the request's own LoRA (who she is), under the pose
        g["lora"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["p", 0], "lora_name": p["lora"],
                                                                      "strength_model": float(p.get("lora_strength") or 1.0)}}
        g["pl"]["inputs"]["model"] = ["lora", 0]
    if (p.get("pose_try") or {}).get("skeleton"):
        for k in ("101", "p", "pl", "lora", "102", "103", "104", "105", "104e", "105e", "106", "107", "108"):
            g.pop(k, None)
        g["9"]["inputs"]["images"] = ["pd", 0]
    return g


# How much a Model that reads no pictures repaints the picture another Model placed its references into: enough to
# give it this Model's own line and colour, little enough that the faces, clothes and places stay the ones read. At
# 0.4, with the likeness add-on following both references at once, WAI gave two people each other's hair and clothes
# (a real run, 2026-12-25): the add-on follows every reference everywhere in the picture. So the repaint is light and
# is held to nothing but the picture it starts from.
FINISH = 0.25


def read_passes(prompt, read, refs):
    """The passes that draw one image from a prompt and up to a few pictures, for a Model that reads one person a pass
    (reads_graph): [(words, pictures, read_as)]. read says what each picture in refs is ({"name", "kind"}: a location,
    a character, a prop, or a plain "picture"), a place first. The first pass puts the first person or thing into the
    place (or draws them from their picture when there is no place); each later pass keeps the picture so far, which
    its None stands for, and adds one more. The Creator's own words go to the last pass, which is the image they see;
    without a place they also set the first pass's scene."""
    def named(x, where):
        if x["kind"] == "character":
            return f"{x['name']} is the person in the {where}, with that person's face, hair, body and clothes"
        if x["kind"] == "prop":
            return f"{x['name']} is the thing in the {where}, exactly as it looks there"
        return f"The person or thing in the {where} is in this picture, looking exactly as it does there"

    items = [dict(x, image=f) for f, x in zip(refs, read)]
    place = items[0] if items[0]["kind"] == "location" else None
    rest = items[1:] if place else items
    if not rest:
        return [(f"The place is the one in the picture. {prompt}", [place["image"]], "same")]
    first, more = rest[0], rest[1:]
    lead = f"The place is the one in the first picture. {named(first, 'second picture')}" if place else named(first, "picture")
    pictures = [place["image"], first["image"]] if place else [first["image"]]
    if not more:
        return [(f"{lead}. {prompt}", pictures, "person")]
    alone = "They are alone, to one side of the frame, with room beside them. Exactly one person is in the picture."
    passes = []
    if not place:  # no place was given: the setting is drawn first, empty, from the words alone (no pictures: a plain image),
        # so the pass that puts the first person in is told nothing of the others. Told the whole scene with one
        # person's picture, it drew a second figure from that same picture (seen on real runs, 2026-12-25).
        passes.append((f"The setting of this scene and nothing else, empty, with nobody in it yet: {prompt}", [], None))
        lead, pictures = f"The place is the one in the first picture. {named(first, 'second picture')}", [None, first["image"]]
    passes.append((f"{lead}. {alone}", pictures, "person"))
    for i, x in enumerate(more):
        last = i == len(more) - 1
        passes.append((f"Keep the first picture as it is: the place, the framing, the light and everyone already in it, who stay the "
                       f"same. Add one more beside them. {named(x, 'second picture')}. The picture then shows exactly {i + 2}, each of them "
                       f"once. " + (prompt if last else "Nothing else changes."),
                       [None, x["image"]], "person"))
    return passes


def likeness_ready(model):
    """Whether this Model's redraws can be held to a layout's outlines and to reference pictures: it is an SDXL
    checkpoint (the only family the ControlNet and the IP-Adapter are made for), their files are in model storage, and
    the IP-Adapter add-on is in ComfyUI (setup/add_likeness.sh puts all of it there)."""
    return (model in SDXL_FILES and all(comfy.has_file(folder, name) for folder, name in LIKENESS_FILES)
            and any(comfy.has_addon(a) for a in comfyui.ADDONS))


# How firmly a redraw is held: the ControlNet keeps the layout's outlines for the first part of the drawing, then lets
# the Model finish its own way; the IP-Adapter pulls the picture toward the reference pictures' look.
OUTLINE_HOLD, OUTLINE_UNTIL, LIKENESS_PULL = 0.6, 0.7, 0.7


def likeness_graph(g, like_names):
    """Hold an SDXL redraw (over_graph has run) to its layout and to reference pictures. The layout's outlines go to a
    ControlNet, so poses, outfits and the room stay where FLUX Klein put them however much is redrawn. The reference
    pictures (the cast in the frame) go to an IP-Adapter, so faces, hair and clothes follow them and not only the words.
    Each reference is padded to a square first: the adapter looks at the middle square, which would cut off a
    standing figure's head and feet."""
    g["c1"] = {"class_type": "Canny", "inputs": {"image": ["o2", 0], "low_threshold": 0.15, "high_threshold": 0.4}}
    g["c2"] = {"class_type": "ControlNetLoader", "inputs": {"control_net_name": LIKENESS_CONTROLNET}}
    g["c3"] = {"class_type": "SetUnionControlNetType", "inputs": {"control_net": ["c2", 0], "type": "canny/lineart/anime_lineart/mlsd"}}
    g["c4"] = {"class_type": "ControlNetApplyAdvanced", "inputs": {
        "positive": ["104", 0], "negative": ["105", 0], "control_net": ["c3", 0], "image": ["c1", 0], "vae": g["108"]["inputs"]["vae"],
        "strength": OUTLINE_HOLD, "start_percent": 0.0, "end_percent": OUTLINE_UNTIL}}
    g["107"]["inputs"].update(positive=["c4", 0], negative=["c4", 1])
    if like_names:
        last = None
        for i, name in enumerate(like_names):
            g[f"l{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
            g[f"s{i}"] = {"class_type": "ResizeAndPadImage", "inputs": {"image": [f"l{i}", 0], "target_width": 448, "target_height": 448,
                                                                        "padding_color": "white", "interpolation": "lanczos"}}
            if last is None:
                last = [f"s{i}", 0]
            else:
                g[f"b{i}"] = {"class_type": "ImageBatch", "inputs": {"image1": last, "image2": [f"s{i}", 0]}}
                last = [f"b{i}", 0]
        g["i1"] = {"class_type": "IPAdapterModelLoader", "inputs": {"ipadapter_file": LIKENESS_ADAPTER}}
        g["i2"] = {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": LIKENESS_ENCODER}}
        g["i3"] = {"class_type": "IPAdapterAdvanced", "inputs": {
            "model": g["107"]["inputs"]["model"], "ipadapter": ["i1", 0], "image": last, "clip_vision": ["i2", 0],
            "weight": LIKENESS_PULL, "weight_type": "linear", "combine_embeds": "concat", "start_at": 0.0, "end_at": 0.9,
            "embeds_scaling": "V only"}}
        g["107"]["inputs"]["model"] = ["i3", 0]
    return g


def image_graph(p, seed, ref_names=(), prompt=None, mask_name=None, orig_size=None, over_name=None, like_names=None, read_names=None):
    if read_names:
        return reads_graph(p, seed, prompt, read_names)
    if p.get("model", "flux") in TEXT_GRAPHS:
        g = TEXT_GRAPHS[p["model"]](p, seed, prompt)
        if not over_name:
            return g
        g = over_graph(g, over_name, p.get("strength", 0.5), p["size"])
        return likeness_graph(g, like_names) if like_names is not None else g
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



def with_negative(graph, extra):
    """Add a request's own negative prompt to a graph, after the Model's own and never in its place. It goes wherever
    a sampler that runs with guidance reads its negative from a text node; a sampler at guidance 1 reads none, so its
    graph is left as it is. Returns whether anything was added (models.READS_NEGATIVE names the Models where it is)."""
    extra = " ".join(str(extra or "").split())
    done = set()
    for node in graph.values() if extra else ():
        inputs = node.get("inputs") or {}
        if node.get("class_type") not in ("KSampler", "KSamplerAdvanced") or float(inputs.get("cfg") or 1) <= 1:
            continue
        source = inputs.get("negative")
        text = graph.get(source[0]) if isinstance(source, list) else None
        if text and text.get("class_type") == "CLIPTextEncode" and source[0] not in done:
            own = text["inputs"].get("text") or ""
            text["inputs"]["text"] = f"{own}, {extra}" if own else extra
            done.add(source[0])
    return bool(done)


def saved_image(job, history):
    """The picture a finished graph made, brought home into the images folder under a name of Backlot's own; its name."""
    name, n = media.stamped("studio", job, "png"), 1
    while (IMAGE_DIR / name).exists():  # a Job that draws several pictures within one second
        n += 1
        name = media.stamped("studio", job, "png").replace(".png", f"_{n}.png")
    return comfy.save(history, IMAGE_DIR / name).name


def run_image(job, p=None, run=None, label="", span=(0.0, 1.0)):
    """Render one image. Director jobs pass their own params, prompt, stage label and progress span."""
    p = p or job["params"]
    comfy.ensure(job)
    comfy.make_room(p.get("model") or "flux")
    lo, hi = span
    run = run or job_run(job, p, "image")
    refs = run["refs"]
    if refs:
        update(job["id"], stage=f"{label}Uploading {len(refs)} reference image(s)")
    ref_names = [comfy.upload(r) for r in refs]
    mask_name = orig_size = None
    if p.get("mask") and refs:  # area edit: the mask matches the original (ref 0) pixel for pixel
        mask_name, orig_size = comfy.upload(p["mask"]), media.image_size(refs[0])
    # a redraw (a Film's Shot frame): a text-only Model starts from this picture, laid out by FLUX Klein
    over_name = comfy.upload(p["over"]) if p.get("over") and p.get("model") in TEXT_GRAPHS else None
    # with the likeness files here, an SDXL Model's redraw is also held to the layout's outlines and the cast's pictures
    like_names = [comfy.upload(r) for r in p.get("likeness") or []] if over_name and likeness_ready(p.get("model")) else None
    # a Model that reads pictures (reads_ready) draws straight from the place's and the person's pictures
    read_names = [comfy.upload(r) for r in (p.get("reads") or [])[:2]] if reads_ready(p.get("model")) else None
    def draw(graph, lo, hi, said=""):
        with_negative(graph, p.get("negative"))  # a request's own, after the Model's
        h = comfy.run(job, graph, lambda node, value, top: update(job["id"], progress=lo + (hi - lo) * value / top,
                                                                 stage=f"{label}Generating{said}, step {value}/{top}"), label)
        return saved_image(job, h)

    if p.get("pose"):  # a person from the words, in the pose of the person in this picture (pose.py)
        t = p.get("pose_try") or {}
        update(job["id"], stage=f"{label}Uploading the pose picture")
        pose_name = comfy.upload(p["pose"])
        finish = float(t["finish"]) if "finish" in t else POSE_FINISH  # 0: plain Krea 2 Turbo's picture as it is
        if t.get("own"):  # one pass, on the request's own Model: to compare, while this is being proved
            return media.image_result(draw(posed_graph(p, job["seed"], run["prompt"], pose_name, own=True), lo, hi))
        if t.get("skeleton") or not finish:
            comfy.make_room(POSE_UNET)
            return media.image_result(draw(posed_graph(p, job["seed"], run["prompt"], pose_name), lo, hi))
        comfy.make_room(POSE_UNET)  # plain Krea 2 Turbo places her; the request's Model then repaints in its own look
        mid = lo + (hi - lo) / 2
        placed = Path(IMAGE_DIR) / draw(posed_graph(p, job["seed"], run["prompt"], pose_name), lo, mid, ", picture 1 of 2")
        comfy.make_room(p["model"])
        made = draw(image_graph(dict(p, strength=finish), job["seed"], (), run["prompt"], over_name=comfy.upload(str(placed))),
                    mid, hi, ", picture 2 of 2")
        placed.unlink(missing_ok=True)
        return media.image_result(made)
    reader = models.reader_for(p.get("model")) if run.get("read") and refs else None
    if reader and reads_ready(reader):  # an image from Elements or reference images, a picture a pass
        passes, made = read_passes(run["prompt"], run["read"], refs), None
        finish = reader != p.get("model")  # another Model read the pictures: this one repaints the result in its own look
        total = len(passes) + finish
        if finish:
            comfy.make_room(reader)
        for i, (words, pictures, read_as) in enumerate(passes):
            names = [comfy.upload(x) if x else comfy.upload(str(Path(IMAGE_DIR) / made)) for x in pictures]
            if made:  # the picture so far was only this pass's start
                (Path(IMAGE_DIR) / made).unlink(missing_ok=True)
            said = f", picture {i + 1} of {total}" if total > 1 else ""
            graph = (reads_graph(dict(p, model=reader, read_as=read_as), job["seed"], words, names) if names
                     else image_graph(dict(p, model=reader), job["seed"], (), words))  # the empty setting, from words alone
            made = draw(graph, lo + (hi - lo) * i / total, lo + (hi - lo) * (i + 1) / total, said)
        if finish:
            comfy.make_room(p["model"])
            placed = Path(IMAGE_DIR) / made
            made = draw(image_graph(dict(p, strength=FINISH), job["seed"], (), run["prompt"], over_name=comfy.upload(str(placed))),
                        lo + (hi - lo) * (total - 1) / total, hi, f", picture {total} of {total}")
            placed.unlink(missing_ok=True)
        return media.image_result(made)
    return media.image_result(draw(image_graph(p, job["seed"], ref_names, run["prompt"], mask_name, orig_size, over_name, like_names, read_names), lo, hi))
