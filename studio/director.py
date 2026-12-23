"""Director: a Shot planned from Who / Where / What, then rendered as a start frame, a final frame and the video between."""
import hashlib
import json
import re
from pathlib import Path

from .elements import mentioned, plain_names
from .errors import Refused
from .jobs import enqueue, jobs, update
from .presets import (CAMERAS, COLORS, GENRES, LANGUAGES, LEGACY_VIDEO, STYLES, TEMPOS, preset_text, video_dims,
                      video_fps, video_frames)
from .settings import IMAGE_DIR

PLAN_KEYS = ["title", "camera_move", "start_frame", "final_frame", "motion", "why"]


def is_continue(p):
    """A Scene Shot joined to the previous Shot by a Continue: it starts on that Shot's final frame."""
    return (p.get("scene") or {}).get("join") == "continue"


def director_brief(p):
    parts = [f"WHO: {plain_names(p['who'])}", f"WHERE: {plain_names(p['where'])}", f"WHAT: {plain_names(p['what'])}"]
    named = " ".join([p.get("who", ""), p.get("where", ""), p.get("what", "")]).lower()
    extra = [n for n in p.get("elements") or [] if n.lower() not in named]
    if extra:  # Scene Elements the Creator did not name again in this Shot
        parts.append("ALSO IN THE SCENE: " + ", ".join(extra))
    if p.get("style") in STYLES:
        parts.append(f"STYLE: {STYLES[p['style']]}")
    if p.get("genre") in GENRES:
        parts.append(f"GENRE: {p['genre']}")
    if p.get("color") in COLORS:
        parts.append(f"COLOR: {COLORS[p['color']]}")
    if p.get("tempo") in TEMPOS:
        parts.append(f"TEMPO: {TEMPOS[p['tempo']]}")
    if p.get("language") in LANGUAGES:
        parts.append(f"DIALOGUE LANGUAGE: {p['language']}")
    if p.get("camera") in CAMERAS:
        parts.append(f"CAMERA MOVE (requested, use it): {CAMERAS[p['camera']]}")
    parts.append(f"ASPECT RATIO: {p['size']}")
    parts.append("LENGTH: " + ("about 5 seconds" if p["seconds"] == "auto" else f"{p['seconds']} seconds"))
    prev = p.get("previous")
    if prev:  # a Scene Shot: what the previous Shot ended on, so continuity is planned
        parts.append(f"PREVIOUS SHOT, LAST FRAME: {plain_names(prev['final_frame'])}")
        parts.append(f"PREVIOUS SHOT, MOTION: {plain_names(prev['motion'])}")
        if is_continue(p):
            parts.append("JOIN: Continue. This shot starts exactly on the previous shot's last frame, which already exists: "
                         "start_frame must describe that frame as it is.")
        else:
            parts.append("JOIN: Cut. A new angle on the same characters, place and look, with no shared frame.")
    return "\n".join(parts)


def director_elements(p):
    """Elements named with @ in Who / Where / What, in order of first mention, then a Scene's Elements (p["elements"],
    names) that this Shot did not mention, so a Shot added to a Scene keeps the Scene's Elements."""
    scene_names = " ".join("@" + n for n in p.get("elements") or [])
    return mentioned(" ".join([p.get("who", ""), p.get("where", ""), p.get("what", ""), scene_names]))


def frame_prompt(caption, ents, offset):
    """Point each element's name in a frame caption at its reference image."""
    caption = plain_names(caption)
    for k, e in enumerate(ents):
        tag = f"{e['name']} (the {e['kind']} shown in <ref_image_{k + offset}>)"
        pat = re.compile(rf"\b{re.escape(e['name'])}\b", re.I)
        if pat.search(caption):
            caption = pat.sub(tag, caption, count=1)
        else:
            caption = caption.rstrip(" .") + f". Featuring {tag}."
    return caption


def estimate(p):
    """Rough render time in seconds from measured runs: FLUX ~75 s per frame, LTX 720p 4 s draft 192 s, final 1260 s."""
    W, H = video_dims(p)
    fps = video_fps(p)
    frames = video_frames(5 if p["seconds"] == "auto" else p["seconds"], fps)
    scale = (W * H * frames) / (1280 * 704 * 97)
    video = 30 + (1260 if p["quality"] == "final" else 192) * scale
    if p.get("res") == "1080p" or (p["seconds"] != "auto" and float(p["seconds"]) > 8):
        video *= 1.15  # spatial tiling overhead
    frames_s = (1 if is_continue(p) else 2) * 75  # a Continue reuses the previous final frame as its start
    return {"frames": round(frames_s), "video": round(video), "total": round(frames_s + video)}


def anchor_start(plan, p):
    """A Continue Shot's start frame is the previous Shot's final frame, which already exists: its caption is that frame's."""
    if is_continue(p) and p.get("previous"):
        plan["start_frame"] = p["previous"]["final_frame"]


