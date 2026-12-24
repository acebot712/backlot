"""The HTTP API and the page: request shapes and thin routes that check a request and call the domain modules."""
import os
import subprocess
import threading
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import director, edits, elements, films, installed, library, media, pipeline, recipes, scenes, wan
from .errors import Refused
from .extend import extend_estimate, extend_params
from .flux import comfy_up, model_installed, prompt_refusal
from .jobs import enqueue, jobs, lock, planned_order, update, workflows
from .llm import ENHANCE_SYSTEM
from .presets import (ASPECTS, CAMERAS, COLORS, GENRES, IMAGE_MODELS, IMAGE_SIZES, LANGUAGES, STYLES, TEMPOS, VIDEO_MODELS, VIDEO_SIZES,
                      check_video_settings, image_can, look_ok, model_guide, resolve, video_can)
from .settings import IMAGE_DIR, NAME, PORT, STATIC, TEST_MODE, UPLOAD_DIR, VIDEO_DIR

app = FastAPI(title=NAME)


@app.exception_handler(Refused)
async def refused(_request, e: Refused):
    """A request a domain module refused: answered exactly like an HTTPException with that status and detail."""
    return JSONResponse({"detail": e.detail}, status_code=e.status)


# ---------------------------------------------------------------- request shapes

class Presets(BaseModel):
    style: str = "auto"
    genre: str = "auto"
    color: str = "auto"
    tempo: str = "auto"
    language: str = "auto"
    camera: str = "auto"  # a CAMERAS key, video only


class PlannedStep(BaseModel):
    step: str = Field(max_length=80)
    group: str = Field("", max_length=80)


class Workflow(BaseModel):
    """Marks a Job as one step of a workflow: several Jobs queued as one piece of work, shown together in the queue."""
    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")  # the same on every Job of the workflow
    name: str = Field("", max_length=80)  # shown to the Creator
    step: str = Field("", max_length=80)  # this Job's label within the workflow
    group: str = Field("", max_length=80)  # the part of the workflow this Job belongs to ("views", "background"), if any
    total: int | None = Field(None, ge=1, le=200)  # how many steps the workflow will have, when not all are queued at once
    # every step of the workflow in order, so steps not queued yet show with their names; enough to send with one Job
    plan: list[PlannedStep] | None = Field(None, max_length=200)


class ImageReq(Presets):
    prompt: str
    size: str = "1:1"  # an aspect ratio, or "ref": match the first reference image
    count: int = 1
    quality: str = "fast"  # draft = distilled at storyboard speed, fast = distilled, max = base
    model: str = "flux"  # an IMAGE_MODELS id; only FLUX Klein reads reference images
    seed: int = -1
    refs: list[str] = []  # absolute paths of reference images, up to 10
    edit_of: str | None = None  # job id of the image being edited (its current version is ref 0)
    workflow: Workflow | None = None
    collections: list[str] = []  # Collections the new Generation goes into as it is queued


class VideoReq(Presets):
    prompt: str
    size: str = "16:9"  # aspect ratio
    res: str = "720p"
    fps: int = 24
    count: int = 1
    quality: str = "draft"  # draft = distilled, final = two-stage
    seconds: str = "4"  # 1 to 20, or "auto"
    model: str = "ltx"  # a VIDEO_MODELS id; Wan 2.2 needs a start image
    seed: int = -1
    image: str | None = None  # absolute path of a start image (first frame)
    end_image: str | None = None  # last frame the video should arrive at
    look_image: str | None = None  # look/identity reference, guides without being shown
    workflow: Workflow | None = None
    collections: list[str] = []  # Collections the new Generation goes into as it is queued


class DirectorReq(Presets):
    who: str
    where: str
    what: str
    size: str = "16:9"
    res: str = "720p"
    fps: int = 24
    quality: str = "draft"
    seconds: str = "5"
    seed: int = -1


class RenderReq(DirectorReq):
    plan_id: str | None = None
    plan: dict
    workflow: Workflow | None = None
    collections: list[str] = []  # Collections the new Generation goes into as it is queued
    retry_of: str | None = None  # a failed or cancelled director job: frames it finished are reused when still valid


