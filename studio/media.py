"""Image and video files: the result a runner returns, output names, reading sizes and lengths, the Trash."""
import json
import re
import subprocess
import time
from pathlib import Path

from .errors import Refused
from .settings import IMAGE_DIR, TEST_MODE

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")  # what can be uploaded and used as a reference
VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm")  # a video of movement for a motion transfer (animate.py)


def image_result(name):
    return {"kind": "image", "file": name, "url": f"/files/images/{name}"}


def video_result(name):
    return {"kind": "video", "file": name, "url": f"/files/videos/{name}"}


# A stretch counts as frozen when the picture changes by less than FREEZE_NOISE (mean difference between frames, 0 to 1)
# for at least FREEZE_SECONDS. Measured on nine real renders: none has such a stretch even at 0.01, and good ones only
# start to count at 0.02, so 0.005 flags a picture that has stopped without flagging slow motion.
FREEZE_NOISE = 0.005
FREEZE_SECONDS = 1.5


def freeze_check(video):
    """Where a finished video stands still: {"longest", "total"} in seconds over its frozen stretches (0 and 0 when it
    keeps moving), or None when ffmpeg could not read it. A note for the Creator; it never fails a Job."""
    try:
        log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-an",
                              "-vf", f"freezedetect=n={FREEZE_NOISE}:d={FREEZE_SECONDS}", "-f", "null", "-"],
                             capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return None
    if log.returncode != 0:
        return None
    starts = [float(x) for x in re.findall(r"freeze_start: ([0-9.]+)", log.stderr)]
    ends = [float(x) for x in re.findall(r"freeze_end: ([0-9.]+)", log.stderr)]
    if len(starts) > len(ends):  # frozen to the last frame: ffmpeg reports the start only, so the video's length ends it
        d = re.search(r"Duration: (\d+):(\d+):([0-9.]+)", log.stderr)
        if not d:
            return None
        ends.append(int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3)))
    spans = [e - s for s, e in zip(starts, ends)]
    return {"longest": round(max(spans, default=0.0), 1), "total": round(sum(spans), 1)}


_memory = {"at": 0.0, "value": None}


def memory_tight():
    """{"swap_gb"} when this Mac is short of memory (macOS reports memory pressure, or 8 GB or more is in swap), else
    None. A large model loaded into a full Mac runs many times slower. Read at most every 10 seconds; None in test mode."""
    if TEST_MODE:
        return None
    if time.time() - _memory["at"] > 10:
        try:
            out = subprocess.run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level", "vm.swapusage"],
                                 capture_output=True, text=True, timeout=5).stdout
            level = int(out.split()[0])
            swap = float(re.search(r"used = ([\d.]+)M", out).group(1)) / 1024
            _memory["value"] = {"swap_gb": round(swap, 1)} if level >= 2 or swap >= 8 else None
        except Exception:  # noqa: BLE001 - a notice only: never fail the job list over it
            _memory["value"] = None
        _memory["at"] = time.time()
    return _memory["value"]


def stamped(prefix, job, ext):
    """An output name with the time and the job: prefix_YYYYmmdd_HHMMSS_<job id start>.ext"""
    return f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{job['id'][:6]}.{ext}"


def file_in(path, *folders):
    """The resolved path when it is an existing file directly inside one of folders, else None."""
    f = Path(path).resolve()
    if f.parent not in [d.resolve() for d in folders] or not f.is_file():
        return None
    return f


def image_size(path):
    """(width, height) of an image file, via macOS sips."""
    out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)], capture_output=True, text=True).stdout
    w = re.search(r"pixelWidth: (\d+)", out)
    h = re.search(r"pixelHeight: (\d+)", out)
    if not (w and h):
        raise RuntimeError(f"Could not read the size of {Path(path).name}.")
    return int(w.group(1)), int(h.group(1))


def probe(path, entries):
    """ffprobe's JSON for the given -show_entries."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", entries, "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def media_info(path):
    """Duration of the video stream (format duration as a fallback) and whether the file has sound."""
    data = probe(path, "format=duration:stream=codec_type,duration")
    streams = data.get("streams", [])
    v = next((x for x in streams if x.get("codec_type") == "video"), {})
    dur = float(v.get("duration") or data.get("format", {}).get("duration") or 0)
    return dur, any(x.get("codec_type") == "audio" for x in streams)


def last_frame(video, job):
    """Save the last frame of a video as a PNG in the images folder: {"file", "url"} like a Director final frame."""
    name = stamped("lastframe", job, "png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.5", "-i", str(video), "-update", "1",
                    str(IMAGE_DIR / name)], check=True)
    return {"file": name, "url": f"/files/images/{name}"}


def move_to_trash(path: Path):
    """Move a file to the macOS Trash (recoverable), not a permanent delete. Test mode uses standins.move_to_trash."""
    if path.exists():
        script = f'tell application "Finder" to delete (POSIX file "{path}" as alias)'
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if r.returncode != 0:
            raise Refused(500, f"Could not move {path.name} to the Trash: {r.stderr.strip()}")
