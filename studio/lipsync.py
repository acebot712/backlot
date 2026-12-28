"""Lip sync: redraw the mouth in a video so it matches speech (LatentSync 1.6, a program of its own on the rented
machine). The result is a new clip; the video it was made from is not changed.

Only the mouth area is drawn again, frame by frame, from the sound: the head, the body and everything else in the
picture are the video's own. It is for a clip whose picture and sound were made apart, such as a motion transfer given
another voice, where the mouth follows the video it was moved by and not the words now heard.

It runs on the rented machine only: the model needs a card this Mac does not have, and it is not a ComfyUI model, so
ComfyUI there is asked to unload what it holds and a script of Backlot's own is run beside it (setup/rented_lipsync.sh,
sent with each Job). The video and the sound go to the machine through ComfyUI's own upload and the result comes back
the same way as any clip, so nothing new is opened on the machine.

The model works at 25 frames a second whatever it is given. A clip at another rate is converted on the machine, and a
16 frames a second clip then has a third of its frames twice: the body stands still for those while the mouth is drawn
again a little differently, which shows as the mouth twitching by itself (seen on the first real run, 2026-12-28: 69
repeated frames in ten seconds). So the result is brought back to the video's own frame rate here, which leaves one
drawn mouth for each frame of the video.

First real runs (2026-12-28, one 47 second clip at 480x848, on a rented L4 set up by hand): 23 minutes, of which 8
were installing, about 18 seconds for each 16 frames. A frame in which no face is found keeps its own picture (8 of
1189 in that clip, where the head was turned away).
"""
import re
import subprocess

from . import comfy, media, models, pictures, places
from .errors import Refused
from .jobs import app_of, check_cancel, update
from .settings import APP_DIR, VIDEO_DIR

KEY = "lipsync"  # its files in model storage (model_files.FILES) and what the queue compares
NAME = "the lip-sync model"
SCRIPT = APP_DIR / "setup" / "rented_lipsync.sh"
MAX_SECONDS = 120  # a longer clip is made in parts by whoever asks; the model holds every frame in memory at once
RATE = 25  # the frames a second the model works at
BATCH = 16  # frames it draws at a time: its progress counts these
ONLY_RENTED = ("Lip sync runs on the rented machine only: this Mac does not have the card its model needs. "
               'Leave "place" out, or say "rented".')


def guess(p):
    """A starting guess in seconds on the rented machine: the model loading, then each batch of 16 frames. From the
    first run on a slower card than the one Backlot rents; finished runs correct it (learns)."""
    return 90 + 8 * (float(p.get("seconds") or 10) * RATE / BATCH)


def unavailable():
    """Why a lip sync cannot be asked for, in a few words, or None when it can."""
    if places.machine() is None:
        return "Needs a rented machine, not set up yet"
    with places.at(places.RENTED):
        return None if models.here(KEY) else f"Needs {NAME} in the rented machine's bucket"


def lipsync_params(r):
    """Check a lip sync request and build its Job's settings. The video, and the video whose sound is the speech when
    that is another one, are named by what made them (pictures.py) and stay names in the Job."""
    if r.get("place") not in (None, "", places.RENTED):
        raise Refused(400, ONLY_RENTED)
    for key, label in (("video", "The video"), ("sound", "The video whose sound is the speech")):
        if key == "sound" and not r.get(key):
            continue
        if not pictures.is_name(r.get(key)):
            raise Refused(400, pictures.HOW.replace("a picture", "a video").replace("one you uploaded", "a video you uploaded")
                          if r.get(key) else f"{label} is missing.")
        if not pictures.find_video(r[key]):
            raise Refused(400, f"{label} was not found.")
    try:
        length, own = media.media_info(pictures.find_video(r["video"]))
        heard = media.media_info(pictures.find_video(r["sound"])) if r.get("sound") else (length, own)
    except (subprocess.CalledProcessError, ValueError):
        raise Refused(400, "The video cannot be read.")
    if not heard[1]:
        raise Refused(400, "There is no sound to match the mouth to: " + ("that video is silent." if r.get("sound") else
                           'the video is silent. Name the video whose sound is the speech as "sound".'))
    if not 1 <= length <= MAX_SECONDS + 0.05:
        raise Refused(400, f"A lip sync is made of a video 1 to {MAX_SECONDS} seconds long; this one is {length:.1f} s.")
    return {"video": r["video"], **({"sound": r["sound"]} if r.get("sound") else {}), "seconds": round(length, 3),
            "place": places.RENTED}