class RecipeReq(BaseModel):
    text: str


class SceneReq(BaseModel):
    from_job: str  # a finished director job: the Scene's first Shot
    name: str = ""


class SceneShotReq(BaseModel):
    what: str  # what happens next; who, where, Elements and Presets come from the Scene
    join: str = "cut"
    seconds: str | None = None  # this Shot's length; the Scene's (the first Shot's) by default
    camera: str = "auto"  # a CAMERAS key for this Shot only
    seed: int = -1


class FilmReq(BaseModel):
    prompt: str  # the whole idea, and all a Film needs; @Name uses a saved character Element as cast
    seconds: int | None = None  # the Film's length; None: what the prompt says, else 20 s
    name: str = ""
    size: str | None = None  # the shape; None: what the prompt says, else 16:9
    res: str = "480p"
    fps: int = 24
    quality: str = "draft"
    video_model: str = "ltx"
    auto: bool = False  # render straight through, with no pause at the Storyboard


class FilmRedrawReq(BaseModel):
    scene: int  # 0-based
    shot: int  # 0-based
    which: str = "start"  # start | end
    caption: str | None = None  # a new caption for that frame; the old one when left out


class SceneNameReq(BaseModel):
    name: str


class SceneOrderReq(BaseModel):
    shots: list[str]  # the Scene's Shot ids (its entries' "shot"), every one exactly once, in the new order


class SceneReplaceReq(BaseModel):
    take: str  # a finished director job: the new take
    confirm: bool = False  # proceed even though the Shot after this one is a Continue


class EditReq(BaseModel):
    instruction: str = ""  # empty with a mask is a Remove
    quality: str = "fast"
    mask: str | None = None  # data:image/png;base64 at the image's own size: white = change, black = keep


class EnhanceReq(BaseModel):
    prompt: str
    kind: str = "image"  # image or video
    model: str = ""  # the image model the prompt is for: one that reads tags gets tags back


class ExtendReq(BaseModel):
    seconds: float = 4  # seconds to add, 1 to 20
    prompt: str = ""  # what happens in the added seconds; empty keeps the source's own prompt
    seed: int = -1


class CollectionsReq(BaseModel):
    names: list[str]


class ElementReq(BaseModel):
    name: str
    kind: str  # character, location, prop
    image: str  # absolute path of an upload or a generated image


class ElementChange(BaseModel):
    """What to change on an Element; leave out what stays."""
    name: str | None = None
    kind: str | None = None  # character, location, prop
    image: str | None = None  # absolute path of an upload or a generated image


class CollectionRename(BaseModel):
    name: str  # the Collection as it is called now
    to: str  # its new name; an existing Collection's name merges the two


def job_or_404(job_id):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404)
    return job


def check_count(count):
    if not 1 <= count <= 4:
        raise HTTPException(400, "Count must be 1 to 4.")


def queue_copies(kind, r):
    """Queue r.count Generations of one image or video request; a fixed seed counts up from the given one."""
    params = r.model_dump(exclude={"count", "workflow", "collections"})
    run = resolve(kind, params)
    workflow = r.workflow.model_dump() if r.workflow else None
    return [filed(enqueue(kind, params, r.seed + i if r.seed >= 0 else -1, run, workflow=workflow), r.collections)
            for i in range(r.count)]


def filed(job, names):
    """Put a Job just queued into Collections (none: left as it is); returns the Job."""
    names = library.collection_names(names or [])
    if names:
        update(job["id"], collections=names)
    return job


# ---------------------------------------------------------------- making images, videos and Director Shots

