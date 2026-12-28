"""Music: a finished video given a track of instrumental music made for it (ACE-Step 1.5, through Backlot's own
headless ComfyUI). The result is a new clip with the same picture, frame for frame; the video it was made from is not
changed.

The music is made from words (its style, as a few tags) and from numbers the request gives: beats a minute, beats to a
bar and the key. The video Model cannot hear and this Model cannot see, so nothing follows the picture by itself: a
video is cut to music by choosing the tempo so that a Shot lasts a whole number of bars (a Shot of 3.43 seconds is one
bar of four at 70 beats a minute). The track is exactly as long as the video, fades in quickly and fades out at the end.

It is always instrumental: no lyrics are given, and "instrumental" leads the tags, because sung words in a made-up voice
are the first thing that gives such a track away. A commercial recording can be laid under a video with ffmpeg but
cannot be posted; a track made here can.

Add sound (sound.py, MMAudio) is the other half: it makes what the picture shows (a room, footsteps) and is told to
leave music out. The two do not mix here; a video given music loses the sound it had.

The graph is ComfyUI's own example for the Model (eight steps, no guidance, shift 3), with the one file that holds
all of it in place of the separate ones. First real runs (2026-12-28, a 48 GB M5 Pro): three tracks for a 20.6 second
video at 70 beats a minute, about 40 seconds each with the Model already loaded. Two of the three kept the tempo (their
beats within 12 and 41 thousandths of a second of the grid) and one ran at another, so ask for two or three and measure
them. The first beat does not fall at the start of the track (0.36 and 0.41 seconds in): whoever cuts a video to it
moves the track so a beat lands on the first cut.
"""
import subprocess

from model_files import MUSIC_FILES

from . import comfy, media, models, pictures
from .errors import Refused
from .jobs import app_of, update
from .presets import PROMPT_MAX
from .settings import VIDEO_DIR

KEY = "music"  # its file in model storage (model_files.FILES) and what the queue compares
NAME = "ACE-Step 1.5"
MAX_SECONDS = 240
BPM = (40, 200)
BARS = ("2", "3", "4", "6")  # beats to a bar the Model was taught
KEYS = tuple(f"{root} {kind}" for kind in ("major", "minor") for root in ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"))
STEPS = 8


def guess(p):
    """A starting guess in seconds, until this Mac has finished some: loading, then the track. Finished runs correct
    it (learns)."""
    return 60 + 1.5 * float(p.get("seconds") or 30)


def unavailable():
    """Why music cannot be asked for here, in a few words, or None when it can."""
    return None if models.here(KEY) else models.needs_said(KEY)


def music_params(r):
    """Check a music request and build its Job's settings. The video is named by what made it (pictures.py) and stays
    a name in the Job; the words are used as written."""
    prompt = (r.get("prompt") or "").strip()
    if not prompt:
        raise Refused(400, "Prompt is empty: say what the music is like in a few words (slow, sultry, deep bass, soft keys).")
    if len(prompt) > PROMPT_MAX:
        raise Refused(400, "That description is too long.")
    if not pictures.is_name(r.get("video")):
        raise Refused(400, pictures.HOW.replace("a picture", "a video").replace("one you uploaded", "a video you uploaded")
                      if r.get("video") else "The video is missing.")
    video = pictures.find_video(r["video"])
    if not video:
        raise Refused(400, "The video was not found.")
    try:
        bpm = int(r.get("bpm") or 90)
    except (TypeError, ValueError):
        raise Refused(400, "Beats a minute is a number.")
    if not BPM[0] <= bpm <= BPM[1]:
        raise Refused(400, f"Beats a minute is {BPM[0]} to {BPM[1]}.")
    bar, key = str(r.get("bar") or "4"), r.get("key") or "E minor"
    if bar not in BARS:
        raise Refused(400, f"Beats to a bar is one of {', '.join(BARS)}.")
    if key not in KEYS:
        raise Refused(400, 'The key is a note and "major" or "minor", such as "E minor" or "Bb major".')
    try:
        length = media.media_info(video)[0]
    except (subprocess.CalledProcessError, ValueError):
        raise Refused(400, "The video cannot be read.")
    if not 3 <= length <= MAX_SECONDS + 0.05:
        raise Refused(400, f"Music is made for a video 3 to {MAX_SECONDS} seconds long; this one is {length:.1f} s.")
    return {"prompt": prompt, "video": r["video"], "bpm": bpm, "bar": bar, "key": key, "seconds": round(length, 3),
            **({"place": r["place"]} if r.get("place") else {})}


def music_graph(p, seed, prefix="music/studio"):
    """The graph ComfyUI is given: the words and the numbers to the Model's own text node, eight steps, an MP3 out."""
    f = MUSIC_FILES["model"][1]
    words = {"clip": ["ckpt", 1], "tags": "instrumental, no vocals, " + p["prompt"], "lyrics": "", "seed": seed, "bpm": p["bpm"],
             "duration": float(p["seconds"]), "timesignature": p["bar"], "language": "en", "keyscale": p["key"],
             "generate_audio_codes": True, "cfg_scale": 2.0, "temperature": 0.85, "top_p": 0.9, "top_k": 0, "min_p": 0.0}
    return {
        "ckpt": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": f}},
        "shift": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["ckpt", 0], "shift": 3.0}},
        "pos": {"class_type": "TextEncodeAceStepAudio1.5", "inputs": words},
        "neg": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["pos", 0]}},
        "empty": {"class_type": "EmptyAceStep1.5LatentAudio", "inputs": {"seconds": float(p["seconds"]), "batch_size": 1}},
        "k": {"class_type": "KSampler", "inputs": {"model": ["shift", 0], "seed": seed, "steps": STEPS, "cfg": 1.0, "sampler_name": "euler",
                                                   "scheduler": "simple", "positive": ["pos", 0], "negative": ["neg", 0],
                                                   "latent_image": ["empty", 0], "denoise": 1.0}},
        "dec": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["k", 0], "vae": ["ckpt", 2]}},
        "save": {"class_type": "SaveAudioMP3", "inputs": {"audio": ["dec", 0], "filename_prefix": prefix, "quality": "V0"}},
    }


