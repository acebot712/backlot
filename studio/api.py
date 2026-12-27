"""The HTTP API and the page: thin routes that take a request (its shape is in schemas.py) and call the domain modules."""
import json
import os
import subprocess
import threading

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import director, edits, elements, estimates, films, generations, library, media, models, nextsteps, pictures, pipeline, recipes, scenes
from .enhance import queue_enhance
from .errors import Refused
from .extend import extend_estimate, extend_params
from .sound import sound_params
from .flux import comfy_up
from .jobs import APP_NAME, NOTE_MAX, OWN, asking, line, mine, readable
from .jobs import cancel as cancel_job
from .jobs import enqueue, expected, jobs, lock, planned_order, update, workflows
from .outline import MAX_SECONDS, MIN_SECONDS
from .presets import (ASPECTS, CAMERAS, CLIP_SECONDS, COLORS, GENRES, IMAGE_SIZES, LANGUAGES, PROMPT_MAX, STYLES, TEMPOS, VIDEO_SIZES,
                      check_video_settings)
from .schemas import (CollectionRename, CollectionsReq, DirectorReq, EditReq, ElementChange, ElementReq, EnhanceReq, ExtendReq, ShareReq,
                      FilmExtendReq, FilmPartReq, FilmRedrawReq, FilmReq, FilmScriptReq, FilmShotReq, FilmTakeReq, ImageReq, KernelImage, KernelVideo, RecipeReq, RenderReq,
                      SceneNameReq, SceneOrderReq, SceneReplaceReq, SceneReq, SceneShotReq, SoundReq, VideoReq, EstimateReq)
from .settings import IMAGE_DIR, NAME, PORT, STATIC, TEST_MODE, UPLOAD_DIR, VERSION, VIDEO_DIR

app = FastAPI(title=NAME, version=VERSION)


@app.exception_handler(Refused)
async def refused(_request, e: Refused):
    """A request a domain module refused: answered exactly like an HTTPException with that status and detail."""
    return JSONResponse({"detail": e.detail}, status_code=e.status)


@app.middleware("http")
async def name_the_app(request, call_next):
    """Which App is asking: the X-Backlot-App header, a short name the App gives itself. None means Backlot's own page
    and commands. The name is not checked against anything (Backlot has no accounts): it keeps each App's Jobs apart."""
    name = (request.headers.get("x-backlot-app") or OWN).strip().lower()
    if not APP_NAME.fullmatch(name):
        return JSONResponse({"detail": "X-Backlot-App is a short name for the app that is asking: lower-case letters, digits, - and _, up to 40."}, status_code=400)
    mark = asking.set(name)
    try:
        return await call_next(request)
    finally:
        asking.reset(mark)


def settings_of(r):
    """The settings of one image or video request, as a Job keeps them."""
    kept = r.model_dump(exclude={"count", "workflow", "collections", "note"})
    if not kept.get("beats"):  # a clip of one part says nothing of parts: its settings are as they always were
        kept.pop("beats", None)
    return kept


def note_of(r):
    """The asking App's own note for the Jobs of a request, or None. Kept on each Job and given back; never read here."""
    if r.note is not None and len(json.dumps(r.note)) > NOTE_MAX:
        raise HTTPException(400, f"The note is too long: keep it under {NOTE_MAX} characters as JSON.")
    return r.note


def job_or_404(job_id, own=False):
    """A Job the asking App may read by id (its own, or one from before Jobs said who asked). own: only its own, for
    what changes or removes it. Another App's Job answers as if it were not there."""
    job = jobs.get(job_id)
    if not job or not (mine(job) if own else readable(job)):
        raise HTTPException(404, "No such Job.")
    return job


def hidden_or_404(job_id):
    """Another App's Job answers as if it were not there. A Job that is truly unknown is left to the caller, which says
    in its own words why it cannot be used (an Extend or Add sound of nothing is a 400 with a sentence)."""
    job = jobs.get(job_id)
    if job and not readable(job):
        raise HTTPException(404, "No such Job.")


# ---------------------------------------------------------------- making images, videos and Director Shots