@app.post("/api/image")
def new_image(r: ImageReq):
    if not r.prompt.strip():
        raise HTTPException(400, "Prompt is empty.")
    if (r.size not in IMAGE_SIZES and r.size != "ref") or r.quality not in ("draft", "fast", "max"):
        raise HTTPException(400, "Unknown size or quality.")
    if r.model not in IMAGE_MODELS:
        raise HTTPException(400, "Unknown image model.")
    if r.model != "flux":
        name = IMAGE_MODELS[r.model]
        if not image_can(r.model)["refs"] and (r.refs or r.size == "ref" or r.edit_of):
            raise HTTPException(400, f"{name} makes images from text only. Remove the reference images, or use FLUX Klein.")
        if not TEST_MODE and not model_installed(r.model):
            raise HTTPException(400, f"{name} is not installed on this Mac.")
        if prompt_refusal(r.model, r.prompt):
            raise HTTPException(400, prompt_refusal(r.model, r.prompt))
    if not look_ok(r.model, r.style):
        can = image_can(r.model)
        raise HTTPException(400, f"{IMAGE_MODELS[r.model]} draws {can.get('draws', 'its own look')} only, so it cannot make the Look "
                                 f"\"{r.style}\". Choose Auto or one of: {', '.join(can['looks']) or 'none'}. FLUX Klein draws every Look.")
    if r.size == "ref" and not r.refs:
        raise HTTPException(400, "\"Match first reference\" needs at least one reference image.")
    if len(r.refs) > 10:
        raise HTTPException(400, "Use at most 10 reference images.")
    for f in r.refs:
        if not Path(f).is_file():
            raise HTTPException(400, f"Reference image not found: {f}")
    check_count(r.count)
    return queue_copies("image", r)


@app.post("/api/video")
def new_video(r: VideoReq):
    if not r.prompt.strip():
        raise HTTPException(400, "Prompt is empty.")
    check_video_settings(r.model_dump())
    check_count(r.count)
    if r.model not in VIDEO_MODELS:
        raise HTTPException(400, "Unknown video model.")
    name, can = VIDEO_MODELS[r.model], video_can(r.model)  # what this model takes and makes (presets.VIDEO_CAN)
    if can["start"] == "required" and not r.image:
        raise HTTPException(400, f"{name} animates a picture: add a start frame, or use Wan 2.2 5B or LTX-2.5.")
    if r.image and not can["start"]:
        raise HTTPException(400, f"{name} does not take a start frame. Remove it, or use another model.")
    if r.end_image and not can["end"]:
        raise HTTPException(400, f"{name} does not take an end frame. Remove it, or use Wan 2.2 or LTX-2.5.")
    if r.look_image and not can["look"]:
        raise HTTPException(400, f"{name} does not take a look reference. Remove it, or use LTX-2.5.")
    if r.res not in can["sizes"] or (r.seconds != "auto" and float(r.seconds) > can["max_seconds"]):
        raise HTTPException(400, f"{name} makes clips of up to {can['max_seconds']} seconds, at {' or '.join(can['sizes'])}.")
    if r.model != "ltx":
        if not TEST_MODE and not wan.installed(r.model):
            raise HTTPException(400, f"{name} is not installed on this Mac.")
    for f, label in ((r.image, "Start image"), (r.end_image, "End frame"), (r.look_image, "Look reference")):
        if f and not Path(f).is_file():
            raise HTTPException(400, f"{label} not found.")
    return queue_copies("video", r)


@app.post("/api/director/plan", deprecated=True)  # the old way to plan one Shot: POST /api/films does it now (ADR 0004)
def director_plan(r: DirectorReq):
    """Queue a shot plan. It goes to the front of the queue so the plan is ready for review quickly."""
    if not (r.who.strip() and r.where.strip() and r.what.strip()):
        raise HTTPException(400, "Fill in Who, Where and What.")
    params = r.model_dump()
    check_video_settings(params)
    return director.queue_plan(params)


@app.post("/api/director/estimate", deprecated=True)  # the old way to plan one Shot: POST /api/films does it now (ADR 0004)
def director_estimate(r: DirectorReq):
    params = r.model_dump()
    check_video_settings(params)
    return director.estimate(params)