def finish(job, p, track, video):
    """The video with the track as its sound, under a name of Backlot's own: the picture copied as it is, the music cut
    to the video's length with a quick fade in and a fade out over the last two seconds (a shorter one on a short clip)."""
    name, seconds = media.stamped("studio", job, "mp4"), float(p["seconds"])
    out = min(2.0, seconds / 4)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(track), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                    "-af", f"apad=whole_dur={seconds:.3f},afade=t=in:d=0.3,afade=t=out:st={seconds - out:.3f}:d={out:.3f}",
                    "-c:a", "aac", "-b:a", "192k", "-t", f"{seconds:.3f}", "-movflags", "+faststart", str(VIDEO_DIR / name)], check=True)
    return name


def render(job, p):
    """The real run: the graph runs in ComfyUI and the track comes back, beside the videos, for the caller to remove."""
    comfy.ensure(job)
    comfy.make_room(KEY)

    def progress(node, value, top):
        if node == "k":
            update(job["id"], progress=0.9 * value / top, stage=f"Making the music, step {value}/{top}")

    return comfy.save(comfy.run(job, music_graph(p, job["seed"], f"music/studio_{job['id'][:6]}"), progress),
                      VIDEO_DIR / f".music_{job['id'][:6]}.mp3")


def run_music(job, render=render):
    """Run one music Job. render: what makes the track (the real run, or test mode's stand-in: runners.py)."""
    p, app = job["params"], app_of(job)
    video = pictures.find_video(p["video"], app)
    if not video:
        raise RuntimeError(f"The video this was to be made for is no longer there: {p['video']}")
    update(job["id"], stage="Loading the music Model")
    track = None
    try:
        track = render(job, p)
        update(job["id"], stage="Saving")
        name = finish(job, p, track, video)
    finally:
        if track:
            track.unlink(missing_ok=True)
    update(job["id"], progress=1.0, stage="Saved")
    return media.video_result(name)
