"""Tests of the pose a picture request may ask for (studio/pose.py): what is taken and what is refused, on both ways
in, and the graph FinePorn is given. Test mode in this Python (a state folder of its own): nothing is drawn.

Run on its own: uv run python pose_test.py
"""
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported
from model_files import FINEPORN_UNET, POSE_LORA, POSE_READER, POSE_UNET  # noqa: E402
from studio import comfy, flux, generations, pictures, pose, submit  # noqa: E402
from studio import runners  # noqa: E402,F401 (says which Models are here: in test mode, all of them)
from studio.errors import Refused  # noqa: E402
from studio.jobs import asking  # noqa: E402
from studio.settings import CFG, UPLOAD_DIR  # noqa: E402

ASK = {"prompt": "a woman in a red coat on a pier", "model": "fineporn", "size": "9:16", "quality": "draft"}


def refusal(do):
    try:
        do()
    except Refused as e:
        return str(e.detail)
    return ""


def run():
    results = []
    storage = Path(CFG["models"])
    for folder, name in (("loras", POSE_LORA), ("checkpoints", POSE_READER), ("diffusion_models", POSE_UNET), ("loras", "mira.safetensors")):
        (storage / folder).mkdir(parents=True, exist_ok=True)
        (storage / folder / name).write_bytes(b"a file")
    addon = comfy.MAC.code / "custom_nodes" / pose.ADDON
    results.append(check("pose: without the Krea 2 Ostris edit add-on no Model is said to take one", pose.takers() == [], str(pose.takers())))
    addon.mkdir(parents=True, exist_ok=True)

    asking.set("probe")  # an App of its own, with its own uploads
    folder = pictures.uploads_of("probe")
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=90x160", "-frames:v", "1", str(folder / "stance.png")], check=True)
    named = "upload:stance.png"

    plain = submit.submit("image", dict(ASK, pose=None, pose_strength=None))[0]
    results.append(check("pose: a request that asks for none runs as it always did, and its Job says nothing of one",
                         "pose" not in plain["params"] and "pose_strength" not in plain["params"] and "pd" not in flux.image_graph(plain["params"], 1), str(plain["params"])))

    job = submit.submit("image", dict(ASK, pose=named))[0]
    results.append(check("pose: the Kernel takes a pose picture by name and keeps the name, held at full strength unless told",
                         job["params"]["pose"] == named and job["params"]["pose_strength"] == 1.0 and ("pose", named) in pictures.named(job), str(job["params"])))
    found = pictures.found(job["params"], "probe")
    results.append(check("pose: the name is turned into its file as the Job runs", found["pose"] == str((folder / "stance.png").resolve()), found.get("pose")))

    g = flux.posed_graph(dict(job["params"], pose_strength=0.8), 5, "words", "stance.png")
    results.append(check("pose: the picture is fitted to the new one's shape, its skeleton found and drawn, and the drawing given to the Model beside the words",
                         g["pz"]["inputs"]["image"] == ["pi", 0] and (g["pz"]["inputs"]["width"], g["pz"]["inputs"]["height"]) == (g["106"]["inputs"]["width"], g["106"]["inputs"]["height"])
                         and g["pk"]["class_type"] == "SDPoseKeypointExtractor" and g["pk"]["inputs"]["image"] == ["pz", 0] and g["ps"]["inputs"]["ckpt_name"] == POSE_READER
                         and g["pd"]["class_type"] == "SDPoseDrawKeypoints"
                         and g["104e"] == {"class_type": "TextEncodeKrea2OstrisEdit", "inputs": {"clip": ["102", 0], "prompt": "words", "vae": ["103", 0], "image1": ["pd", 0]}}
                         and g["105e"]["inputs"]["image1"] == ["pd", 0] and g["105e"]["inputs"]["prompt"] == "", str(g["104e"])))
    results.append(check("pose: the drawing is read as the LoRA's own example reads it, its tokens seeing only each other",
                         g["104"] == {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["104e", 0], "reference_latents_method": "index_timestep_zero"}}
                         and g["105"]["inputs"]["conditioning"] == ["105e", 0] and g["107"]["inputs"]["positive"] == ["104", 0]
                         and g["p"] == {"class_type": "Krea2OstrisEditModelPatch", "inputs": {"model": ["101", 0], "kv_cache": True}}))
    results.append(check("pose: plain Krea 2 Turbo draws it, in ten steps without guidance, and never the request's own Model",
                         g["101"]["inputs"]["unet_name"] == POSE_UNET and FINEPORN_UNET not in str(g)
                         and (g["107"]["inputs"]["steps"], g["107"]["inputs"]["cfg"], g["107"]["inputs"]["scheduler"]) == (10, 1.0, "simple")))
    over = flux.image_graph(dict(job["params"], strength=flux.POSE_FINISH, lora="mira.safetensors", lora_strength=0.9), 5, (), "words", over_name="placed.png")
    results.append(check("pose: the request's own Model then repaints that picture lightly, with the request's LoRA",
                         over["101"]["inputs"]["unet_name"] == FINEPORN_UNET and over["107"]["inputs"]["denoise"] == flux.POSE_FINISH == 0.4
                         and over["o1"]["inputs"]["image"] == "placed.png" and over["lora"]["inputs"]["lora_name"] == "mira.safetensors", str(over["107"])))
    results.append(check("pose: the pose LoRA is on the model at the strength asked for",
                         g["pl"]["inputs"] == {"model": ["p", 0], "lora_name": POSE_LORA, "strength_model": 0.8}
                         and g["107"]["inputs"]["model"] == ["pl", 0] and g["107"]["inputs"]["seed"] == 5, str(g["pl"])))
    results.append(check("pose: the pose picture itself never reaches the Model, only the drawing of its skeleton",
                         all(["pi", 0] not in list(n["inputs"].values()) and ["pz", 0] not in list(n["inputs"].values())
                             for k, n in g.items() if k not in ("pz", "pk")), ""))
    both = flux.posed_graph(dict(job["params"], lora="mira.safetensors", lora_strength=0.9), 5, "words", "stance.png")
    results.append(check("pose: a LoRA the request named is applied first, and the pose over it",
                         both["lora"]["inputs"] == {"model": ["p", 0], "lora_name": "mira.safetensors", "strength_model": 0.9}
                         and both["pl"]["inputs"]["model"] == ["lora", 0]))
    alone = flux.posed_graph(dict(job["params"], pose_try={"skeleton": True}), 5, "words", "stance.png")
    results.append(check("pose: asked for the skeleton alone, no Model is loaded and the drawing is the picture",
                         alone["9"]["inputs"]["images"] == ["pd", 0] and "101" not in alone and "107" not in alone))
    with_lora = submit.submit("image", dict(ASK, pose=named, lora="mira.safetensors"))[0]
    results.append(check("pose: a request may ask for a pose and a LoRA together",
                         with_lora["params"]["lora"] == "mira.safetensors" and with_lora["params"]["pose"] == named))

    own = generations.make("image", dict(ASK, pose=named, pose_strength=0.6, refs=[], edit_of=None))[0]
    results.append(check("pose: Backlot's own way in takes it too, and keeps the file as its page reads pictures",
                         own["params"]["pose"] == str((folder / "stance.png").resolve()) and own["params"]["pose_strength"] == 0.6, str(own["params"].get("pose"))))
    results.append(check("pose: the words are still held to the adults-only rule",
                         "adult characters only" in refusal(lambda: submit.submit("image", dict(ASK, prompt="a child on a pier", pose=named)))))

    results.append(check("pose: the Kernel takes a name, never a path, and a name that stands for nothing is refused",
                         refusal(lambda: submit.submit("image", dict(ASK, pose="/tmp/stance.png"))) == pictures.HOW
                         and refusal(lambda: submit.submit("image", dict(ASK, pose="upload:nobody.png"))) == "Pose picture not found."))
    results.append(check("pose: only a Krea 2 Model is given one, on a picture made from text",
                         "is not given a pose yet" in refusal(lambda: submit.submit("image", dict(ASK, model="wai", pose=named)))
                         and "from text only" in refusal(lambda: generations.make("image", dict(ASK, pose=named, refs=[str(folder / "stance.png")], edit_of=None)))))
    results.append(check("pose: its strength is above 0 and at most 2",
                         all("strength is above 0" in refusal(lambda s=s: submit.submit("image", dict(ASK, pose=named, pose_strength=s))) for s in (0, -1, 2.5))))
    results.append(check("pose: the options name the Models that take one while its files are here", pose.takers() == ["fineporn"], str(pose.takers())))
    (storage / "checkpoints" / POSE_READER).unlink()
    said = refusal(lambda: submit.submit("image", dict(ASK, pose=named)))
    results.append(check("pose: without its files it is refused with a sentence that names them, and no Model is said to take one",
                         POSE_READER in said and POSE_LORA in said and POSE_UNET in said and pose.takers() == [], said))
    return results


if __name__ == "__main__":
    checks.main(run)
