"""Asking the planner a question: the local LLM (Qwen 3.5 9B through mlx-lm), run by planner.py in a subprocess. This
is all the Kernel knows of the planner. What it is asked (a Director Shot's Plan, a Film's Outline, an Improve) is
each App's own: director.py, outline.py and enhance.py."""
import json
import os
import subprocess

from .jobs import check_cancel, communicate
from .settings import LTX_DIR, PLANNER, PLANNER_MODEL, TEST_MODE

# Test mode asks no LLM at all: whatever would have asked the planner answers from a canned reply of its own instead.
# STUDIO_PLANNER_MODEL (a tiny LLM) lets a test server check the planner's real JSON.
CANNED = TEST_MODE and not os.environ.get("STUDIO_PLANNER_MODEL")


def planner_env(model=PLANNER_MODEL):
    """planner.py reads its model from STUDIO_PLANNER_MODEL; an explicit override (a tiny test model) wins over the config."""
    return dict(os.environ, STUDIO_PLANNER_MODEL=os.environ.get("STUDIO_PLANNER_MODEL") or str(model))


def ask(job, req, what, model=PLANNER_MODEL):
    """Run planner.py on one request in the ltx-2-mlx venv and return its JSON answer; what names it in errors."""
    proc = subprocess.Popen(["uv", "run", "python", str(PLANNER)], cwd=LTX_DIR, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, env=planner_env(model))
    out, err = communicate(proc, json.dumps(req))
    check_cancel(job)
    line = next((l for l in reversed(out.splitlines()) if l.startswith("{")), None)
    if proc.returncode != 0 or not line:
        raise RuntimeError(f"{what} failed (exit {proc.returncode}).\n{err[-800:]}")
    return json.loads(line)


# What this module held before the Kernel kept only the question: Improve (enhance.py) and a Shot's Plan (director.py).
# The owner's own checks still ask for them here by their old names, so each is fetched from its new home when asked
# for, and only then: loading this module loads neither.
MOVED = {"run_plan": "director", "queue_enhance": "enhance", "enhance_system": "enhance", "run_enhance": "enhance", "clean_text": "enhance",
         "FILM_SECONDS": "enhance"}


def __getattr__(name):
    home = MOVED.get(name) or ("enhance" if name.startswith("ENHANCE_") else None)
    if not home:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib
    return getattr(importlib.import_module(f"{__package__}.{home}"), name)
