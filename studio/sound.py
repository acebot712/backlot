"""Add sound: a finished video given a soundtrack made from its own picture (MMAudio). The result is a new Generation
with the same picture, frame for frame; the source is unchanged. It is for clips from a Model with no sound (Wan 2.2,
DaSiWa), and on a clip that has sound the new track takes its place in the copy.

MMAudio hears what the picture shows: footsteps, rain, an engine, a room. It does not make speech that can be
understood, and it sometimes adds music unasked, so "music, speech, voice" is always in what it is told to leave out.
"""
import os
import re
import subprocess
import threading
import time

from . import media, models
from .errors import Refused
from .comfy import free_mac as comfy_free
from .jobs import check_cancel, current, enqueue, jobs, on_ended, update
from .ltx import watch_for_stall
from .presets import PROMPT_MAX
from .settings import SOUND_DIR, SOUND_MODEL, SOUNDTRACK, VIDEO_DIR

SOUND_FROM = ("video", "director", "extend", "assemble")  # one clip, or a joined Film or Scene film short enough
SOUND_MAX = 30  # seconds: MMAudio learned from 8 s clips and drifts far past that (soundtrack.py MAX_SECONDS)
SOUND_SLACK = 1  # a joined 30 s Film runs a few frames over; the last moment of a video this much longer stays silent
LEAVE_OUT = "music, speech, voice"
STEP_RE = re.compile(r"^step (\d+)/(\d+)")
STAGE_RE = re.compile(r"^\[([^\]]+)\] \.\.\.")


def cannot_add_sound(src):
    """Why this Generation cannot be given sound, as one sentence, or None when it can. (Whether MMAudio is on this Mac
    is the queue's question: models.require.)"""
    if not src or src["type"] not in SOUND_FROM or src["status"] != "done" or not src.get("result"):
        return "Only finished videos can be given sound."
    path = VIDEO_DIR / src["result"]["file"]
    if not path.is_file():
        return "The video file for this Generation is missing."
    try:
        seconds = media.media_info(path)[0]
    except subprocess.CalledProcessError:
        return "The video file for this Generation cannot be read."
    if seconds > SOUND_MAX + SOUND_SLACK:
        return f"This video is {round(seconds)} s long. Sound can be made for clips up to {SOUND_MAX} s."
    return None


def unavailable(src):
    """Why "Add sound" is not offered for this Generation, in a few words or a sentence, or None when it is."""
    return (None if models.here("mmaudio") else models.needs_said("mmaudio")) or cannot_add_sound(src)


def sound_params(job_id, prompt, said=None):
    """Check an Add sound request against its source and build the new job's params. The words are used as written.
    said: the words as whoever asked first wrote them, kept as the Job's "description", when prompt is those words made
    ready for the Model."""
    src = jobs.get(job_id)
    if cannot_add_sound(src):
        raise Refused(400, cannot_add_sound(src))
    desc = prompt.strip()
    if len(desc) > PROMPT_MAX:
        raise Refused(400, "That description is too long.")
    path, sp = VIDEO_DIR / src["result"]["file"], src["params"]
    return {"prompt": desc, "description": desc if said is None else said.strip(), "sound_of": job_id, "sound_source": str(path),
            "seconds": round(media.media_info(path)[0], 2), "size": sp.get("size", "16:9"), "res": sp.get("res") or "720p",
            "fps": models.facts(src)["fps"]}


def with_sound(video, sound, out):
    """The video's picture, untouched, with this sound as its only track. The sound is made a little shorter than the
    picture (MMAudio works in eighths of a second), so it is padded with silence to the picture's length: cutting the
    file at the end of the sound would drop the last frames."""
    seconds = media.media_info(video)[0]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(sound), "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "copy", "-af", f"apad=whole_dur={seconds:.3f}", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", str(out)], check=True)


def run_sound(job):
    """Make the sound with MMAudio in its own Python (soundtrack.py), then put it under a copy of the picture."""
    p = job["params"]
    comfy_free()  # give MMAudio the memory ComfyUI was holding
    name = media.stamped("studio", job, "mp4")
    out, wav, log_path = VIDEO_DIR / name, VIDEO_DIR / (name + ".wav"), VIDEO_DIR / (name + ".log")
    cmd = [str(SOUND_DIR / ".venv" / "bin" / "python"), str(SOUNDTRACK), "--video", p["sound_source"], "--out", str(wav),
           "--weights", str(SOUND_MODEL), "--prompt", p["prompt"], "--negative", LEAVE_OUT, "--seed", str(job["seed"])]
    env = dict(os.environ, HF_HOME=str(SOUND_MODEL / "hf"), HF_HUB_OFFLINE="1")
    proc = subprocess.Popen(cmd, cwd=SOUND_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    current["proc"] = proc
    stage = "Starting"
    heard, done = [time.monotonic()], threading.Event()
    watcher, stalled = watch_for_stall(proc, heard, done)
    with open(log_path, "wb") as log:
        for raw in proc.stdout:
            heard[0] = time.monotonic()
            log.write(raw)
            line = raw.decode(errors="replace").strip()
            sm, m = STAGE_RE.match(line), STEP_RE.match(line)
            if sm:
                stage = sm.group(1)
                update(job["id"], stage=stage)
            elif m:  # loading and watching the clip are about the first third, the steps the rest
                a, b = int(m.group(1)), int(m.group(2))
                update(job["id"], progress=0.35 + 0.6 * a / b, stage=f"Making the sound, step {a}/{b}")
    done.set()
    watcher.join()
    code = proc.wait()
    current["proc"] = None
    check_cancel(job)
    if stalled[0]:
        raise RuntimeError(f"The sound stopped making progress (last stage: {stage}), so it was stopped. Try again. Log: {log_path}")
    if code != 0 or not wav.exists():
        raise RuntimeError(f"Making the sound failed (exit {code}). Log: {log_path}\n{log_path.read_text(errors='replace')[-600:]}")
    update(job["id"], progress=0.97, stage="Putting the sound under the picture")
    with_sound(p["sound_source"], wav, out)
    wav.unlink()
    return media.video_result(name)


@on_ended
def clip_ended(job):
    """A video asked for with sound (its "sound" setting) from a Model that makes silent clips: once it is done, Add
    sound is queued for it, for the same App. A clip that cannot be given sound (too long, MMAudio not on this Mac) is
    left as it is, silent. Whatever asked for the clip decides by that setting alone: a Film, which makes its own
    sound for the joined film, asks for none on its clips."""
    p = job["params"]
    if job["type"] != "video" or job["status"] != "done" or not p.get("sound"):
        return
    if models.can("video", p.get("model"))["sound"] or unavailable(job):
        return
    enqueue("sound", sound_params(job["id"], ""), -1)