@app.post("/api/image")
def new_image(r: ImageReq):
    return generations.make("image", settings_of(r), r.count, r.workflow.model_dump() if r.workflow else None, r.collections, note_of(r))


@app.post("/api/video")
def new_video(r: VideoReq):
    return generations.make("video", settings_of(r), r.count, r.workflow.model_dump() if r.workflow else None, r.collections, note_of(r))


# ---------------------------------------------------------------- the Kernel's own way in (ADR 0005)
# A request used exactly as written, for an App that has already worked out its words and pictures. Backlot's own
# routes above apply its Presets and Elements first and then queue the same kind of Job.

@app.post("/api/kernel/image")
def kernel_image(r: KernelImage):
    return generations.submit("image", r.model_dump(exclude={"count", "note"}), r.count, note_of(r))


@app.post("/api/kernel/video")
def kernel_video(r: KernelVideo):
    return generations.submit("video", r.model_dump(exclude={"count", "note"}), r.count, note_of(r))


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
    return library.filed(director.queue_render(params, plan, r.plan_id, r.seed, director.kept_frames(r.retry_of),
                                       r.workflow.model_dump() if r.workflow else None), r.collections)


@app.post("/api/enhance")
def enhance(r: EnhanceReq):
    """Queue a prompt rewrite. It runs next (front of the queue); the UI reads result.text and then removes the job."""
    return queue_enhance(r.prompt, r.kind, r.model, r.seconds)


# ---------------------------------------------------------------- Recipes

@app.get("/api/jobs/{job_id}/recipe")
def get_recipe(job_id: str):
    """The Recipe of a finished image, video or Director Shot, as plain text."""
    job = jobs.get(job_id) if jobs.get(job_id) and readable(jobs[job_id]) else None
    if not job:
        raise HTTPException(404, "No such Generation.")
    if recipes.cannot_copy(job):
        raise HTTPException(400, recipes.cannot_copy(job))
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
    settings = {"seconds": r.seconds, "size": r.size, "res": r.res, "fps": r.fps, "quality": r.quality,
                "video_model": r.video_model, "image_model": r.image_model, "redraw": r.redraw, "auto": r.auto, "sound": r.sound, "script": r.script}
    return films.film_view(films.create(r.prompt, settings, r.name, r.collections))


@app.get("/api/films")
def list_films():
    return {"films": films.list_views()}


@app.get("/api/films/{film_id}")
def get_film(film_id: str):
    return films.film_view(films.film_or_404(film_id))


@app.post("/api/films/{film_id}/script")
def edit_film_script(film_id: str, r: FilmScriptReq):
    """Change the words of a Film that waits at its script (status "script"): descriptions of its characters and
    places, and each Shot's first frame, action and last frame. Nothing is drawn yet, so this costs nothing."""
    film = films.film_or_404(film_id)
    films.edit_script(film, r.cast, r.places, r.shots)
    return films.film_view(film)


@app.post("/api/films/{film_id}/script/approve")
def approve_film_script(film_id: str):
    """Approve the script: the cast, the places and the Storyboard are drawn from it."""
    film = films.film_or_404(film_id)
    films.approve_script(film)
    return films.film_view(film)


@app.post("/api/films/{film_id}/approve")
def approve_film(film_id: str):
    """Approve the Storyboard: the Shots' videos render and the Film is joined."""
    film = films.film_or_404(film_id)
    films.approve(film)
    return films.film_view(film)


@app.post("/api/films/{film_id}/shot")
def revise_film_shot(film_id: str, r: FilmShotReq):
    """Change one Shot's action, camera move or length. Only its video and the joined Film are made again."""
    film = films.film_or_404(film_id)
    films.revise(film, r.scene, r.shot, r.action, r.camera, r.seconds)
    return films.film_view(film)


@app.post("/api/films/{film_id}/take-again")
def take_film_shot_again(film_id: str, r: FilmTakeReq):
    """Make one finished Shot's video again from the same frames, with a new seed, then join the Film again."""
    film = films.film_or_404(film_id)
    films.take_again(film, r.scene, r.shot)
    return films.film_view(film)


