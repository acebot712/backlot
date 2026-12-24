"""The one place that picks real runners or test-mode stand-ins (standins.py), once at startup."""
import os

from . import assembly, flux, llm, ltx, media, outline, standins, wan
from .settings import TEST_MODE

if TEST_MODE:
    run_image, run_video, run_extend = standins.run_image, standins.run_video, standins.run_extend
    run_assemble, move_to_trash = standins.run_assemble, standins.move_to_trash
else:
    run_image, run_extend = flux.run_image, ltx.run_extend

    def run_video(job, p=None, run=None, label="", span=(0.0, 1.0)):
        """LTX-2.5 unless the Job asks for Wan 2.2."""
        runner = wan.run_video if (p or job["params"]).get("model", "ltx") != "ltx" else ltx.run_video
        return runner(job, p, run, label, span)
    run_assemble, move_to_trash = assembly.run_assemble, media.move_to_trash
# STUDIO_PLANNER_MODEL (a tiny LLM) lets a test server check the planner's real JSON; otherwise no LLM runs in test mode
if TEST_MODE and not os.environ.get("STUDIO_PLANNER_MODEL"):
    run_plan, run_enhance, run_outline = standins.run_plan, standins.run_enhance, standins.run_outline
else:
    run_plan, run_enhance, run_outline = llm.run_plan, llm.run_enhance, outline.run_outline