def prepare(job, video, heard, seconds):
    """What the machine is sent: the video without sound, and the speech as the model reads it (one channel, 16 kHz),
    cut or padded to the video's length (the model plays the video backwards to fill sound that runs longer). Beside
    the videos, for the caller to remove."""
    silent, speech = VIDEO_DIR / f".lipsync_{job['id'][:6]}_in.mp4", VIDEO_DIR / f".lipsync_{job['id'][:6]}_in.wav"
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-an", "-c:v", "libx264", "-crf", "14",
                        "-pix_fmt", "yuv420p", str(silent)], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(heard), "-vn", "-af", f"apad=whole_dur={seconds:.3f}",
                        "-t", f"{seconds:.3f}", "-ar", "16000", "-ac", "1", str(speech)], check=True)
    except subprocess.CalledProcessError as e:
        silent.unlink(missing_ok=True)
        speech.unlink(missing_ok=True)
        raise RuntimeError("The video or its sound could not be read.") from e
    return silent, speech


def frame_rate(video):
    """The video's own frames a second, as ffmpeg writes it ("16/1")."""
    streams = media.probe(video, "stream=codec_type,r_frame_rate").get("streams", [])
    return next((s["r_frame_rate"] for s in streams if s.get("codec_type") == "video" and s.get("r_frame_rate", "0/0") != "0/0"), "25/1")


def finish(job, raw, video, heard, seconds):
    """The clip as the model made it, under a name of Backlot's own: at the video's own frame rate again (see the top
    of this file), with the speech it was matched to as its sound."""
    name = media.stamped("studio", job, "mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-i", str(heard), "-map", "0:v:0", "-map", "1:a:0",
                    "-vf", f"fps={frame_rate(video)}", "-c:v", "libx264", "-crf", "14", "-preset", "slow", "-pix_fmt", "yuv420p",
                    "-af", f"apad=whole_dur={seconds:.3f}", "-c:a", "aac", "-b:a", "192k", "-t", f"{seconds:.3f}",
                    "-movflags", "+faststart", str(VIDEO_DIR / name)], check=True)
    return name


STEP = re.compile(r"Doing inference.*?(\d+)/(\d+)")
NO_FACE = re.compile(r"NO_FACE_FRAMES count=(\d+) of (\d+)")


def render(job, silent, speech):
    """The real run: both files go to the rented machine, its ComfyUI lets go of what it holds, the script runs there,
    and the clip comes back. Returns (the clip beside the videos, how many frames had no face, of how many)."""
    comfy.ensure(job)  # the machine turned on and connected, the model's files brought to it (places.engine)
    far = comfy._engine()
    if not hasattr(far, "machine"):
        raise RuntimeError(ONLY_RENTED)
    comfy.make_room(KEY)
    comfy.free()  # always: the card is shared with ComfyUI, which would otherwise keep its last Model beside this one
    update(job["id"], stage="Uploading the video and the speech")
    names = comfy.upload(silent, timeout=900), comfy.upload(speech, timeout=300)
    out, seen = f"lipsync_{job['id'][:6]}.mp4", {"none": 0, "of": 0}

    def said(line):
        far.touch()
        if line.startswith("STAGE "):
            update(job["id"], stage=line[6:])
        elif m := STEP.search(line):
            update(job["id"], progress=0.9 * int(m[1]) / int(m[2]), stage=f"Drawing the mouth, part {m[1]}/{m[2]}")
        elif m := NO_FACE.search(line):
            seen.update(none=int(m[1]), of=int(m[2]))

    if not far.machine.script(SCRIPT, *names, out, on_line=said, stopped=lambda: bool(job.get("cancel"))):
        check_cancel(job)
    update(job["id"], stage="Fetching the clip")
    raw = comfy.save({"outputs": {"lipsync": {"videos": [{"filename": out, "subfolder": "", "type": "output"}]}}},
                     VIDEO_DIR / f".comfy_{job['id'][:6]}.mp4")
    return raw, seen["none"], seen["of"]


def run_lipsync(job, render=render):
    """Run one lip sync. render: what makes the clip from the prepared video and speech (the real run, or test mode's
    stand-in: runners.py)."""
    p, app = job["params"], app_of(job)
    video = pictures.find_video(p["video"], app)
    heard = pictures.find_video(p["sound"], app) if p.get("sound") else video
    if not video or not heard:
        raise RuntimeError(f"The video this was to be made from is no longer there: {p['video' if not video else 'sound']}")
    update(job["id"], stage="Preparing the video and the speech")
    silent, speech = prepare(job, video, heard, p["seconds"])
    raw = None
    try:
        raw, none, of = render(job, silent, speech)
        update(job["id"], stage="Saving")
        name = finish(job, raw, video, heard, p["seconds"])
    finally:
        for f in (silent, speech, raw):
            if f:
                f.unlink(missing_ok=True)
    update(job["id"], progress=1.0, stage="Saved")
    # frames in which no face was found keep the video's own mouth: said, so a clip full of them is not taken as done
    return dict(media.video_result(name), **({"no_face": {"frames": none, "of": of}} if none else {}))
