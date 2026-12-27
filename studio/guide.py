"""What a script or an agent needs to drive Backlot without reading its code: the guide at /api/help (docs/api.md),
one Job by id, a 404 that points at the guide, and an OpenAPI schema that names the allowed values and the Job.

api.py imports this module last, so these routes join the same app.
"""
from fastapi import HTTPException
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .api import app
from .jobs import jobs, lock, readable
from . import edits, library, models, nextsteps
from .presets import ASPECTS, CAMERAS, IMAGE_QUALITIES, VIDEO_QUALITIES, VIDEO_SIZES
from .settings import APP_DIR, NAME

GUIDE = APP_DIR / "docs" / "api.md"
POINTER = "See /api/help for how to drive Backlot, and /docs for every route."
STATUSES = ["queued", "running", "done", "failed", "cancelled"]


@app.get("/api/help", response_class=PlainTextResponse)
def api_help():
    """How to drive Backlot from a script or an agent: the request shape, waiting for a Job, fetching the file, with
    examples (docs/api.md, as Markdown)."""
    return PlainTextResponse(GUIDE.read_text(), media_type="text/markdown; charset=utf-8")


@app.get("/llms.txt", response_class=PlainTextResponse, include_in_schema=False)
def llms_txt():
    return (f"# {NAME}\n\n> A private image and video studio that runs on this Mac. Its local HTTP API has no key.\n\n"
            "- [Drive Backlot from a script or an agent](/api/help): requests, waiting for a Job, fetching the file\n"
            "- [Every route](/docs)\n- [OpenAPI schema](/openapi.json)\n")


@app.get("/api/jobs/{job_id}")
def one_job(job_id: str):
    """One Job by id: poll this until status is done (then fetch result.url), failed (see error) or cancelled. A finished
    Generation also says what can be done with it next ("next"), and every Job which Model made it ("made_by")."""
    with lock:
        job = jobs.get(job_id)
        if job and not readable(job):  # another App's Job: as if it were not there
            raise HTTPException(404, "No such Job.")
        if not job:
            # a finished Edit is no longer a Job of its own: it became a version of its picture
            edit = edits.finished(job_id)
            if edit:
                return edit
            raise HTTPException(404, "No such Job.")
        job = dict(job)
    # the Model that made it, and what can be done with it next (each step says why when it cannot be taken)
    return dict(job, made_by=nextsteps.made_by(job), next=nextsteps.next_steps(job), **library.facts(job_id))


@app.exception_handler(StarletteHTTPException)
async def http_error(_request, e: StarletteHTTPException):
    """As FastAPI answers it, except that an address that does not exist also says where the guide is."""
    detail = f"Not Found. {POINTER}" if e.status_code == 404 and e.detail == "Not Found" else e.detail
    return JSONResponse({"detail": detail}, status_code=e.status_code, headers=getattr(e, "headers", None))


# ---------------------------------------------------------------- the schema, with what the request shapes leave out

