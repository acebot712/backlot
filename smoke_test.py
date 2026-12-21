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
PORT = os.environ.get("STUDIO_TEST_PORT", "8766")  # set a different port to run several test servers at once
BASE = f"http://127.0.0.1:{PORT}"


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
        vin = (vid.get("runner_inputs") or {}).get("video") or {}
        results.append(check("video records its runner inputs", "a test clip" in vin.get("prompt", "") and vin.get("seconds") == "2"
                             and vin.get("frames") == 49 and vin.get("start_image") is None and vin.get("end_image") is None, json.dumps(vin)))
        iin = (img.get("runner_inputs") or {}).get("image") or {}
        results.append(check("image records its runner inputs", "a test cube" in iin.get("prompt", "") and iin.get("refs") == [],
                             json.dumps(iin)))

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
        ri = d.get("runner_inputs") or {}
        dv, sf, ff = ri.get("video") or {}, ri.get("start_frame") or {}, ri.get("final_frame") or {}
        results.append(check("director video starts on the start frame and ends on the final frame",
                             dv.get("start_image") == str(files[0]) and dv.get("end_image") == str(files[1]), json.dumps(ri)[:400]))
        results.append(check("director final frame gets Element references only, never the start frame",
                             "refs" in ff and ff.get("refs") == sf.get("refs") and str(files[0]) not in ff["refs"], json.dumps(ri)[:400]))

        c = call(f"/api/jobs/{img['id']}/collections", {"names": ["Tests", "tests", " Picks "]})
        results.append(check("collections dedupe", c["collections"] == ["Tests", "Picks"], str(c)))
        e = call("/api/director/estimate", brief)
        results.append(check("estimate", e["total"] > 0, str(e)))

        # UI overhaul features: camera presets, enhance prompt, area (mask) edit
        opts = call("/api/options")
        results.append(check("options list cameras and speed effects", "orbit" in opts.get("cameras", []) and "slowmo" in opts["tempos"], str(opts.get("cameras"))))
        cam = wait(call("/api/video", {"prompt": "a test clip", "seconds": "2", "camera": "orbit", "tempo": "slowmo"})[0]["id"])
        run_prompt = (cam.get("run") or {}).get("prompt", "")
        results.append(check("camera and speed reach the video prompt", cam["status"] == "done" and "orbits around" in run_prompt
                             and "slow motion" in run_prompt, run_prompt))
        en = wait(call("/api/enhance", {"prompt": "a fox in snow", "kind": "image"})["id"])
        results.append(check("enhance job", en["status"] == "done" and "a fox in snow" in en["result"]["text"], en.get("error", "")))
        import base64
        png = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=336x192", "-frames:v", "1", "-f", "image2pipe",
                              "-vcodec", "png", "-"], capture_output=True, check=True).stdout
        ed = call(f"/api/jobs/{img['id']}/edit", {"instruction": "make it red", "mask": "data:image/png;base64," + base64.b64encode(png).decode()})
        mask = ed["params"].get("mask", "")
        end, root, edit_job = time.time() + 60, {}, None
        while time.time() < end:  # a finished edit leaves the list and becomes a version of its image
            js = call("/api/jobs")["jobs"]
            root = next(x for x in js if x["id"] == img["id"])
            edit_job = next((x for x in js if x["id"] == ed["id"]), None)
            if len(root.get("versions", [])) == 2 or (edit_job and edit_job["status"] in ("failed", "cancelled")):
                break
            time.sleep(0.3)
        results.append(check("area edit becomes a version", Path(mask).is_file() and len(root.get("versions", [])) == 2,
                             f"mask={mask} versions={len(root.get('versions', []))} edit={edit_job and edit_job.get('error')}"))
        ups = call("/api/uploads")
        results.append(check("masks hidden from uploads", not any("/mask_" in u["path"] for u in ups), str(ups)[:200]))
        Path(mask).unlink(missing_ok=True)  # uploads/ is shared with the real studio
        try:
            call(f"/api/jobs/{img['id']}/edit", {"instruction": "x", "mask": "data:image/jpeg;base64,AAAA"})
            results.append(check("bad mask rejected", False, "accepted a JPEG mask"))
        except urllib.error.HTTPError as err:
            results.append(check("bad mask rejected", err.code == 400, str(err.code)))

        # Remove: a Region edit with a painted area and no description
        before = root["result"]["file"]
        rm = call(f"/api/jobs/{img['id']}/edit", {"mask": "data:image/png;base64," + base64.b64encode(png).decode()})
        rm_mask = rm["params"].get("mask", "")
        end = time.time() + 60
        while time.time() < end:
            js = call("/api/jobs")["jobs"]
            root = next(x for x in js if x["id"] == img["id"])
            rm_job = next((x for x in js if x["id"] == rm["id"]), None)
            if len(root.get("versions", [])) == 3 or (rm_job and rm_job["status"] in ("failed", "cancelled")):
                break
            time.sleep(0.3)
        latest = root.get("versions", [{}])[-1]
        rin = (latest.get("runner_inputs") or {}).get("image") or {}
        results.append(check("remove becomes a version", len(root.get("versions", [])) == 3 and latest.get("instruction") == "Remove",
                             f"versions={len(root.get('versions', []))} instruction={latest.get('instruction')}"))
        results.append(check("remove sends the removal prompt and the painted area to the image runner",
                             "plausibly belongs behind it" in rin.get("prompt", "") and rin.get("mask") == rm_mask
                             and rin.get("refs") == [str(APP / ".test" / "images" / before)], json.dumps(rin)[:400]))
        call(f"/api/jobs/{img['id']}/undo", {})
        root = next(x for x in call("/api/jobs")["jobs"] if x["id"] == img["id"])
        results.append(check("undo after remove returns the previous version", root["result"]["file"] == before and root["vidx"] == 1,
                             f"file={root['result']['file']} vidx={root.get('vidx')}"))
        Path(rm_mask).unlink(missing_ok=True)
        try:
            call(f"/api/jobs/{img['id']}/edit", {"instruction": "  "})
            results.append(check("no description and no painted area refused", False, "accepted"))
        except urllib.error.HTTPError as err:
            msg = json.loads(err.read()).get("detail", "")
            results.append(check("no description and no painted area refused", err.code == 400 and "paint" in msg, f"{err.code} {msg}"))
    finally:
        srv.terminate()
        srv.wait(timeout=10)
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
