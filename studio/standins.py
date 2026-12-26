"""Test mode (STUDIO_TEST=1): instant stand-ins for every runner and for the Trash, so code paths are checked without
loading a model or touching anything outside .test/. Each records what the real runner would have received
(jobs.record_inputs). runners.py picks these instead of the real ones; nothing else knows about them."""
import subprocess
import uuid

from . import assembly, media
from .director import anchor_start, director_brief, director_elements, estimate
from .elements import mentioned, plain_names
from .errors import Refused
from .jobs import record_inputs, update
from .outline import clean_brief, is_one_shot, keep_stated, settle
from .presets import IMAGE_SIZES, extend_frames, job_run, video_dims, video_fps, video_frames
from .settings import IMAGE_DIR, TEST_DIR, VIDEO_DIR

FAIL_VIDEO = "[[fail the test video]]"  # in a video prompt: the stand-in video fails
FREEZE_VIDEO = "[[freeze the test video]]"  # in a Film Shot's prompt: its stand-in video is one held picture


def run_image(job, p=None, run=None, label="", span=(0.0, 1.0)):
    """A flat 256 px image at the requested aspect, made instantly with ffmpeg."""
    p = p or job["params"]
    run = run or job_run(job, p, "image")
    W, H = IMAGE_SIZES.get(p["size"], IMAGE_SIZES["1:1"])
    record_inputs(job, label, {"prompt": run["prompt"], "start_image": None, "end_image": None, "refs": list(run["refs"]),
                               "mask": p.get("mask"), "size": p["size"], "over": p.get("over"), "strength": p.get("strength"), "likeness": p.get("likeness"), "reads": p.get("reads")})
    name = f"test_{job['id'][:6]}_{uuid.uuid4().hex[:4]}.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x{job['seed'] % 0xFFFFFF:06x}:s={W // 4}x{H // 4}",
                    "-frames:v", "1", str(IMAGE_DIR / name)], check=True)
    update(job["id"], progress=span[1], stage=label + "Test image")
    return media.image_result(name)


def run_video(job, p=None, run=None, label="", span=(0.0, 1.0)):
    """A tiny clip of the requested length (the start image if given, else a test pattern) with a tone."""
    p = p or job["params"]
    run = run or job_run(job, p, "video")
    if FAIL_VIDEO in run["prompt"]:  # lets a test fail the video step after the frames are done
        raise RuntimeError("Test video failure.")
    secs = (2 if p["seconds"] == "auto" else float(p["seconds"])) * (1 + len(p.get("beats") or []))  # a chained clip: every part
    W, H = video_dims(p)
    fps = video_fps(p)
    record_inputs(job, label, {"prompt": run["prompt"], "start_image": p.get("image"), "end_image": p.get("end_image"), "beats": p.get("beats") or [],
                               "refs": list(run["guides"]), "seconds": p["seconds"], "frames": video_frames(p["seconds"], fps),
                               "fps": fps, "width": W, "height": H})
    name = f"test_{job['id'][:6]}.mp4"
    src = ["-loop", "1", "-i", p["image"]] if p.get("image") else ["-f", "lavfi", "-i", "testsrc=s=160x96"]
    # a Film checks its Shots for a picture that stands still, so a Film's stand-in Shot moves unless a test says not
    moving = ",noise=alls=60:allf=t" if p.get("film") and FREEZE_VIDEO not in run["prompt"] else ""
    subprocess.run(["ffmpeg", "-v", "error", "-y", *src, "-f", "lavfi", "-i", "sine=f=440", "-t", str(secs),
                    "-vf", "scale=160:-2" + moving, "-pix_fmt", "yuv420p", "-shortest", str(VIDEO_DIR / name)], check=True)
    update(job["id"], progress=span[1], stage=label + "Test video")
    return media.video_result(name)


