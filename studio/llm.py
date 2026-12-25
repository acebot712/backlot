"""The planner and Enhance prompt: the local LLM (Qwen 3.5 9B through mlx-lm) run by planner.py in a subprocess."""
import json
import os
import re
import subprocess

from .director import PLAN_KEYS, anchor_start, director_brief, estimate
from .flux import comfy_free
from .errors import Refused
from .jobs import check_cancel, communicate, enqueue, update
from . import models
from .presets import PROMPT_MAX
from .settings import DIRECTOR_SYSTEM, ENHANCE_MODEL, LTX_DIR, PLANNER, PLANNER_MODEL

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
# For the image models that read tags (its "tags" in models.py), by what the model draws.
ENHANCE_TAGS = {
    "anime": ("You rewrite a short image idea into a prompt for an anime image model that reads Danbooru-style tags. Reply with 15 "
              "to 35 short tags separated by commas, most important first: the number of people (1girl, 1boy, 2girls), or no humans "
              "when the idea has no person in it (an animal, an object or a place stays what it is: never turn it into a person), "
              "then who they are and how they look, clothing, pose and expression, the setting, the framing (close-up, "
              "upper body, full body, wide shot), and the lighting. Lower case, no sentences, no full stops. Keep every "
              "subject and detail the user gave. Reply with the tags only: no preamble, no quotes, no Markdown."),
    "photos": ("You rewrite a short image idea into a prompt for a photorealistic image model that reads short comma-separated "
               "phrases. Reply with 12 to 30 short phrases separated by commas, most important first: the subject and how it "
               "looks, what it does, the setting, the framing, the lens or camera, the lighting, and the mood. No sentences, no "
               "full stops. Keep every subject and detail the user gave. Reply with the phrases only: no preamble, no quotes, "
               "no Markdown."),
}


# The video Models with no sound ("sound" false in models.py) get a brief that asks for motion only: one for a Model
# that must start from a picture, one for a Model that can start from text.
ENHANCE_SILENT = {
    "from a picture": ("You rewrite a short video idea into one prompt for an image-to-video model with no sound. The clip starts from a "
            "picture the model can see, so do not describe the picture again. In 20 to 45 words of plain prose, in time order: "
            "only what moves, and one clear camera move. No sounds, no dialogue. Keep every action the user gave. "
            "Reply with the prompt only: no preamble, no quotes, no Markdown."),
    "from text": ("You rewrite a short video idea into one prompt for a small video model with no sound that makes clips of up to "
              "5 seconds. In 20 to 45 words of plain prose: the subject and place in a few words, one simple action, and one "
              "clear camera move. No sounds, no dialogue. Keep every subject and action the user gave. "
              "Reply with the prompt only: no preamble, no quotes, no Markdown."),
}


# Film mode: the idea is told more fully, never changed. The planner pads a short idea to fill a Film's Shots with things
# of its own, so Improve lets the Creator see and edit the fuller telling before the Film is planned from it.
ENHANCE_FILM = ("You rewrite a short film idea into a fuller telling of the SAME film, for a film of about {seconds} seconds "
                "made as about {shots} shots. Write plain prose in time order, {low} to {high} words: who and what is in it "
                "and how they look, where it happens, and what happens step by step, as things a camera can see, with about "
                "one clear action per shot. Keep every character, object, place, action and detail the user gave, in the "
                "user's own words and in the user's order: never soften, replace or leave out any of them. To fill the "
                "length, break the user's actions into their natural smaller steps; invent no new character, place, object "
                "or event. Keep anything the user said about the look, the shape or the length. Keep tokens like @Name "
                "exactly as written. Reply with the idea only: no preamble, no quotes, no Markdown, no shot numbers.")
FILM_SECONDS = 20  # the length an Improve writes for when the Film's length is left on Auto (what a Film defaults to)


def queue_enhance(prompt, kind, model="", seconds=None):
    """Queue an Improve: a rewrite of the Creator's idea for the Model it is for (none: the default of its kind), or a
    fuller telling of a Film idea for a Film of that many seconds. It
    goes to the front of the queue, since the Creator is waiting on it."""
    if not prompt.strip():
        raise Refused(400, "Write a prompt to enhance.")
    if kind not in (*ENHANCE_SYSTEM, "film"):
        raise Refused(400, "Kind must be image, video or film.")
    if len(prompt) > PROMPT_MAX:
        raise Refused(400, "That prompt is too long to enhance.")
    if model and not models.known("video" if kind == "film" else kind, model):
        raise Refused(400, "Unknown model.")
    params = {"prompt": prompt.strip(), "kind": kind, "model": model}
    if kind == "film":
        params["seconds"] = int(seconds or FILM_SECONDS)
    return enqueue("enhance", params, -1, front=True)


def enhance_system(p):
    """The instructions for one Improve: sentences, tags when the image Model it is for reads tags, or motion only when
    the video Model it is for makes no sound (and then by whether it must start from a picture). A Film idea is told
    more fully, sized to the Film's length."""
    if p["kind"] == "film":
        from .outline import shot_count  # outline imports this module
        seconds = int(p.get("seconds") or FILM_SECONDS)
        shots = shot_count(seconds)
        return ENHANCE_FILM.format(seconds=seconds, shots=shots, low=max(40, 15 * shots), high=max(80, 30 * shots))
    model = p.get("model") or models.DEFAULT[p["kind"]]
    can = models.MODELS[model]["can"] if models.known(p["kind"], model) else {}
    if p["kind"] == "video":
        if can.get("sound", True):
            return ENHANCE_SYSTEM["video"]
        return ENHANCE_SILENT["from a picture" if can["start"] == "required" else "from text"]
    return ENHANCE_TAGS.get(can.get("draws"), ENHANCE_SYSTEM["image"]) if can.get("tags") else ENHANCE_SYSTEM["image"]


def clean_text(raw):
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
    text = re.sub(r"^```\w*|```$", "", text, flags=re.M).strip()
    text = re.sub(r"^(here is|here's|prompt:|rewritten prompt:)[^\n]*\n", "", text, flags=re.I).strip()
    return text.strip('"').strip()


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
    if not ENHANCE_MODEL.is_dir() and not os.environ.get("STUDIO_PLANNER_MODEL"):
        raise RuntimeError(f"Improve's model is not at {ENHANCE_MODEL}. Check enhance_model in config.json, or leave it empty "
                           "to use the planner's model.")
    update(job["id"], stage="Improving the prompt", progress=0.2)
    req = {"system": enhance_system(p), "brief": p["prompt"], "seed": job["seed"], "raw": True, "max_tokens": 900 if p["kind"] == "film" else 400}
    text = clean_text(ask(job, req, "Enhance", ENHANCE_MODEL)["raw"])
    if not text:
        raise RuntimeError("The model returned an empty prompt. Try again.")
    return {"kind": "text", "text": text}
