"""Scenes: ordered Director Shots joined by Cuts or Continues, edited, and assembled into one video.

A Scene record: {"id", "name", "created", "updated",
  "settings": {"who", "where", "elements": [Element names], "style", "genre", "color", "tempo", "language",
               "size", "res", "fps", "quality", "seconds"},   taken from the first Shot, shared by every Shot
  "entries": [{"shot": director job id, "join": None for the first entry, else a JOINS value}],
  "assemblies": [assemble job ids, oldest first], "collections": [Collection names] (absent until set)}
An entry's "shot" is usually a director job; after an Extend of the last Shot it is that extend job
(params["scene_extend"]). A Shot is added in two steps like any Director Shot: a plan job (params["scene"] =
{"id", "join", "after"}) that the Creator reviews, then the director job rendered from it, which joins the Scene's
entries when it finishes. Both jobs also carry params["previous"] = {"shot", "final_frame", "motion", "final"}: the
previous Shot's Plan final frame caption and motion (for the brief) and its final frame result (a Continue reuses that
file as its start frame).
"""
import json
import time
import uuid

from . import director, library
from .elements import plain_names
from .errors import Refused
from .extend import extend_params
from .extend import unavailable as extend_unavailable
from .jobs import enqueue, jobs, lock, on_ended
from .presets import CAMERAS, check_video_settings
from .schemas import DirectorReq
from .settings import SCENES_FILE, VIDEO_DIR
from .storage import write_json

JOINS = ("cut", "continue")
SCENE_KEYS = ("who", "where", "style", "genre", "color", "tempo", "language", "size", "res", "fps", "quality", "seconds")

scenes: dict[str, dict] = {}


def save_scenes():
    with lock:
        data = json.dumps(list(scenes.values()), indent=1)
    write_json(SCENES_FILE, data)


def load_scenes():
    if SCENES_FILE.exists():
        for sc in json.loads(SCENES_FILE.read_text()):
            scenes[sc["id"]] = sc


def scene_or_404(scene_id):
    sc = scenes.get(scene_id)
    if not sc:
        raise Refused(404, "Scene not found.")
    return sc


def scene_settings(p):
    """The settings a Scene takes from its first Shot's params."""
    st = {k: p.get(k) for k in SCENE_KEYS}
    st["elements"] = [e["name"] for e in director.director_elements(p)]
    return st


def joined_scene(job):
    """The id of the Scene a join was made for, or None: the Scene's own note on the Job (a join from before the Kernel
    stopped being told kept it in its settings)."""
    return (job.get("note") or {}).get("scene_id") or (job.get("params") or {}).get("scene_id")


# ---------------------------------------------------------------- after a Shot or an Extend finishes

def link_shot(job):
    """A finished director job rendered from a Scene plan becomes the Scene's next entry."""
    sc_ref = job["params"].get("scene") or {}
    with lock:
        sc = scenes.get(sc_ref.get("id"))
        if not sc or any(e["shot"] == job["id"] for e in sc["entries"]):
            return
        sc["entries"].append({"shot": job["id"], "join": sc_ref.get("join")})
        sc["updated"] = time.time()
    save_scenes()


def link_extend(job):
    """A finished Extend of a Scene's Shot takes that Shot's place (same position, same Join): the extended video starts
    with the original, so keeping both would show the original twice. The original stays a Generation."""
    ref = job["params"]["scene_extend"]
    with lock:
        sc = scenes.get(ref["scene"])
        e = next((e for e in sc["entries"] if e["shot"] == ref["shot"]), None) if sc else None
        if not e:
            return
        e["shot"] = job["id"]
        sc["updated"] = time.time()
    save_scenes()


# ---------------------------------------------------------------- reading Scenes

def started_after(job):
    """The Shot this one was planned after (params["previous"]["shot"]); an Extend answers for the Shot it extends."""
    seen = set()
    while job and job["type"] == "extend" and job["id"] not in seen:
        seen.add(job["id"])
        job = jobs.get(job["params"].get("extend_of"))
    return ((job or {}).get("params", {}).get("previous") or {}).get("shot")


def shot_previous(shot_id):
    """What a new Shot needs from the Shot before it: {"shot", "final_frame", "motion", "final"}, or None when that Shot
    has no finished final frame. A Director Shot gives its Plan's captions; a Scene Extend gives its source's captions
    plus what was added, and the last frame saved when it finished."""
    prev = jobs.get(shot_id)
    if not prev or prev["status"] != "done" or not (prev.get("result") or {}).get("final"):
        return None
    if prev["type"] == "director" and prev["params"].get("plan"):
        plan = prev["params"]["plan"]
        return {"shot": shot_id, "final_frame": plan["final_frame"], "motion": plan["motion"], "final": prev["result"]["final"]}
    ext = prev["params"].get("scene_extend")
    if prev["type"] == "extend" and ext:
        return {"shot": shot_id, "final_frame": ext["final_frame"], "motion": ext["motion"], "final": prev["result"]["final"]}
    return None


