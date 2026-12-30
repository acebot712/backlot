"""Tests that the Kernel starts and works with no App: loading it brings none of Backlot's own features with it, its
worker runs each of its nine kinds of Job, and a kind nobody added fails with a sentence. A kind added from outside runs
on the same queue. Test mode in this Python (stand-ins, a state folder of its own): no server, nothing real is read or
rendered. Must run in a Python of its own: it checks which modules were loaded.

Run on its own: uv run python kernel_alone_test.py
"""
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported
from studio import extend, guard, kernel, kernel_api, kinds, llm, sound  # noqa: E402,F401 (the Kernel: its start, its routes, and all it offers an App)
from studio.jobs import enqueue, jobs  # noqa: E402
from studio.settings import IMAGE_DIR, VIDEO_DIR  # noqa: E402

# Backlot's own App, and the routes that still serve both until they are told apart (ADR 0005, step 5)
APPS = ("films", "scenes", "director", "director_time", "outline", "enhance", "edits", "recipes", "elements", "library",
        "nextsteps", "generations", "pipeline", "api", "guide", "schemas")
PORT = 8772
CLIP = {"size": "16:9", "res": "720p", "fps": 24, "seconds": "2", "quality": "draft", "model": "ltx"}


def wait(job, seconds=60):
    end = time.time() + seconds
    while time.time() < end and jobs[job["id"]]["status"] in ("queued", "running"):
        time.sleep(0.05)
    return jobs[job["id"]]


