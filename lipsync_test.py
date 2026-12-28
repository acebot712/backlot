"""Tests of lip sync (studio/lipsync.py): what a request may ask and what is refused, that it runs in the rented
machine's lane and nowhere else, what the machine is sent and what comes back (the real ffmpeg steps, with a stand-in
for the model), and how a script of Backlot's own is run on a machine and followed (places.Machine.script, against a
shell on this Mac). The rented machine is the stand-in of places_test.py: nothing is rented and no model is loaded.

Test mode in this Python (a state folder of its own); the real ComfyUI is never started or called.

Run on its own: uv run python lipsync_test.py
"""
import io
import json
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import comfy_test  # noqa: F401 (its Fake ComfyUI; importing it sets this test's own state folder first)
import checks
from checks import check
from comfy_test import Fake
from places_test import Stand

import comfyui
from model_files import FILES, RENTED_ONLY
from setup import sources
from studio import comfy, jobs, kinds, lipsync, models, pictures, places, standins
from studio import kernel  # noqa: F401 (adds the Kernel's kinds and tells the queue which lane a Job is in)
from studio.errors import Refused


def refusal(do):
    try:
        do()
    except Refused as e:
        return str(e.detail)
    return ""


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=codec_type,width,height,nb_read_frames,r_frame_rate,sample_rate,channels",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    streams = json.loads(out)["streams"]
    return next((s for s in streams if s["codec_type"] == "video"), {}), next((s for s in streams if s["codec_type"] == "audio"), {})


class Shell(Stand):
    """A stand-in machine whose SSH is a shell on this Mac, with a sudo that only runs what it is given."""

    def __init__(self, fake, url, tools):
        super().__init__(fake, url)
        self.tools = tools

    def ssh(self, *words):
        return ["env", f"PATH={self.tools}:/usr/bin:/bin", "bash", "-c"]


