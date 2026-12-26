"""The mix: a Film's sound laid in layers under its joined picture, each layer kept as its own file (a stem).

Effects are what each Shot's own action sounds like, one clip per Shot, placed where that Shot plays. Ambience is the
place's own sound, one bed per scene, so it does not change at each cut inside the scene. Later layers (music, dialogue)
join the same mix. The levels follow common practice for the web: the bed sits under the effects, and the whole is set
to about -16 LUFS with peaks under -1.5 dB, so a Film is as loud as other video a browser plays. The loudness is
measured first and then set by one fixed gain with a limiter on the peaks: a single normalising pass left a short Film
with sharp effects about 5 dB too quiet.
"""
import re
import subprocess
from pathlib import Path

from . import media

TARGET = -16.0  # LUFS, the whole mix
LIMIT = 0.77  # the limiter's ceiling as a sample value (about -2.3 dB): encoding adds a little, and true peaks stay under -1.5 dB
LIMITER = f"alimiter=limit={LIMIT}:level=false"
PASSES = 4  # at most this many measurements of one mix
MAX_GAIN = 24.0  # dB: a near-silent mix is not raised into noise
AMBIENCE_LEVEL = 0.5  # the bed, against effects at 1
EDGE = 0.04  # seconds: each effects clip fades in and out this long, so a cut between two Shots does not click


def _track(first, files, label, fade):
    """The filter chains that make one layer from clips in order: each clip's sound, as long as its own picture (padded
    with silence or cut), then all of them end to end. first: the ffmpeg input index of the first clip."""
    chains, pads = [], []
    for i, f in enumerate(files):
        dur, has_audio = media.media_info(f)
        src = f"[{first + i}:a:0]" if has_audio else f"anullsrc=r=48000:cl=stereo,atrim=duration={dur:.6f},"
        fades = f",afade=t=in:d={EDGE},afade=t=out:st={max(0.0, dur - EDGE):.6f}:d={EDGE}" if fade and dur > 4 * EDGE else ""
        chains.append(f"{src}aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,"
                      f"atrim=duration={dur:.6f},asetpts=PTS-STARTPTS{fades}[{label}{i}]")
        pads.append(f"[{label}{i}]")
    chains.append("".join(pads) + f"concat=n={len(files)}:v=0:a=1[{label}]")
    return chains


def _loudness(inputs, chains, others):
    """The loudness in LUFS of the [mix] these chains make, or None when it cannot be measured (silence).
    others: the chains' other outputs, which ffmpeg wants sent somewhere too."""
    done = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *inputs, "-filter_complex", ";".join(chains),
                           "-map", "[mix]", *[x for pad in others for x in ("-map", pad)], "-f", "null", "-"],
                          capture_output=True, text=True)
    found = re.search(r'"input_i"\s*:\s*"(-?[0-9.]+)"', done.stderr)
    return float(found.group(1)) if found else None


def _gain(inputs, chains, premix, others):
    """The gain in dB that brings the limited mix to TARGET. The limiter takes some loudness back when it holds the
    peaks, so the gain is corrected by what comes out, a few times; 0 when the mix cannot be measured."""
    gain = 0.0
    for _ in range(PASSES):
        got = _loudness(inputs, chains + [f"{premix},volume={gain:.2f}dB,{LIMITER},loudnorm=print_format=json[mix]"], others)
        if got is None or abs(TARGET - got) < 0.5:
            break
        gain = max(-MAX_GAIN, min(MAX_GAIN, gain + TARGET - got))
    return gain


def layer(video, layers, out):
    """Put the layers under the picture of video (kept as it is) and write out; returns the stems written beside it:
    {"effects": path, "ambience": path}. layers: {"fx": [a clip per Shot, in order], "ambience": [a clip per part of the
    Film, in order]}; each clip is a video file whose sound is that layer for as long as its picture lasts."""
    video, out = Path(video), Path(out)
    fx, amb = list(layers.get("fx") or []), list(layers.get("ambience") or [])
    if not fx and not amb:
        raise RuntimeError("There is no sound to mix.")
    inputs, chains, mixed, stems = ["-i", str(video)], [], [], {}
    n = 1
    for name, files, fade, level in (("effects", fx, True, 1.0), ("ambience", amb, False, AMBIENCE_LEVEL)):
        if not files:
            continue
        for f in files:
            inputs += ["-i", str(f)]
        key = name[:3]
        chains += _track(n, files, key, fade)
        chains.append(f"[{key}]asplit=2[{key}m][{key}s]")
        chains.append(f"[{key}m]volume={level}[{key}v]")
        mixed.append(f"[{key}v]")
        stems[name] = (f"[{key}s]", out.with_name(f"{out.stem}.{name}.wav"))
        n += len(files)
    premix = "".join(mixed) + (f"amix=inputs={len(mixed)}:normalize=0" if len(mixed) > 1 else "anull")
    gain = _gain(inputs, chains, premix, [pad for pad, path in stems.values()])
    chains.append(f"{premix},volume={gain:.2f}dB,{LIMITER},aresample=48000[mix]")
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(chains),
           "-map", "0:v:0", "-map", "[mix]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
    for pad, path in stems.values():
        cmd += ["-map", pad, "-c:a", "pcm_s16le", str(path)]
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode != 0 or not out.exists():
        raise RuntimeError(f"Mixing the Film's sound failed (exit {done.returncode}).\n{done.stderr[-800:]}")
    return {name: str(path) for name, (pad, path) in stems.items()}
