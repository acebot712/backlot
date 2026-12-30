"""Test mode (STUDIO_TEST=1): instant stand-ins for the Kernel's runners and for the Trash, so code paths are checked without
loading a model or touching anything outside .test/. Each records what the real runner would have received
(jobs.record_inputs). runners.py picks these instead of the real ones; nothing else knows about them. A kind an App
adds brings a stand-in of its own (a Plan's in director.py, an Outline's in outline.py, an Improve's in enhance.py)."""
import subprocess
import uuid

from . import animate, assembly, lipsync, media, music, refine
from .errors import Refused
from .jobs import record_inputs, update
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
                               "mask": p.get("mask"), "size": p["size"], "over": p.get("over"), "strength": p.get("strength"), "likeness": p.get("likeness"), "reads": p.get("reads"), "pose": p.get("pose")})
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


def run_animate(job):
    """The real fitting and saving of a motion transfer (plain ffmpeg), with the fitted video of the movement standing
    in for the clip the model would make."""
    def render(job, p, ref, drive, frames):
        if FAIL_VIDEO in p["prompt"]:  # lets a test fail a motion transfer after its files are fitted
            raise RuntimeError("Test video failure.")
        W, H = video_dims(p)
        record_inputs(job, "", {"prompt": p["prompt"], "motion": p.get("motion", ""), "start_image": p["image"], "end_image": None, "refs": [],
                                "video": p["video"], "start": p.get("start"), "seconds": p["seconds"], "frames": frames, "fps": p["fps"], "width": W, "height": H,
                                "graph": sorted(animate.animate_graph(p, job["seed"], ref.name, drive.name, frames))})
        raw = VIDEO_DIR / f".comfy_{job['id'][:6]}.mp4"
        raw.write_bytes(drive.read_bytes())
        return raw
    return animate.run_animate(job, render)


def run_music(job):
    """The real saving of a music Job (plain ffmpeg), with a tone standing in for the track the model would make."""
    def render(job, p):
        record_inputs(job, "", {"prompt": p["prompt"], "video": p["video"], "bpm": p["bpm"], "bar": p["bar"], "key": p["key"], "seconds": p["seconds"],
                                "graph": sorted(music.music_graph(p, job["seed"]))})
        track = VIDEO_DIR / f".music_{job['id'][:6]}.mp3"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=220:d={float(p['seconds']) + 2:.2f}", str(track)], check=True)
        return track
    return music.run_music(job, render)


def run_refine(job):
    """The real choosing of frames, joining and saving of a refine Job (plain ffmpeg), with ffmpeg repeating and scaling the
    frames in place of the two models."""
    def render(job, p, video, work):
        fps, n = p["fps"], round(p["seconds"] * p["fps"])
        first, last = refine.span(n, set(), p.get("part"))
        ends = not p.get("part") or p["part"][0] == p["part"][1]
        record_inputs(job, "", {"video": p["video"], "first": first, "last": last, "clips": refine.smooth_clips(first, last, set())})
        chain = [f"select='between(n,{first},{last if ends else last - 1})'", f"setpts=N/{fps:g}/TB"]
        chain += [f"fps={2 * fps:g}"] if p.get("smooth") else []
        chain += ["scale=2*iw:2*ih"] if p.get("enlarge") else []
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-an", "-vf", ",".join(chain), "-c:v", "libx264", "-crf", "12",
                        "-pix_fmt", "yuv420p", str(work / "clip.mp4")], check=True)
        return work / "clip.mp4", dict({"held": [2 * first + 1], "redrawn": []} if p.get("smooth") else {}, fps=fps * (2 if p.get("smooth") else 1))
    return refine.run_refine(job, render)


def run_lipsync(job):
    """The real preparing and saving of a lip sync (plain ffmpeg), with the prepared video standing in for the clip the
    model would make."""
    def render(job, silent, speech):
        record_inputs(job, "", {"video": job["params"]["video"], "sound": job["params"].get("sound"), "seconds": job["params"]["seconds"],
                                "sent": [silent.suffix, speech.suffix]})
        raw = VIDEO_DIR / f".comfy_{job['id'][:6]}.mp4"
        raw.write_bytes(silent.read_bytes())
        return raw, 0, 0
    return lipsync.run_lipsync(job, render)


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
