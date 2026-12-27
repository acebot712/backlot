"""Tests for the Kernel's HTTP interface as an App sees it: which App a Job is, what each App can list, read, cancel and
remove, the queue every App sees, the Library's own facts, and the one-time move of those facts off the Jobs.
A test-mode server of its own (stand-ins, its own state folder and port): nothing real is read or rendered.

Run on its own: uv run python kernel_test.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
from checks import check, main  # noqa: E402

PORT = 8771


def kernel(path):
    """The Kernel's route for what Backlot's own page asks at this path: an App asks under /api/kernel/."""
    for own in ("/api/jobs", "/api/queue", "/api/uploads", "/api/upload", "/api/estimate", "/api/options", "/api/image", "/api/video"):
        if path == own or path.startswith(own + "/") or path.startswith(own + "?"):
            return "/api/kernel" + path[4:]
    return path


def call(method, path, body=None, app=None, port=PORT, own_route=False):
    """own_route: ask Backlot's own route even as a named App (to see it refused); otherwise an App asks the Kernel's."""
    path = kernel(path) if app and not own_route else path
    headers = {"content-type": "application/json", **({"X-Backlot-App": app} if app else {})}
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode() if body is not None else None, headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            return f.status, json.load(f)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def serve(state):
    env = dict(os.environ, STUDIO_TEST="1", STUDIO_TEST_DIR=str(state), STUDIO_TEST_PORT=str(PORT))
    proc = subprocess.Popen([sys.executable, str(APP / "server.py")], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for _ in range(100):
        try:
            if call("GET", "/api/health")[0] == 200:
                return proc
        except (urllib.error.URLError, OSError):
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("the test server did not start: " + proc.stderr.read().decode()[-400:])


def done(job_id, app=None):
    for _ in range(200):
        status, job = call("GET", f"/api/jobs/{job_id}", app=app)
        if status != 200 or job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.05)
    return job


def run():
    r = []
    state = Path(tempfile.mkdtemp(prefix="backlot-kernel-"))
    # a Job store from before Jobs said who asked: one liked and filed, one plain
    old = [{"id": "old1", "type": "image", "status": "done", "created": 1, "seed": 1, "progress": 1.0, "stage": "Done", "liked": True,
            "collections": ["Trips"], "params": {"prompt": "a", "model": "flux", "size": "1:1", "quality": "fast"}, "result": {"kind": "image", "file": "x.png", "url": "/files/images/x.png"}},
           {"id": "old2", "type": "image", "status": "done", "created": 2, "seed": 1, "progress": 1.0, "stage": "Done",
            "params": {"prompt": "b", "model": "flux", "size": "1:1", "quality": "fast"}, "result": {"kind": "image", "file": "y.png", "url": "/files/images/y.png"}}]
    proc = serve(state)   # the first start writes the test config and its folders
    proc.terminate(); proc.wait()
    store = next(state.rglob("jobs.json"), None) or state / "library" / "jobs.json"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps(old))
    (store.parent / "library.json").unlink(missing_ok=True)
    proc = serve(state)
    try:
        # ---- the one-time move
        mine = call("GET", "/api/jobs")[1]["jobs"]
        by = {j["id"]: j for j in mine}
        kept = json.loads(store.read_text())
        r.append(check("kernel: Jobs from before are Backlot's own, and their likes and Collections are still shown",
                       by["old1"]["app"] == "backlot" and by["old1"]["liked"] is True and by["old1"]["collections"] == ["Trips"]
                       and "liked" not in by["old2"] and "collections" not in by["old2"]))
        r.append(check("kernel: those facts moved to the Library's own file, off the Job store, and the store as it was is kept beside it",
                       all("liked" not in j and "collections" not in j for j in kept)
                       and json.loads((store.parent / "library.json").read_text()) == {"old1": {"liked": True, "collections": ["Trips"]}}
                       and json.loads((store.parent / "jobs.json.before-apps").read_text()) == old))
        r.append(check("kernel: a Job from before can be read by id by any App, since nothing recorded whose it was",
                       call("GET", "/api/jobs/old2", app="parlor")[0] == 200 and "old2" not in [j["id"] for j in call("GET", "/api/jobs", app="parlor")[1]["jobs"]]))

        # ---- whose a new Job is
        ask = {"prompt": "a red door", "model": "flux", "size": "1:1", "quality": "fast"}
        b = call("POST", "/api/image", ask)[1][0]
        p = call("POST", "/api/image", dict(ask, note={"media": 41}, collections=["Mira"]), app="parlor")[1][0]
        r.append(check("kernel: a Job says which App asked, and a request that names none is Backlot's own",
                       b["app"] == "backlot" and p["app"] == "parlor"))
        r.append(check("kernel: an App's note is kept on its Job and given back untouched", done(p["id"], "parlor").get("note") == {"media": 41}))
        r.append(check("kernel: a name that is not a short plain word is refused with what it should be",
                       call("GET", "/api/jobs", app="Not A Name!")[0] == 400 and "short name" in call("GET", "/api/jobs", app="Not A Name!")[1]["detail"]))
        done(b["id"])
        seen = lambda app: [j["id"] for j in call("GET", "/api/jobs", app=app)[1]["jobs"]]
        r.append(check("kernel: each App lists only its own Jobs",
                       b["id"] in seen(None) and p["id"] not in seen(None) and seen("parlor") == [p["id"]] and seen("other") == []))
        r.append(check("kernel: another App's Job cannot be read, edited, liked, filed, removed or found by path: it is not there",
                       [call(m, f"/api/jobs/{p['id']}{tail}", body)[0] for m, tail, body in (
                           ("GET", "", None), ("POST", "/edit", {"instruction": "x"}), ("POST", "/like", {}), ("POST", "/collections", {"names": ["A"]}),
                           ("DELETE", "", None))] == [404] * 5 and call("GET", f"/api/image-path/{p['id']}")[0] == 404
                       and call("GET", f"/api/image-path/{p['id']}", app="parlor")[0] == 403))  # a path is Backlot's own page's: an App names a picture
        r.append(check("kernel: another App's Job is not in Backlot's Library, whatever Collections it asked for",
                       "collections" not in call("GET", f"/api/jobs/{p['id']}", app="parlor")[1]))

        # ---- the Library's own facts
        r.append(check("kernel: liking and filing a Job are the Library's, and show on the Job when it is read",
                       call("POST", f"/api/jobs/{b['id']}/like", {})[1] == {"liked": True}
                       and call("POST", f"/api/jobs/{b['id']}/collections", {"names": ["Doors", "doors", " "]})[1] == {"collections": ["Doors"]}
                       and call("GET", f"/api/jobs/{b['id']}")[1]["collections"] == ["Doors"] and call("GET", f"/api/jobs/{b['id']}")[1]["liked"] is True
                       and "liked" not in next(j for j in json.loads(store.read_text()) if j["id"] == b["id"])))
        r.append(check("kernel: renaming a Collection renames it in the Library's file, and removing a Job forgets its facts",
                       call("POST", "/api/collections/rename", {"name": "Doors", "to": "Gates"})[1]["changed"] == 1
                       and call("GET", f"/api/jobs/{b['id']}")[1]["collections"] == ["Gates"]
                       and call("DELETE", f"/api/jobs/{b['id']}")[0] == 200 and b["id"] not in json.loads((store.parent / "library.json").read_text())))

        # ---- a request used exactly as written
        k = call("POST", "/api/kernel/image", {"prompt": "  @Mika by a red door  ", "model": "flux", "size": "3:4", "style": "cinematic",
                                               "genre": "action", "collections": ["X"], "note": {"n": 1}}, app="parlor")
        kj = done(k[1][0]["id"], "parlor") if k[0] == 200 else {}
        r.append(check("kernel: a Kernel request runs with its own words: an @Name stays text and no Preset is applied or kept",
                       k[0] == 200 and kj.get("run", {}).get("prompt") == "@Mika by a red door" and kj["run"].get("refs") == []
                       and not any(x in kj["params"] for x in ("style", "genre", "color", "tempo", "camera", "language", "collections"))
                       and kj.get("note") == {"n": 1} and kj["app"] == "parlor", json.dumps(k)[:300]))
        own = call("POST", "/api/image", {"prompt": "a red door", "model": "flux", "size": "3:4", "style": "cinematic"})[1][0]
        r.append(check("kernel: Backlot's own route still applies its Presets", done(own["id"])["run"]["prompt"] != "a red door"))
        neg = call("POST", "/api/kernel/image", {"prompt": "a woman", "model": "wai", "size": "3:4", "negative": "  hat,   gloves "}, app="parlor")[1][0]
        off = call("POST", "/api/kernel/image", {"prompt": "a woman", "model": "flux", "size": "3:4", "negative": "hat"}, app="parlor")[1][0]
        r.append(check("kernel: a negative prompt is kept for a Model that reads one, and left out with a sentence for one that does not",
                       neg["params"]["negative"] == "hat, gloves" and not neg.get("changes")
                       and off["params"]["negative"] == "" and "does not read a negative prompt" in " ".join(off.get("changes") or [])))
        no = [call("POST", "/api/kernel/image", {"prompt": "a child in a park", "model": "fineporn", "size": "3:4"}, app="parlor"),
              call("POST", "/api/kernel/video", {"prompt": "she waves", "model": "dasiwa", "res": "320p", "size": "3:4", "seconds": "4",
                                                 "image": f"job:{kj.get('id')}", "beats": [{"prompt": "a child runs in"}]}, app="parlor")]
        r.append(check("kernel: an adults-only Model is refused words that name a child by the Kernel's own routes too, in any part",
                       [x[0] for x in no] == [400, 400] and all("adult characters only" in x[1]["detail"] for x in no), json.dumps(no)[:300]))
        r.append(check("kernel: an empty prompt, an unknown Model and a missing picture are each refused in plain words",
                       call("POST", "/api/kernel/image", {"prompt": " "}, app="parlor")[1]["detail"] == "Prompt is empty."
                       and call("POST", "/api/kernel/image", {"prompt": "x", "model": "nope"}, app="parlor")[0] == 400
                       and "not found" in call("POST", "/api/kernel/image", {"prompt": "x", "refs": ["job:" + "0" * 32]}, app="parlor")[1]["detail"]))

        # ---- the fourth step: a picture is named by what made it, never by a path
        def upload(app=None):
            body = (b"--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"face.png\"\r\nContent-Type: image/png\r\n\r\n"
                    + (IMAGES / kj["result"]["file"]).read_bytes() + b"\r\n--b--\r\n")
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}{kernel('/api/upload') if app else '/api/upload'}", body, {"content-type": "multipart/form-data; boundary=b",
                                                                                         **({"X-Backlot-App": app} if app else {})}, method="POST")
            with urllib.request.urlopen(req, timeout=30) as f:
                return json.load(f)
        IMAGES = next(store.parent.rglob(kj["result"]["file"])).parent
        theirs, ours = upload("parlor"), upload()
        r.append(check("kernel: an upload answers with its name, and only Backlot's own page is also given a path",
                       theirs["id"].startswith("upload:") and "path" not in theirs and ours["id"].startswith("upload:") and Path(ours["path"]).is_file()
                       and ours["path"] not in json.dumps(call("GET", "/api/uploads", app="parlor")[1])
                       and theirs["id"][7:] not in json.dumps(call("GET", "/api/uploads")[1]), json.dumps([theirs, ours])[:300]))
        drawn = call("POST", "/api/kernel/image", {"prompt": "her again", "model": "flux", "size": "3:4", "refs": [f"job:{kj['id']}", theirs["id"]]}, app="parlor")
        dj = done(drawn[1][0]["id"], "parlor") if drawn[0] == 200 else {}
        clip = call("POST", "/api/kernel/video", {"prompt": "she turns", "model": "wan", "res": "480p", "size": "3:4", "seconds": "2", "fps": 16,
                                                  "image": f"job:{kj['id']}", "end_image": theirs["id"],
                                                  "beats": [{"prompt": "she waves", "end_image": f"job:{kj['id']}"}]}, app="parlor")
        cj = done(clip[1][0]["id"], "parlor") if clip[0] == 200 else {}
        seen = lambda j: json.dumps([j.get("params"), j.get("run")])
        r.append(check("kernel: a request names its pictures, the Job keeps the names, and the runner is given the files",
                       dj.get("status") == "done" and dj["params"]["refs"] == [f"job:{kj['id']}", theirs["id"]] and str(IMAGES.parent) not in seen(dj)
                       and [Path(x).is_file() for x in dj["runner_inputs"]["image"]["refs"]] == [True, True]
                       and cj.get("status") == "done" and cj["params"]["image"] == f"job:{kj['id']}" and str(IMAGES.parent) not in seen(cj)
                       and Path(cj["runner_inputs"]["video"]["start_image"]).is_file() and Path(cj["runner_inputs"]["video"]["end_image"]).is_file()
                       and Path(cj["runner_inputs"]["video"]["beats"][0]["end_image"]).is_file(),
                       f"{json.dumps(drawn)[:200]} {json.dumps(clip)[:200]} {dj.get('error')} {cj.get('error')}"))
        ask = lambda ref, app="parlor": call("POST", "/api/kernel/image", {"prompt": "x", "model": "flux", "size": "3:4", "refs": [ref]}, app=app)
        r.append(check("kernel: a path is refused with how to name a picture, and an App can name only what is its own",
                       ask(str(IMAGES / kj["result"]["file"]))[1].get("detail", "").startswith("Name a picture by what made it")
                       and ask(f"job:{own['id']}")[0] == 400 and ask(ours["id"])[0] == 400 and ask(theirs["id"], "other")[0] == 400
                       and ask(f"job:{kj['id']}", "other")[0] == 400 and ask("job:old1")[0] in (200, 400)))
        r.append(check("kernel: Backlot's own page shares one of its Jobs with an App by name, and only it can",
                       call("POST", f"/api/jobs/{own['id']}/share", {"app": "parlor"}, app="parlor")[0] == 404
                       and call("POST", f"/api/jobs/{own['id']}/share", {"app": "Not A Name"})[0] == 400
                       and call("POST", f"/api/jobs/{own['id']}/share", {"app": "parlor"})[1].get("shared_with") == ["parlor"]
                       and ask(f"job:{own['id']}")[0] == 200 and ask(f"job:{own['id']}", "other")[0] == 400
                       and call("GET", f"/api/jobs/{own['id']}", app="parlor")[0] == 200 and call("GET", f"/api/jobs/{own['id']}", app="other")[0] == 404
                       and own["id"] not in [j["id"] for j in call("GET", "/api/jobs", app="parlor")[1]["jobs"]]))

        def fetch(path, app=None):
            try:
                with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}{kernel(path) if app else path}", headers={"X-Backlot-App": app} if app else {}), timeout=30) as f:
                    return f.status, len(f.read())
            except urllib.error.HTTPError as e:
                return e.code, 0
        size = (IMAGES / kj["result"]["file"]).stat().st_size
        unshared = done(call("POST", "/api/image", {"prompt": "kept to Backlot", "model": "flux", "size": "1:1"})[1][0]["id"])
        r.append(check("kernel: an App fetches what its Job made through the Job, and by name only a file of a Job it may read",
                       fetch(f"/api/jobs/{kj['id']}/file", "parlor") == (200, size) and fetch(f"/api/jobs/{kj['id']}/file", "other")[0] == 404
                       and fetch(f"/api/jobs/{kj['id']}/file?name=jobs.json", "parlor")[0] == 404
                       and fetch(f"/files/images/{kj['result']['file']}", "parlor") == (200, size)
                       and fetch(f"/files/images/{unshared['result']['file']}", "parlor")[0] == 404
                       and fetch(f"/files/images/{unshared['result']['file']}")[0] == 200
                       and fetch(f"/api/jobs/{cj['id']}/file", "parlor")[0] == 200))
        mine_ = done(call("POST", "/api/video", {"prompt": "it turns", "model": "wan", "res": "480p", "size": "3:4", "seconds": "2", "fps": 16,
                                                 "image": f"job:{own['id']}"})[1][0]["id"])
        r.append(check("kernel: Backlot's own route takes a name too, and its Job keeps the file as its page reads it",
                       mine_["status"] == "done" and Path(mine_["params"]["image"]).is_file(), f"{mine_.get('error')} {mine_.get('params', {}).get('image')}"))

        # ---- the queue every App sees
        held = [call("POST", "/api/video", {"prompt": "waves", "seconds": "4"}, app=a)[1][0] for a in ("parlor", "parlor", None)]
        line = call("GET", "/api/queue", app="other")[1]["line"]
        ours = [x for x in line if x["id"] in [h["id"] for h in held]]
        r.append(check("kernel: the queue shows every App's running and waiting Jobs in order, as which App, what kind and how long",
                       all(set(x) == {"id", "app", "type", "what", "status", "expected", "started", "progress"} for x in line)
                       and {x["app"] for x in ours} <= {"parlor", "backlot"} and all(x["what"] == "a video" and x["expected"] >= 1 for x in ours)))
        r.append(check("kernel: and nothing of what was asked for", "waves" not in json.dumps(line)))
        r.append(check("kernel: Backlot's own Job list carries the same line for its page", "line" in call("GET", "/api/jobs")[1]))
        waiting = next((h for h in held[:2] if call("GET", f"/api/jobs/{h['id']}", app="parlor")[1]["status"] == "queued"), None)
        if waiting:
            r.append(check("kernel: another App cannot cancel a Job that is not its own, but Backlot's own page can while it waits",
                           call("POST", f"/api/jobs/{waiting['id']}/cancel", {}, app="other")[0] == 404
                           and call("POST", f"/api/jobs/{waiting['id']}/cancel", {})[0] == 200
                           and call("GET", f"/api/jobs/{waiting['id']}", app="parlor")[1]["status"] == "cancelled"))
        for h in held:
            done(h["id"], h["app"])
        r.append(check("kernel: a finished Job of another App cannot be cancelled or removed by Backlot's page",
                       call("POST", f"/api/jobs/{held[1]['id']}/cancel", {})[0] == 404 and call("DELETE", f"/api/jobs/{held[1]['id']}")[0] == 404))
        r.append(check("kernel: an App removes its own finished Job", call("DELETE", f"/api/jobs/{held[1]['id']}", app="parlor")[0] == 200))

        # ---- the third step: what the Kernel does itself, and what Backlot's own App adds around it
        clip = done(call("POST", "/api/video", {"prompt": "a quiet street", "model": "wan5b", "seconds": "2", "res": "720p", "sound": True,
                                               "collections": ["Clips"]})[1][0]["id"])
        for _ in range(200):
            given = [j for j in call("GET", "/api/jobs")[1]["jobs"] if j["params"].get("sound_of") == clip["id"]]
            if given and given[0]["status"] not in ("queued", "running"):
                break
            time.sleep(0.05)
        r.append(check("kernel: the Kernel gives a silent clip its sound, and the Library files that sound beside the clip",
                       clip["status"] == "done" and len(given) == 1 and given[0]["status"] == "done" and given[0].get("collections") == ["Clips"],
                       f"{clip.get('error')} {[(j['status'], j.get('collections')) for j in given]}"))
        longer = done(call("POST", f"/api/jobs/{clip['id']}/extend", {"seconds": 2, "prompt": "@Mira walks past", "keep_last_frame": True})[1]["id"])
        plain = done(call("POST", f"/api/jobs/{clip['id']}/extend", {"seconds": 2})[1]["id"])
        r.append(check("kernel: an Extend keeps its last frame when asked, joins its source's Collections, and Backlot's route makes an @Name a plain name",
                       longer["status"] == "done" and longer["result"].get("final", {}).get("url", "").startswith("/files/images/")
                       and longer.get("collections") == ["Clips"] and longer["params"]["prompt"] == "Mira walks past"
                       and longer["params"]["description"] == "@Mira walks past" and "final" not in plain["result"],
                       f"{longer.get('error')} {longer.get('result')} {longer.get('collections')} {longer['params'].get('prompt')}"))
        theirs = done(call("POST", "/api/kernel/video", {"prompt": "a quiet lane", "model": "wan5b", "seconds": "2", "res": "720p", "sound": True}, app="parlor")[1][0]["id"], "parlor")
        for _ in range(200):
            sounds = [j for j in call("GET", "/api/jobs", app="parlor")[1]["jobs"] if j["params"].get("sound_of") == theirs["id"]]
            if sounds and sounds[0]["status"] not in ("queued", "running"):
                break
            time.sleep(0.05)
        r.append(check("kernel: another App's silent clip gets its sound too, as that App's own Job, and Backlot's Library does not file it",
                       len(sounds) == 1 and sounds[0]["app"] == "parlor" and sounds[0]["status"] == "done" and "collections" not in sounds[0]
                       and not [j for j in call("GET", "/api/jobs")[1]["jobs"] if j["params"].get("sound_of") == theirs["id"]],
                       str([(j["app"], j["status"]) for j in sounds])))

        # ---- the fifth step: an App asks the Kernel's routes, and Backlot's own answer its own page
        as_app = lambda method, path, body=None: call(method, path, body, app="parlor", own_route=True)
        refused = [as_app("GET", "/api/jobs"), as_app("POST", "/api/image", {"prompt": "x"}), as_app("GET", "/api/films"), as_app("GET", "/api/options"),
                   as_app("POST", f"/api/jobs/{kj['id']}/extend", {"seconds": 2}), as_app("DELETE", f"/api/jobs/{kj['id']}"), as_app("GET", "/api/elements")]
        r.append(check("kernel: Backlot's own routes refuse a named App with a sentence that points to the Kernel's",
                       [x[0] for x in refused] == [403] * 7 and all("/api/kernel/" in x[1]["detail"] for x in refused)
                       and call("GET", "/api/jobs")[0] == 200 and call("GET", "/api/options")[0] == 200, json.dumps(refused)[:300]))
        r.append(check("kernel: what is still shared answers an App: an Edit and its undo and redo, read by its Job, and the guide",
                       as_app("GET", f"/api/jobs/{kj['id']}")[0] == 200 and as_app("POST", f"/api/jobs/{kj['id']}/undo", {})[0] in (200, 400)
                       and as_app("GET", "/openapi.json")[0] == 200))
        seen = call("GET", f"/api/jobs/{cj['id']}", app="parlor")[1]
        opts = call("GET", "/api/options", app="parlor")[1]
        r.append(check("kernel: the Kernel shows a Job as Kernel facts and what can be done to it, and its options name no Preset or Film",
                       "next" not in seen and "made_by" not in seen and "liked" not in seen and set(seen["can"]) == {"extend", "sound"}
                       and all(set(v) == {"ok", "why"} for v in seen["can"].values())
                       and {"image_models", "video_models", "reads_negative", "limits"} <= set(opts) and not {"styles", "genres", "film_reads", "setup"} & set(opts),
                       f"{sorted(seen)} {sorted(opts)}"))
        sounded = done(call("POST", f"/api/jobs/{cj['id']}/sound", {"prompt": "@Mira humming", "note": {"k": 1}}, app="parlor")[1]["id"], "parlor")
        own_clip = longer["params"]["extend_of"]  # Backlot's own clip from the third step: one that can be made longer
        grown = done(call("POST", f"/api/jobs/{own_clip}/extend", {"seconds": 2, "prompt": "@Mira walks on", "keep_last_frame": True})[1]["id"])
        theirs_grown = call("POST", f"/api/jobs/{own_clip}/extend", {"seconds": 2, "prompt": "@Mira walks on"}, app="parlor")
        r.append(check("kernel: the Kernel's Extend and Add sound use the words as written and keep the App's note; another App's Job is not there",
                       sounded["status"] == "done" and sounded["params"]["prompt"] == "@Mira humming" and sounded.get("note") == {"k": 1}
                       and sounded["app"] == "parlor" and grown["params"]["prompt"] == "Mira walks on" and theirs_grown[0] == 404,
                       f"{sounded.get('error')} {sounded.get('params', {}).get('prompt')} {theirs_grown}"))
        gone = call("DELETE", f"/api/jobs/{sounded['id']}?trash=true", app="parlor")
        r.append(check("kernel: an App removes its own finished Job through the Kernel, and its file goes with it when asked",
                       gone[0] == 200 and call("GET", f"/api/jobs/{sounded['id']}", app="parlor")[0] == 404
                       and fetch(f"/files/videos/{sounded['result']['file']}")[0] == 404, json.dumps(gone)))
        told = done(call("POST", "/api/enhance", {"prompt": "a fox in snow", "kind": "image"})[1]["id"])
        r.append(check("kernel: a kind Backlot's own App adds (an Improve) runs on the same queue",
                       told["status"] == "done" and told["result"]["text"].startswith("a fox in snow"), str(told.get("error"))))
    finally:
        proc.terminate(); proc.wait()
    return r


if __name__ == "__main__":
    main(run)