def frame_key(run, img_p):
    """What a frame was rendered from (prompt, references, size and quality), as a short hash. The seed is left out
    on purpose: a retry gets a new seed for its video and still keeps a frame made from the same words and images."""
    return hashlib.sha1(json.dumps([run["prompt"], run["refs"], img_p], sort_keys=True).encode()).hexdigest()[:16]


def kept_frames(retry_of):
    """The frames a failed or cancelled Director render finished before it stopped, for its retry to reuse:
    {"start", "final", "keys"} as run_director saved them, or None when retry_of is not such a job."""
    old = jobs.get(retry_of) if retry_of else None
    if not old or old["type"] != "director" or old["status"] not in ("failed", "cancelled"):
        return None
    return dict(old["partial"]) if old.get("partial") else None


def run_director(job, render_image, render_video):
    """Render an approved Plan with the given image and video runners: start frame, final frame, then the video.
    A retry (params["frames"], from kept_frames) skips a frame the failed try already rendered from the same
    prompt, references and size, so a failure in the video step does not cost the frames again."""
    p = job["params"]
    plan = p["plan"]
    ents = director_elements(p)
    imgs = [e["image"] for e in ents]
    img_p = {"size": LEGACY_VIDEO.get(p["size"], p["size"]), "quality": "fast"}
    style = preset_text(p, "image")
    kept = p.get("frames") or {}
    keys = {}

    def frame(which, run, label, span):
        keys[which] = frame_key(run, img_p)
        old = kept.get(which)
        if old and (kept.get("keys") or {}).get(which) == keys[which] and (IMAGE_DIR / old["file"]).is_file():
            update(job["id"], stage=label + "kept from the last try", progress=span[1])
            return dict(old)
        return render_image(job, img_p, run, label, span)

    if is_continue(p):  # starts exactly on the previous Shot's final frame: reuse that file, render no start frame
        start = dict(p["previous"]["final"])
        start_path = str(IMAGE_DIR / start["file"])
        if not Path(start_path).is_file():
            raise RuntimeError(f"The previous Shot's final frame is missing: {start['file']}")
    else:
        start = frame("start", {"prompt": frame_prompt(plan["start_frame"], ents, 0) + style, "refs": imgs},
                      "Start frame: ", (0.0, 0.08))
        start_path = str(IMAGE_DIR / start["file"])
    update(job["id"], partial={"start": start, "keys": dict(keys)})
    # The final frame gets identity from the Element images only. Passing the start frame as a reference made
    # FLUX Klein copy its pose and composition (verified with a real render), so the payoff never appeared.
    final_prompt = frame_prompt(plan["final_frame"], ents, 0) + style
    final = frame("final", {"prompt": final_prompt, "refs": imgs}, "Final frame: ", (0.08, 0.16))
    update(job["id"], partial={"start": start, "final": final, "keys": dict(keys)})
    vp = dict(p, image=start_path, end_image=str(IMAGE_DIR / final["file"]), look_image=None)
    motion = plan["motion"].strip()
    if plan.get("camera_move") and plan["camera_move"].lower() not in motion.lower():
        motion = f"Camera: {plan['camera_move']}. " + motion
    if motion and motion[-1] not in ".!?":
        motion += "."
    # the plan already carries the camera move, so the camera preset is not repeated here
    video = render_video(job, vp, {"prompt": plain_names(motion) + preset_text(dict(p, camera="auto"), "video"), "guides": []},
                         "Video: ", (0.16, 1.0))
    return dict(video, kind="director", start=start, final=final)


def queue_plan(params):
    """Queue a Shot's Plan at the front of the queue, so it is ready for review quickly."""
    params["prompt"] = f"{params['who'].strip()} / {params['where'].strip()} / {params['what'].strip()}"
    return enqueue("plan", params, params["seed"], front=True)


def approved_plan(raw):
    """The Plan the Creator approved, trimmed; refused when a field the render needs is empty."""
    plan = {k: str(raw.get(k, "")).strip() for k in PLAN_KEYS}
    for k, label in (("start_frame", "Start frame"), ("final_frame", "Final frame"), ("motion", "Motion")):
        if not plan[k]:
            raise Refused(400, f"{label} is empty.")
    return plan


def queue_render(params, plan, plan_id, seed, frames=None, workflow=None):
    """Queue the render of an approved Plan; the plan job (if any) remembers which render it became. frames (from
    kept_frames) are a failed try's finished frames for this render to reuse. workflow marks it as a workflow step."""
    params["plan"] = plan
    if frames:
        params["frames"] = frames
    params["prompt"] = plan["title"] or plan["motion"][:80]
    job = enqueue("director", params, seed, workflow=workflow)
    if plan_id and plan_id in jobs:
        update(plan_id, rendered=job["id"])
    return job