@app.post("/api/director/render", deprecated=True)  # the old way to plan one Shot: POST /api/films does it now (ADR 0004)
def director_render(r: RenderReq):
    """Render an approved (and possibly edited) plan: start frame, final frame, then the video."""
    check_video_settings(r.model_dump())
    plan = director.approved_plan(r.plan)
    params = r.model_dump(exclude={"plan", "retry_of", "workflow", "collections"})
    scenes.render_settings(params, plan, jobs.get(r.plan_id) if r.plan_id else None)
    return filed(director.queue_render(params, plan, r.plan_id, r.seed, director.kept_frames(r.retry_of),
                                       r.workflow.model_dump() if r.workflow else None), r.collections)


@app.post("/api/enhance")
def enhance(r: EnhanceReq):
    """Queue a prompt rewrite. It runs next (front of the queue); the UI reads result.text and then removes the job."""
    if not r.prompt.strip():
        raise HTTPException(400, "Write a prompt to enhance.")
    if r.kind not in ENHANCE_SYSTEM:
        raise HTTPException(400, "Kind must be image or video.")
    if len(r.prompt) > 4000:
        raise HTTPException(400, "That prompt is too long to enhance.")
    if r.model and r.model not in (IMAGE_MODELS if r.kind == "image" else VIDEO_MODELS):
        raise HTTPException(400, "Unknown model.")
    return enqueue("enhance", {"prompt": r.prompt.strip(), "kind": r.kind, "model": r.model}, -1, front=True)


# ---------------------------------------------------------------- Recipes

@app.get("/api/jobs/{job_id}/recipe")
def get_recipe(job_id: str):
    """The Recipe of a finished image, video or Director Shot, as plain text."""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "No such Generation.")
    if job["type"] not in recipes.RECIPE_KINDS or job["status"] != "done":
        raise HTTPException(400, "Only finished images, videos and Director Shots have a Recipe.")
    return {"recipe": recipes.recipe_text(job), "kind": job["type"]}


@app.post("/api/recipe/parse")
def parse_recipe(r: RecipeReq):
    """Read pasted Recipe text. Returns the filled request plus warnings; changes nothing and queues nothing."""
    if len(r.text) > 100_000:
        recipes.recipe_fail("the text is too long to be a Recipe.")
    return recipes.recipe_parse(r.text)


# ---------------------------------------------------------------- Films

@app.post("/api/films")
def create_film(r: FilmReq):
    """Start a Film from one prompt: Outline, cast and places, Storyboard, then (once approved) video and the join."""
    if not r.prompt.strip():
        raise HTTPException(400, "Describe the film.")
    if r.seconds is not None and not 4 <= r.seconds <= 3 * 60 * 60:
        raise HTTPException(400, "A Film is from 4 seconds to 3 hours long.")
    if r.video_model not in VIDEO_MODELS:
        raise HTTPException(400, "Unknown video model.")
    settings = {"seconds": r.seconds, "size": r.size, "res": r.res, "fps": r.fps, "quality": r.quality,
                "video_model": r.video_model, "auto": r.auto}
    check_video_settings(dict(settings, seconds="4", size=r.size or "16:9", model=r.video_model))
    if r.video_model != "ltx":
        name = VIDEO_MODELS[r.video_model]
        if r.res == "1080p":
            raise HTTPException(400, f"{name} makes Shots at 720p or smaller.")
        if not TEST_MODE and not wan.installed(r.video_model):
            raise HTTPException(400, f"{name} is not installed on this Mac.")
    return films.film_view(films.create(r.prompt, settings, r.name))


@app.get("/api/films")
def list_films():
    return {"films": films.list_views()}


@app.get("/api/films/{film_id}")
def get_film(film_id: str):
    return films.film_view(films.film_or_404(film_id))


@app.post("/api/films/{film_id}/approve")
def approve_film(film_id: str):
    """Approve the Storyboard: the Shots' videos render and the Film is joined."""
    film = films.film_or_404(film_id)
    films.approve(film)
    return films.film_view(film)


class FilmShotReq(BaseModel):
    scene: int  # 0-based
    shot: int  # 0-based
    action: str | None = None  # what happens in the Shot; unchanged when left out
    camera: str | None = None  # one of the Film's "cameras"
    seconds: int | None = None  # within the Film's "shot_seconds"


