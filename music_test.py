"""Tests of music for a video (studio/music.py): what a request may ask and what is refused, the graph ComfyUI would be
given, and one Job run end to end with test mode's stand-in in place of the model (the saving of the clip is the real
ffmpeg step). A test-mode server of its own for the routes, and test mode in this Python for the graph: nothing real
is read or rendered.

Run on its own: uv run python music_test.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import animate_test as at  # noqa: E402 (its test server, uploads and probes)
import checks  # noqa: E402
from checks import check  # noqa: E402

at.PORT = 8776


def run():
    r = []
    state = Path(tempfile.mkdtemp(prefix="backlot-music-"))
    _, dance, quiet = at.made(state)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:r=16:d=2", "-pix_fmt", "yuv420p", str(state / "short.mp4")], check=True)
    proc = at.serve(state)
    try:
        vid = at.call("POST", "/api/kernel/upload", files=("dance.mp4", dance))[1]
        silent = at.call("POST", "/api/kernel/upload", files=("quiet.mp4", quiet))[1]
        short = at.call("POST", "/api/kernel/upload", files=("short.mp4", (state / "short.mp4").read_bytes()))[1]
        ask = {"video": silent["id"], "prompt": "slow, sultry, deep bass, soft electric piano"}
        refused = lambda **over: at.call("POST", "/api/kernel/music", dict(ask, **over))[1].get("detail", "")
        r.append(check("music: the words and the video are both needed, and the video is named by what made it",
                       "Prompt is empty" in refused(prompt=" ") and refused(video="") == "The video is missing."
                       and "A path on this Mac is not taken here" in refused(video="/tmp/x.mp4") and refused(video="upload:nothere.mp4") == "The video was not found."))
        r.append(check("music: the tempo, the beats to a bar and the key are held to what the Model was taught",
                       "40 to 200" in refused(bpm=20) and "one of 2, 3, 4, 6" in refused(bar="5") and '"E minor"' in refused(key="H minor")
                       and "3 to 240 seconds" in refused(video=short["id"])))
        r.append(check("music: another App's upload is as if it were not there",
                       at.call("POST", "/api/kernel/music", ask, app="other")[1].get("detail") == "The video was not found."))
        s, job = at.call("POST", "/api/kernel/music", dict(ask, bpm=70, bar="4", key="A minor", note={"for": "a test"}))
        p = job.get("params", {})
        r.append(check("music: a request is queued as a Job of its own kind, as long as the video, with the video kept as a name",
                       s == 200 and job["type"] == "music" and p == {"prompt": ask["prompt"], "video": silent["id"], "bpm": 70, "bar": "4", "key": "A minor", "seconds": 3.0}
                       and job["note"] == {"for": "a test"}, str(job)))
        line = at.call("GET", "/api/kernel/queue", app="other")[1]["line"]
        r.append(check("music: the Queue calls it music for a video to another App, and says nothing more",
                       all(x["what"] == "music for a video" for x in line if x["id"] == job["id"]) and "sultry" not in str(line), str(line)))
        end = at.done(job["id"])
        got = end.get("runner_inputs", {}).get("music", {})
        r.append(check("music: the runner is given the words and the numbers", end["status"] == "done" and got.get("bpm") == 70 and got.get("key") == "A minor"
                       and "pos" in got.get("graph", []), str(end.get("error") or got)))
        clip = next(iter(state.rglob(end["result"]["file"])), None) if end.get("result") else None
        v, has_sound = at.probe(clip) if clip else ({}, False)
        was = at.probe(state / "quiet.mp4")[0]
        r.append(check("music: the clip has the video's own picture, every frame of it, and now a sound track",
                       v.get("nb_read_frames") == was.get("nb_read_frames") and (v.get("width"), v.get("height")) == (was.get("width"), was.get("height")) and has_sound, str(v)))
        left = [f.name for f in state.rglob(".music_*")]
        r.append(check("music: the track is removed once the clip is saved, and the video it was made for is unchanged",
                       left == [] and not at.probe(next(iter(state.rglob(silent["id"].split(":")[1]))))[1], str(left)))
        over = at.done(at.call("POST", "/api/kernel/music", dict(ask, video=vid["id"]))[1]["id"])
        from_job = at.call("POST", "/api/kernel/music", dict(ask, video=f"job:{job['id']}"))
        r.append(check("music: a video that had sound, or one a Job made, is taken too", over["status"] == "done" and from_job[0] == 200
                       and at.done(from_job[1]["id"])["status"] == "done", str((over.get("error"), from_job[1]))))
        opts = at.call("GET", "/api/kernel/options")[1].get("music", {})
        r.append(check("music: the options say whether it is installed and what may be asked",
                       opts.get("installed") is True and opts.get("bpm") == [40, 200] and opts.get("bars") == ["2", "3", "4", "6"] and "E minor" in opts.get("keys", [])
                       and opts.get("seconds") == [3, 240], str(opts)))
    finally:
        proc.terminate()
        proc.wait()

    checks.own_state()
    from model_files import BUCKET_ALWAYS, FILES  # noqa: E402
    from setup import sources  # noqa: E402
    from studio import kinds, music, places  # noqa: E402
    from studio import kernel  # noqa: E402,F401 (adds the Kernel's kinds)

    g = music.music_graph({"prompt": "slow, sultry", "bpm": 70, "bar": "4", "key": "A minor", "seconds": 20.5}, 7)
    w = g["pos"]["inputs"]
    r.append(check("music: the graph gives the words, the tempo, the bar, the key and the length to the Model's own text node, and asks for no singing",
                   g["pos"]["class_type"] == "TextEncodeAceStepAudio1.5" and w["tags"].startswith("instrumental, no vocals, slow, sultry") and w["lyrics"] == ""
                   and (w["bpm"], w["timesignature"], w["keyscale"], w["duration"]) == (70, "4", "A minor", 20.5) and g["empty"]["inputs"]["seconds"] == 20.5, str(w)))
    r.append(check("music: one file holds the Model, and eight steps without guidance make the track, saved as sound",
                   g["ckpt"]["inputs"]["ckpt_name"] == FILES["music"][0][1] and (g["k"]["inputs"]["steps"], g["k"]["inputs"]["cfg"]) == (8, 1.0)
                   and g["k"]["inputs"]["model"] == ["shift", 0] and g["neg"]["class_type"] == "ConditioningZeroOut" and g["save"]["class_type"] == "SaveAudioMP3"))
    rel = f"checkpoints/{FILES['music'][0][1]}"
    r.append(check("music: it may run on the rented machine, and setup fetches its file into the bucket whether or not this Mac has it",
                   places.far_work("music", {}) and "music" in BUCKET_ALWAYS and rel in sources.SOURCES and rel in sources.wanted(Path(tempfile.mkdtemp()))
                   and kinds.get("music")["adults_only"] is None))
    r.append(check("music: a longer video is expected to take longer", music.guess({"seconds": 120}) > music.guess({"seconds": 10}) > 0))
    return r


if __name__ == "__main__":
    checks.main(run)