def extend_inputs(p):
    """What the extend runner receives, recorded in the video record shape plus the extend fields."""
    W, H = video_dims(p)
    fps = video_fps(p)
    k = extend_frames(p["extend_seconds"], fps)
    return {"prompt": p["prompt"], "start_image": None, "end_image": None, "refs": [], "seconds": str(p["extend_seconds"]),
            "frames": 8 * k, "fps": fps, "width": W, "height": H,
            "extend_source": p["extend_source"], "extend_seconds": p["extend_seconds"]}


def run_extend(job):
    """The source clip unchanged, then the added seconds of test pattern and tone, joined with ffmpeg."""
    p = job["params"]
    if FAIL_VIDEO in p["prompt"]:  # lets a test fail an Extend
        raise RuntimeError("Test video failure.")
    record_inputs(job, "", extend_inputs(p))
    src = p["extend_source"]
    info = media.probe(src, "stream=codec_type,width,height,r_frame_rate:format=duration")
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    secs = str(p["extend_seconds"])
    name = f"test_{job['id'][:6]}_ext.mp4"
    inputs = ["-i", src, "-f", "lavfi", "-i", f"testsrc=s={v['width']}x{v['height']}:r={v['r_frame_rate']}:d={secs}",
              "-f", "lavfi", "-i", f"sine=f=660:d={secs}"]
    if any(s["codec_type"] == "audio" for s in info["streams"]):
        a0 = "[0:a]"
    else:  # a silent source gets silence of its own length, so the tone still starts where the new seconds do
        inputs += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono"]
        a0 = f"[3:a]atrim=0:{info['format']['duration']},"
    graph = (f"[0:v]format=yuv420p,setsar=1[v0];{a0}aresample=44100,aformat=channel_layouts=mono[a0];"
             f"[1:v]format=yuv420p,setsar=1[nv];[2:a]aresample=44100,aformat=channel_layouts=mono[na];"
             f"[v0][a0][nv][na]concat=n=2:v=1:a=1[v][a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                    "-pix_fmt", "yuv420p", str(VIDEO_DIR / name)], check=True)
    update(job["id"], progress=1.0, stage="Test extend")
    return media.video_result(name)


def run_sound(job):
    """The source's picture unchanged with a tone as its sound, the length of the clip."""
    p = job["params"]
    if FAIL_VIDEO in p["prompt"]:  # lets a test fail an Add sound
        raise RuntimeError("Test video failure.")
    record_inputs(job, "", {"prompt": p["prompt"], "start_image": None, "end_image": None, "refs": [],
                            "seconds": p["seconds"], "sound_source": p["sound_source"]})
    name = f"test_{job['id'][:6]}_snd.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", p["sound_source"], "-f", "lavfi", "-i", "sine=f=880", "-map", "0:v:0",
                    "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-shortest", str(VIDEO_DIR / name)], check=True)
    update(job["id"], progress=1.0, stage="Test sound")
    return media.video_result(name)


def run_plan(job):
    """A canned Plan, no LLM at all (wiring tests)."""
    p = job["params"]
    ents = director_elements(p)
    who = plain_names(p["who"]).split(",")[0]
    plan = {"title": "Test plan", "camera_move": "slow push-in",
            "start_frame": f"Medium shot of {who} before the action. " + plain_names(p["where"]),
            "final_frame": f"Close-up of {who} after: {plain_names(p['what'])}. " + plain_names(p["where"]),
            "motion": "SOUND. Room tone. ACTION. 0-1s " + plain_names(p["what"]) + " TALK. No dialogue.",
            "why": f"Canned test plan ({len(ents)} element(s) mentioned)."}
    anchor_start(plan, p)
    record_inputs(job, "", {"prompt": director_brief(p), "start_image": None, "end_image": None, "refs": []})
    update(job["id"], progress=1.0, stage="Test plan")
    return {"kind": "plan", "plan": plan, "brief": director_brief(p), "seconds": 0, "estimate": estimate(p)}


