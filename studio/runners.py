"""The one place that picks the Kernel's real runners or their test-mode stand-ins (standins.py), once at startup, and
with them what says which Models are on this Mac: the files on disk, or in test mode everything (the stand-ins need no models)."""
import os

from . import animate, assembly, comfy, flux, h3, lipsync, ltx, media, music, models, places, refine, sound, standins, wan
from .settings import CFG, LTX_MODEL, PLANNER_MODEL, SOUND_DIR, SOUND_MODEL, TEST_MODE

# STUDIO_PLANNER_MODEL points the planner at another model (see llm.py), so the planner then counts as here
# and while ComfyUI work runs on the rented machine, what that machine has (places.probe)
models.use(models.everything if TEST_MODE else places.probe(
           models.on_disk(CFG["models"], LTX_MODEL, PLANNER_MODEL, planner_elsewhere=bool(os.environ.get("STUDIO_PLANNER_MODEL")),
                          sound=SOUND_MODEL, sound_runner=SOUND_DIR,
                          addons=comfy.MAC.code / "custom_nodes")))
models.kept_elsewhere(places.placed, places.look_again)  # a Job for the rented machine is asked after there
if TEST_MODE:
    run_image, run_video, run_extend = standins.run_image, standins.run_video, standins.run_extend
    run_assemble, move_to_trash, run_sound = standins.run_assemble, standins.move_to_trash, standins.run_sound
    run_animate, run_lipsync, run_music, run_refine = standins.run_animate, standins.run_lipsync, standins.run_music, standins.run_refine
else:
    run_image, run_extend = flux.run_image, ltx.run_extend

    def run_video(job, p=None, run=None, label="", span=(0.0, 1.0)):
        """The runner of the Job's video Model (its "runner" in models.py)."""
        model = (p or job["params"]).get("model") or models.DEFAULT["video"]
        return VIDEO_RUNNERS[models.MODELS[model]["runner"]](job, p, run, label, span)
    VIDEO_RUNNERS = {"ltx": ltx.run_video, "wan": wan.run_video, "h3": h3.run_video}
    run_assemble, move_to_trash, run_sound = assembly.run_assemble, media.move_to_trash, sound.run_sound
    run_animate, run_lipsync, run_music, run_refine = animate.run_animate, lipsync.run_lipsync, music.run_music, refine.run_refine