@app.post("/api/films/{film_id}/shot")
def revise_film_shot(film_id: str, r: FilmShotReq):
    """Change one Shot's action, camera move or length. Only its video and the joined Film are made again."""
    film = films.film_or_404(film_id)
    films.revise(film, r.scene, r.shot, r.action, r.camera, r.seconds)
    return films.film_view(film)


class FilmTakeReq(BaseModel):
    scene: int  # 0-based
    shot: int  # 0-based


class FilmExtendReq(FilmTakeReq):
    seconds: int = 2  # whole seconds to add, 1 to 20
    prompt: str = ""  # what happens in the added seconds; the Shot's own action when left out


@app.post("/api/films/{film_id}/take-again")
def take_film_shot_again(film_id: str, r: FilmTakeReq):
    """Make one finished Shot's video again from the same frames, with a new seed, then join the Film again."""
    film = films.film_or_404(film_id)
    films.take_again(film, r.scene, r.shot)
    return films.film_view(film)


@app.post("/api/films/{film_id}/extend")
def extend_film_shot(film_id: str, r: FilmExtendReq):
    """Make one finished Shot longer from its last moment (see the Film's "can_extend"), then join the Film again."""
    film = films.film_or_404(film_id)
    films.extend_shot(film, r.scene, r.shot, r.seconds, r.prompt)
    return films.film_view(film)


@app.post("/api/films/{film_id}/redraw")
def redraw_film_frame(film_id: str, r: FilmRedrawReq):
    """Draw one Storyboard frame again, optionally from a new caption."""
    film = films.film_or_404(film_id)
    films.redraw(film, r.scene, r.shot, r.which, r.caption)
    return films.film_view(film)


@app.post("/api/films/{film_id}/resume")
def resume_film(film_id: str):
    film = films.film_or_404(film_id)
    films.resume(film)
    return films.film_view(film)


@app.post("/api/films/{film_id}/stop")
def stop_film(film_id: str):
    """Stop a Film where it is. What it has made so far is kept, and Resume carries on."""
    film = films.film_or_404(film_id)
    for jid in films.stop(film):
        if jid in jobs:
            pipeline.cancel(jobs[jid])
    return films.film_view(film)


@app.delete("/api/films/{film_id}")
def delete_film(film_id: str):
    """Delete a Film. Anything still rendering for it is cancelled; what it already made stays in the Library."""
    for jid in films.delete(films.film_or_404(film_id)):
        if jid in jobs:
            pipeline.cancel(jobs[jid])
    return {"ok": True}


# ---------------------------------------------------------------- Scenes

@app.post("/api/scenes")
def create_scene(r: SceneReq):
    """Start a Scene from a finished Director Shot."""
    return scenes.scene_view(scenes.create(r.from_job, r.name))


@app.get("/api/scenes")
def list_scenes(q: str = "", collection: str = ""):
    """Scenes, most recently updated first. Optional filters: q (words that must all appear in the Scene's name or its
    Shots' prompts, titles and what-happens text) and collection (a Collection name). The page can also filter the
    full list itself: each Scene carries its name, collections and, per entry, title, what and prompt."""
    return {"scenes": scenes.list_views(q, collection)}


@app.get("/api/scenes/{scene_id}")
def get_scene(scene_id: str):
    return scenes.scene_view(scenes.scene_or_404(scene_id))


@app.post("/api/scenes/{scene_id}/shots")
def add_scene_shot(scene_id: str, r: SceneShotReq):
    """Queue the Plan for the Scene's next Shot. The Creator reviews it, then renders it with /api/director/render
    (plan_id = this job), and the finished Shot joins the Scene."""
    sc = scenes.scene_or_404(scene_id)
    if not r.what.strip():
        raise HTTPException(400, "Say what happens next.")
    if r.join not in scenes.JOINS:
        raise HTTPException(400, "Join must be one of: " + ", ".join(scenes.JOINS) + ".")
    if r.camera != "auto" and r.camera not in CAMERAS:
        raise HTTPException(400, "Unknown camera move.")
    req = DirectorReq(**{k: v for k, v in sc["settings"].items() if k != "elements" and v is not None}, what=r.what,
                      camera=r.camera, seed=r.seed)
    if r.seconds:
        req.seconds = r.seconds
    params = req.model_dump()
    check_video_settings(params)
    return scenes.queue_next_shot(sc, params, r.join)


