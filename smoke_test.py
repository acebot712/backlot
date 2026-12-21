"""Fast end-to-end smoke test, no real models: starts a test-mode server (port 8766, state and config in .test/),
drives image, video and the Director flow through the API, and checks the outputs and the config file.

Run: cd ~/Projects/local-studio && uv run python smoke_test.py
Add STUDIO_PLANNER_MODEL=/path/to/tiny-mlx-model to also check the planner's JSON with a tiny LLM.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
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


def start_server():
    srv = subprocess.Popen([sys.executable, str(APP / "server.py")], cwd=APP, env=dict(os.environ, STUDIO_TEST="1"),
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


def config_checks():
    """Unit-level: the migration reads the home folder, which the API under test mode must never touch."""
    sys.path.insert(0, str(APP))
    import config
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        old, new = Path(tmp) / "old", Path(tmp) / "new"
        old.mkdir()
        (old / "jobs.json").write_text("{}")
        c = config.load(old / "config.json")
        written = json.loads((old / "config.json").read_text())
        results.append(check("existing install keeps today's locations", written == config.LEGACY and c["library"] == old.resolve()
                             and c["images"] == (Path.home() / "ComfyUI-Shared" / "output").resolve()
                             and c["ltx_model"] == (Path.home() / "video-gen" / "models" / "ltx-2.5-mlx-q8").resolve(), str(written)))
        c = config.load(new / "config.json")
        results.append(check("new install defaults under Backlot's folder", all(v.is_relative_to(new.resolve()) for v in c.values()
                                                                                if isinstance(v, Path)), str(c)))
        results.append(check("new install runs its own ComfyUI from tools on port 8190",
                             c["comfyui"] == new.resolve() / "tools" / "ComfyUI" and c["comfyui_port"] == 8190, str(c)))
        pre = Path(tmp) / "pre"  # an existing install whose config was written before the ComfyUI keys existed
        pre.mkdir()
        (pre / "jobs.json").write_text("{}")
        before = {k: v for k, v in config.LEGACY.items() if not k.startswith("comfyui")}
        before["videos"] = str(Path(tmp) / "my-videos")
        (pre / "config.json").write_text(json.dumps(before))
        c = config.load(pre / "config.json")
        written = json.loads((pre / "config.json").read_text())
        results.append(check("older config gains the ComfyUI keys, pointing at the existing ComfyUI", written == dict(config.LEGACY, videos=before["videos"])
                             and c["comfyui"] == (Path.home() / "ComfyUI-Installs" / "ComfyUI" / "ComfyUI").resolve()
                             and c["comfyui_python"] == Path.home() / "ComfyUI-Installs" / "ComfyUI" / "ComfyUI" / ".venv" / "bin" / "python3"
                             and c["comfyui_port"] == 8190, str(written)))
        ext = Path(tmp) / "external-drive" / "models"
        cfg = json.loads((new / "config.json").read_text())
        cfg["models"] = str(ext)
        (new / "config.json").write_text(json.dumps(cfg))
        c = config.load(new / "config.json")
        results.append(check("model storage can move", c["ltx_model"] == ext.resolve() / "ltx-2.5-mlx-q8"
                             and c["planner_model"] == ext.resolve() / "qwen3.5-9b-mlx-8bit" and json.loads((new / "config.json").read_text()) == cfg,
                             str(c)))
    return results


def comfyui_checks():
    """Unit-level: how Backlot launches its own ComfyUI, without starting it."""
    sys.path.insert(0, str(APP))
    import comfyui
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        cfg = {"comfyui": t / "ComfyUI", "comfyui_python": t / "py" / "python", "comfyui_port": 8190,
               "images": t / "my images", "models": t / "drive" / "models"}
        c = comfyui.ComfyUI(cfg, t / "state")
        cmd = c.command()
        flag = lambda name: cmd[cmd.index(name) + 1] if name in cmd else None
        results.append(check("ComfyUI launches headless on its own port", cmd[:2] == [str(cfg["comfyui_python"]), str(cfg["comfyui"] / "main.py")]
                             and flag("--listen") == "127.0.0.1" and flag("--port") == "8190" and "--disable-auto-launch" in cmd
                             and c.url == "http://127.0.0.1:8190", " ".join(cmd)))
        results.append(check("ComfyUI writes only to Backlot's folders", flag("--output-directory") == str(cfg["images"])
                             and all(Path(flag(f)).is_relative_to(t / "state") for f in
                                     ("--input-directory", "--temp-directory", "--user-directory", "--extra-model-paths-config")), " ".join(cmd)))
        y = comfyui.extra_model_paths(cfg["models"])
        results.append(check("extra model paths point ComfyUI at model storage", f'base_path: {json.dumps(str(cfg["models"]))}' in y
                             and "  diffusion_models: |\n    diffusion_models\n" in y and "  text_encoders: |\n    text_encoders\n" in y
                             and "  vae: |\n    vae\n" in y, y))
        off = comfyui.ComfyUI(dict(cfg, comfyui_python=t / "never-run"), t / "state", enabled=False)
        try:
            off.ensure()
            refused = False
        except RuntimeError:
            refused = True
        results.append(check("test mode refuses to start ComfyUI", refused and off.proc is None and not off.up()
                             and not (t / "state").exists()))
    return results


def main():
    shutil.rmtree(APP / ".test", ignore_errors=True)
    real_cfg = APP / "config.json"
    real_before = real_cfg.read_bytes() if real_cfg.exists() else None
    results = config_checks() + comfyui_checks()
    srv = start_server()
    try:
        test_cfg = APP / ".test" / "config.json"
        results.append(check("test config written when missing", test_cfg.is_file()))
        sys.path.insert(0, str(APP))
        import config
        cfg = config.load(test_cfg, migrate=False)
        results.append(check("test mode locations stay in .test", all(v.is_relative_to((APP / ".test").resolve()) for v in cfg.values()
                                                                      if isinstance(v, Path)), str(cfg)))
        images, videos = cfg["images"], cfg["videos"]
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
        files = [images / r.get("start", {}).get("file", "x"), images / r.get("final", {}).get("file", "x"),
                 videos / r.get("file", "x")]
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
        results.append(check("test uploads stay in .test", Path(mask).resolve().is_relative_to(cfg["library"]), mask))
        try:
            call(f"/api/jobs/{img['id']}/edit", {"instruction": "x", "mask": "data:image/jpeg;base64,AAAA"})
            results.append(check("bad mask rejected", False, "accepted a JPEG mask"))
        except urllib.error.HTTPError as err:
            results.append(check("bad mask rejected", err.code == 400, str(err.code)))

        # a relocated output folder, set by editing the config, is where new images land and are served from
        stop_server(srv)
        moved = Path(tempfile.mkdtemp(prefix="backlot-images-"))
        raw = json.loads(test_cfg.read_text())
        raw["images"] = str(moved)
        # a ComfyUI that would leave a marker if test mode ever launched it
        fake = APP / ".test" / "fake-comfyui"
        fake.mkdir()
        (fake / "main.py").write_text("")
        launcher = fake / "python"
        launcher.write_text(f"#!/bin/sh\ntouch '{fake / 'launched'}'\n")
        launcher.chmod(0o755)
        raw["comfyui"], raw["comfyui_python"] = str(fake), str(launcher)
        test_cfg.write_text(json.dumps(raw))
        srv = start_server()
        img2 = wait(call("/api/image", {"prompt": "a relocated cube", "size": "1:1"})[0]["id"])
        results.append(check("test mode never starts ComfyUI", not (fake / "launched").exists() and call("/api/jobs")["comfy"] is False))
        f = (img2.get("result") or {}).get("file", "x")
        try:
            served = urllib.request.urlopen(BASE + img2["result"]["url"], timeout=10).status == 200
        except Exception:
            served = False
        results.append(check("relocated image folder is honored", img2["status"] == "done" and (moved / f).is_file() and served,
                             img2.get("error", "") or f))
        old = next((x for x in call("/api/jobs")["jobs"] if x["id"] == img["id"]), None)
        results.append(check("job list survives a restart", old is not None))
        shutil.rmtree(moved, ignore_errors=True)
    finally:
        stop_server(srv)
    after = real_cfg.read_bytes() if real_cfg.exists() else None
    results.append(check("test mode leaves the real config alone", after == real_before))
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