@app.post("/api/films/{film_id}/extend")
def extend_film_shot(film_id: str, r: FilmExtendReq):
    """Make one finished Shot longer from its last moment (each Shot's "extend" says whether it can, and why not), then join the Film again."""
    film = films.film_or_404(film_id)
    films.extend_shot(film, r.scene, r.shot, r.seconds, r.prompt)
    return films.film_view(film)


@app.post("/api/films/{film_id}/redraw")
def redraw_film_frame(film_id: str, r: FilmRedrawReq):
    """Draw one Storyboard frame again, optionally from a new caption."""
    film = films.film_or_404(film_id)
    films.redraw(film, r.scene, r.shot, r.which, r.caption, r.strength, r.keep_layout)
    return films.film_view(film)


@app.post("/api/films/{film_id}/part")
def redraw_film_part(film_id: str, r: FilmPartReq):
    """Draw a character's or a place's picture again, optionally from a new description, and the Shots that show it."""
    film = films.film_or_404(film_id)
    films.redraw_part(film, r.kind, r.index, r.spec, r.shots)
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
    films.stop(film)
    return films.film_view(film)


@app.delete("/api/films/{film_id}")
def delete_film(film_id: str):
    """Delete a Film. Anything still rendering for it is cancelled; what it already made stays in the Library."""
    films.delete(films.film_or_404(film_id))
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
    return scenes.plan_next_shot(scenes.scene_or_404(scene_id), r.what, r.join, r.seconds, r.camera, r.seed)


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
    job_or_404(job_id)
    return edits.queue_edit(job_id, r.instruction, r.quality, r.mask, r.model, r.strength)


@app.post("/api/jobs/{job_id}/undo")
def undo(job_id: str):
    job_or_404(job_id)
    edits.undo(job_id)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/redo")
def redo(job_id: str):
    job_or_404(job_id)
    edits.redo(job_id)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/extend/estimate")
def extend_estimate_api(job_id: str, r: ExtendReq):
    """Rough time for an Extend, shown before it runs. Same shape as /api/director/estimate."""
    hidden_or_404(job_id)
    return extend_estimate(extend_params(job_id, r.seconds, elements.plain_names(r.prompt), said=r.prompt))


@app.post("/api/jobs/{job_id}/extend")
def extend(job_id: str, r: ExtendReq):
    """Queue an Extend of a finished video. The result is a new Generation in the source's Collections (the Library
    files it as it is queued); the source is not changed. keep_last_frame also saves the longer video's last frame as a
    picture, in the result's "final"."""
    hidden_or_404(job_id)
    return library.filed(enqueue("extend", extend_params(job_id, r.seconds, elements.plain_names(r.prompt), r.keep_last_frame, said=r.prompt), r.seed), [])


@app.post("/api/jobs/{job_id}/sound")
def add_sound(job_id: str, r: SoundReq):
    """Queue Add sound for a finished video clip: MMAudio makes a soundtrack from the picture, steered by the prompt when
    one is given. The result is a new Generation in the source's Collections with the same picture; the source is not
    changed. Sound effects and ambience only: it does not make speech that can be understood."""
    hidden_or_404(job_id)
    return library.filed(enqueue("sound", sound_params(job_id, elements.plain_names(r.prompt), said=r.prompt), r.seed), [])


# ---------------------------------------------------------------- the Library: Uploads, Elements, likes, Collections

@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    """Keep a picture to start from. The answer's "id" is its name in any request (upload:<id>, see pictures.py).
    Backlot's own page is also given its path, which it still sends."""
    f = pictures.save_upload(file.filename, file.file)
    return {"id": pictures.name_of(f), **({"path": str(f)} if asking.get() == OWN else {})}


@app.get("/api/uploads")
def list_uploads():
    """The asking App's own uploads, newest first. Backlot's page is given each one's path and thumbnail; another App
    its names."""
    if asking.get() == OWN:
        return library.list_uploads()
    folder = pictures.uploads_of(asking.get())
    files = sorted((f for f in folder.iterdir() if f.suffix.lower() in media.IMAGE_EXTS), key=lambda f: f.stat().st_mtime, reverse=True) if folder.is_dir() else []
    return [{"id": pictures.name_of(f)} for f in files]


