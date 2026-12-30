"""Tests of refine (studio/refine.py): what a request may ask, which frames go to the model and where they come back to,
the graphs ComfyUI would be given, and Jobs run end to end with test mode's stand-in in place of the two models, whole and
in parts. The frames program (refine_frames.py) is run on small made videos when ComfyUI's Python is on this Mac.

Run on its own: uv run python refine_test.py
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import animate_test as at  # noqa: E402 (its test server, uploads and probes)
import checks  # noqa: E402
from checks import check  # noqa: E402

at.PORT = 8778


def run():
    r = []
    state = Path(tempfile.mkdtemp(prefix="backlot-refine-"))
    _, dance, quiet = at.made(state)
    for name, src in (("fast", "testsrc=s=320x180:r=60:d=2"), ("wide", "testsrc=s=1920x1080:r=16:d=1")):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", src, "-pix_fmt", "yuv420p", str(state / f"{name}.mp4")], check=True)
    proc = at.serve(state)
    try:
        up = lambda name, data: at.call("POST", "/api/kernel/upload", files=(name, data))[1]["id"]
        vid, silent, fast, wide = up("dance.mp4", dance), up("quiet.mp4", quiet), up("fast.mp4", (state / "fast.mp4").read_bytes()), up("wide.mp4", (state / "wide.mp4").read_bytes())
        ask = lambda **over: at.call("POST", "/api/kernel/refine", dict({"video": vid}, **over))
        no = lambda **over: ask(**over)[1].get("detail", "")
        r.append(check("refine: the video is needed and is named by what made it", no(video="") == "The video is missing."
                       and "A path on this Mac is not taken here" in no(video="/tmp/x.mp4") and no(video="upload:nothere.mp4") == "The video was not found."))
        r.append(check("refine: something must be asked for, a smooth video is not smoothed again, and a large one is not enlarged",
                       "smooth, enlarge or both" in no(smooth=False, enlarge=False) and "nothing to smooth" in no(video=fast) and "at most 1440" in no(video=wide)))
        r.append(check("refine: a video is cut into no more parts than it has seconds", "Parts is 1 to 8" in no(parts=9) and "Parts is" in no(parts=0 - 1) and "a second long" in no(parts=8)))
        s, made = ask(note={"for": "a test"})
        end = at.done(made[0]["id"])
        clip = next(iter(state.rglob(end["result"]["file"])), None) if end.get("result") else None
        was, (v, heard) = at.probe(next(iter(state.rglob(vid.split(":")[1]))))[0], at.probe(clip) if clip else ({}, False)
        r.append(check("refine: one Job gives a clip twice the size with twice the frames, and the video's own sound",
                       s == 200 and len(made) == 1 and end["status"] == "done" and (int(v["width"]), int(v["height"])) == (2 * int(was["width"]), 2 * int(was["height"]))
                       and int(v["nb_read_frames"]) == 2 * int(was["nb_read_frames"]) and heard and end["note"] == {"for": "a test"}, str(end.get("error") or v)))
        r.append(check("refine: the result says which new frames were torn and held, and the frames a second", end.get("result", {}).get("held") == [1] and end["result"].get("fps") == 2 * made[0]["params"]["fps"], str(end.get("result"))))
        only = at.done(ask(video=silent, smooth=False)[1][0]["id"])
        o, o_heard = at.probe(next(iter(state.rglob(only["result"]["file"])))) if only.get("result") else ({}, True)
        r.append(check("refine: a silent video only enlarged keeps its frames and stays silent", only["status"] == "done" and not o_heard and "held" not in only["result"]
                       and o["nb_read_frames"] == at.probe(state / "quiet.mp4")[0]["nb_read_frames"], str(only.get("error") or o)))
        parts = ask(parts=2)[1]
        ends = [at.done(j["id"]) for j in parts]
        until, whole = time.time() + 30, None
        while time.time() < until and not (whole and whole["status"] == "done"):
            whole = next((j for j in at.call("GET", "/api/kernel/jobs")[1]["jobs"] if j["params"].get("join")), None)
            time.sleep(0.1)
        w, w_heard = at.probe(next(iter(state.rglob(whole["result"]["file"])))) if whole and whole.get("result") else ({}, False)
        spans = [(j["runner_inputs"]["refine"]["first"], j["runner_inputs"]["refine"]["last"]) for j in ends if "runner_inputs" in j]
        r.append(check("refine: parts are Jobs of their own that meet on one frame, and the last to end queues the join",
                       len(parts) == 2 and spans and spans[0][1] == spans[1][0] and whole and whole["params"]["join"] == [j["id"] for j in parts], str((spans, whole and whole["status"]))))
        r.append(check("refine: the joined clip is the whole video, no frame lost or shown twice where the parts meet, with its sound",
                       w.get("nb_read_frames") == v.get("nb_read_frames") and w_heard and whole["result"]["held"] == [1, 2 * spans[1][0] + 1], str((w, whole and (whole.get("error") or whole.get("result"))))))
        r.append(check("refine: only one join is queued, and nothing is left beside the videos",
                       len([j for j in at.call("GET", "/api/kernel/jobs")[1]["jobs"] if j["params"].get("join")]) == 1 and not list(state.rglob(".refine_*"))))
        opts = at.call("GET", "/api/kernel/options")[1].get("refine", {})
        r.append(check("refine: the options say what is installed and the limits", opts.get("smooth", {}).get("installed") is True and opts.get("parts") == [1, 8], str(opts)))
    finally:
        proc.terminate()
        proc.wait()

    checks.own_state()
    from model_files import BUCKET_ALWAYS, FILES  # noqa: E402
    from setup import sources  # noqa: E402
    from studio import kinds, places, refine  # noqa: E402
    from studio import kernel  # noqa: E402,F401 (adds the Kernel's kinds)
    from studio.settings import CFG  # noqa: E402

    def slots(clips):
        return sorted({c["slot"] + j for c in clips for j in range((len(c["frames"]) - 1) * c["times"] + 1)})
    plain, gaps = refine.smooth_clips(0, 231, set()), refine.smooth_clips(0, 231, {5, 80, 81, 230})
    r.append(check("refine: every slot of a long video is drawn, in clips no longer than one run, stuck frames or not",
                   slots(plain) == slots(gaps) == list(range(463)) and max(len(c["frames"]) for c in plain + gaps) <= refine.RUN["smooth"]))
    r.append(check("refine: the model never sees a stuck frame, and the gap over it is filled in one go",
                   not {5, 80, 81, 230} & {i for c in gaps for i in c["frames"]} and {"frames": [79, 82], "times": 6, "slot": 158} in gaps and {"frames": [4, 6], "times": 4, "slot": 8} in gaps))
    cuts = [refine.span(232, {58, 59}, [i, 4]) for i in (1, 2, 3, 4)]
    r.append(check("refine: parts cover the video end to end and never meet on a stuck frame", cuts[0][0] == 0 and cuts[-1][1] == 231
                   and all(a[1] == b[0] for a, b in zip(cuts, cuts[1:])) and cuts[0][1] == 60, str(cuts)))
    g, e = refine.graph("smooth", "x.mp4", 16, "p", 4), refine.graph("enlarge", "x.mp4", 32, "p")
    r.append(check("refine: the graphs name each model's own file and are ComfyUI's own nodes",
                   g["m"]["inputs"]["model_name"] == FILES["smooth"][0][1] and g["k"]["inputs"]["multiplier"] == 4 and e["m"]["inputs"]["model_name"] == FILES["enlarge"][0][1]
                   and (g["k"]["class_type"], e["k"]["class_type"]) == ("FrameInterpolate", "ImageUpscaleWithModel")))
    lane = lambda **p: places.lane({"type": "refine", "params": dict({"place": "rented"}, **p)})
    rels = {f"{kind}/{name}" for k in ("smooth", "enlarge") for kind, name in FILES[k]}
    r.append(check("refine: it may run on the rented machine, whose bucket gets both files; the join stays on this Mac",
                   lane(smooth=True, enlarge=True) == "rented" and lane(smooth=True, enlarge=True, join=["x"]) == "mac" and {"smooth", "enlarge"} <= set(BUCKET_ALWAYS)
                   and rels <= set(sources.SOURCES) and rels <= set(sources.wanted(Path(tempfile.mkdtemp()))) and kinds.get("refine")["adults_only"] is None))
    r.append(check("refine: a part is expected to take less than the whole, and enlarging more than smoothing",
                   refine.guess({"seconds": 14, "smooth": True, "enlarge": True, "part": [1, 4]}) < refine.guess({"seconds": 14, "smooth": True, "enlarge": True})
                   and refine.guess({"seconds": 14, "smooth": True}) < refine.guess({"seconds": 14, "enlarge": True})))

    torch_python = next((p for p in (Path(CFG["comfyui_python"]), APP / "tools" / "ComfyUI" / ".venv" / "bin" / "python") if p.exists()), None)
    if torch_python:  # setup puts it there; GitHub's machine has none
        CFG["comfyui_python"] = str(torch_python)
        work = Path(tempfile.mkdtemp(prefix="backlot-refine-frames-"))
        # a square crossing the picture, seven frames of ten moving and frame 6 a repeat of frame 5
        make = """