@app.post("/api/scenes/{scene_id}/assemble")
def assemble_scene(scene_id: str):
    """Queue one video of the Scene's Shots in order, with their sound. It becomes a new Generation (job type "assemble");
    the Shots are not changed."""
    return scenes.queue_assembly(scenes.scene_or_404(scene_id))


@app.patch("/api/scenes/{scene_id}")
def rename_scene(scene_id: str, r: SceneNameReq):
    sc = scenes.scene_or_404(scene_id)
    scenes.rename(sc, r.name)
    return scenes.scene_view(sc)


@app.post("/api/scenes/{scene_id}/order")
def reorder_scene(scene_id: str, r: SceneOrderReq):
    """Put the Scene's Shots in a new order. Each Shot keeps its Join, except that the first has none and a Shot moved
    off the front becomes a Cut. A Continue whose previous Shot changed is marked "broken" in the response."""
    sc = scenes.scene_or_404(scene_id)
    scenes.reorder(sc, r.shots)
    return scenes.scene_view(sc)


@app.delete("/api/scenes/{scene_id}/shots/{shot_id}")
def remove_scene_shot(scene_id: str, shot_id: str):
    """Take a Shot out of the Scene. The Shot stays a Generation in the Library."""
    sc = scenes.scene_or_404(scene_id)
    scenes.remove_shot(sc, shot_id)
    return scenes.scene_view(sc)


@app.post("/api/scenes/{scene_id}/shots/{shot_id}/replace")
def replace_scene_shot(scene_id: str, shot_id: str, r: SceneReplaceReq):
    """Put a new take (a finished Director Shot) in this Shot's place, with the same Join (see scenes.replace_shot;
    409 with {"warning", "continue_shot"} when the next Shot is a Continue and confirm is not true)."""
    sc = scenes.scene_or_404(scene_id)
    scenes.replace_shot(sc, shot_id, r.take, r.confirm)
    return scenes.scene_view(sc)


@app.post("/api/scenes/{scene_id}/extend")
def extend_scene(scene_id: str, r: ExtendReq):
    """Extend the Scene's last Shot (the same Extend as /api/jobs/{id}/extend); the longer video takes its place."""
    return scenes.queue_extend(scenes.scene_or_404(scene_id), r.seconds, r.prompt, r.seed)


@app.post("/api/scenes/{scene_id}/collections")
def set_scene_collections(scene_id: str, r: CollectionsReq):
    """Set the Collections a Scene is in (the same names as for Generations; a Scene can be in several)."""
    sc = scenes.scene_or_404(scene_id)
    names = library.collection_names(r.names)
    scenes.set_collections(sc, names)
    return {"collections": names}


@app.delete("/api/scenes/{scene_id}")
def delete_scene(scene_id: str, trash_shots: bool = False, trash_assemblies: bool = False):
    """Delete a Scene. Its Shots and assembled videos stay Generations unless asked separately: trash_shots=true also
    deletes its Shots (and their files go to the Trash), trash_assemblies=true the same for its assembled videos. A Shot
    that another Scene still uses, or a job still queued or running, is kept and listed in "kept"."""
    trashed, kept = scenes.delete(scenes.scene_or_404(scene_id), trash_shots, trash_assemblies)
    return {"ok": True, "trashed": trashed, "kept": kept}


# ---------------------------------------------------------------- Edits and Extend of a Generation

@app.post("/api/jobs/{job_id}/edit")
def edit(job_id: str, r: EditReq):
    """Queue an AI edit of an image result. The result becomes the next version of the same card."""
    return edits.queue_edit(job_id, r.instruction, r.quality, r.mask)