@app.delete("/api/uploads")
def delete_upload(path: str):
    """Move one upload to the Trash (path as /api/uploads lists it). Generations made from it stay."""
    if asking.get() != OWN:  # the Library's uploads are Backlot's own App's
        raise HTTPException(404, "No such upload.")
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
    job_or_404(job_id, own=True)  # only what is in this App's Library
    return {"liked": library.note(job_id, liked=not library.facts(job_id)["liked"])["liked"]}


@app.post("/api/jobs/{job_id}/collections")
def set_collections(job_id: str, r: CollectionsReq):
    """Set the collections (folders) a result belongs to. Collections exist while any result is in them."""
    job_or_404(job_id, own=True)
    return {"collections": library.note(job_id, collections=library.collection_names(r.names))["collections"]}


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


@app.get("/api/options")
def options():
    return {"name": NAME, "styles": list(STYLES), "genres": GENRES, "colors": list(COLORS), "tempos": list(TEMPOS), "cameras": list(CAMERAS),
            "languages": LANGUAGES, "aspects": ASPECTS, "video_sizes": VIDEO_SIZES,
            "image_sizes": {a: IMAGE_SIZES[a] for a in ASPECTS},
            # each Model with whether it is here, what it can take and make ("can") and how to write for it, and the
            # default Model of each kind: the page shows only the controls that apply
            **models.offer(),
            # which of setup's models are here, and for each mode that cannot run yet, the sentence that says how to get it
            "setup": models.status(),
            # the limits a request must keep, each from the module that owns it, so the page and a script need no copy
            # the image Models that draw a Film's Shots straight from its place and cast pictures (no layout, no redraw)
            "film_reads": [k for k in models.names("image") if films.reader(k)],  # styles whose Shots are drawn from the cast and place pictures
            "recipe_kinds": list(recipes.RECIPE_KINDS),  # the kinds of Generation that have a Recipe
            "reads_negative": list(models.READS_NEGATIVE),  # the image Models that read a request's negative prompt
            "limits": {"count": list(generations.COUNT), "prompt": PROMPT_MAX, "clip_seconds": list(CLIP_SECONDS),
                       "film_seconds": [MIN_SECONDS, MAX_SECONDS]}}


@app.post("/api/estimate")
def estimate(r: EstimateReq):
    """How long Jobs would take if asked for now, in seconds, for one or several sets of settings: what this Mac's
    finished Jobs like them took, or a starting guess. Nothing is queued."""
    if len(r.requests) > 64:
        raise HTTPException(400, "Ask about at most 64 at once.")
    with lock:
        history = [j for j in jobs.values() if j["status"] == "done"]
    return {"seconds": [max(1, round(estimates.expected_seconds({"type": q.kind, "params": q.settings}, history))) for q in r.requests]}


@app.get("/api/jobs")
def list_jobs():
    with lock:  # the asking App's own Jobs, each with what the Library knows of it
        data = [dict(j, made_by=nextsteps.made_by(j), **library.shown(j["id"]))
                for j in sorted((j for j in jobs.values() if mine(j)), key=lambda j: j["created"], reverse=True)]
        # how long each waiting or running Job is expected to take: the figures the queue orders by, for the page to show
        for j, seconds in zip([j for j in data if j["status"] in ("queued", "running")],
                              expected([j["id"] for j in data if j["status"] in ("queued", "running")]).values()):
            j["expected"] = max(1, round(seconds))
        order = planned_order()  # the waiting Jobs in the order they will run: the shortest first (jobs._pick)
        whole = line()  # every App's running and waiting Jobs, in order: the Queue shows the others' as a line each
    return {"jobs": data, "queue": order, "line": whole, "workflows": workflows(), "comfy": comfy_up(), "memory": media.memory_tight()}


