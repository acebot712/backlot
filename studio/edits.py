"""Edits: a change to a finished image saved as the next version of the same Generation, with undo and redo."""
from . import installed, library
from .errors import Refused
from .jobs import enqueue, jobs, lock, save_state
from .presets import resolve
from .settings import IMAGE_DIR, TEST_MODE

# Remove is a Region edit with no description: this fixed change fills the painted area
REMOVE_INSTRUCTION = ("remove what is in the painted area and fill it with what plausibly belongs behind it, "
                      "matching the surroundings")


def edit_quality(quality, has_base):
    """The quality an Edit runs at. Every Edit is made by FLUX Klein, whichever model made the picture, and its Best
    detail is the base model: where that is not installed, a Best detail picture is edited at Quick instead of refused."""
    return "fast" if quality == "max" and not has_base else quality


def queue_edit(job_id, instruction, quality, mask):
    """Queue an Edit of a finished image; mask (a PNG data URL) makes it a Region edit, and with no instruction a Remove."""
    root = jobs.get(job_id)
    if not root or root["type"] != "image" or root["status"] != "done":
        raise Refused(400, "Only finished images can be edited.")
    instruction = instruction.strip()
    if not instruction and not mask:
        raise Refused(400, "Describe the edit, or paint over something to remove it.")
    if any(j.get("params", {}).get("edit_of") == job_id and j["status"] in ("queued", "running") for j in jobs.values()):
        raise Refused(400, "This image already has an edit in progress.")
    quality = edit_quality(quality, TEST_MODE or installed.present("flux_base"))
    change = instruction.rstrip(".") if instruction else REMOVE_INSTRUCTION
    prompt = (f"In <ref_image_0>, {change}. "
              "Keep everything else in the image unchanged: composition, lighting, colors and all other details.")
    params = {"prompt": prompt, "size": "ref", "quality": quality, "seed": -1,
              "refs": [str(IMAGE_DIR / root["result"]["file"])], "edit_of": job_id, "instruction": instruction or "Remove"}
    if mask:
        params["mask"] = library.save_mask(mask)
    return enqueue("image", params, -1, resolve("image", params))


def set_version(root, idx):
    root["vidx"] = idx
    root["result"] = dict(root["versions"][idx])


def add_version(job, result):
    """A finished Edit becomes the newest version of its root image; the edit job itself is dropped."""
    root_id = job["params"].get("edit_of")
    if not (root_id and root_id in jobs):
        return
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
        jobs.pop(job["id"])  # the edit lives on as a version of its root card
    save_state()


def undo(job_id):
    root = jobs.get(job_id)
    if not root or root.get("vidx", 0) <= 0:
        raise Refused(400, "Nothing to undo.")
    with lock:
        set_version(root, root["vidx"] - 1)
    save_state()


def redo(job_id):
    root = jobs.get(job_id)
    if not root or "versions" not in root or root["vidx"] >= len(root["versions"]) - 1:
        raise Refused(400, "Nothing to redo.")
    with lock:
        set_version(root, root["vidx"] + 1)
    save_state()