@on_ended
def job_ended(job):
    """A finished Scene Shot or Scene Extend takes its place in its Scene. (One that failed or was cancelled leaves the
    Scene as it was: scene_view shows it as pending until the Creator retries or removes it.)"""
    if job["status"] != "done":
        return
    if job["type"] == "director" and job["params"].get("scene"):
        link_shot(job)
    if job["type"] == "extend" and job["params"].get("scene_extend"):
        link_extend(job)


def scene_view(sc):
    """A Scene as the page shows it: the stored record, with each entry describing its Shot (and "broken" on a Continue
    whose previous Shot is no longer the one it starts from), "collections", and "pending": Shots added but not yet in
    its entries (a plan to review, a render or an Extend in progress)."""
    pending, entries = [], []
    with lock:
        for j in sorted(jobs.values(), key=lambda j: j["created"]):
            ref = j["params"].get("scene") or {}
            ext = j["params"].get("scene_extend") or {}
            if ext.get("scene") == sc["id"] and j["status"] in ("queued", "running"):
                pending.append({"job": j["id"], "type": "extend", "status": j["status"], "join": None, "extends": ext["shot"]})
            if ref.get("id") != sc["id"]:
                continue
            waiting = j["status"] in ("queued", "running") or (j["type"] == "plan" and j["status"] == "done" and not j.get("rendered"))
            if waiting:
                pending.append({"job": j["id"], "type": j["type"], "status": j["status"], "join": ref.get("join")})
        for i, e in enumerate(sc["entries"]):
            j = jobs.get(e["shot"])
            r = (j or {}).get("result") or {}
            p = (j or {}).get("params") or {}
            src = jobs.get(p.get("extend_of")) if j and j["type"] == "extend" else j
            sp = (src or {}).get("params") or {}
            entries.append(dict(e, type=(j or {}).get("type"), status=(j or {}).get("status", "missing"),
                                title=((src or {}).get("result") or {}).get("title") or (sp.get("plan") or {}).get("title", ""),
                                what=sp.get("what", ""), prompt=p.get("prompt", ""), url=r.get("url"),
                                final=(r.get("final") or {}).get("url"),
                                broken=bool(i and e["join"] == "continue" and j and started_after(j) != sc["entries"][i - 1]["shot"])))
    last = jobs.get(sc["entries"][-1]["shot"]) if sc["entries"] else None
    why = extend_unavailable(last)  # whether the last Shot can be made longer, and why not: the page offers it from this
    return dict(sc, entries=entries, collections=sc.get("collections", []), pending=pending, extend={"ok": why is None, "why": why})


def list_views(q="", collection=""):
    """Scenes, most recently updated first, optionally filtered by words (all must appear in the Scene's name or its
    Shots' prompts, titles and what-happens text) and by a Collection name."""
    with lock:
        data = sorted(scenes.values(), key=lambda s: s["updated"], reverse=True)
    views = [scene_view(sc) for sc in data]
    if collection.strip():
        views = [v for v in views if collection.strip().lower() in (c.lower() for c in v["collections"])]
    words = q.lower().split()
    if words:
        def text(v):
            return " ".join([v["name"]] + [" ".join([e["title"], e["what"], e["prompt"]]) for e in v["entries"]]).lower()
        views = [v for v in views if all(w in text(v) for w in words)]
    return views


# ---------------------------------------------------------------- making a Scene and its Shots

def cannot_start(job):
    """Why a Scene cannot be started from this Generation, as one sentence, or None when it can."""
    if not job or job["type"] != "director" or job["status"] != "done":
        return "A Scene starts from a finished Director Shot."
    return None


def scene_of(shot_id):
    """The Scene a Shot is in (the most recently updated, when it is in several), or None."""
    with lock:
        found = [sc for sc in scenes.values() if any(e["shot"] == shot_id for e in sc["entries"])]
    return max(found, key=lambda sc: sc["updated"]) if found else None


def create(from_job, name):
    """Start a Scene from a finished Director Shot."""
    job = jobs.get(from_job)
    if cannot_start(job):
        raise Refused(400, cannot_start(job))
    now = time.time()
    name = name.strip() or job["result"].get("title") or job["params"].get("prompt") or "Untitled Scene"
    sc = {"id": uuid.uuid4().hex, "name": name[:120], "created": now, "updated": now, "settings": scene_settings(job["params"]),
          "entries": [{"shot": job["id"], "join": None}], "assemblies": []}
    with lock:
        scenes[sc["id"]] = sc
    save_scenes()
    return sc