ENUMS = {  # request shape -> field -> allowed values
    "ImageReq": {"size": ASPECTS + ["ref"], "quality": list(IMAGE_QUALITIES), "model": list(models.names("image"))},
    "VideoReq": {"size": ASPECTS, "res": list(VIDEO_SIZES), "quality": list(VIDEO_QUALITIES), "model": list(models.names("video"))},
    "DirectorReq": {"size": ASPECTS, "res": list(VIDEO_SIZES), "quality": list(VIDEO_QUALITIES)},
    "RenderReq": {"size": ASPECTS, "res": list(VIDEO_SIZES), "quality": list(VIDEO_QUALITIES)},
    "SceneShotReq": {"join": ["cut", "continue"], "camera": ["auto"] + list(CAMERAS)},
    "EditReq": {"quality": ["draft", "fast", "max"]},
    "EnhanceReq": {"kind": ["image", "video"]},
}
NOTES = {  # request shape -> field -> what the bare type does not say
    "VideoReq": {"seconds": 'A string: "1" to "20", or "auto".', "fps": "24, 25 or 30 for LTX-2.5. A Model with one frame rate uses its own, whatever is sent.",
                 "image": "Absolute path of a start frame (POST /api/upload gives one for a file of yours)."},
    "DirectorReq": {"seconds": 'A string: "1" to "20", or "auto".'},
    "RenderReq": {"seconds": 'A string: "1" to "20", or "auto".', "plan": "The plan Job\'s result.plan, edited or not.",
                  "plan_id": "The plan Job\'s id; send it with the plan Job\'s own params."},
    "ImageReq": {"refs": "Absolute paths of up to 10 reference images.", "count": "1 to 4."},
    "SceneReq": {"from_job": "The id of a finished Director render Job (not the plan Job)."},
}
JOB = {"type": "object", "description": "A Job: one thing Backlot makes. Poll GET /api/jobs/{id} until status is done.",
       "required": ["id", "type", "status", "params"],
       "properties": {
           "id": {"type": "string"},
           "type": {"type": "string", "enum": ["image", "video", "plan", "director", "extend", "sound", "assemble", "enhance"]},
           "status": {"type": "string", "enum": STATUSES},
           "stage": {"type": "string", "description": "What it is doing now, in words."},
           "progress": {"type": "number", "description": "0 to 1."},
           "params": {"type": "object", "description": "The request as sent."},
           "seed": {"type": "integer"},
           "error": {"type": "string", "description": "Why it failed (status failed or cancelled)."},
           "result": {"type": "object", "description": "There once status is done.", "properties": {
               "kind": {"type": "string", "enum": ["image", "video"]},
               "file": {"type": "string", "description": "The file's name."},
               "url": {"type": "string", "description": "Where to GET the file, on this same address."},
               "plan": {"type": "object", "description": "A plan Job's shot plan, to send to /api/director/render."}}}}}
JOB_REF = {"$ref": "#/components/schemas/Job"}
ANSWERS = {  # (path, method) -> the schema of its 200 answer
    ("/api/image", "post"): {"type": "array", "items": JOB_REF}, ("/api/video", "post"): {"type": "array", "items": JOB_REF},
    ("/api/director/plan", "post"): JOB_REF, ("/api/director/render", "post"): JOB_REF, ("/api/jobs/{job_id}", "get"): JOB_REF,
    ("/api/scenes/{scene_id}/shots", "post"): JOB_REF, ("/api/scenes/{scene_id}/assemble", "post"): JOB_REF,
    ("/api/jobs/{job_id}/extend", "post"): JOB_REF, ("/api/jobs/{job_id}/sound", "post"): JOB_REF, ("/api/jobs/{job_id}/edit", "post"): JOB_REF,
    ("/api/jobs", "get"): {"type": "object", "properties": {"jobs": {"type": "array", "items": JOB_REF}}},
}
SUMMARIES = {  # the two routes everything starts from had no description
    ("/api/image", "post"): "Queue an image (or 1 to 4 copies). Answers a list of Jobs; see /api/help.",
    ("/api/video", "post"): "Queue a video (or 1 to 4 copies). Answers a list of Jobs; see /api/help.",
    ("/api/jobs", "get"): "Every Job, newest first, with the workflows in the queue.",
}


def openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes,
                         description="Backlot's local API. Start with /api/help: it shows the request shape, how to wait "
                                     "for a Job and where its file is. This API serves Backlot's own page and can change.")
    shapes = schema.get("components", {}).setdefault("schemas", {})
    shapes["Job"] = JOB
    for shape, fields in ENUMS.items():
        for field, values in fields.items():
            if field in shapes.get(shape, {}).get("properties", {}):
                shapes[shape]["properties"][field]["enum"] = values
    for shape, fields in NOTES.items():
        for field, note in fields.items():
            if field in shapes.get(shape, {}).get("properties", {}):
                shapes[shape]["properties"][field]["description"] = note
    for (path, method), answer in ANSWERS.items():
        op = schema["paths"].get(path, {}).get(method)
        if op:
            op["responses"]["200"]["content"] = {"application/json": {"schema": answer}}
    for (path, method), text in SUMMARIES.items():
        op = schema["paths"].get(path, {}).get(method)
        if op and not op.get("description"):
            op["description"] = text
    app.openapi_schema = schema
    return schema


app.openapi = openapi
