"""Fast end-to-end smoke test, no real models: starts a test-mode server (port 8766, state in .test/),
drives image, video, the Director flow and a two-Shot Cut Scene through the API, and checks the outputs.
It restarts the test server once near the end to check that Scenes persist.

Run: cd ~/Projects/local-studio && uv run python smoke_test.py
Add STUDIO_PLANNER_MODEL=/path/to/tiny-mlx-model to also check the planner's JSON with a tiny LLM.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent
PORT = os.environ.get("STUDIO_TEST_PORT", "8766")  # set a different port to run several test servers at once
BASE = f"http://127.0.0.1:{PORT}"


def call(path, body=None, method=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method=method)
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


def start_server():
    """Start the test-mode server on the existing .test/ state and wait until it answers."""
    env = dict(os.environ, STUDIO_TEST="1")
    srv = subprocess.Popen([sys.executable, str(APP / "server.py")], cwd=APP, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    for _ in range(60):
        try:
            call("/api/jobs")
            break
        except Exception:
            time.sleep(0.2)
    return srv


def stop_server(srv):
    srv.terminate()
    srv.wait(timeout=10)


def probe(path):
    """Duration in seconds, stream types and video size/frame rate of a media file, via ffprobe."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    v = next((x for x in data["streams"] if x["codec_type"] == "video"), {})
    return {"duration": float(data["format"]["duration"]), "types": [x["codec_type"] for x in data["streams"]],
            "width": v.get("width"), "height": v.get("height"), "fps": v.get("r_frame_rate")}


def scene_checks(results, brief, d):
    """A two-Shot Cut Scene: start it from a finished Director Shot, add a Cut, review and render its Plan, assemble it."""
    foxy = call("/api/elements", {"name": "Foxy", "kind": "character",
                                  "image": str(APP / ".test" / "images" / d["result"]["start"]["file"])})
    try:
        sc = call("/api/scenes", {"from_job": d["id"], "name": "Fox story"})
        st = sc.get("settings") or {}
        results.append(check("scene starts from a finished Director Shot",
                             sc.get("name") == "Fox story" and [(e["shot"], e["join"]) for e in sc.get("entries", [])] == [(d["id"], None)]
                             and st.get("who") == brief["who"] and st.get("where") == brief["where"] and st.get("res") == "480p"
                             and st.get("elements") == ["Foxy"], json.dumps(sc)[:400]))
        try:
            call(f"/api/scenes/{sc['id']}/shots", {"what": "x", "join": "dissolve"})
            results.append(check("unknown join rejected", False, "accepted a dissolve"))
        except urllib.error.HTTPError as err:
            results.append(check("unknown join rejected", err.code == 400, str(err.code)))

        p2 = wait(call(f"/api/scenes/{sc['id']}/shots", {"what": "turns and runs into the trees", "join": "cut"})["id"])
        pl2 = (p2.get("result") or {}).get("plan") or {}
        pb = ((p2.get("runner_inputs") or {}).get("plan") or {}).get("prompt", "")
        results.append(check("added Shot asks only what happens next; who and where carry over to the plan brief",
                             p2["status"] == "done" and "WHO: Foxy, a small fox" in pb and "WHERE: a snowy forest" in pb
                             and "WHAT: turns and runs into the trees" in pb and "ASPECT RATIO: 16:9" in pb, pb or p2.get("error", "")))
        mid = call(f"/api/scenes/{sc['id']}")
        results.append(check("new Shot waits for Plan approval before rendering",
                             len(mid["entries"]) == 1 and [x["job"] for x in mid.get("pending", [])] == [p2["id"]]
                             and not any(j["type"] == "director" and (j["params"].get("scene") or {}).get("id") == sc["id"]
                                         for j in call("/api/jobs")["jobs"]), json.dumps(mid)[:400]))

        d2 = wait(call("/api/director/render", dict(p2["params"], plan_id=p2["id"], plan=pl2))["id"])
        sc2 = call(f"/api/scenes/{sc['id']}")
        ri2 = d2.get("runner_inputs") or {}
        r2 = d2.get("result") or {}
        own_start = str(APP / ".test" / "images" / (r2.get("start") or {}).get("file", "x"))
        results.append(check("rendered Cut Shot is linked into the Scene with its own start frame and the Scene's Elements",
                             d2["status"] == "done" and [(e["shot"], e["join"]) for e in sc2["entries"]] == [(d["id"], None), (d2["id"], "cut")]
                             and not sc2.get("pending") and (ri2.get("video") or {}).get("start_image") == own_start
                             and (ri2.get("start_frame") or {}).get("refs") == [foxy["image"]]
                             and (ri2.get("start_frame") or {}).get("size") == "16:9",
                             d2.get("error", "") or json.dumps(sc2)[:400]))

        shots = [d, d2]
        originals = []
        for j in shots:
            r = j["result"]
            originals += [APP / ".test" / "videos" / r["file"], APP / ".test" / "images" / r["start"]["file"],
                          APP / ".test" / "images" / r["final"]["file"]]
        before = {f: (f.stat().st_size, f.stat().st_mtime_ns) for f in originals}
        a = wait(call(f"/api/scenes/{sc['id']}/assemble", {})["id"])
        out = APP / ".test" / "videos" / ((a.get("result") or {}).get("file") or "x")
        want = sum(probe(APP / ".test" / "videos" / j["result"]["file"])["duration"] for j in shots)
        got = probe(out) if out.is_file() else {"duration": 0, "types": []}
        results.append(check("assembled Scene is one video as long as its Shots, with sound, at the Scene's size and frame rate",
                             a["status"] == "done" and a["type"] == "assemble" and abs(got["duration"] - want) < 0.25
                             and "audio" in got["types"] and (got.get("width"), got.get("height"), got.get("fps")) == (864, 480, "24/1"),
                             a.get("error", "") or f"want {want:.2f}s got {json.dumps(got)}"))
        results.append(check("original Shots unchanged after assembling",
                             all(f.is_file() and (f.stat().st_size, f.stat().st_mtime_ns) == before[f] for f in originals),
                             str([str(f) for f in originals if not f.is_file()])))
        return sc["id"], a["id"]
    finally:
        call(f"/api/elements/{foxy['id']}", method="DELETE")
        Path(foxy["image"]).unlink(missing_ok=True)  # uploads/ is shared with the real studio


def main():
    shutil.rmtree(APP / ".test", ignore_errors=True)
    srv = start_server()
    results = []
    try:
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
        scene_id, assembly_id = scene_checks(results, brief, d)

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

        stop_server(srv)  # every job above is finished, so a restart interrupts nothing
        srv = start_server()
        listed = call("/api/scenes")["scenes"]
        back = next((x for x in listed if x["id"] == scene_id), {})
        results.append(check("scene survives a restart", len(back.get("entries", [])) == 2 and back.get("assemblies") == [assembly_id]
                             and call(f"/api/scenes/{scene_id}")["name"] == "Fox story", json.dumps(listed)[:400]))
    finally:
        stop_server(srv)
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