def plan_next_shot(sc, what, join="continue", seconds=None, camera="auto", seed=-1):
    """Queue the Plan for the Scene's next Shot: what happens, how it joins the Shot before, and optionally its length
    and camera move. Everything else comes from the Scene's own settings."""
    if not what.strip():
        raise Refused(400, "Say what happens next.")
    if join not in JOINS:
        raise Refused(400, "Join must be one of: " + ", ".join(JOINS) + ".")
    if camera != "auto" and camera not in CAMERAS:
        raise Refused(400, "Unknown camera move.")
    req = DirectorReq(**{k: v for k, v in sc["settings"].items() if k != "elements" and v is not None}, what=what,
                      camera=camera, seed=seed)
    if seconds:
        req.seconds = seconds
    params = req.model_dump()
    check_video_settings(params)
    return queue_next_shot(sc, params, join)


def queue_next_shot(sc, params, join):
    """Queue the Plan for the Scene's next Shot from checked Director params (the Scene's settings plus this Shot's)."""
    params["elements"] = list(sc["settings"]["elements"])
    after = sc["entries"][-1]["shot"]
    params["scene"] = {"id": sc["id"], "join": join, "after": after}
    prev = shot_previous(after)
    if prev:  # what the previous Shot ended on: its final frame and motion for the brief, its final frame file for a Continue
        params["previous"] = prev
    elif join == "continue":
        raise Refused(400, "A Continue needs the previous Shot's final frame, and it is not available.")
    return director.queue_plan(params)


def render_settings(params, plan, plan_job):
    """A Scene Shot's render: the Scene's shared settings win over whatever the page sent back, and a Continue keeps the
    start frame it already has. Nothing changes for a Shot that is not in a Scene."""
    sc_ref = (plan_job or {}).get("params", {}).get("scene")
    if not sc_ref:
        return
    sc = scenes.get(sc_ref["id"])
    if not sc:
        raise Refused(404, "This plan's Scene no longer exists.")
    params.update({k: v for k, v in sc["settings"].items() if k != "seconds"})
    params["scene"] = sc_ref
    params["previous"] = plan_job["params"].get("previous")
    if sc_ref.get("join") == "continue":
        if not params["previous"]:
            raise Refused(400, "A Continue Shot needs the previous Shot's final frame.")
        director.anchor_start(plan, params)  # the start frame is the existing one, whatever the page sent back


def queue_assembly(sc):
    """Queue one video of the Scene's Shots in order, with their sound. It becomes a new Generation (job type
    "assemble"); the Shots are not changed."""
    files, shots = [], []
    for e in sc["entries"]:
        j = jobs.get(e["shot"])
        if not j or j["status"] != "done" or not j.get("result"):
            raise Refused(400, "Every Shot in the Scene must be finished before assembling.")
        f = VIDEO_DIR / j["result"]["file"]
        if not f.is_file():
            raise Refused(400, f"A Shot's video is missing: {f.name}")
        files.append(str(f))
        shots.append(j["id"])
    st = sc["settings"]
    params = {"prompt": f"Scene: {sc['name']}", "shots": shots, "files": files,
              "size": st["size"], "res": st["res"], "fps": st["fps"], "seconds": "auto"}
    job = enqueue("assemble", params, -1, note={"scene_id": sc["id"]})  # the join is told nothing of the Scene: this note is ours
    with lock:
        sc["assemblies"].append(job["id"])
        sc["updated"] = time.time()
    save_scenes()
    return job


def queue_extend(sc, seconds, prompt, seed):
    """Extend the Scene's last Shot. When it finishes, the longer video takes that Shot's place in the Scene, keeping
    its Join, and its last frame is saved so a Continue can follow. The original Shot stays a Generation."""
    last = sc["entries"][-1]["shot"]
    params = extend_params(last, seconds, plain_names(prompt), keep_last_frame=True, said=prompt)  # a Continue starts on that frame
    prev = shot_previous(last)
    desc = params["description"]
    params["scene_extend"] = {"scene": sc["id"], "shot": last,
                              "final_frame": (prev or {}).get("final_frame") or params["prompt"],
                              "motion": " ".join(x for x in [(prev or {}).get("motion", ""),
                                                             f"Then it goes on: {desc}" if desc else ""] if x)}
    return enqueue("extend", params, seed)


# ---------------------------------------------------------------- editing a Scene

