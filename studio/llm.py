"""The planner and Enhance prompt: the local LLM (Qwen 3.5 9B through mlx-lm) run by planner.py in a subprocess."""
import json
import os
import re
import subprocess

from .director import PLAN_KEYS, anchor_start, director_brief, estimate
from .flux import comfy_free
from .jobs import check_cancel, communicate, update
from .settings import DIRECTOR_SYSTEM, LTX_DIR, PLANNER, PLANNER_MODEL

ENHANCE_SYSTEM = {
    "image": ("You rewrite a short image idea into one vivid, specific prompt for an image model. Describe the subject, setting, "
              "composition and framing, lighting, lens or medium, and mood, in 40 to 90 words of plain prose. Keep every subject, "
              "detail, quoted text and style the user gave. Keep tokens like @Name and <ref_image_0> exactly as written. "
              "Decide about words in the picture: if the idea asks for any, give them exactly, in quotes, and say where they "
              "sit; if it asks for none and the picture is a photograph or realistic scene, end by saying there is no text, "
              "lettering, logos or signage anywhere in frame. "
              "Reply with the prompt only: no preamble, no quotes, no Markdown."),
    "video": ("You rewrite a short video idea into one prompt for a text-to-video model with sound. In 50 to 110 words of plain prose, "
              "in time order: the setting and light, the subject and what it does, one clear camera move, and the sounds (ambience, "
              "effects, any short dialogue in quotes). Keep every subject and detail the user gave. Keep tokens like @Name exactly "
              "as written. Reply with the prompt only: no preamble, no quotes, no Markdown."),
}


def clean_text(raw):
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
    text = re.sub(r"^```\w*|```$", "", text, flags=re.M).strip()
    text = re.sub(r"^(here is|here's|prompt:|rewritten prompt:)[^\n]*\n", "", text, flags=re.I).strip()
    return text.strip('"').strip()


def planner_env():
    """The planner reads its model from STUDIO_PLANNER_MODEL; an explicit override (a tiny test model) wins over the config."""
    return dict(os.environ, STUDIO_PLANNER_MODEL=os.environ.get("STUDIO_PLANNER_MODEL") or str(PLANNER_MODEL))


def ask(job, req, what):
    """Run planner.py on one request in the ltx-2-mlx venv and return its JSON answer; what names it in errors."""
    proc = subprocess.Popen(["uv", "run", "python", str(PLANNER)], cwd=LTX_DIR, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, env=planner_env())
    out, err = communicate(proc, json.dumps(req))
    check_cancel(job)
    line = next((l for l in reversed(out.splitlines()) if l.startswith("{")), None)
    if proc.returncode != 0 or not line:
        raise RuntimeError(f"{what} failed (exit {proc.returncode}).\n{err[-800:]}")
    return json.loads(line)


def run_plan(job):
    p = job["params"]
    comfy_free()  # the planner needs GPU memory too
    update(job["id"], stage="Planning the shot (Qwen 3.5 9B)", progress=0.1)
    req = {"system": DIRECTOR_SYSTEM.read_text(), "brief": director_brief(p), "seed": job["seed"]}
    res = ask(job, req, "Planner")
    plan = res["plan"]
    if not plan:  # keep the raw reply so the user can still edit it into a plan
        plan = {k: "" for k in PLAN_KEYS}
        plan.update(title="Unparsed plan", motion=res["raw"].strip()[:2000],
                    why="The planner did not return valid JSON. Edit the fields by hand.")
    anchor_start(plan, p)
    return {"kind": "plan", "plan": plan, "brief": req["brief"], "seconds": res["seconds"],
            "estimate": estimate(p)}


def run_enhance(job):
    p = job["params"]
    comfy_free()  # the LLM needs GPU memory too
    update(job["id"], stage="Enhancing the prompt (Qwen 3.5 9B)", progress=0.2)
    req = {"system": ENHANCE_SYSTEM[p["kind"]], "brief": p["prompt"], "seed": job["seed"], "raw": True, "max_tokens": 400}
    text = clean_text(ask(job, req, "Enhance")["raw"])
    if not text:
        raise RuntimeError("The model returned an empty prompt. Try again.")
    return {"kind": "text", "text": text}