def run():
    results, tmp = [], Path(tempfile.mkdtemp(prefix="backlot-lipsync-test-"))
    mac_fake, far_fake = Fake(), Fake()
    mac = comfyui.ComfyUI({"comfyui": tmp / "no", "comfyui_python": tmp / "no", "comfyui_port": 1, "models": tmp, "comfyui_url": mac_fake.start()},
                          tmp / "state", enabled=True)
    comfy.use(mac)
    models.use(models.everything)
    ff = ["ffmpeg", "-v", "error", "-y"]
    subprocess.run([*ff, "-f", "lavfi", "-i", "testsrc=s=320x576:r=16:d=3", "-f", "lavfi", "-i", "sine=f=440:d=3", "-pix_fmt", "yuv420p", "-shortest", str(tmp / "says.mp4")], check=True)
    subprocess.run([*ff, "-f", "lavfi", "-i", "testsrc=s=320x576:r=16:d=3", "-pix_fmt", "yuv420p", str(tmp / "quiet.mp4")], check=True)
    subprocess.run([*ff, "-f", "lavfi", "-i", "testsrc=s=320x576:r=16:d=1", "-f", "lavfi", "-i", "sine=f=220:d=1", "-pix_fmt", "yuv420p", "-shortest", str(tmp / "short.mp4")], check=True)
    says, quiet, short = (pictures.name_of(pictures.save_video(n, io.BytesIO((tmp / n).read_bytes()))) for n in ("says.mp4", "quiet.mp4", "short.mp4"))

    # ---- what may be asked
    places.use(None)
    results.append(check("lipsync: with no rented machine set up it cannot be asked for, and the options say why",
                         refusal(lambda: jobs.enqueue("lipsync", lipsync.lipsync_params({"video": says}), 1)) == places.ASKED_NOT_SET_UP
                         and not jobs.queue and "rented machine" in (lipsync.unavailable() or "")))
    stand = Stand(far_fake, far_fake.start())
    places.use(stand)
    ask = lambda **r: lipsync.lipsync_params(r)
    results.append(check("lipsync: it runs on the rented machine whether or not the request says so, and this Mac is refused",
                         ask(video=says)["place"] == "rented" and ask(video=says, place="rented")["place"] == "rented"
                         and refusal(lambda: ask(video=says, place="mac")) == lipsync.ONLY_RENTED and lipsync.unavailable() is None))
    results.append(check("lipsync: a video is named by what made it, and one that is not there is refused",
                         "A path on this Mac is not taken here" in refusal(lambda: ask(video="/tmp/x.mp4")) and refusal(lambda: ask()) == "The video is missing."
                         and refusal(lambda: ask(video="upload:nothere.mp4")) == "The video was not found."
                         and refusal(lambda: ask(video=says, sound="upload:nothere.mp4")) == "The video whose sound is the speech was not found."))
    results.append(check("lipsync: a silent video needs the video whose sound is the speech, and that one must have sound",
                         'Name the video whose sound is the speech as "sound"' in refusal(lambda: ask(video=quiet))
                         and "that video is silent" in refusal(lambda: ask(video=says, sound=quiet))
                         and ask(video=quiet, sound=says) == {"video": quiet, "sound": says, "seconds": 3.0, "place": "rented"}, str(ask(video=quiet, sound=says))))
    lane = lambda p: places.lane({"type": "lipsync", "params": p})
    results.append(check("lipsync: its Job is in the rented machine's lane though the switch is on this Mac, and takes no words for the adults-only rule to read",
                         places.switched() == "mac" and lane(ask(video=says)) == "rented" and kinds.get("lipsync")["adults_only"] is None
                         and kinds.get("lipsync")["words"] == "a lip sync"))
    results.append(check("lipsync: a longer clip is expected to take longer", lipsync.guess({"seconds": 47}) > lipsync.guess({"seconds": 5}) > 0))

    # ---- its files
    rels = {f"latentsync/{name}" for _, name in FILES["lipsync"]}
    results.append(check("lipsync: its two files are kept in the bucket only: setup fetches them there though this Mac has neither",
                         "lipsync" in RENTED_ONLY and rels <= set(sources.wanted(tmp / "nomodels")) and rels <= set(sources.SOURCES)
                         and {r for r, _ in sources.split(sorted(rels))[0]} == rels and not models.on_disk(tmp, "x", "y")("lipsync"), str(sources.wanted(tmp / "nomodels"))))
    stand.stock = lambda: {"latentsync": [name for _, name in FILES["lipsync"]]}
    places._state["has"] = stand.stock()
    results.append(check("lipsync: a Job has the machine brought both files",
                         set(places.needed({"type": "lipsync", "params": ask(video=says)})) == rels, str(places.needed({"type": "lipsync", "params": ask(video=says)}))))

    # ---- one run, with the stand-in for the model
    def go(params):
        job = {"id": f"{len(jobs.jobs):032x}", "app": jobs.asking.get(), "type": "lipsync", "params": params, "status": "running", "seed": 1, "progress": 0.0, "stage": ""}
        jobs.jobs[job["id"]] = job
        sent = {}

        def render(job, silent, speech):
            v, _ = probe(silent)
            _, a = probe(speech)
            sent.update(video=v, video_sound=probe(silent)[1], speech=a, speech_seconds=float(subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(speech)], capture_output=True, text=True).stdout))
            raw = lipsync.VIDEO_DIR / f".comfy_{job['id'][:6]}.mp4"  # as the model gives it back: 25 frames a second, some frames twice
            subprocess.run([*ff, "-i", str(silent), "-vf", "fps=25", "-pix_fmt", "yuv420p", str(raw)], check=True)
            return raw, 2, 75
        return lipsync.run_lipsync(job, render), sent, job

    result, sent, job = go(ask(video=quiet, sound=short))
    clip = lipsync.VIDEO_DIR / result["file"]
    v, a = probe(clip)
    results.append(check("lipsync: the machine is sent the video without sound and the speech as the model reads it, as long as the video",
                         sent["video"].get("nb_read_frames") == "48" and not sent["video_sound"] and sent["speech"].get("sample_rate") == "16000"
                         and sent["speech"].get("channels") == 1 and abs(sent["speech_seconds"] - 3.0) < 0.05, str(sent)))
    results.append(check("lipsync: the clip is back at the video's own frame rate with each of its frames once, and has the speech as its sound",
                         v.get("r_frame_rate") == "16/1" and v.get("nb_read_frames") == "48" and (v.get("width"), v.get("height")) == (320, 576) and bool(a), str((v, a))))
    results.append(check("lipsync: the result says how many frames had no face, and nothing sent or fetched is left behind",
                         result.get("no_face") == {"frames": 2, "of": 75} and job["progress"] == 1.0
                         and not [f.name for f in lipsync.VIDEO_DIR.iterdir() if f.name.startswith((".lipsync_", ".comfy_"))], str(result)))
    job2 = {"id": "f" * 32, "app": jobs.asking.get(), "type": "lipsync", "params": ask(video=says), "status": "running", "seed": 1, "progress": 0.0, "stage": ""}
    jobs.jobs[job2["id"]] = job2
    stood = standins.run_lipsync(job2)
    results.append(check("lipsync: test mode's stand-in runs the same preparing and saving", stood.get("kind") == "video" and (lipsync.VIDEO_DIR / stood["file"]).is_file()
                         and "no_face" not in stood))

    # ---- a script of Backlot's own on a machine
    tools = tmp / "tools"
    tools.mkdir()
    (tools / "sudo").write_text('#!/bin/bash\n[ "$1" = -n ] && shift\nexec "$@"\n')
    (tools / "sudo").chmod(0o755)
    shell = Shell(far_fake, far_fake.url if hasattr(far_fake, "url") else "http://127.0.0.1:1", tools)
    script = tmp / "says.sh"
    script.write_text('echo "STAGE Loading"\nprintf "Doing inference...:  50%%|x| 1/2\\rDoing inference...: 100%%|x| 2/2\\n"\necho "got $1 $2 as $(id -un)"\n')
    heard = []
    ok = shell.script(script, "a b", "c", on_line=heard.append)
    results.append(check("lipsync: a script is sent to the machine and run there, its words kept whole, and each line it prints is heard, a progress bar's steps too",
                         ok is True and heard[0] == "STAGE Loading" and [lipsync.STEP.search(h)[1] for h in heard if lipsync.STEP.search(h)] == ["1", "2"]
                         and heard[-1].startswith("got a b c as "), str(heard)))
    script.write_text('echo "starting"\necho "the lip-sync model is not on the machine: x" >&2\nexit 3\n')
    try:
        shell.script(script)
        said = ""
    except RuntimeError as e:
        said = str(e)
    results.append(check("lipsync: a script that fails says the last thing it said", said == "the rented machine said: the lip-sync model is not on the machine: x", said))
    script.write_text('echo "starting"\nsleep 30\necho "finished"\n')
    flag, t0 = threading.Event(), time.time()
    threading.Timer(1.0, flag.set).start()
    ended = shell.script(script, stopped=flag.is_set)
    results.append(check("lipsync: a cancelled Job ends the script within seconds and is not taken as a failure", ended is False and time.time() - t0 < 8, f"{time.time() - t0:.1f}s"))
    try:
        shell.script(script, timeout=1)
        said = ""
    except RuntimeError as e:
        said = str(e)
    results.append(check("lipsync: a script that never finishes is ended and said so", "did not finish in time" in said, said))
    places.use(None)
    return results


if __name__ == "__main__":
    checks.main(run)