@app.post("/api/jobs/{job_id}/undo")
def undo(job_id: str):
    edits.undo(job_id)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/redo")
def redo(job_id: str):
    edits.redo(job_id)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/extend/estimate")
def extend_estimate_api(job_id: str, r: ExtendReq):
    """Rough time for an Extend, shown before it runs. Same shape as /api/director/estimate."""
    return extend_estimate(extend_params(job_id, r.seconds, r.prompt))


@app.post("/api/jobs/{job_id}/extend")
def extend(job_id: str, r: ExtendReq):
    """Queue an Extend of a finished video. The result is a new Generation in the source's Collections; the source is
    not changed."""
    return filed(enqueue("extend", extend_params(job_id, r.seconds, r.prompt), r.seed), (jobs.get(job_id) or {}).get("collections"))


# ---------------------------------------------------------------- the Library: Uploads, Elements, likes, Collections

@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    return {"path": str(library.save_upload(file.filename, file.file))}


@app.get("/api/uploads")
def list_uploads():
    return library.list_uploads()


@app.delete("/api/uploads")
def delete_upload(path: str):
    """Move one upload to the Trash (path as /api/uploads lists it). Generations made from it stay."""
    library.delete_upload(path)
    return {"ok": True}


@app.get("/api/local-file")
def local_file(path: str):
    """Serve a thumbnail for a studio upload or generated image (only from those two folders)."""
    f = media.file_in(path, UPLOAD_DIR, IMAGE_DIR)
    if not f:
        raise HTTPException(404)
    return FileResponse(f)


@app.get("/api/elements")
def list_elements():
    return [dict(e, url=library.local_url(e["image"])) for e in elements.elements]


@app.post("/api/elements")
def add_element(r: ElementReq):
    return elements.add(r.name, r.kind, r.image)


@app.patch("/api/elements/{eid}")
def change_element(eid: str, r: ElementChange):
    """Rename an Element, change its type or replace its image. Prompts written with the old @Name stop finding it."""
    done = elements.update(eid, r.name, r.kind, r.image)
    if not done:
        raise HTTPException(404, "No such Element.")
    e, replaced = done
    if replaced:
        library.discard_element_image(replaced)
    return dict(e, url=library.local_url(e["image"]))


@app.delete("/api/elements/{eid}")
def delete_element(eid: str):
    """Delete an Element; its private copy of the image goes to the Trash."""
    image = next((e["image"] for e in elements.elements if e["id"] == eid), None)
    if not elements.delete(eid):
        raise HTTPException(404)
    library.discard_element_image(image)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/like")
def like(job_id: str):
    job = job_or_404(job_id)
    update(job_id, liked=not job.get("liked"))
    return {"liked": jobs[job_id]["liked"]}


@app.post("/api/jobs/{job_id}/collections")
def set_collections(job_id: str, r: CollectionsReq):
    """Set the collections (folders) a result belongs to. Collections exist while any result is in them."""
    job_or_404(job_id)
    names = library.collection_names(r.names)
    update(job_id, collections=names)
    return {"collections": names}


def _collection(name):
    names = library.collection_names([name])
    if not names:
        raise HTTPException(400, "The collection needs a name.")
    return names[0]


@app.post("/api/collections/rename")
def rename_collection(r: CollectionRename):
    """Rename a Collection everywhere it is used, on Generations and Scenes. Renaming to an existing Collection's name
    merges the two."""
    old, new = _collection(r.name), _collection(r.to)
    n = library.rename_collection(old, new) + scenes.rename_collection(old, new)
    if not n:
        raise HTTPException(404, "No such collection.")
    return {"name": new, "changed": n}


@app.delete("/api/collections")
def remove_collection(name: str):
    """Take everything out of a Collection, which removes it. The Generations and Scenes themselves stay."""
    old = _collection(name)
    n = library.rename_collection(old) + scenes.rename_collection(old)
    if not n:
        raise HTTPException(404, "No such collection.")
    return {"changed": n}


