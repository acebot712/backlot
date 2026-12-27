"""Next steps: what can be done with a finished Generation, and for each step that cannot be taken, why. The page shows
them in the viewer and a script reads them from GET /api/jobs/{id}, so an offer and the refusal behind it cannot
disagree: each answer comes from the function its owner also refuses with (edits, extend, scenes, recipes), and whether
a Model is on this Mac from models.py.

This module holds no rule of its own: only which steps a kind of Generation has, in what order, and who to ask.
"""
from . import edits, extend, models, recipes, scenes, sound

MADE_BY = {  # for a Job that no single picture or video Model made
    "director": "FLUX Klein for the two frames, LTX-2.5 for the video",
    "plan": "The planner (a local language model)", "enhance": "The planner (a local language model)",
    "outline": "The planner (a local language model)",
    "sound": "MMAudio made the sound; the picture is the source video's",
}


def made_by(job):
    """The Model that made a Job: {"id", "name", "said"}, or None for a Job no Model makes (an assembly). id and name are
    None when several Models made it or the studio no longer has the Model; said is the line the page shows."""
    kind, p = job["type"], job.get("params") or {}
    if kind == "image" and p.get("edit_of"):
        return {"id": "flux", "name": models.MODELS["flux"]["name"], "said": "FLUX Klein (every change to a picture is drawn by it)"}
    fact = models.facts(job)
    if kind in MADE_BY:
        return {"id": fact["model"], "name": fact["name"], "said": MADE_BY[kind]}
    if not fact["model"]:
        return None
    return {"id": fact["model"], "name": fact["name"], "said": fact["name"] or fact["model"]}


def _step(name, why=None, **more):
    """One step. A reason of more than one sentence is given whole in "detail" and by its first sentence in "why", which
    is what fits under a button."""
    step = {"step": name, "ok": why is None, "why": why, **more}
    if why and ". " in why:
        step.update(why=why.split(". ", 1)[0] + ".", detail=why)
    return step


def _needs(keys):
    """The first of these Models that is not on this Mac, in a few words, or None."""
    return next((models.needs_said(k) for k in keys if not models.here(k)), None)


def next_steps(job):
    """The steps the viewer offers for a finished Generation, in order: [{"step", "ok", "why", ...}]. why is one
    sentence when ok is false (with the whole reason in "detail" when it is longer). Some steps carry what they offer: "looks" (the Looks another look can be; None: every
    Look), "sizes" (the sizes a variation of a video can be), "by" (the Model that does the step, when it is not the
    one that made the Generation), "scene" (the Scene to open). A Job that is not finished, or makes nothing to look
    at, has none."""
    kind, p = job["type"], job.get("params") or {}
    if job.get("status") != "done" or kind not in ("image", "video", "director", "extend", "sound", "assemble"):
        return []
    made = models.facts(job)
    rec = models.MODELS.get(made["model"]) if made["model"] else None
    name = (rec or {}).get("name") or made["model"]
    again = _needs(models.loads(kind, p)) if kind in ("image", "video", "director") else None
    if again and rec is None:
        again = f"{made['model']} is not a Model this Backlot has"
    steps = []
    if kind == "image":
        by = None if made["model"] == "flux" else models.MODELS["flux"]["name"]  # every change to a picture is drawn by FLUX Klein
        edit = edits.unavailable(job)
        looks = rec["can"]["looks"] if rec else None
        others = None if looks is None else [v for v in looks if v != p.get("style")]
        steps += [_step("animate"), _step("edit_region", edit, by=by), _step("edit_all", edit, by=by),
                  _step("restyle", again or (f"{name} draws this look only" if others == [] else None), looks=others),
                  _step("variation", again), _step("element")]
    if kind in ("video", "director"):
        steps += [_step("variation", again, sizes=rec["can"]["sizes"] if rec else []), _step("restyle", again, looks=None)]
    if kind in extend.EXTEND_FROM:  # an assembled Scene film is not made longer: its Scene's last Shot is
        steps.append(_step("extend", extend.unavailable(job),
                           by=None if made["model"] == "ltx" else models.MODELS["ltx"]["name"]))
    if kind in sound.SOUND_FROM:
        steps.append(_step("sound", sound.unavailable(job), by="MMAudio"))
    if kind == "director":
        sc = scenes.scene_of(job["id"])
        steps.append(_step("open_scene", scene=sc["id"]) if sc else _step("scene", scenes.cannot_start(job)))
    if kind == "assemble" and scenes.joined_scene(job):
        steps.append(_step("open_scene", scene=scenes.joined_scene(job)))
    if kind in ("video", "director"):
        steps.append(_step("reuse"))
    if kind in recipes.RECIPE_KINDS:
        steps.append(_step("recipe", recipes.cannot_copy(job)))
    return steps