@app.get("/api/queue")
def queue_line():
    """Everything running or waiting, from every App, in the order it will run: {"line": [{"id", "app", "type", "what",
    "status", "expected", "started", "progress"}]}. It says which App each Job is and how long it should take, and
    nothing of what was asked for."""
    with lock:
        return {"line": line()}


@app.post("/api/jobs/{job_id}/cancel")
def cancel(job_id: str):
    """Cancel one of the asking App's own Jobs. Backlot's own page can also cancel another App's Job that is still
    waiting, since the Queue is the Creator's; it cannot stop one that is running, or remove what another App made."""
    job = jobs.get(job_id)
    if not job or not (mine(job) or (asking.get() == OWN and job["status"] == "queued")):
        raise HTTPException(404, "No such Job.")
    cancel_job(job)
    return {"ok": True}


@app.delete("/api/jobs/{job_id}")
def remove(job_id: str, trash: bool = False):
    """Remove a finished job from the list; with trash=true also move its file(s) to the Trash."""
    job = job_or_404(job_id, own=True)
    if job["status"] in ("queued", "running"):
        raise HTTPException(400, "Only finished jobs can be deleted.")
    library.delete_job(job_id, trash)
    return {"ok": True}


def serve(folder, name, download):
    """A finished file by its name. Backlot's own page is given any; another App only a file one of the Jobs it may
    read made (an App fetches by its Job: GET /api/jobs/{id}/file)."""
    f = media.file_in(folder / name, folder)
    if not f:
        raise HTTPException(404)
    if asking.get() != OWN:
        with lock:
            theirs = any(name in pictures.files_of(j) for j in jobs.values() if readable(j))
        if not theirs:
            raise HTTPException(404)
    return FileResponse(f, filename=name if download else None)


@app.get("/api/jobs/{job_id}/file")
def job_file(job_id: str, name: str = "", download: bool = False):
    """What a Job made, for an App that may read it: its picture or video, or with name= another of its own files (an
    earlier version of an edited picture, a kept last frame)."""
    job = job_or_404(job_id)
    made = (job.get("result") or {}).get("file")
    name = name or made
    if not name or name not in pictures.files_of(job):
        raise HTTPException(404, "This Job made no such file.")
    f = media.file_in(IMAGE_DIR / name, IMAGE_DIR) or media.file_in(VIDEO_DIR / name, VIDEO_DIR)
    if not f:
        raise HTTPException(404, "The file is no longer here.")
    return FileResponse(f, filename=name if download else None)


@app.post("/api/jobs/{job_id}/share")
def share(job_id: str, r: ShareReq):
    """Let another App read one of Backlot's own Jobs, and so start from its picture. Only Backlot's own page may:
    the Creator hands a picture over, and nothing else of his is shown."""
    job = job_or_404(job_id, own=True)
    if asking.get() != OWN:
        raise HTTPException(404, "No such Job.")
    if not APP_NAME.fullmatch(r.app) or r.app == OWN:
        raise HTTPException(400, "Name the App to share with: lower-case letters, digits, - and _.")
    update(job_id, shared_with=sorted(set(job.get("shared_with") or []) | {r.app}))
    return {"ok": True, "shared_with": jobs[job_id]["shared_with"]}


@app.get("/files/images/{name}")
def image_file(name: str, download: bool = False):
    return serve(IMAGE_DIR, name, download)


@app.get("/files/videos/{name}")
def video_file(name: str, download: bool = False):
    return serve(VIDEO_DIR, name, download)


@app.post("/api/reveal/{job_id}")
def reveal(job_id: str):
    job = jobs.get(job_id)
    if not job or not mine(job) or not job.get("result") or job["type"] == "plan":
        raise HTTPException(404)
    folder = IMAGE_DIR if job["type"] == "image" else VIDEO_DIR
    subprocess.Popen(["open", "-R", str(folder / job["result"]["file"])])
    return {"ok": True}


@app.get("/api/image-path/{job_id}")
def image_path(job_id: str):
    job = jobs.get(job_id)
    if not job or not readable(job) or job["type"] != "image" or not job.get("result"):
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
from . import guard  # noqa: E402,F401  only this Mac's own page and programs may use the server (guard.py)