# ---------------------------------------------------------------- the job list, files, and the studio itself

@app.get("/api/health")
def health():
    """Who is answering: the backlot command uses this to tell a running Backlot apart and to find its process."""
    return {"name": NAME, "pid": os.getpid(), "port": PORT, "test": TEST_MODE}


def image_offer(model, ready):
    """What an image model can do on this Mac right now: FLUX Klein's Best detail only while its base model is here."""
    can = dict(image_can(model))
    if model == "flux" and not ready["best_detail"]:
        can["qualities"] = [q for q in can["qualities"] if q != "max"]
    return can


@app.get("/api/options")
def options():
    ready = installed.status()
    return {"name": NAME, "styles": list(STYLES), "genres": GENRES, "colors": list(COLORS), "tempos": list(TEMPOS), "cameras": list(CAMERAS),
            "languages": LANGUAGES, "aspects": ASPECTS, "video_sizes": VIDEO_SIZES,
            "image_sizes": {a: IMAGE_SIZES[a] for a in ASPECTS},
            # each model with what it can take and make ("can"): the page shows only the controls that apply
            "video_models": [{"id": k, "name": v, "installed": ready["video"] if k == "ltx" else TEST_MODE or wan.installed(k),
                              "can": video_can(k), "guide": model_guide(k)} for k, v in VIDEO_MODELS.items()],
            "image_models": [{"id": k, "name": v, "installed": ready["image"] if k == "flux" else TEST_MODE or model_installed(k),
                              "can": image_offer(k, ready), "guide": model_guide(k)} for k, v in IMAGE_MODELS.items()],
            # which of setup's models are here, and for each mode that cannot run yet, the sentence that says how to get it
            "setup": ready}


@app.get("/api/jobs")
def list_jobs():
    with lock:
        data = sorted(jobs.values(), key=lambda j: j["created"], reverse=True)
        order = planned_order()  # the waiting Jobs in the order they will run: the shortest first (jobs._pick)
    return {"jobs": data, "queue": order, "workflows": workflows(), "comfy": comfy_up(), "memory": media.memory_tight()}


@app.post("/api/jobs/{job_id}/cancel")
def cancel(job_id: str):
    pipeline.cancel(job_or_404(job_id))
    return {"ok": True}


@app.delete("/api/jobs/{job_id}")
def remove(job_id: str, trash: bool = False):
    """Remove a finished job from the list; with trash=true also move its file(s) to the Trash."""
    job = jobs.get(job_id)
    if not job or job["status"] in ("queued", "running"):
        raise HTTPException(400, "Only finished jobs can be deleted.")
    library.delete_job(job_id, trash)
    return {"ok": True}


def serve(folder, name, download):
    f = media.file_in(folder / name, folder)
    if not f:
        raise HTTPException(404)
    return FileResponse(f, filename=name if download else None)


@app.get("/files/images/{name}")
def image_file(name: str, download: bool = False):
    return serve(IMAGE_DIR, name, download)


@app.get("/files/videos/{name}")
def video_file(name: str, download: bool = False):
    return serve(VIDEO_DIR, name, download)


@app.post("/api/reveal/{job_id}")
def reveal(job_id: str):
    job = jobs.get(job_id)
    if not job or not job.get("result") or job["type"] == "plan":
        raise HTTPException(404)
    folder = IMAGE_DIR if job["type"] == "image" else VIDEO_DIR
    subprocess.Popen(["open", "-R", str(folder / job["result"]["file"])])
    return {"ok": True}


@app.get("/api/image-path/{job_id}")
def image_path(job_id: str):
    job = jobs.get(job_id)
    if not job or job["type"] != "image" or not job.get("result"):
        raise HTTPException(404)
    return {"path": str(IMAGE_DIR / job["result"]["file"])}


@app.post("/api/quit")
def quit_studio():
    threading.Thread(target=pipeline.shutdown, daemon=True).start()
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


from . import guide  # noqa: E402,F401  the guide, one Job by id and the schema notes join the app (guide.py)
