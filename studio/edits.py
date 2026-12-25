"""Edits: a change to a finished image saved as the next version of the same Generation, with undo and redo."""
from . import library, models
from .errors import Refused
from .jobs import enqueue, jobs, lock, on_ended, save_state
from .presets import resolve
from .settings import IMAGE_DIR

# Remove is a Region edit with no description: this fixed change fills the painted area
REMOVE_INSTRUCTION = ("remove what is in the painted area and fill it with what plausibly belongs behind it, "
                      "matching the surroundings")


def cannot_edit(job):
    """Why this Generation cannot be edited now, as one sentence, or None when it can. (Whether FLUX Klein, which draws
    every Edit, is on this Mac is the queue's question: models.require.)"""
    if not job or job["type"] != "image" or job["status"] != "done":
        return "Only finished images can be edited."
    if any(j.get("params", {}).get("edit_of") == job["id"] and j["status"] in ("queued", "running") for j in jobs.values()):
        return "This image already has an edit in progress."
    return None


def unavailable(job):
    """Why a change to this picture is not offered, in a few words or a sentence, or None when it is."""
    return (None if models.here("flux") else models.needs_said("flux")) or cannot_edit(job)


def queue_edit(job_id, instruction, quality, mask):
    """Queue an Edit of a finished image; mask (a PNG data URL) makes it a Region edit, and with no instruction a Remove."""
    root = jobs.get(job_id)
    if cannot_edit(root):
        raise Refused(400, cannot_edit(root))
    instruction = instruction.strip()
    if not instruction and not mask:
        raise Refused(400, "Describe the edit, or paint over something to remove it.")
    runs_at = models.offered_quality("flux", quality)  # every Edit is made by FLUX Klein, whichever Model made the picture
    changes = [] if runs_at == quality else ["FLUX Klein cannot make Best detail on this Mac, so this change is made at Quick."]
    quality = runs_at
    change = instruction.rstrip(".") if instruction else REMOVE_INSTRUCTION
    prompt = (f"In <ref_image_0>, {change}. "
              "Keep everything else in the image unchanged: composition, lighting, colors and all other details.")
    params = {"prompt": prompt, "size": "ref", "quality": quality, "seed": -1,
              "refs": [str(IMAGE_DIR / root["result"]["file"])], "edit_of": job_id, "instruction": instruction or "Remove"}
    if mask:
        params["mask"] = library.save_mask(mask)
    return enqueue("image", params, -1, resolve("image", params), changes=changes)


def set_version(root, idx):
    root["vidx"] = idx
    root["result"] = dict(root["versions"][idx])


@on_ended
def job_ended(job):
    """A finished Edit becomes a version of its picture."""
    if job["status"] == "done":
        add_version(job, job["result"])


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
        # edit_id is the id the request was answered with, so whoever asked can still read how it ended
        version = dict(result, instruction=job["params"]["instruction"], edit_id=job["id"])
        if "runner_inputs" in job:  # test mode: keep what the runner received once the edit job is gone
            version["runner_inputs"] = job["runner_inputs"]
        root["versions"].append(version)
        set_version(root, len(root["versions"]) - 1)
        jobs.pop(job["id"])  # the edit lives on as a version of its root card
    save_state()


def finished(edit_id):
    """A finished Edit, read by the id its request was answered with, as a done Job: its result is the version it made
    and edit_of the picture that version belongs to. None when no Edit with that id has finished."""
    for root in jobs.values():
        for version in root.get("versions", []):
            if version.get("edit_id") == edit_id:
                result = {k: v for k, v in version.items() if k not in ("edit_id", "runner_inputs")}
                return {"id": edit_id, "type": "image", "status": "done", "progress": 1.0, "stage": "Done",
                        "edit_of": root["id"], "result": result}
    return None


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
