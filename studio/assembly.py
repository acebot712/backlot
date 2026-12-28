"""The join: clips made one video with ffmpeg, in order, with their sound. What the clips are (a Scene's Shots, a Film's)
is whoever asked's own business: it is given their files, a size and a frame rate, and optional layers of sound."""
import subprocess
from pathlib import Path

from . import media
from .jobs import communicate, update
from .presets import video_dims, video_fps
from .settings import VIDEO_DIR


def check_files(files):
    for f in files:
        if not Path(f).is_file():
            raise RuntimeError(f"A Shot's video is missing: {f}")


def run_assemble(job, x264_preset="medium"):
    """Concatenate the clips (params["files"]) in order with their sound, re-encoded to the size and frame rate asked for.

    Plain ffmpeg in real and test mode alike. Each Shot is letterboxed to the common size, and its sound is padded or trimmed
    to its picture (silence for a Shot without sound), so the result lasts exactly the sum of the Shots."""
    p = job["params"]
    W, H = video_dims(p)
    fps = video_fps(p)
    files = p["files"]
    check_files(files)
    update(job["id"], stage="Joining the Shots", progress=0.1)
    inputs, chains, pads, total, n = [], [], [], 0.0, 0  # n = ffmpeg input index
    cut = max(0.0, min(2.0, float(p.get("trim_tail") or 0)))  # seconds taken off the end of each clip: a clip slows to a stop
    # in its last moments, and a cut that lands on a still frame shows; cutting while something still moves does not
    fast = max(1.0, min(2.0, float(p.get("speed") or 1)))  # how much faster each clip plays: this video Model moves as if
    # in slow motion, and a clip played a quarter faster moves at the pace a person does. Its sound is sped up with it
    for i, f in enumerate(files):
        dur, has_audio = media.media_info(f)
        dur = max(1.0, dur - cut) if dur - cut >= 1.0 else dur
        total += dur / fast
        vi = ai = n
        inputs += ["-i", f]
        n += 1
        if not has_audio:  # silence as long as the picture, so the concat stays in step
            ai = n
            inputs += ["-f", "lavfi", "-t", f"{dur:.6f}", "-i", "anullsrc=r=48000:cl=stereo"]
            n += 1
        chains.append(f"[{vi}:v:0]trim=duration={dur:.6f},setpts=(PTS-STARTPTS)/{fast:.4f},scale={W}:{H}:force_original_aspect_ratio=decrease,"
                      f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[v{i}]")
        chains.append(f"[{ai}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,"
                      f"atrim=duration={dur:.6f},asetpts=PTS-STARTPTS,atempo={fast:.4f}[a{i}]")
        pads.append(f"[v{i}][a{i}]")
    graph = ";".join(chains) + ";" + "".join(pads) + f"concat=n={len(files)}:v=1:a=1[v][a]"
    name = media.stamped("join", job, "mp4")
    out = VIDEO_DIR / name
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", x264_preset, "-crf", "18", "-r", str(fps),
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, start_new_session=True)
    _, err = communicate(proc)
    if job.get("cancel"):
        out.unlink(missing_ok=True)
        raise RuntimeError("Cancelled")
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"Assembling the Scene failed (exit {proc.returncode}).\n{err[-800:]}")
    stems = {}
    if p.get("layers"):  # clips that are silent: the sound is mixed from layers, each kept beside the join as a stem
        from . import mix  # only a join with layers needs it
        update(job["id"], progress=0.9, stage="Mixing the sound")
        silent = out.with_name(out.stem + ".picture.mp4")
        out.rename(silent)
        try:
            stems = mix.layer(silent, p["layers"], out)
        finally:
            silent.unlink(missing_ok=True)
    update(job["id"], progress=1.0, stage="Assembled")
    return dict(media.video_result(name), seconds=round(total, 3), **({"stems": stems} if stems else {}))