def normalize_joins(sc):
    """After a reorder, removal or replacement: the first entry has no Join, and any other entry without one is a Cut."""
    for i, e in enumerate(sc["entries"]):
        if i == 0:
            e["join"] = None
        elif e["join"] is None:
            e["join"] = "cut"
    sc["updated"] = time.time()


def entry_index(sc, shot_id):
    i = next((i for i, e in enumerate(sc["entries"]) if e["shot"] == shot_id), None)
    if i is None:
        raise Refused(404, "That Shot is not in this Scene.")
    return i


def rename(sc, name):
    name = name.strip()
    if not name:
        raise Refused(400, "Give the Scene a name.")
    with lock:
        sc["name"] = name[:120]
        sc["updated"] = time.time()
    save_scenes()


def reorder(sc, shots):
    """Put the Scene's Shots in a new order. Each Shot keeps its Join, except that the first has none and a Shot moved
    off the front becomes a Cut. A Continue whose previous Shot changed is then marked "broken" in its view."""
    with lock:
        by_shot = {e["shot"]: e for e in sc["entries"]}
        if sorted(shots) != sorted(by_shot) or len(set(shots)) != len(shots):
            raise Refused(400, "List every Shot of the Scene exactly once.")
        sc["entries"] = [by_shot[x] for x in shots]
        normalize_joins(sc)
    save_scenes()


def remove_shot(sc, shot_id):
    """Take a Shot out of the Scene. The Shot stays a Generation in the Library."""
    with lock:
        i = entry_index(sc, shot_id)
        if len(sc["entries"]) == 1:
            raise Refused(400, "This is the Scene's only Shot; delete the Scene instead.")
        sc["entries"].pop(i)
        normalize_joins(sc)
    save_scenes()


def replace_shot(sc, shot_id, take_id, confirm):
    """Put a new take (a finished Director Shot) in this Shot's place, with the same Join. The old take stays a Generation.
    If the next Shot is a Continue, it starts on the old take's final frame, so replacing would leave a visible jump:
    without confirm nothing changes and the answer is 409 with {"warning", "continue_shot"}. A take that is already
    in the Scene (for example rendered from a Scene plan and so appended) moves from its own place to this one."""
    take = jobs.get(take_id)
    if not take or take["type"] != "director" or take["status"] != "done" or not take.get("result"):
        raise Refused(400, "A new take must be a finished Director Shot.")
    with lock:
        i = entry_index(sc, shot_id)
        if take_id == shot_id:
            raise Refused(400, "That take is already this Shot.")
        nxt = sc["entries"][i + 1] if i + 1 < len(sc["entries"]) else None
        if nxt and nxt["join"] == "continue" and not confirm:
            raise Refused(409, {"warning": "The next Shot continues from this Shot's final frame. Replacing this Shot "
                                           "will leave a visible jump there unless you also replace the next Shot.",
                                "continue_shot": nxt["shot"]})
        entry = sc["entries"][i]
        sc["entries"] = [e for e in sc["entries"] if e["shot"] != take_id]
        entry["shot"] = take_id
        normalize_joins(sc)
    save_scenes()


def rename_collection(old, new=""):
    """The Scenes' side of library.rename_collection. Returns how many Scenes changed."""
    changed = 0
    with lock:
        for sc in scenes.values():
            names = sc.get("collections") or []
            if any(n.lower() == old.lower() for n in names):
                sc["collections"] = library.retitled(names, old, new)
                sc["updated"] = time.time()
                changed += 1
    if changed:
        save_scenes()
    return changed


def set_collections(sc, names):
    with lock:
        sc["collections"] = names
        sc["updated"] = time.time()
    save_scenes()


def delete(sc, trash_shots, trash_assemblies):
    """Delete a Scene. Its Shots and assembled videos stay Generations unless asked separately: trash_shots also
    deletes its Shots (and their files go to the Trash), trash_assemblies the same for its assembled videos. A Shot
    that another Scene still uses, or a job still queued or running, is kept. Returns (trashed, kept) job ids."""
    others = {e["shot"] for o in scenes.values() if o["id"] != sc["id"] for e in o["entries"]}
    targets = ([e["shot"] for e in sc["entries"]] if trash_shots else []) + (list(sc["assemblies"]) if trash_assemblies else [])
    trashed, kept = [], []
    for jid in targets:
        j = jobs.get(jid)
        if not j:
            continue
        if jid in others or j["status"] in ("queued", "running"):
            kept.append(jid)
            continue
        library.delete_job(jid, trash=True)
        trashed.append(jid)
    with lock:
        scenes.pop(sc["id"], None)
    save_scenes()
    return trashed, kept