import sys, numpy as np
sys.path.insert(0, sys.argv[1]); import refine_frames as f
def pic(x, torn=False):
    p = np.full((320, 176, 3), 90, np.uint8); p[:, :, 1] += (np.arange(176) // 4 % 2 * 20).astype(np.uint8)
    p[120:200, int(x):int(x) + 40] = (200, 60, 40); p[140:180, int(x) + 10:int(x) + 30] = (240, 240, 60)
    if torn: p[110:210, 20:150:3] = (10, 10, 250)
    return p
at = [10 + 6 * i for i in range(12)]; at[6] = at[5]
v = f.Clip(sys.argv[2] + "/v.mp4", 16, f.LOSSLESS); [v.add(pic(x)) for x in at]; v.close()
a = f.Clip(sys.argv[2] + "/a.mp4", 16, f.LOSSLESS); [a.add(pic(10 + 3 * j, j == 3)) for j in range(11)]; a.close()
b = f.Clip(sys.argv[2] + "/b.mp4", 16, f.LOSSLESS); [b.add(pic(40 + 3 * j)) for j in range(5)]; b.close()
c = f.Clip(sys.argv[2] + "/c.mp4", 16, f.LOSSLESS); [c.add(pic(52 + 3 * j)) for j in range(9)]; c.close()
d = f.Clip(sys.argv[2] + "/d.mp4", 16, f.LOSSLESS); [d.add(pic(10 + 3 * j) - np.uint8(5)) for j in range(11)]; d.close()
y, x = np.mgrid[0:320, 0:176]; soft = np.stack([60 + x * .7 + y * .1, 50 + x * .4 + y * .2, 70 + y * .3], 2).astype(np.uint8)
v = f.Clip(sys.argv[2] + "/s.mp4", 16, f.LOSSLESS); v.add(soft); v.close()
if sys.argv[3:]:
    v, o = ([x.mean() for x in f.frames(sys.argv[2] + "/" + n)] for n in ("s.mp4", "dark.mp4"))
    print(abs(v[0] - soft.mean()), max(abs(o[i] - (o[i - 1] + o[i + 1]) / 2) for i in range(1, 10, 2)))
"""
        subprocess.run([str(torch_python), "-c", make, str(APP / "studio"), str(work)], check=True)
        seen = refine.helper("look", video=str(work / "v.mp4"))
        r.append(check("refine frames: a repeated frame is found, and only that one", seen["stuck"] == [6] and seen["frames"] == 12, str(seen)))
        clips = refine.smooth_clips(0, 11, {6})
        for c, name in zip(clips, "abc"):
            c["made"] = str(work / f"{name}.mp4")
        got = refine.helper("settle", video=str(work / "v.mp4"), clips=clips, first=0, last=11, out=str(work / "o.mp4"))
        r.append(check("refine frames: a torn new frame is held, a good one kept, and the stuck frame is redrawn", got["held"] == [3] and got["redrawn"] == [12]
                       and len(got["order"]) == 23 and got["order"][3] == got["order"][2] and got["frames"] == 22, json.dumps(got)))
        refine.helper("settle", video=str(work / "v.mp4"), clips=[dict(clips[0], made=str(work / "d.mp4"))], first=0, last=5, out=str(work / "dark.mp4"))
        read, beside = map(float, subprocess.run([str(torch_python), "-c", make, str(APP / "studio"), str(work), "x"], check=True, capture_output=True, text=True).stdout.split())
        r.append(check("refine frames: a video is read as bright as it is, and frames the model made darker are brought back to the real ones beside them", read < 0.15 and beside < 0.5, f"{read} {beside}"))
        refine.helper("lay", files=[str(work / "o.mp4")], order=got["order"] + got["order"][-1:], out=str(work / "l.mp4"), fps="32")
        r.append(check("refine frames: the clip is as long as the video, at twice its frames a second", at.probe(work / "l.mp4")[0]["nb_read_frames"] == "24"
                       and abs(refine.media.media_info(work / "l.mp4")[0] - refine.media.media_info(work / "v.mp4")[0]) < 0.01))
    return r


if __name__ == "__main__":
    checks.main(run)
