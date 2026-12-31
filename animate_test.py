"""Tests of the motion transfer (studio/animate.py): a video upload by name, what a request may ask and what is
refused, the graph ComfyUI would be given, and one Job run end to end with test mode's stand-in in place of the model
(the fitting of the picture and the video and the saving of the clip are the real ffmpeg steps). A test-mode server of
its own for the routes, and test mode in this Python for the graph: nothing real is read or rendered.

Run on its own: uv run python animate_test.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import checks  # noqa: E402
from checks import check, main  # noqa: E402

PORT = 8774
ME = "dancer"  # the App that asks


def call(method, path, body=None, app=ME, files=None):
    headers = {"X-Backlot-App": app} if app else {}
    data = None
    if files:  # one form field named file
        name, content = files
        mark = uuid.uuid4().hex
        data = (f"--{mark}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + content + f"\r\n--{mark}--\r\n".encode()
        headers["content-type"] = f"multipart/form-data; boundary={mark}"
    elif body is not None:
        data, headers["content-type"] = json.dumps(body).encode(), "application/json"
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data, headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=60) as f:
            return f.status, json.load(f)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def serve(state):
    env = dict(os.environ, STUDIO_TEST="1", STUDIO_TEST_DIR=str(state), STUDIO_TEST_PORT=str(PORT))
    proc = subprocess.Popen([sys.executable, str(APP / "server.py")], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for _ in range(100):
        try:
            if call("GET", "/api/kernel/health")[0] == 200:
                return proc
        except (urllib.error.URLError, OSError):
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("the test server did not start: " + proc.stderr.read().decode()[-400:])


def done(job_id, app=ME):
    for _ in range(400):
        status, job = call("GET", f"/api/kernel/jobs/{job_id}", app=app)
        if status != 200 or job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.05)
    return job


def made(folder):
    """A picture, a 3 s video with a tone and a 3 s video without sound, as bytes."""
    ff = ["ffmpeg", "-v", "error", "-y"]
    subprocess.run([*ff, "-f", "lavfi", "-i", "color=c=red:s=300x400", "-frames:v", "1", str(folder / "who.png")], check=True)
    subprocess.run([*ff, "-f", "lavfi", "-i", "testsrc=s=640x360:r=30:d=3", "-f", "lavfi", "-i", "sine=f=440:d=3", "-pix_fmt", "yuv420p",
                    "-shortest", str(folder / "dance.mp4")], check=True)
    subprocess.run([*ff, "-f", "lavfi", "-i", "testsrc=s=640x360:r=30:d=3", "-pix_fmt", "yuv420p", str(folder / "quiet.mp4")], check=True)
    return [(folder / n).read_bytes() for n in ("who.png", "dance.mp4", "quiet.mp4")]


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=codec_type,width,height,nb_read_frames,r_frame_rate",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    streams = json.loads(out)["streams"]
    v = next(s for s in streams if s["codec_type"] == "video")
    return v, any(s["codec_type"] == "audio" for s in streams)


def run():
    r = []
    state = Path(tempfile.mkdtemp(prefix="backlot-animate-"))
    who, dance, quiet = made(state)
    proc = serve(state)
    try:
        # ---- uploads
        s, pic = call("POST", "/api/kernel/upload", files=("who.png", who))
        s2, vid = call("POST", "/api/kernel/upload", files=("dance.mp4", dance))
        _, silent = call("POST", "/api/kernel/upload", files=("quiet.mp4", quiet))
        r.append(check("animate: a picture and a video are each uploaded and named, and say which they are",
                       (s, s2) == (200, 200) and pic["kind"] == "image" and vid["kind"] == "video" and vid["id"].startswith("upload:") and vid["id"].endswith(".mp4"), str((pic, vid))))
        listed = call("GET", "/api/kernel/uploads")[1]
        r.append(check("animate: the App's uploads list both, and another App sees neither",
                       {(u["id"], u["kind"]) for u in listed} == {(pic["id"], "image"), (vid["id"], "video"), (silent["id"], "video")}
                       and call("GET", "/api/kernel/uploads", app="other")[1] == [], str(listed)))
        s, bad = call("POST", "/api/kernel/upload", files=("notes.mp4", b"these are not frames"))
        r.append(check("animate: a file that is not a video is refused and not kept",
                       s == 400 and "cannot be read as a video" in bad["detail"] and len(call("GET", "/api/kernel/uploads")[1]) == 3, str(bad)))

        ask = {"prompt": "a woman in a red dress in a white studio", "image": pic["id"], "video": vid["id"]}
        refused = lambda **over: call("POST", "/api/kernel/animate", dict(ask, **over))

        # ---- what is refused
        r.append(check("animate: a video cannot stand for the picture, nor a picture for the video",
                       refused(image=vid["id"])[1].get("detail") == "The picture of the character was not found."
                       and refused(video=pic["id"])[1].get("detail") == "The video of the movement was not found."))
        r.append(check("animate: a path is not taken for either",
                       all("A path on this Mac is not taken here" in refused(**{k: "/tmp/x.mp4"})[1].get("detail", "") for k in ("image", "video"))))
        r.append(check("animate: another App's upload is as if it were not there",
                       call("POST", "/api/kernel/animate", ask, app="other")[1].get("detail") == "The picture of the character was not found."))
        s, word = refused(prompt="a child in a red dress")
        s2, word2 = refused(motion="a kid dancing")
        r.append(check("animate: the words are held to the adults-only rule, the prompt and the movement alike, and nothing is queued",
                       (s, s2) == (400, 400) and "adult characters only" in word["detail"] and "\"kid\"" in word2["detail"]
                       and call("GET", "/api/kernel/jobs")[1]["jobs"] == [], str((word, word2))))
        r.append(check("animate: it is 1 to 60 seconds, no more than the video has, at a size it makes",
                       "1 to 60 seconds" in refused(seconds="90")[1].get("detail", "") and "ask for that or less" in refused(seconds="5")[1].get("detail", "")
                       and "not a second of it" in refused(start=2.5)[1].get("detail", "") and "Unknown size" in refused(res="1080p")[1].get("detail", "")))
        r.append(check("animate: the movement's strength is above 0 and at most 4",
                       all("strength is above 0 and at most 4" in refused(strength=s)[1].get("detail", "") for s in (0, -1, 4.5))))
        r.append(check("animate: empty words are refused", "Prompt is empty" in refused(prompt="  ")[1].get("detail", "")))

        est = call("POST", "/api/kernel/estimate", {"requests": [{"kind": "animate", "settings": {"size": "9:16", "res": "480p", "seconds": 5}},
                                                                {"kind": "animate", "settings": {"size": "9:16", "res": "320p", "seconds": 2}}]})[1].get("seconds", [])
        r.append(check("animate: before this Mac has finished one, a longer, larger clip is expected to take longer", len(est) == 2 and est[0] > est[1] > 0, str(est)))

        # ---- one run, end to end with the stand-in
        s, job = call("POST", "/api/kernel/animate", dict(ask, motion="a person dancing", start=1, strength=2, note={"for": "a test"}))
        p = job.get("params", {})
        r.append(check("animate: a request is queued as a Job of its own kind, with names kept as names and as much of the video as there is",
                       s == 200 and job["type"] == "animate" and job["app"] == ME and p["image"] == pic["id"] and p["video"] == vid["id"]
                       and p["seconds"] == 2 and p["fps"] == 16 and p["size"] == "9:16" and p["res"] == "480p" and p["sound"] is True and p["strength"] == 2.0 and job["note"] == {"for": "a test"}, str(job)))
        line = call("GET", "/api/kernel/queue", app="other")[1]["line"]
        r.append(check("animate: the Queue calls it a motion transfer to another App, and says nothing more",
                       all(x["what"] == "a motion transfer" for x in line if x["id"] == job["id"]) and "prompt" not in json.dumps(line), str(line)))
        end = done(job["id"])
        got = end.get("runner_inputs", {}).get("animate", {})
        r.append(check("animate: the runner is given the words, the frames of the clip and the clip's size",
                       end["status"] == "done" and got.get("frames") == 33 and (got.get("width"), got.get("height")) == (480, 864)
                       and got.get("motion") == "a person dancing" and "a2v" in got.get("graph", []) and "posm" in got.get("graph", []), str(end.get("error") or got)))
        clip = state / "videos" / end["result"]["file"] if end.get("result") else None
        if not (clip and clip.is_file()):  # the test config may keep videos elsewhere: ask where
            found = list(state.rglob(end["result"]["file"])) if end.get("result") else []
            clip = found[0] if found else None
        v, has_sound = probe(clip) if clip else ({}, False)
        r.append(check("animate: the clip is the size asked for, 16 frames a second, exactly its frames, with the video's sound",
                       (v.get("width"), v.get("height")) == (480, 864) and v.get("r_frame_rate") == "16/1" and v.get("nb_read_frames") == "33" and has_sound, str(v)))
        left = [f.name for f in clip.parent.iterdir() if f.name.startswith((".animate_", ".comfy_"))] if clip else ["no clip"]
        r.append(check("animate: the fitted picture and video are removed once the clip is saved", left == [], str(left)))
        s, f = 0, None
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/api/kernel/jobs/{job['id']}/file", headers={"X-Backlot-App": ME}), timeout=30) as resp:
                s, f = resp.status, resp.read()
        except urllib.error.HTTPError as e:
            s = e.code
        r.append(check("animate: the App fetches its clip, and another App cannot",
                       s == 200 and len(f or b"") > 1000 and call("GET", f"/api/kernel/jobs/{job['id']}", app="other")[0] == 404))

        again = done(call("POST", "/api/kernel/animate", dict(ask, video=silent["id"], seconds="1", sound=True))[1]["id"])
        mute = done(call("POST", "/api/kernel/animate", dict(ask, seconds="1", sound=False, size="1:1", res="320p"))[1]["id"])
        clips = [next(iter(state.rglob(j["result"]["file"])), None) if j.get("result") else None for j in (again, mute)]
        v1, v2 = (probe(c)[0] if c else {} for c in clips)
        r.append(check("animate: a clip from a video without sound, or one asked to be silent, still has a track, so it joins with others",
                       all(c and probe(c)[1] for c in clips) and v1.get("nb_read_frames") == "17" and (v2.get("width"), v2.get("height")) == (448, 448), str((again.get("error"), mute.get("error")))))

        from_job = call("POST", "/api/kernel/animate", dict(ask, video=f"job:{job['id']}", seconds="1"))
        r.append(check("animate: the video of the movement may be one a Job made, named job:<id>",
                       from_job[0] == 200 and done(from_job[1]["id"])["status"] == "done", str(from_job[1])))
        failed = done(call("POST", "/api/kernel/animate", dict(ask, prompt="[[fail the test video]] a woman", seconds="1"))[1]["id"])
        left = [f.name for f in state.rglob(".animate_*")]
        r.append(check("animate: a run that fails says so and leaves no fitted file behind", failed["status"] == "failed" and left == [], str((failed.get("error"), left))))

        opts = call("GET", "/api/kernel/options")[1].get("animate", {})
        r.append(check("animate: the options say whether it is installed, its sizes and its limits",
                       opts.get("installed") is True and opts.get("sizes") == ["320p", "480p", "720p"] and opts.get("seconds") == [1, 60] and opts.get("fps") == 16
                       and opts.get("strength") == [0.0, 4.0] and opts.get("video_mb") == 200 and opts.get("video_seconds") == 120, str(opts)))
    finally:
        proc.terminate()
        proc.wait()

    # ---- the graph and the rule, in this Python
    checks.own_state()
    from model_files import ANIMATE_FILES, FILES  # noqa: E402
    from studio import animate, kinds, models  # noqa: E402
    from studio import kernel  # noqa: E402,F401 (adds the Kernel's kinds)
    from studio.errors import Refused  # noqa: E402

    p = {"prompt": "a woman in a red dress", "motion": "", "size": "9:16", "res": "480p", "seconds": 5}
    g = animate.animate_graph(p, 7, "who.png", "moves.mp4", 81)
    a = g["a2v"]["inputs"]
    r.append(check("animate: the graph gives the picture and the video's frames to WanAnimate2ToVideo at the clip's size and length",
                   g["a2v"]["class_type"] == "WanAnimate2ToVideo" and a["reference_image"] == ["ref", 0] and a["pose_video"] == ["moves", 0]
                   and (a["width"], a["height"], a["length"]) == (480, 864, 81) and g["ref"]["inputs"]["image"] == "who.png"
                   and g["drive"] == {"class_type": "LoadVideo", "inputs": {"file": "moves.mp4"}} and "positive_pose" not in a, str(a)))
    r.append(check("animate: it has no input that takes the video's own face, background or a mask",
                   not {"face_video", "background_video", "character_mask"} & set(a) and "WanAnimateToVideo" not in {n["class_type"] for n in g.values()}))
    r.append(check("animate: the model runs ten steps without guidance, with the files of the distilled workflow",
                   g["sigmas"]["inputs"]["steps"] == 10 and g["k"]["inputs"]["cfg"] == 1.0 and g["k"]["inputs"]["noise_seed"] == 7
                   and g["u"]["inputs"]["unet_name"] == ANIMATE_FILES["model"][1] and g["cv"]["inputs"]["clip_name"] == "clip_vision_h.safetensors"
                   and FILES["animate"] == list(ANIMATE_FILES.values())))
    r.append(check("animate: the Model's own negative prompt names a child and a minor", all(w in g["neg"]["inputs"]["text"] for w in ("child", "minor"))))
    r.append(check("animate: the movement in words goes to the video's own run only when given",
                   animate.animate_graph(dict(p, motion="a person dancing"), 7, "a", "b", 81)["a2v"]["inputs"]["positive_pose"] == ["posm", 0]))
    long = animate.animate_graph(dict(p, strength=2.0), 7, "a", "b", 161)
    r.append(check("animate: the strength asked for goes to every run of the model, and is 1 when none was",
                   a["pose_strength"] == 1.0 and [long[k]["inputs"]["pose_strength"] for k in ("a2v", "a2v1")] == [2.0, 2.0]))
    r.append(check("animate: frames sit on the 4k+1 grid at 16 a second, at most a minute's",
                   [animate.frames_for(s) for s in (1, 2, 3.4, 5, 9, 90)] == [17, 33, 57, 81, 145, 961]))

    def refusal(do):
        try:
            do()
        except Refused as e:
            return str(e.detail)
        return ""
    r.append(check("animate: the rule is the queue's own, whoever asks: a Job of this kind with such a word is refused as it is queued",
                   "Wan Animate 2 shows adult characters only" in refusal(lambda: models.keep_adult("animate", {"prompt": "a toddler dancing", "motion": ""}))
                   and refusal(lambda: models.keep_adult("animate", {"prompt": "a woman dancing", "motion": ""})) == ""
                   and kinds.get("animate")["adults_only"]["words"] == ("prompt", "motion")))
    models.use(models.only("flux"))
    said = refusal(lambda: models.require("animate", {}))
    r.append(check("animate: without its files it is refused as it is queued, with a sentence that names it",
                   said.startswith("Wan Animate 2, which moves a character the way a video moves, is not installed on this Mac") and animate.unavailable() == "Needs Wan Animate 2, not installed yet", said))
    from studio import animate as an
    long = an.animate_graph({"prompt": "x", "motion": "", "size": "9:16", "res": "480p"}, 5, "r.png", "d.mp4", 241)
    r.append(check("animate: a clip longer than one run is made run after run in one Job, each starting on the frames the one before ended on, and joined without them",
                    an.runs_for(81) == [81] and an.runs_for(241) == [81, 81, 81] and an.runs_for(757)[-1] == 37
                    and long["a2v1"]["inputs"]["continue_motion"] == ["dec", 0] and long["a2v2"]["inputs"]["continue_motion"] == ["dec1", 0]
                    and long["a2v2"]["inputs"]["video_frame_offset"] == ["a2v1", 5] and long["new2"]["inputs"]["batch_index"] == ["a2v2", 4]
                    and long["k1"]["inputs"]["noise_seed"] == 6
                    # each run is saved as a clip of its own, in order, and no node holds all the frames at once
                    and [long[f"vid{n}"]["inputs"]["images"] for n in ("", "1", "2")] == [["dec", 0], ["new1", 0], ["new2", 0]]
                    and [long[f"save{n}"]["inputs"]["filename_prefix"][-3:] for n in ("", "1", "2")] == ["_00", "_01", "_02"]
                    and not [k for k in long if long[k]["class_type"] == "ImageBatch"]))
    parts = []
    for i, colour in enumerate(("red", "blue")):
        part = an.VIDEO_DIR / f".animate_join_part{i:02d}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=64x64:r=16:d=1", "-pix_fmt", "yuv420p", str(part)], check=True)
        parts.append(part)
    whole = an.joined({"id": "joined00"}, parts)
    r.append(check("animate: the runs' clips are put end to end as one clip with every frame once, and the parts are removed",
                   probe(whole)[0].get("nb_read_frames") == "32" and probe(whole)[0].get("r_frame_rate") == "16/1" and not any(f.exists() for f in parts), str(probe(whole)[0])))
    whole.unlink(missing_ok=True)
    fg = an.follow_graph({"prompt": "her", "motion": "", "size": "9:16", "res": "720p", "guide": "outlines"}, 7, "r.png", "d.mp4", 81)
    r.append(check("animate: asked to follow outlines, the video's frames go through Canny into Wan 2.2 Fun Control with the picture as its reference, two experts, two steps each",
                   an.loads({"guide": "outlines"}) == ("follow",) and an.loads({}) == ("animate",) and an.loads(None) == ("animate",)
                   and fg["edges"]["class_type"] == "Canny" and fg["edges"]["inputs"]["image"] == ["moves", 0]
                   and fg["c2v"]["class_type"] == "Wan22FunControlToVideo" and fg["c2v"]["inputs"]["control_video"] == ["edges", 0]
                   and fg["c2v"]["inputs"]["ref_image"] == ["ref", 0] and fg["c2v"]["inputs"]["length"] == 81 and (fg["c2v"]["inputs"]["width"], fg["c2v"]["inputs"]["height"]) == (704, 1280)
                   and fg["h"]["inputs"]["end_at_step"] == 2 and fg["l"]["inputs"]["start_at_step"] == 2 and fg["l"]["inputs"]["latent_image"] == ["h", 0]
                   and fg["uh"]["inputs"]["unet_name"].startswith("wan2.2_fun_control_high") and fg["save"]["inputs"]["filename_prefix"].endswith("_00")
                   and an.graph_for({"prompt": "x", "motion": "", "size": "9:16", "res": "480p"}, 5, "r.png", "d.mp4", 81).keys() == an.animate_graph({"prompt": "x", "motion": "", "size": "9:16", "res": "480p"}, 5, "r.png", "d.mp4", 81).keys()))
    lg = an.follow_graph({"prompt": "her", "motion": "", "size": "9:16", "res": "720p", "guide": "outlines", "lora": "her", "lora_strength": 0.8}, 7, "r.png", "d.mp4", 81)
    r.append(check("animate: a likeness named for the outline guide is loaded for each expert after its 4-step LoRA, and none is loaded when none is named",
                   lg["ch"]["inputs"] == {"model": ["lh", 0], "lora_name": "her_high_noise.safetensors", "strength_model": 0.8}
                   and lg["cl"]["inputs"]["lora_name"] == "her_low_noise.safetensors" and lg["sh"]["inputs"]["model"] == ["ch", 0] and lg["sl"]["inputs"]["model"] == ["cl", 0]
                   and "ch" not in fg and fg["sh"]["inputs"]["model"] == ["lh", 0] and an.lora_files({}) == []))
    vg = an.follow_graph({"prompt": "her", "motion": "", "size": "9:16", "res": "720p", "guide": "outlines_vace", "lora": "her"}, 7, "r.png", "d.mp4", 81)
    r.append(check("animate: the second outline guide runs Wan 2.2 Fun VACE with the text-to-video 4-step LoRAs, the picture as its reference, and the reference's frames taken off before decoding",
                   an.loads({"guide": "outlines_vace"}) == ("follow_vace",) and vg["c2v"]["class_type"] == "WanVaceToVideo" and vg["c2v"]["inputs"]["reference_image"] == ["ref", 0]
                   and vg["c2v"]["inputs"]["control_video"] == ["edges", 0] and vg["uh"]["inputs"]["unet_name"].startswith("wan2.2_fun_vace_high") and "t2v" in vg["lh"]["inputs"]["lora_name"]
                   and vg["trim"]["inputs"] == {"samples": ["l", 0], "trim_amount": ["c2v", 3]} and vg["dec"]["inputs"]["samples"] == ["trim", 0]
                   and vg["ch"]["inputs"]["lora_name"] == "her_high_noise.safetensors" and "trim" not in fg and fg["dec"]["inputs"]["samples"] == ["l", 0]))
    cg = an.follow_graph({"prompt": "her", "motion": "", "size": "9:16", "res": "720p", "guide": "outlines_vace", "after": "job:x"}, 7, "r.png", "d.mp4", 81)
    r.append(check("animate: a clip that carries on from another hands Fun VACE that clip's last 9 frames as they are, kept by a mask, and outlines for the 72 after them",
                   cg["lead"]["inputs"] == {"image": ["moves", 0], "batch_index": 0, "length": 9} and cg["rest"]["inputs"]["batch_index"] == 9 and cg["rest"]["inputs"]["length"] == 72
                   and cg["edges"]["inputs"]["image"] == ["rest", 0] and cg["ctl"]["inputs"] == {"image1": ["lead", 0], "image2": ["edges", 0]}
                   and (cg["m0"]["inputs"]["batch_size"], cg["m0"]["inputs"]["color"], cg["m1"]["inputs"]["batch_size"], cg["m1"]["inputs"]["color"]) == (9, 0, 72, 0xFFFFFF)
                   and cg["c2v"]["inputs"]["control_video"] == ["ctl", 0] and cg["c2v"]["inputs"]["control_masks"] == ["mask", 0]
                   and "control_masks" not in vg["c2v"]["inputs"] and "lead" not in vg and an.carried({}, "pose", 81) == {}))
    said = [refusal(lambda: an.carried({"after": "job:x"}, "outlines", 81)), refusal(lambda: an.carried({"after": "upload:nope.mp4"}, "outlines_vace", 81))]
    r.append(check("animate: carrying on from a clip is refused with a sentence without Fun VACE, or when the clip is not found", all(said), said))
    said = [refusal(lambda: an.likeness({"lora": "her"}, "pose")), refusal(lambda: an.likeness({"lora": "a/b"}, "outlines")),
            refusal(lambda: an.likeness({"lora": "her", "lora_strength": 3}, "outlines")), refusal(lambda: an.likeness({"lora": "no_such_file_here"}, "outlines"))]
    r.append(check("animate: a likeness without the outline guide, named by a path, too strong or not in the loras folder is refused with a sentence, and none asked for adds nothing",
                   all(said) and an.likeness({}, "pose") == {}, said))
    said = refusal(lambda: an.animate_params({"prompt": "her", "image": "upload:nope.png", "video": "upload:nope.mp4", "guide": "edges"}))
    r.append(check("animate: a guide that is neither pose nor outlines is refused with a sentence, once the picture and the video are found", bool(said), said))
    return r


if __name__ == "__main__":
    main(run)