def served_alone():
    """Start server.py --kernel in a Python of its own and ask it as an App would: [(what, answer)]."""
    import json
    import os
    import subprocess
    import tempfile
    import urllib.error
    import urllib.request

    def call(method, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", json.dumps(body).encode() if body is not None else None,
                                     {"content-type": "application/json", "X-Backlot-App": "an-app"}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as f:
                raw = f.read()
                return f.status, (json.loads(raw) if f.headers.get("content-type", "").startswith("application/json") else len(raw))
        except urllib.error.HTTPError as e:
            return e.code, None
    env = dict(os.environ, STUDIO_TEST="1", STUDIO_TEST_DIR=tempfile.mkdtemp(prefix="backlot-alone-"), STUDIO_TEST_PORT=str(PORT))
    proc = subprocess.Popen([sys.executable, str(APP / "server.py"), "--kernel"], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for _ in range(100):
            try:
                if call("GET", "/api/kernel/health")[0] == 200:
                    break
            except (urllib.error.URLError, OSError):
                time.sleep(0.1)
        else:
            return {"error": proc.stderr.read().decode()[-400:] if proc.poll() is not None else "it did not answer"}
        made = call("POST", "/api/kernel/image", {"prompt": "a red door", "model": "flux", "size": "1:1"})
        job = made[1][0] if made[0] == 200 else {}
        for _ in range(200):
            status, job = call("GET", f"/api/kernel/jobs/{job.get('id')}")
            if status != 200 or job["status"] not in ("queued", "running"):
                break
            time.sleep(0.05)
        return {"job": job, "file": call("GET", f"/api/kernel/jobs/{job.get('id')}/file"), "options": call("GET", "/api/kernel/options"),
                "queue": call("GET", "/api/kernel/queue")[0], "page": call("GET", "/")[0], "own": [call("GET", p)[0] for p in ("/api/jobs", "/api/films", "/api/options", "/api/elements")],
                "paths": sorted(call("GET", "/openapi.json")[1]["paths"])}
    finally:
        proc.terminate()
        proc.wait()


def run():
    r = []
    came = sorted(m.split(".", 1)[1] for m in sys.modules if m.startswith("studio.") and m.split(".", 1)[1] in APPS)
    r.append(check("kernel alone: loading the Kernel loads none of Backlot's own features", came == [], str(came)))
    r.append(check("kernel alone: it runs nine kinds of Job, each with its words for the Queue",
                   {k: v["words"] for k, v in kinds.kinds.items()} == {"image": "an image", "video": "a video", "extend": "a longer video",
                                                                       "sound": "sound for a video", "assemble": "a join", "animate": "a motion transfer", "lipsync": "a lip sync", "music": "music for a video",
                                                                       "refine": "a smoother, larger video"}, str(sorted(kinds.kinds))))
    kernel.start_worker()
    image = wait(enqueue("image", {"prompt": "a red door", "size": "1:1", "quality": "fast", "model": "flux"}, 1))
    video = wait(enqueue("video", dict(CLIP, prompt="waves on a shore"), 1))
    r.append(check("kernel alone: an image and a video are made",
                   image["status"] == "done" and (IMAGE_DIR / image["result"]["file"]).is_file()
                   and video["status"] == "done" and (VIDEO_DIR / video["result"]["file"]).is_file(),
                   f"{image.get('error')} {video.get('error')}"))
    plain = wait(enqueue("extend", extend.extend_params(video["id"], 2, "the tide comes in"), 1))
    kept = wait(enqueue("extend", extend.extend_params(video["id"], 2, "@Mira walks in", keep_last_frame=True), 1))
    r.append(check("kernel alone: an Extend keeps its last frame as a picture only when asked, and uses its words as written",
                   plain["status"] == "done" and "final" not in plain["result"]
                   and kept["status"] == "done" and (IMAGE_DIR / kept["result"]["final"]["file"]).is_file()
                   and kept["params"]["prompt"] == "@Mira walks in" == kept["params"]["description"],
                   f"{plain.get('error')} {kept.get('error')} {kept.get('result')}"))
    heard = wait(enqueue("sound", sound.sound_params(video["id"], "@Mira humming", said="what was typed"), 1))
    r.append(check("kernel alone: sound is made for a video, from the words as written, and what was first typed is kept beside them",
                   heard["status"] == "done" and (VIDEO_DIR / heard["result"]["file"]).is_file()
                   and heard["params"]["prompt"] == "@Mira humming" and heard["params"]["description"] == "what was typed", str(heard.get("error"))))
    files = [str(VIDEO_DIR / j["result"]["file"]) for j in (video, plain)]
    join = wait(enqueue("assemble", {"prompt": "two clips", "files": files, "size": "16:9", "res": "720p", "fps": 24, "seconds": "auto"},
                        1, note={"whose": "the asker's own business"}))
    r.append(check("kernel alone: a join is given clips, a size and a frame rate and nothing of what they belong to; the asker's note is kept",
                   join["status"] == "done" and (VIDEO_DIR / join["result"]["file"]).is_file() and round(join["result"]["seconds"]) == 6
                   and "scene" not in join["result"] and join["note"] == {"whose": "the asker's own business"},
                   f"{join.get('error')} {join.get('result')}"))
    before = set(jobs)
    silent = wait(enqueue("video", dict(CLIP, prompt="a quiet street", model="wan5b", res="480p", fps=24, sound=True), 1))
    end = time.time() + 30
    while time.time() < end and not [j for j in jobs.values() if j["params"].get("sound_of") == silent["id"] and j["status"] == "done"]:
        time.sleep(0.05)
    given = [j for j in jobs.values() if j["params"].get("sound_of") == silent["id"]]
    quiet = wait(enqueue("video", dict(CLIP, prompt="a quiet street", model="wan5b", res="480p", fps=24), 1))
    time.sleep(0.3)
    r.append(check("kernel alone: a video asked for with sound from a Model that makes none is given a sound Job, and one not asked is left silent",
                   silent["status"] == "done" and len(given) == 1 and given[0]["status"] == "done" and given[0]["app"] == silent["app"]
                   and not [j for j in jobs.values() if j["params"].get("sound_of") == quiet["id"]],
                   f"{silent.get('error')} {[(j['type'], j['status']) for i, j in jobs.items() if i not in before]}"))
    from studio import pictures  # noqa: E402
    name, file = f"job:{image['id']}", IMAGE_DIR / image["result"]["file"]
    jobs["waiting"] = {"id": "waiting", "type": "video", "status": "queued", "app": image["app"], "params": dict(CLIP, prompt="x", image=name)}
    held = pictures.waiting_on(file)
    jobs.pop("waiting")
    gone = wait(enqueue("video", dict(CLIP, prompt="from a picture", image="job:" + "0" * 32), 1))
    r.append(check("kernel alone: a picture is named by its Job, a waiting Job holds it, and a Job whose picture is gone fails saying which",
                   pictures.find(name) == file.resolve() and pictures.find(name, "another-app") is None and pictures.find(str(file)) is None
                   and pictures.find(f"job:{kept['id']}") == (IMAGE_DIR / kept["result"]["final"]["file"]).resolve() and pictures.find(f"job:{video['id']}") is None
                   and held and not pictures.waiting_on(file)
                   and gone["status"] == "failed" and gone["error"] == "A picture this was to start from is no longer there: job:" + "0" * 32,
                   f"{pictures.find(name)} {held} {gone.get('error')}"))
    unknown = wait(enqueue("plan", {"who": "a fox", "where": "snow", "what": "runs"}, 1))
    r.append(check("kernel alone: a kind nobody added fails with a sentence, and the worker carries on",
                   unknown["status"] == "failed" and unknown["error"] == 'Nothing here runs a Job of the kind "plan".'
                   and wait(enqueue("image", {"prompt": "after", "size": "1:1", "quality": "fast", "model": "flux"}, 1))["status"] == "done",
                   str(unknown.get("error"))))
    kinds.add("count", lambda job: {"kind": "text", "text": str(len(job["params"]["words"].split()))}, seconds=3, words="a count")
    counted = wait(enqueue("count", {"words": "one two three"}, 1))
    from studio import estimates, jobs as queue  # noqa: E402
    r.append(check("kernel alone: a kind added from outside runs on the same queue, with its own time and words",
                   counted["status"] == "done" and counted["result"]["text"] == "3"
                   and estimates.expected_seconds({"type": "count", "params": {}}) == 3 and kinds.get("count")["words"] == "a count"
                   and queue.engine({"type": "count", "params": {}}) is None, str(counted.get("error"))))
    came = sorted(m.split(".", 1)[1] for m in sys.modules if m.startswith("studio.") and m.split(".", 1)[1] in APPS)
    r.append(check("kernel alone: after all of that, still none of Backlot's own features is loaded", came == [], str(came)))
    alone = served_alone()
    r.append(check("kernel alone: served by itself, it makes a picture for an App and gives it the file",
                   (alone.get("job") or {}).get("status") == "done" and alone["job"]["app"] == "an-app" and alone["file"][0] == 200 and alone["file"][1] > 0
                   and alone["queue"] == 200 and len(alone["options"][1]["image_models"]) > 0, str(alone)[:400]))
    r.append(check("kernel alone: and it has no page and none of Backlot's own routes: every route is the Kernel's",
                   alone.get("page") == 404 and alone.get("own") == [404] * 4
                   and all(p.startswith("/api/kernel/") or p == "/api/health" for p in alone.get("paths", ["?"])), str(alone.get("paths"))[:400]))
    return r


if __name__ == "__main__":
    checks.main(run)
