"""Fast end-to-end smoke test, no real models: starts a test-mode server (port 8766, state in .test/),
drives image, video and the Director flow through the API, and checks the outputs.

Run: cd ~/Projects/local-studio && uv run python smoke_test.py
Add STUDIO_PLANNER_MODEL=/path/to/tiny-mlx-model to also check the planner's JSON with a tiny LLM.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8766"


def call(path, body=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def wait(job_id, timeout=300):
    end = time.time() + timeout
    while time.time() < end:
        j = next(x for x in call("/api/jobs")["jobs"] if x["id"] == job_id)
        if j["status"] in ("done", "failed", "cancelled"):
            return j
        time.sleep(0.3)
    raise TimeoutError(job_id)


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    return ok


def main():
    shutil.rmtree(APP / ".test", ignore_errors=True)
    env = dict(os.environ, STUDIO_TEST="1")
    srv = subprocess.Popen([sys.executable, str(APP / "server.py")], cwd=APP, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    results = []
    try:
        for _ in range(60):
            try:
                call("/api/jobs")
                break
            except Exception:
                time.sleep(0.2)
        img = wait(call("/api/image", {"prompt": "a test cube", "size": "16:9"})[0]["id"])
        results.append(check("image job", img["status"] == "done", img.get("error", "")))
        vid = wait(call("/api/video", {"prompt": "a test clip", "seconds": "2"})[0]["id"])
        results.append(check("video job", vid["status"] == "done", vid.get("error", "")))

        brief = {"who": "@Foxy, a small fox", "where": "a snowy forest", "what": "lifts a lantern", "seconds": "3", "res": "480p"}
        plan = wait(call("/api/director/plan", brief)["id"])
        pl = (plan.get("result") or {}).get("plan") or {}
        results.append(check("plan job", plan["status"] == "done" and all(pl.get(k) for k in ("start_frame", "final_frame", "motion")),
                             plan.get("error", "") or json.dumps(pl)[:300]))
        if os.environ.get("STUDIO_PLANNER_MODEL"):
            results.append(check("planner returned JSON", pl.get("title") != "Unparsed plan", pl.get("motion", "")[:200]))

        d = wait(call("/api/director/render", dict(brief, plan_id=plan["id"], plan=pl))["id"])
        r = d.get("result") or {}
        files = [APP / ".test" / "images" / r.get("start", {}).get("file", "x"), APP / ".test" / "images" / r.get("final", {}).get("file", "x"),
                 APP / ".test" / "videos" / r.get("file", "x")]
        results.append(check("director render", d["status"] == "done" and all(f.is_file() for f in files), d.get("error", "")))

        c = call(f"/api/jobs/{img['id']}/collections", {"names": ["Tests", "tests", " Picks "]})
        results.append(check("collections dedupe", c["collections"] == ["Tests", "Picks"], str(c)))
        e = call("/api/director/estimate", brief)
        results.append(check("estimate", e["total"] > 0, str(e)))
    finally:
        srv.terminate()
        srv.wait(timeout=10)
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