def run_outline(job):
    """A canned Outline, no LLM at all: one Scene per 30 s (three at most), two Shots each, the second with a last frame."""
    p = job["params"]
    said = p["prompt"].lower()  # a canned reading of the prompt: a few words the checks use
    brief = clean_brief({"look": "storybook" if "storybook" in said else "",
                         "medium": next((m for m in ("anime", "live action", "stop motion") if m in said), "")}, p["prompt"])
    seconds, size = settle(p, brief)
    named = mentioned(p["prompt"])
    names = [e["name"] for e in named if e["kind"] in ("character", "prop")] or ["Hero"]
    props = [e["name"] for e in named if e["kind"] == "prop"]
    own_places = [{"name": e["name"], "spec": "the Creator's own place"} for e in named if e["kind"] == "location"]
    scenes = [{"title": f"Test scene {i + 1}", "place": i % 2, "light": "noon light", "summary": plain_names(p["prompt"]), "seconds": 4,
               "shots": [{"seconds": 2, "size": "wide", "camera": "static frame", "cast": names, "start": f"{names[0]} stands at the left.",
                          "action": f"{names[0]} walks to the right.", "end": ""},
                         {"seconds": 2, "size": "close-up", "camera": "slow push in", "cast": names[:1], "start": f"{names[0]} looks up.",
                          "action": f"{names[0]} smiles.", "end": f"{names[0]} is smiling."}]}
              for i in range(min(3, max(1, round(seconds / 30))))]
    outline = {"title": "Test film", "logline": "A canned test story.", "look": keep_stated("Flat test colours.", brief),
               "cast": [{"name": n, "kind": "object" if n in props else "animal" if "fox" in said else "person",
                         "spec": "" if mentioned("@" + n) else "a small red test fox" if "fox" in said else "a test person in a grey coat"}
                        for n in names],
               "places": (own_places + [{"name": "Yard", "spec": "an empty yard"}, {"name": "Hall", "spec": "an empty hall"}])[:max(1, min(2, len(scenes)))],
               "scenes": scenes}
    if is_one_shot(brief, seconds, p.get("video_model")):  # one moment: one Shot, as long as the Film
        scenes[:] = [dict(scenes[0], seconds=seconds, shots=[dict(scenes[0]["shots"][1], seconds=seconds)])]
        outline["places"] = outline["places"][:1]
    record_inputs(job, "", {"prompt": p["prompt"], "start_image": None, "end_image": None, "refs": [], "seconds": p["seconds"]})
    update(job["id"], progress=1.0, stage="Test outline")
    return {"kind": "outline", "outline": outline, "brief": brief, "seconds": seconds, "size": size}


def run_enhance(job):
    """The prompt with a fixed phrase added, no LLM at all (wiring tests)."""
    p = job["params"]
    record_inputs(job, "", {"prompt": p["prompt"], "start_image": None, "end_image": None, "refs": [], "kind": p["kind"]})
    update(job["id"], progress=1.0, stage="Test enhance")
    return {"kind": "text", "text": p["prompt"].strip() + ", enhanced with more detail (test)"}


def run_assemble(job):
    """The real assembly (plain ffmpeg), faster settings, with its inputs recorded."""
    p = job["params"]
    W, H = video_dims(p)
    assembly.check_files(p["files"])
    record_inputs(job, "", {"prompt": p["prompt"], "start_image": None, "end_image": None, "refs": [], "files": list(p["files"]),
                            "width": W, "height": H, "fps": video_fps(p)})
    return assembly.run_assemble(job, x264_preset="veryfast")


def move_to_trash(path):
    """Never Finder: move the file to .test/trash/, and refuse any file outside .test/."""
    if not path.exists():
        return
    if not path.resolve().is_relative_to(TEST_DIR.resolve()):
        raise Refused(500, f"Test mode refuses to trash a file outside .test: {path}")
    (TEST_DIR / "trash").mkdir(exist_ok=True)
    path.replace(TEST_DIR / "trash" / f"{uuid.uuid4().hex[:6]}_{path.name}")
