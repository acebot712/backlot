"""Fast end-to-end smoke test, no real models: starts a test-mode server (port 8766, state and config in .test/),
drives image, video and the Director flow through the API, and checks the outputs and the config file. Then runs the
backlot command against another test-mode server on a spare port (start, start again, status, stop, stop again).
Also drives a three-Shot Scene (a Cut, then a Continue) through the API, edits it (rename, replace, reorder, remove,
Collections, search, Extend, delete with and without the Trash) and checks that Scenes persist across a restart.
It also runs the test files that need no server (models_test.py, estimates_test.py, queue_test.py, films_test.py,
ltx_test.py: each also runs on its own), setup's checks (setup_test.py: fake machine facts, a fake model folder, no network) and the install script's
(install_test.py: install.sh, update and uninstall against local file:// tarballs in a temporary HOME).

Run: cd ~/Projects/backlot && uv run python smoke_test.py
Add STUDIO_PLANNER_MODEL=/path/to/tiny-mlx-model to also check the planner's JSON with a tiny LLM.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import checks
from checks import check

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


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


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


def config_checks():
    """Unit-level: reading and writing config.json, in temporary folders only."""
    sys.path.insert(0, str(APP))
    import config
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        old, new = Path(tmp) / "old", Path(tmp) / "new"
        old.mkdir()
        mine = dict(config.DEFAULTS, library=".", images=str(Path(tmp) / "my-images"), models=str(Path(tmp) / "my-models"))
        (old / "config.json").write_text(json.dumps(mine))
        before = (old / "config.json").read_bytes()
        c = config.load(old / "config.json")
        results.append(check("an existing config.json is read as it is and left unchanged",
                             (old / "config.json").read_bytes() == before and c["library"] == old.resolve()
                             and c["images"] == (Path(tmp) / "my-images").resolve()
                             and c["ltx_model"] == (Path(tmp) / "my-models" / "ltx-2.5-mlx-q8").resolve(), str(c)))
        c = config.load(new / "config.json")
        results.append(check("new install defaults under Backlot's folder", all(v.is_relative_to(new.resolve()) for v in c.values()
                                                                                if isinstance(v, Path)), str(c)))
        named = Path(tmp) / "named"
        named.mkdir()
        (named / "config.json").write_text(json.dumps(dict(config.DEFAULTS, enhance_model="my-writer")))
        results.append(check("Improve uses the planner's model unless config.json names its own",
                             c["enhance_model"] == c["planner_model"]
                             and config.load(named / "config.json")["enhance_model"] == named.resolve() / "models" / "my-writer", str(c)))
        results.append(check("new install runs its own ComfyUI from tools on port 8190",
                             c["comfyui"] == new.resolve() / "tools" / "ComfyUI" and c["comfyui_port"] == 8190, str(c)))
        pre = Path(tmp) / "pre"  # a config written before the ComfyUI keys existed
        pre.mkdir()
        before = {k: v for k, v in mine.items() if not k.startswith("comfyui")}
        (pre / "config.json").write_text(json.dumps(before))
        c = config.load(pre / "config.json")
        written = json.loads((pre / "config.json").read_text())
        results.append(check("older config gains the missing keys with their defaults, keeping its own",
                             written == dict(config.DEFAULTS, **before) and c["comfyui"] == pre.resolve() / "tools" / "ComfyUI"
                             and c["images"] == (Path(tmp) / "my-images").resolve() and c["comfyui_port"] == 8190, str(written)))
        ext = Path(tmp) / "external-drive" / "models"
        cfg = json.loads((new / "config.json").read_text())
        cfg["models"] = str(ext)
        (new / "config.json").write_text(json.dumps(cfg))
        c = config.load(new / "config.json")
        results.append(check("model storage can move", c["ltx_model"] == ext.resolve() / "ltx-2.5-mlx-q8"
                             and c["planner_model"] == ext.resolve() / "qwen3.5-9b-mlx-8bit" and json.loads((new / "config.json").read_text()) == cfg,
                             str(c)))
    results.append(check("port and test mode come from the environment", config.test_mode_and_port({}) == (False, 8765)
                         and config.test_mode_and_port({"BACKLOT_PORT": "9001"}) == (False, 9001)
                         and config.test_mode_and_port({"STUDIO_TEST": "1", "BACKLOT_PORT": "9001"}) == (True, 8766)
                         and config.test_mode_and_port({"STUDIO_TEST": "1", "STUDIO_TEST_PORT": "8822"}) == (True, 8822)))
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


def spare_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def launcher_checks():
    """The backlot command, run as the Creator would, against a test-mode server on a spare port (never 8765)."""
    port = spare_port()
    env = dict(os.environ, STUDIO_TEST="1", BACKLOT_NO_OPEN="1")
    env.pop("STUDIO_TEST_PORT", None)

    def backlot(*args):
        r = subprocess.run([sys.executable, str(APP / "backlot.py"), *args, "--port", str(port), "--no-open"], cwd=APP, env=env,
                           capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def health():
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
                return json.loads(r.read())
        except Exception:
            return None

    def alive(pid):
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False

    results = []
    pid = None
    try:
        code, out = backlot()
        h = health()
        pid = h and h.get("pid")
        results.append(check("backlot starts and returns once ready", code == 0 and h is not None and h.get("name") == "Backlot"
                             and h.get("port") == port and h.get("test") is True, out))
        code, out = backlot()
        h2 = health()
        results.append(check("backlot again does not start a second copy", code == 0 and "already running" in out
                             and h2 is not None and h2.get("pid") == pid, out))
        code, out = backlot("status")
        results.append(check("backlot status reports running", code == 0 and "running" in out and "not running" not in out, out))
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "cube"
            code, out = backlot("image", "a test cube", "--size", "16:9", "--out", str(target))
            saved = target.with_suffix(".png")
            results.append(check("backlot image makes one image, waits and saves it where asked",
                                 code == 0 and saved.is_file() and saved.stat().st_size > 0 and str(saved.resolve()) in out, out))
            code, out = backlot("video", "a test wave", "--seconds", "2", "--out", tmp, "--json")
            made = [f for f in Path(tmp).glob("*.mp4")]
            results.append(check("backlot video saves into a folder under Backlot's own name, and --json prints the Job",
                                 code == 0 and len(made) == 1 and '"status": "done"' in out and str(made[0].resolve()) in out, out))
        code, out = backlot("video", "x", "--seconds", "99")
        results.append(check("backlot video passes on a refusal in Backlot's own words", code == 1 and "Length must be 1 to 20 seconds." in out, out))
        code, out = backlot("image", "x", "--ref", "/no/such/picture.png")
        results.append(check("backlot image names a reference file that is not there", code == 1 and "not found: /no/such/picture.png" in out, out))
        code, out = backlot("jobs")
        results.append(check("backlot jobs lists the latest Jobs", code == 0 and out.count(" done ") >= 2 and " image " in out, out))
        code, out = backlot("help")
        results.append(check("backlot help lists every command, setup, update and uninstall included",
                             code == 0 and all(f"backlot {c}" in out for c in ("stop", "status", "image", "video", "jobs", "setup", "update",
                                                                                "uninstall")) and "docs/api.md" in out, out))
        code, out = backlot("stop")
        end = time.time() + 10
        while pid and alive(pid) and time.time() < end:
            time.sleep(0.2)
        results.append(check("backlot stop quits the server", code == 0 and health() is None and not (pid and alive(pid)), out))
        code, out = backlot("stop")
        results.append(check("backlot stop when stopped is a no-op", code == 0 and "not running" in out, out))
        code, out = backlot("status")
        results.append(check("backlot status reports not running", code == 1 and "not running" in out, out))
        with tempfile.TemporaryDirectory() as tmp:
            code, out = backlot("image", "a test cube", "--out", tmp)
            pid = (health() or {}).get("pid")
            results.append(check("backlot image starts Backlot when it is not running", code == 0 and pid and len(list(Path(tmp).glob("*.png"))) == 1, out))
        backlot("stop")
    finally:
        if pid and alive(pid):  # only the test server this check started
            os.kill(pid, 15)
    return results


def reject_reason(text):
    """Paste text that should be refused; return (status, reason) or (200, None) if it was accepted."""
    try:
        call("/api/recipe/parse", {"text": text})
        return 200, None
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read()).get("detail", "")


def recipe_checks(img, d, brief, pl):
    """Recipes: copy a Generation as text, paste it back, get the same request."""
    out = []
    first = APP / ".test" / "library" / "images" / img["result"]["file"]
    el = call("/api/elements", {"name": "Foxy", "kind": "character", "image": str(first)})
    try:
        ibody = {"prompt": "@Foxy sits on a test cube", "size": "4:3", "quality": "max", "seed": 1234,
                 "style": "watercolor", "genre": "auto", "color": "pastel"}
        ij = wait(call("/api/image", dict(ibody, refs=[]))[0]["id"])
        vbody = {"prompt": "a test clip of @Foxy\nsecond line", "size": "9:16", "res": "480p", "fps": 25, "quality": "draft",
                 "seconds": "3", "seed": 77, "style": "cinematic", "genre": "drama", "color": "warm", "tempo": "slowmo",
                 "camera": "orbit", "language": "Japanese"}
        vj = wait(call("/api/video", dict(vbody, image=str(first)))[0]["id"])
        texts = {k: call(f"/api/jobs/{j['id']}/recipe")["recipe"] for k, j in (("image", ij), ("video", vj), ("director", d))}

        p = call("/api/recipe/parse", {"text": texts["image"]})
        req = p.get("request", {})
        out.append(check("recipe round trip: image", texts["image"].startswith("Backlot Recipe v1") and p.get("endpoint") == "/api/image"
                         and all(req.get(k) == v for k, v in ibody.items()) and p.get("elements") == ["Foxy"]
                         and not p.get("missing_elements"), texts["image"] + "\n" + json.dumps(p)))

        p = call("/api/recipe/parse", {"text": texts["video"]})
        req = p.get("request", {})
        out.append(check("recipe round trip: video", p.get("endpoint") == "/api/video" and all(req.get(k) == v for k, v in vbody.items()),
                         texts["video"] + "\n" + json.dumps(p)))
        out.append(check("recipe asks to re-attach the Creator's own images", "(your image)" in texts["video"] and req.get("image") is None
                         and any(r.get("field") == "image" for r in p.get("reattach", [])) and p.get("warnings"), json.dumps(p)))

        p = call("/api/recipe/parse", {"text": texts["director"]})
        req = p.get("request", {})
        want = {k: v for k, v in brief.items()}
        out.append(check("recipe round trip: Director Shot with its Plan", p.get("endpoint") == "/api/director/render"
                         and all(req.get(k) == v for k, v in want.items()) and req.get("seed") == d["seed"]
                         and req.get("plan") == {k: str(pl.get(k, "")) for k in ("title", "camera_move", "start_frame", "final_frame", "motion", "why")}
                         and p.get("elements") == ["Foxy"], texts["director"] + "\n" + json.dumps(p)))

        home, app = str(Path.home()), str(APP)
        leaks = [k for k, t in texts.items() if home in t or app in t or "/Users/" in t or "uploads/" in t
                 or any(ext in t.lower() for ext in (".png", ".jpg", ".jpeg", ".webp", ".mp4"))]
        out.append(check("recipes contain no file paths", not leaks, f"{leaks}: " + "\n".join(texts[k] for k in leaks)))

        p = call("/api/recipe/parse", {"text": texts["image"].replace("Foxy", "Ghost")})
        out.append(check("recipe naming a missing Element loads with a warning", p.get("missing_elements") == ["Ghost"]
                         and any("@Ghost" in w for w in p.get("warnings", [])) and p["request"].get("prompt") == "@Ghost sits on a test cube",
                         json.dumps(p)))

        nj = wait(call("/api/image", {"prompt": "@Foxy on a hill", "model": "noobai", "quality": "draft"})[0]["id"])
        ntext = call(f"/api/jobs/{nj['id']}/recipe")["recipe"]
        nreq = call("/api/recipe/parse", {"text": ntext}).get("request", {})
        out.append(check("a text-only image model reads an @mention as the name alone",
                         nj["status"] == "done" and nj["run"]["prompt"].startswith("Foxy on a hill") and nj["run"]["refs"] == [],
                         json.dumps(nj.get("run"))))
        from studio import flux as fx_reads, models as md_reads
        rj = wait(call("/api/image", {"prompt": "@Foxy on a hill", "model": "fineporn", "quality": "draft", "refs": [str(first)]})[0]["id"])
        rcan = next(m for m in call("/api/options")["image_models"] if m["id"] == "fineporn")
        three = fx_reads.read_passes("They shake hands.", [{"name": "Dock", "kind": "location"}, {"name": "Ana", "kind": "character"},
                                                         {"name": "Ben", "kind": "character"}], ["dock.png", "ana.png", "ben.png"])
        pair = fx_reads.read_passes("They shake hands.", [{"name": "Ana", "kind": "character"}, {"name": "", "kind": "picture"}], ["ana.png", "x.png"])
        one = fx_reads.read_passes("She waves.", [{"name": "Dock", "kind": "location"}, {"name": "Ana", "kind": "character"}], ["dock.png", "ana.png"])
        was_probe = md_reads._probe
        md_reads.use(md_reads.only("fineporn"))  # the Model without its add-on: text only, as before
        try:
            bare = (md_reads.can_here("fineporn")["refs"], md_reads.reads_here("fineporn"))
            md_reads.use(md_reads.only("fineporn", "wai", "krea2_edit", "borrow"))  # as on a Mac with the add-on
            lent = (md_reads.reader_for("wai"), md_reads.reader_for("fineporn"), md_reads.reader_for("flux"), md_reads.can_here("wai").get("reads_by"),
                    md_reads.can_here("wai")["refs"], "references through FinePorn" in md_reads.about_here("wai"))
            lent_run = __import__("studio.presets", fromlist=["resolve"]).resolve("image", {"prompt": "a fox on a hill", "model": "wai", "refs": ["fox.png"]})
            lent_plain = __import__("studio.presets", fromlist=["resolve"]).resolve("image", {"prompt": "a hill", "model": "wai", "refs": []})
            lent_word = None
            try:
                md_reads.admit("image", {"prompt": "a child in a park", "model": "wai", "refs": ["a.png"], "size": "1:1", "quality": "fast"})
            except Exception as e:
                lent_word = getattr(e, "detail", str(e))
        finally:
            md_reads.use(was_probe)
        out.append(check("a Model that reads text only is given references through one that reads them, and is then held to that Model's rules",
                         lent == ("fineporn", "fineporn", None, "FinePorn", 3, True) and lent_run.get("read") == [{"name": "", "kind": "picture"}]
                         and len(lent_run["refs"]) == 1 and "read" not in lent_plain and md_reads.reader_for("wai") is None
                         and "adult characters only" in (lent_word or "") and fx_reads.FINISH == 0.25, json.dumps([lent, lent_run, lent_plain, lent_word])))
        out.append(check("a Model that reads pictures takes Elements and reference images for one image: a place first, then one a pass",
                         rj["status"] == "done" and rj["run"]["prompt"].startswith("Foxy on a hill") and len(rj["run"]["refs"]) == 2
                         and rj["run"]["read"] == [{"name": "", "kind": "picture"}, {"name": "Foxy", "kind": "character"}]
                         and (rcan["can"]["refs"], rcan["can"]["elements"], rcan["can"].get("reads")) == (3, True, True) and "Elements" in rcan["about"]
                         and bare == (0, False)
                         and http_error(lambda: call("/api/image", {"prompt": "@Foxy", "model": "fineporn", "refs": [str(first)] * 3}))[0] == 400
                         and http_error(lambda: call("/api/image", {"prompt": "x", "model": "fineporn", "size": "ref", "refs": [str(first)]}))[0] == 400
                         and [x[1] for x in three] == [["dock.png", "ana.png"], [None, "ben.png"]] and "alone" in three[0][0]
                         and "shake hands" not in three[0][0] and three[1][0].endswith("They shake hands.") and "Ben is the person" in three[1][0]
                         and pair[0][1] == [] and "nobody in it" in pair[0][0] and "shake hands" not in pair[1][0] and pair[1][1] == [None, "ana.png"] and pair[2][1] == [None, "x.png"]
                         and len(one) == 1 and one[0][1] == ["dock.png", "ana.png"] and one[0][0].endswith("She waves."),
                         json.dumps([rj.get("run"), rcan["can"], bare, three, pair])))
        feed_js, jobs_js = (APP / "static" / "js" / "feed.js").read_text(), (APP / "static" / "js" / "jobs.js").read_text()
        out.append(check("a Film's layout pictures stay out of the feed: they are a step towards a picture, not one the Creator made",
                         "!isLayout(j)" in feed_js and "/^(cast|end)?layout:/" in jobs_js, ""))
        out.append(check("recipe carries the Model and Draft quality, and refuses a Model it does not know",
                         "Model: NoobAI-XL" in ntext and nreq.get("model") == "noobai" and nreq.get("quality") == "draft"
                         and "Model: FLUX Klein" in texts["image"] and "Model: LTX-2.5" in texts["video"]
                         and reject_reason(ntext.replace("Model: NoobAI-XL", "Model: Hologram"))[0] == 400, ntext))

        before = len(call("/api/jobs")["jobs"])
        bad = {"not a recipe": "a fox in the snow, cinematic",
               "unknown version": texts["image"].replace("Backlot Recipe v1", "Backlot Recipe v9", 1),
               "malformed line": texts["image"] + "\nthis line has no field",
               "unknown kind": texts["image"].replace("Kind: image", "Kind: hologram"),
               "no prompt": "Backlot Recipe v1\nKind: image\nSeed: 3"}
        got = {k: reject_reason(t) for k, t in bad.items()}
        after = len(call("/api/jobs")["jobs"])
        out.append(check("bad recipes rejected with a plain reason and nothing queued",
                         all(code == 400 and reason for code, reason in got.values()) and "version" in got["unknown version"][1].lower()
                         and before == after, json.dumps(got)))
    finally:
        call_delete(f"/api/elements/{el['id']}")
        Path(el["image"]).unlink(missing_ok=True)  # uploads/ is shared with the real studio
    return out


def call_delete(path):
    req = urllib.request.Request(BASE + path, method="DELETE")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def probe(path):
    """Duration in seconds, stream types and video size/frame rate of a media file, via ffprobe."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    v = next((x for x in data["streams"] if x["codec_type"] == "video"), {})
    return {"duration": float(data["format"]["duration"]), "types": [x["codec_type"] for x in data["streams"]],
            "width": v.get("width"), "height": v.get("height"), "fps": v.get("r_frame_rate")}


def scene_checks(results, brief, d):
    """A three-Shot Scene: start it from a finished Director Shot, add a Cut, review and render its Plan, add a Continue
    that reuses the Cut's final frame as its start, assemble it."""
    foxy = call("/api/elements", {"name": "Foxy", "kind": "character",
                                  "image": str(APP / ".test" / "library" / "images" / d["result"]["start"]["file"])})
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
        own_start = str(APP / ".test" / "library" / "images" / (r2.get("start") or {}).get("file", "x"))
        results.append(check("rendered Cut Shot is linked into the Scene with its own start frame and the Scene's Elements",
                             d2["status"] == "done" and [(e["shot"], e["join"]) for e in sc2["entries"]] == [(d["id"], None), (d2["id"], "cut")]
                             and not sc2.get("pending") and (ri2.get("video") or {}).get("start_image") == own_start
                             and (ri2.get("start_frame") or {}).get("refs") == [foxy["image"]]
                             and (ri2.get("start_frame") or {}).get("size") == "16:9",
                             d2.get("error", "") or json.dumps(sc2)[:400]))

        pl2_used = d2["params"]["plan"]
        results.append(check("Cut Shot's plan brief carries the previous Shot's final frame and motion and says Cut",
                             "PREVIOUS SHOT" in pb and d["params"]["plan"]["final_frame"] in pb
                             and d["params"]["plan"]["motion"] in pb and "JOIN: Cut" in pb, pb))

        # Continue: the next Shot starts exactly on d2's final frame, which is reused, not rendered again
        p3 = wait(call(f"/api/scenes/{sc['id']}/shots", {"what": "stops at the edge of a frozen lake", "join": "continue"})["id"])
        pl3 = (p3.get("result") or {}).get("plan") or {}
        pb3 = ((p3.get("runner_inputs") or {}).get("plan") or {}).get("prompt", "")
        results.append(check("Continue Shot's plan brief carries the previous Shot's final frame and motion and says Continue",
                             p3["status"] == "done" and "PREVIOUS SHOT" in pb3 and pl2_used["final_frame"] in pb3
                             and pl2_used["motion"] in pb3 and "JOIN: Continue" in pb3 and "WHAT: stops at the edge of a frozen lake" in pb3,
                             pb3 or p3.get("error", "")))
        results.append(check("Continue Shot's Plan describes the existing start frame (the previous final frame caption)",
                             pl3.get("start_frame") == pl2_used["final_frame"], json.dumps(pl3)[:400]))
        d3 = wait(call("/api/director/render", dict(p3["params"], plan_id=p3["id"], plan=dict(pl3, start_frame="something new")))["id"])
        ri3 = d3.get("runner_inputs") or {}
        r3 = d3.get("result") or {}
        prev_final = str(APP / ".test" / "library" / "images" / r2["final"]["file"])
        results.append(check("Continue Shot renders no start frame and its video starts on the previous Shot's final frame",
                             d3["status"] == "done" and "start_frame" not in ri3 and "final_frame" in ri3
                             and (ri3.get("video") or {}).get("start_image") == prev_final
                             and (r3.get("start") or {}).get("file") == r2["final"]["file"]
                             and (ri3.get("video") or {}).get("end_image") == str(APP / ".test" / "library" / "images" / (r3.get("final") or {}).get("file", "x"))
                             and d3["params"]["plan"]["start_frame"] == pl2_used["final_frame"],
                             d3.get("error", "") or json.dumps(ri3)[:600]))
        sc3 = call(f"/api/scenes/{sc['id']}")
        results.append(check("Scene shows the Continue Join",
                             [(e["shot"], e["join"]) for e in sc3["entries"]] == [(d["id"], None), (d2["id"], "cut"), (d3["id"], "continue")]
                             and not sc3.get("pending"), json.dumps(sc3)[:400]))

        shots = [d, d2, d3]
        originals = []
        for j in shots:
            r = j["result"]
            originals += [APP / ".test" / "library" / "videos" / r["file"], APP / ".test" / "library" / "images" / r["start"]["file"],
                          APP / ".test" / "library" / "images" / r["final"]["file"]]
        before = {f: (f.stat().st_size, f.stat().st_mtime_ns) for f in originals}
        a = wait(call(f"/api/scenes/{sc['id']}/assemble", {})["id"])
        out = APP / ".test" / "library" / "videos" / ((a.get("result") or {}).get("file") or "x")
        want = sum(probe(APP / ".test" / "library" / "videos" / j["result"]["file"])["duration"] for j in shots)
        got = probe(out) if out.is_file() else {"duration": 0, "types": []}
        results.append(check("assembled Scene is one video as long as its Shots, with sound, at the Scene's size and frame rate",
                             a["status"] == "done" and a["type"] == "assemble" and abs(got["duration"] - want) < 0.25
                             and "audio" in got["types"] and (got.get("width"), got.get("height"), got.get("fps")) == (864, 480, "24/1"),
                             a.get("error", "") or f"want {want:.2f}s got {json.dumps(got)}"))
        results.append(check("original Shots unchanged after assembling",
                             all(f.is_file() and (f.stat().st_size, f.stat().st_mtime_ns) == before[f] for f in originals),
                             str([str(f) for f in originals if not f.is_file()])))
        return sc["id"], a["id"], (d, d2, d3, p2, pl2)
    finally:
        call(f"/api/elements/{foxy['id']}", method="DELETE")
        Path(foxy["image"]).unlink(missing_ok=True)  # uploads/ is shared with the real studio


def retry_checks(results, brief, pl, images):
    """A Director render whose video step fails keeps its frames; a retry reuses the ones still made from the same
    prompt and renders again only what changed."""
    bad = wait(call("/api/director/render", dict(brief, plan=dict(pl, motion=pl["motion"] + " [[fail the test video]]")))["id"])
    part = bad.get("partial") or {}
    results.append(check("a failed Director video keeps both frames", bad["status"] == "failed" and "start" in part and "final" in part
                         and all((images / part[k]["file"]).is_file() for k in ("start", "final")), json.dumps(bad)[:400]))
    if "final" not in part:
        return
    again = wait(call("/api/director/render", dict(brief, plan=pl, retry_of=bad["id"]))["id"])
    r, ri = again.get("result") or {}, again.get("runner_inputs") or {}
    results.append(check("a Director retry reuses both frames and renders only the video",
                         again["status"] == "done" and r.get("start", {}).get("file") == part["start"]["file"]
                         and r.get("final", {}).get("file") == part["final"]["file"] and list(ri) == ["video"]
                         and ri["video"].get("start_image") == str(images / part["start"]["file"]), json.dumps(again)[:600]))
    changed = wait(call("/api/director/render", dict(brief, plan=dict(pl, final_frame=pl["final_frame"] + " At night."),
                                                     retry_of=bad["id"]))["id"])
    r, ri = changed.get("result") or {}, changed.get("runner_inputs") or {}
    results.append(check("a Director retry with an edited final frame renders that frame again and keeps the start frame",
                         changed["status"] == "done" and r.get("start", {}).get("file") == part["start"]["file"]
                         and r.get("final", {}).get("file") != part["final"]["file"] and sorted(ri) == ["final_frame", "video"],
                         json.dumps(changed)[:600]))
    fresh = wait(call("/api/director/render", dict(brief, plan=pl, retry_of=again["id"]))["id"])
    results.append(check("retry_of a finished render reuses nothing", fresh["status"] == "done"
                         and sorted(fresh.get("runner_inputs") or {}) == ["final_frame", "start_frame", "video"],
                         json.dumps(fresh)[:400]))


def workflow_checks(results, brief, pl):
    """Jobs queued with one workflow id are reported as one group by the jobs list, with done and remaining counts."""
    wf = {"id": "smoke-sheet-1", "name": "Smoke sheet", "total": 4}  # four steps announced, three queued: one still to come
    ids = [call("/api/image", {"prompt": "a test cube", "workflow": dict(wf, step="design")})[0]["id"],
           call("/api/video", {"prompt": "a test clip", "seconds": "2", "workflow": dict(wf, step="turnaround")})[0]["id"],
           call("/api/director/render", dict(brief, plan=pl, workflow=dict(wf, step="intro shot")))["id"]]
    group = next((w for w in call("/api/jobs")["workflows"] if w["id"] == wf["id"]), {})
    results.append(check("workflow jobs are grouped as soon as they are queued", group.get("jobs") == ids and group.get("total") == 4
                         and group.get("done", 0) + group.get("running", 0) + group.get("queued", 0) == 3
                         and group.get("remaining") == 4 - group.get("done", 0), json.dumps(group)))
    done = [wait(i) for i in ids]
    listed = call("/api/jobs")
    group = next((w for w in listed["workflows"] if w["id"] == wf["id"]), {})
    results.append(check("a workflow reports its done and remaining steps",
                         all(j["status"] == "done" for j in done) and group.get("name") == "Smoke sheet" and group.get("jobs") == ids
                         and (group.get("done"), group.get("remaining"), group.get("total")) == (3, 1, 4)
                         and (group.get("running"), group.get("queued"), group.get("failed"), group.get("cancelled")) == (0, 0, 0, 0),
                         json.dumps(group)))
    steps = [(j.get("workflow") or {}).get("step") for j in done]
    loose = [j for j in listed["jobs"] if j["id"] not in ids]
    results.append(check("workflow steps keep their labels, stay out of params, and other jobs are not grouped",
                         steps == ["design", "turnaround", "intro shot"] and not any("workflow" in j["params"] for j in done)
                         and loose and not any("workflow" in j for j in loose) and len(listed["workflows"]) == 1
                         and group.get("groups") == [] and [s["job"] for s in group.get("steps", [])] == ids, str(steps)))
    # groups and a plan: steps nest under their group, in the plan's order, and a planned step shows before it is queued
    plan = [{"step": "design", "group": "anchor"}, {"step": "side", "group": "views"}, {"step": "back", "group": "views"},
            {"step": "intro", "group": "clips"}]
    gw = {"id": "smoke-sheet-2", "name": "Grouped sheet"}
    back = call("/api/image", {"prompt": "a test cube", "workflow": dict(gw, step="back", group="views", plan=plan)})[0]["id"]
    design = call("/api/image", {"prompt": "a test cube", "workflow": dict(gw, step="design", group="anchor")})[0]["id"]
    intro = call("/api/video", {"prompt": "a test clip", "seconds": "2", "workflow": dict(gw, step="intro", group="clips")})[0]["id"]
    for i in (back, design, intro):
        wait(i)
    group = next((w for w in call("/api/jobs")["workflows"] if w["id"] == gw["id"]), {})
    results.append(check("workflow steps follow the plan, with the step not queued yet in its place",
                         [(s["group"], s["step"], s["job"]) for s in group.get("steps", [])]
                         == [("anchor", "design", design), ("views", "side", None), ("views", "back", back), ("clips", "intro", intro)]
                         and (group.get("total"), group.get("done"), group.get("remaining")) == (4, 3, 1), json.dumps(group)))
    results.append(check("workflow groups report their own done and total",
                         [(g["name"], g["done"], g["total"]) for g in group.get("groups", [])]
                         == [("anchor", 1, 1), ("views", 1, 2), ("clips", 1, 1)], json.dumps(group.get("groups"))))
    code, _ = http_error(lambda: call("/api/image", {"prompt": "a test cube", "workflow": {"id": "not ok!", "name": "x"}}))
    results.append(check("a workflow id with other characters is refused", code == 422, str(code)))


def http_error(fn):
    """Run a call expected to fail: (status code, parsed detail), or (None, None) if it succeeded."""
    try:
        fn()
        return None, None
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"{}").get("detail")


def scene_edit_checks(results, scene_id, shots, brief):
    """Rename, the replace warning before a Continue, reorder (checked in the next assembly's inputs), remove, collections
    and search on the three-Shot Scene; then Extend of the last Shot, and deleting Scenes with and without the Trash."""
    d, d2, d3, p2, pl2 = shots
    vids = APP / ".test" / "library" / "videos"
    imgs = APP / ".test" / "library" / "images"
    sid = scene_id
    sc = call(f"/api/scenes/{sid}", {"name": "  Fox tale "}, method="PATCH")
    code, _ = http_error(lambda: call(f"/api/scenes/{sid}", {"name": "  "}, method="PATCH"))
    results.append(check("scene can be renamed (an empty name is refused)", sc["name"] == "Fox tale" and code == 400
                         and call(f"/api/scenes/{sid}")["name"] == "Fox tale", f"{sc['name']} {code}"))
    e = sc["entries"]
    results.append(check("scene lists its Shots in order with their Joins and what happens in each",
                         [(x["shot"], x["join"], x["status"]) for x in e] == [(d["id"], None, "done"), (d2["id"], "cut", "done"), (d3["id"], "continue", "done")]
                         and e[1]["what"] == "turns and runs into the trees" and e[2]["url"] and not any(x["broken"] for x in e),
                         json.dumps(e)[:500]))

    # a new take of the middle Shot: render its Plan again (it joins the Scene at the end, like any Scene render)
    d2b = wait(call("/api/director/render", dict(p2["params"], plan_id=p2["id"], plan=pl2))["id"])
    before = [x["shot"] for x in call(f"/api/scenes/{sid}")["entries"]]
    code, detail = http_error(lambda: call(f"/api/scenes/{sid}/shots/{d2['id']}/replace", {"take": d2b["id"]}))
    after = [x["shot"] for x in call(f"/api/scenes/{sid}")["entries"]]
    results.append(check("replacing a Shot before a Continue returns a warning and changes nothing",
                         before == [d["id"], d2["id"], d3["id"], d2b["id"]] and code == 409 and "jump" in (detail or {}).get("warning", "")
                         and (detail or {}).get("continue_shot") == d3["id"] and after == before, f"{code} {detail} {after}"))
    sc = call(f"/api/scenes/{sid}/shots/{d2['id']}/replace", {"take": d2b["id"], "confirm": True})
    results.append(check("replace with confirm puts the new take in place, keeps the Join and flags the Continue after it",
                         [(x["shot"], x["join"], x["broken"]) for x in sc["entries"]]
                         == [(d["id"], None, False), (d2b["id"], "cut", False), (d3["id"], "continue", True)]
                         and any(j["id"] == d2["id"] for j in call("/api/jobs")["jobs"]), json.dumps(sc["entries"])[:500]))
    code, _ = http_error(lambda: call(f"/api/scenes/{sid}/shots/{d['id']}/replace", {"take": p2["id"], "confirm": True}))
    results.append(check("replace refuses a take that is not a finished Director Shot", code == 400, str(code)))

    # reorder: the next assembly takes the Shots in the new order
    code, _ = http_error(lambda: call(f"/api/scenes/{sid}/order", {"shots": [d["id"], d3["id"]]}))
    sc = call(f"/api/scenes/{sid}/order", {"shots": [d3["id"], d["id"], d2b["id"]]})
    a = wait(call(f"/api/scenes/{sid}/assemble", {})["id"])
    files = ((a.get("runner_inputs") or {}).get("assemble") or {}).get("files")
    want = [str(vids / j["result"]["file"]) for j in (d3, d, d2b)]
    results.append(check("reorder changes the next assembly's order (the first Shot loses its Join)",
                         code == 400 and [(x["shot"], x["join"]) for x in sc["entries"]] == [(d3["id"], None), (d["id"], "cut"), (d2b["id"], "cut")]
                         and a["status"] == "done" and files == want, f"{code} {files} {a.get('error')}"))

    # remove: the Shot leaves the Scene, not the Library
    sc = call_delete(f"/api/scenes/{sid}/shots/{d3['id']}")
    code, _ = http_error(lambda: call_delete(f"/api/scenes/{sid}/shots/no-such-shot"))
    results.append(check("removing a Shot takes it out of the Scene but keeps the Generation",
                         [x["shot"] for x in sc["entries"]] == [d["id"], d2b["id"]] and sc["entries"][0]["join"] is None and code == 404
                         and any(j["id"] == d3["id"] for j in call("/api/jobs")["jobs"]) and (vids / d3["result"]["file"]).is_file(),
                         f"{code} {json.dumps(sc['entries'])[:300]}"))
    sc = call(f"/api/scenes/{sid}/order", {"shots": [d2b["id"], d["id"]]})
    sc = call(f"/api/scenes/{sid}/order", {"shots": [d["id"], d2b["id"]]})

    # Collections and search
    c = call(f"/api/scenes/{sid}/collections", {"names": ["Stories", "stories", " Foxes "]})
    by_coll = [x["id"] for x in call("/api/scenes?collection=foxes")["scenes"]]
    by_text = [x["id"] for x in call("/api/scenes?q=Runs+TREES+tale")["scenes"]]
    none = call("/api/scenes?q=zebra")["scenes"]
    listed = next(x for x in call("/api/scenes")["scenes"] if x["id"] == sid)
    results.append(check("scenes go into Collections and are found by name, Shot text and Collection",
                         c["collections"] == ["Stories", "Foxes"] and listed["collections"] == ["Stories", "Foxes"]
                         and by_coll == [sid] and by_text == [sid] and none == [], f"{c} {by_coll} {by_text}"))

    # Extend the last Shot of a 720p Scene: the longer video takes its place, and a Continue can follow it
    code, _ = http_error(lambda: call(f"/api/scenes/{sid}/extend", {"seconds": 1}))  # 480p: LTX extend refuses it
    b720 = dict(brief, res="720p", seconds="2", what="raises the lantern high")
    pl = wait(call("/api/director/plan", b720)["id"])
    s720 = wait(call("/api/director/render", dict(b720, plan_id=pl["id"], plan=pl["result"]["plan"]))["id"])
    sb = call("/api/scenes", {"from_job": s720["id"], "name": "Lantern"})
    ext = wait(call(f"/api/scenes/{sb['id']}/extend", {"seconds": 1, "prompt": "the lantern flickers"})["id"])
    sb = call(f"/api/scenes/{sb['id']}")
    final = imgs / ((ext.get("result") or {}).get("final") or {}).get("file", "x")
    results.append(check("the last Shot can be extended: the longer video takes its place and the original stays a Generation",
                         code == 400 and ext["status"] == "done" and [(x["shot"], x["join"]) for x in sb["entries"]] == [(ext["id"], None)]
                         and ext["params"]["extend_of"] == s720["id"] and final.is_file()
                         and duration(vids / ext["result"]["file"]) > duration(vids / s720["result"]["file"]) + 0.5
                         and any(j["id"] == s720["id"] for j in call("/api/jobs")["jobs"]), ext.get("error", "") or json.dumps(sb)[:400]))
    pc = wait(call(f"/api/scenes/{sb['id']}/shots", {"what": "sets the lantern down", "join": "continue"})["id"])
    dc = wait(call("/api/director/render", dict(pc["params"], plan_id=pc["id"], plan=pc["result"]["plan"]))["id"])
    pb = ((pc.get("runner_inputs") or {}).get("plan") or {}).get("prompt", "")
    results.append(check("a Continue after an extended Shot starts on the extended video's last frame",
                         dc["status"] == "done" and ((dc.get("runner_inputs") or {}).get("video") or {}).get("start_image") == str(final)
                         and "the lantern flickers" in pb and [x["shot"] for x in call(f"/api/scenes/{sb['id']}")["entries"]] == [ext["id"], dc["id"]],
                         dc.get("error", "") or pb))

    # Delete: without the Trash flags every Shot stays; each flag only moves its own kind to the Trash
    trash = APP / ".test" / "trash"
    sc_keep = call("/api/scenes", {"from_job": s720["id"], "name": "Keep"})
    asm = wait(call(f"/api/scenes/{sc_keep['id']}/assemble", {})["id"])
    in_trash_before = sorted(x.name for x in trash.iterdir()) if trash.exists() else []  # deleted Elements' image copies
    r = call_delete(f"/api/scenes/{sc_keep['id']}")
    ids = {j["id"] for j in call("/api/jobs")["jobs"]}
    results.append(check("deleting a Scene without the Trash keeps its Shots and assemblies and their files",
                         r.get("trashed") == [] and not any(x["id"] == sc_keep["id"] for x in call("/api/scenes")["scenes"])
                         and {s720["id"], asm["id"]} <= ids and (vids / s720["result"]["file"]).is_file()
                         and (vids / asm["result"]["file"]).is_file()
                         and (sorted(x.name for x in trash.iterdir()) if trash.exists() else []) == in_trash_before, json.dumps(r)))
    asm_b = wait(call(f"/api/scenes/{sb['id']}/assemble", {})["id"])
    shot_files = [vids / ext["result"]["file"], final, vids / dc["result"]["file"], imgs / dc["result"]["final"]["file"]]
    r = call_delete(f"/api/scenes/{sb['id']}?trash_shots=true")
    ids = {j["id"] for j in call("/api/jobs")["jobs"]}
    in_trash = sorted(x.name.split("_", 1)[1] for x in trash.iterdir()) if trash.exists() else []
    results.append(check("deleting a Scene with trash_shots moves its Shots to the Trash and keeps its assemblies",
                         sorted(r.get("trashed", [])) == sorted([ext["id"], dc["id"]]) and not ({ext["id"], dc["id"]} & ids)
                         and asm_b["id"] in ids and (vids / asm_b["result"]["file"]).is_file()
                         and not any(f.exists() for f in shot_files) and all(f.name in in_trash for f in shot_files)
                         and (vids / s720["result"]["file"]).is_file(), f"{r} {in_trash}"))
    sc_a = call("/api/scenes", {"from_job": s720["id"], "name": "Assembly only"})
    asm_c = wait(call(f"/api/scenes/{sc_a['id']}/assemble", {})["id"])
    r = call_delete(f"/api/scenes/{sc_a['id']}?trash_assemblies=true")
    ids = {j["id"] for j in call("/api/jobs")["jobs"]}
    results.append(check("deleting a Scene with trash_assemblies moves only its assemblies to the Trash",
                         r.get("trashed") == [asm_c["id"]] and asm_c["id"] not in ids and s720["id"] in ids
                         and not (vids / asm_c["result"]["file"]).exists() and (vids / s720["result"]["file"]).is_file(), json.dumps(r)))
    return [d["id"], d2b["id"]], call(f"/api/scenes/{sid}")["assemblies"]


def admission_checks():
    """The rules a request must pass, asked of the modules that own them, with no server: each refuses in plain words
    before anything is queued. (What a Model can do is models_test.py's; these are about the request itself.)"""
    from studio import films, generations, llm, models, presets, scenes
    from studio.errors import Refused
    models.use(models.everything)

    def why(fn, *a, **kw):
        try:
            fn(*a, **kw)
        except Refused as e:
            return e.detail if e.status == 400 else f"status {e.status}"
        return None

    image = {"prompt": "a fox", "size": "1:1", "quality": "fast", "model": "flux", "seed": -1, "refs": []}
    video = {"prompt": "a fox runs", "size": "16:9", "res": "720p", "quality": "draft", "fps": 24, "seconds": "4", "model": "ltx",
             "seed": -1, "image": None, "end_image": None, "look_image": None}
    film = {"seconds": 20, "size": "16:9", "res": "480p", "fps": 24, "quality": "draft", "video_model": "ltx", "auto": False}
    scene = {"settings": {"who": "a fox", "where": "a hill", "size": "16:9", "res": "480p", "fps": 24, "quality": "draft",
                          "seconds": "4", "elements": []}}
    make = generations.make
    return [
        check("admission: an image or video request needs a prompt, settings the studio knows and a count it allows",
              why(make, "image", dict(image, prompt="  ")) == "Prompt is empty." and why(make, "video", dict(video, prompt="")) == "Prompt is empty."
              and why(make, "image", dict(image, quality="ultra")) == "Unknown size or quality."
              and why(make, "image", dict(image, size="5:7")) == "Unknown size or quality."
              and why(make, "video", dict(video, res="4k")) == "Unknown aspect ratio, resolution or quality."
              and why(make, "video", dict(video, seconds="21")) == "Length must be 1 to 20 seconds."
              and why(make, "image", image, 0) == "Count must be 1 to 4." and why(make, "image", image, 5) == "Count must be 1 to 4."
              and why(make, "plan", image) == "Kind must be image or video."),
        check("admission: a picture a request names must exist, and matching a reference needs one",
              why(make, "image", dict(image, size="ref")) == "\"Match first reference\" needs at least one reference image."
              and why(make, "image", dict(image, refs=["/nowhere/a.png"])) == "Reference image not found: /nowhere/a.png"
              and why(make, "video", dict(video, image="/nowhere/s.png")) == "Start image not found."
              and why(make, "video", dict(video, end_image="/nowhere/e.png")) == "End frame not found."
              and why(make, "video", dict(video, look_image="/nowhere/l.png")) == "Look reference not found."),
        check("admission: what the Model cannot do is refused by the same call, before the pictures are looked for",
              "makes images from text only" in (why(make, "image", dict(image, model="wai", refs=["/nowhere/a.png"])) or "")
              and "add a start frame" in (why(make, "video", dict(video, model="wan")) or "")),
        check("admission: a Film needs an idea, a length the studio makes and a video Model that can open a Shot on a picture",
              why(films.check_start, " ", film) == "Describe the film."
              and why(films.check_start, "a fox", dict(film, seconds=3)) == "A Film is from 4 seconds to 3 hours long."
              and why(films.check_start, "a fox", dict(film, seconds=3 * 3600 + 1)) == "A Film is from 4 seconds to 3 hours long."
              and why(films.check_start, "a fox", dict(film, video_model="nope")) == "Unknown video model."
              and why(films.check_start, "a fox", dict(film, image_model="nope")) == "Unknown image model."
              and why(films.check_start, "a fox", dict(film, image_model="realvis")) is None
              and films.picture_model({"settings": {}}) == "flux" and films.picture_model({"settings": {"image_model": "wai"}}) == "wai"
              and why(films.check_start, "a fox", dict(film, image_model="wai", redraw=2)) == "Redraw is from 0 (not at all) to 0.9."
              and films.redraw_strength({"settings": {"image_model": "wai", "redraw": 0.5}}) == 0.5
              and films.redraw_strength({"settings": {"image_model": "flux", "redraw": 0.5}}) == 0
              and films.redraw_strength({"settings": {"image_model": "wai"}}) == 0
              and "cannot make a Film" in (why(films.check_start, "a fox", dict(film, video_model="h3")) or "")
              and "at 320p or 480p or 720p" in (why(films.check_start, "a fox", dict(film, video_model="wan", res="1080p")) or "")
              and "adult characters only" in (why(films.check_start, "a child and a fox", dict(film, video_model="dasiwa")) or "")
              and why(films.check_start, "a fox lifts a lantern", film) is None
              and why(films.check_start, "a fox lifts a lantern", dict(film, seconds=None, size=None)) is None),
        check("admission: a Scene's next Shot needs what happens, a Join and a camera move the studio knows",
              why(scenes.plan_next_shot, scene, " ") == "Say what happens next."
              and why(scenes.plan_next_shot, scene, "it runs", "fade") == "Join must be one of: " + ", ".join(scenes.JOINS) + "."
              and why(scenes.plan_next_shot, scene, "it runs", "cut", None, "spin") == "Unknown camera move."
              and why(scenes.plan_next_shot, scene, "it runs", "cut", "99") == "Length must be 1 to 20 seconds."),
        check("admission: an Improve needs a prompt of a length the planner takes, a kind and a Model of that kind",
              why(llm.queue_enhance, " ", "image") == "Write a prompt to enhance."
              and why(llm.queue_enhance, "a fox", "song") == "Kind must be image, video or film."
              and why(llm.queue_enhance, "a fox", "film", "flux") == "Unknown model."
              and why(llm.queue_enhance, "x" * (presets.PROMPT_MAX + 1), "image") == "That prompt is too long to enhance."
              and why(llm.queue_enhance, "a fox", "image", "ltx") == "Unknown model."),
    ]


def guard_checks():
    """Only this Mac's own page and programs may use the server (studio/guard.py): a web page open in the browser that
    sends requests to 127.0.0.1, or points its own domain name there, is refused before any route runs."""
    def status(headers, path="/api/options", method="GET", body=None):
        req = urllib.request.Request(BASE + path, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
    own = f"http://127.0.0.1:{PORT}"
    post = {"Content-Type": "application/json"}
    made = status({**post, "Origin": "https://evil.example"}, "/api/image", "POST", json.dumps({"prompt": "from another site"}).encode())
    return [check("a script and Backlot's own page are let in",
                  status({}) == 200 and status({"Origin": own, "Sec-Fetch-Site": "same-origin"}) == 200
                  and status({"Host": f"localhost:{PORT}"}) == 200, ""),
            check("a request from another website is refused, whatever it asks for",
                  status({"Origin": "https://evil.example"}) == 403 and made == 403
                  and status({"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors"}, "/static/icon.png") == 403
                  and status({"Origin": "null"}) == 403
                  and not any(j["params"].get("prompt") == "from another site" for j in call("/api/jobs")["jobs"]), str(made)),
            check("a domain name pointed at this Mac is refused, and a page on another local port is too",
                  status({"Host": "evil.example"}) == 403 and status({"Host": f"evil.example:{PORT}"}) == 403
                  and status({"Origin": "http://127.0.0.1:9999"}) == 403
                  and status({"Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "cors"}) == 403, ""),
            check("following a link to Backlot from another site still opens the page",
                  status({"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}, "/") == 200, "")]


def next_step_checks():
    """What can be done with a finished Generation, asked of studio/nextsteps.py with no server: which steps, and for
    one that cannot be taken the same sentence its refusal gives."""
    from studio import edits, extend, models, nextsteps, recipes, scenes, sound
    from studio.errors import Refused

    def job(kind, status="done", **p):
        return {"id": "nx", "type": kind, "status": status, "params": p, "result": {"file": "missing.mp4"}}

    def steps(j):
        return {s["step"]: s for s in nextsteps.next_steps(j)}

    def refused(fn, *a):
        try:
            fn(*a)
        except Refused as e:
            return e.detail
        return None

    models.use(models.everything)
    img, vid, shot = job("image", model="wai", style="shoujo", size="1:1"), job("video", model="dasiwa", size="16:9", res="720p"), job("director", size="16:9", res="480p")
    si, sv, sd = steps(img), steps(vid), steps(shot)
    from studio.settings import VIDEO_DIR   # test mode: .test/
    probe = VIDEO_DIR / "missing.mp4"       # with its file there, only the size decides
    probe.write_bytes(b"x")
    try:
        odd = dict(steps(job("director", size="4:3", res="480p"))["extend"])
        fits = steps(job("director", size="16:9", res="720p"))["extend"]["ok"]
    finally:
        probe.unlink()
    out = [
        check("next steps: each kind of Generation has its own steps, in the viewer's order, and a Job that is not finished has none",
              list(si) == ["animate", "edit_region", "edit_all", "restyle", "variation", "element", "recipe"]
              and list(sv) == ["variation", "restyle", "extend", "sound", "reuse", "recipe"]
              and list(sd) == ["variation", "restyle", "extend", "sound", "scene", "reuse", "recipe"]
              and list(steps(job("extend", size="16:9", res="720p"))) == ["extend", "sound"] and list(steps(job("sound"))) == [] and list(steps(job("assemble", scene_id="s1"))) == ["sound", "open_scene"]
              and list(steps(job("assemble"))) == ["sound"]
              and nextsteps.next_steps(job("image", "running")) == [] and nextsteps.next_steps(job("plan")) == []),
        check("next steps: a step carries what it offers: the other Looks its Model draws, the sizes it makes, and who does the step",
              si["restyle"]["looks"] == [v for v in models.MODELS["wai"]["can"]["looks"] if v != "shoujo"] and sv["restyle"]["looks"] is None
              and sv["variation"]["sizes"] == models.MODELS["dasiwa"]["can"]["sizes"]
              and si["edit_all"]["by"] == "FLUX Klein" and steps(job("image", size="1:1"))["edit_all"]["by"] is None
              and sv["extend"]["by"] == "LTX-2.5" and steps(job("video", size="16:9", res="720p"))["extend"]["by"] is None),
        check("next steps: a step that cannot be taken gives the sentence its refusal gives",
              sv["extend"]["ok"] is False and sv["extend"]["why"] == extend.cannot_extend(vid) == "The video file for this Generation is missing."
              and sd["extend"]["why"] == extend.cannot_extend(shot)
              and odd["ok"] is False and odd["why"] == "This video can't be made longer at its size."
              and odd["detail"].startswith(odd["why"] + " Videos made at 720p") and fits is True
              and refused(extend.extend_params, "no-such-job", 2, "") == extend.cannot_extend(None) == "Only finished videos can be extended."
              and sv["sound"]["ok"] is False and sv["sound"]["why"] == sound.cannot_add_sound(vid) == "The video file for this Generation is missing."
              and refused(sound.sound_params, "no-such-job", "") == sound.cannot_add_sound(None) == "Only finished videos can be given sound."
              and sound.cannot_add_sound(job("image")) == "Only finished videos can be given sound."
              and sound.cannot_add_sound(job("assemble")) == "The video file for this Generation is missing." and sv["sound"]["by"] == "MMAudio"
              and refused(edits.queue_edit, "no-such-job", "x", "fast", None) == edits.cannot_edit(None) == "Only finished images can be edited."
              and refused(scenes.create, "no-such-job", "") == scenes.cannot_start(None) == "A Scene starts from a finished Director Shot."
              and recipes.cannot_copy(job("extend")) == "Only finished images, videos and Director Shots have a Recipe."
              and si["edit_region"]["ok"] and sd["scene"]["ok"] and si["recipe"]["ok"]),
        check("next steps: every Job says which Model made it, and a change to a picture is always FLUX Klein's",
              nextsteps.made_by(img) == {"id": "wai", "name": "WAI-illustrious", "said": "WAI-illustrious"}
              and nextsteps.made_by(job("image", edit_of="x", model="wai"))["id"] == "flux"
              and nextsteps.made_by(shot)["said"].startswith("FLUX Klein for the two frames")
              and nextsteps.made_by(job("extend"))["id"] == "ltx" and nextsteps.made_by(job("plan"))["said"].startswith("The planner")
              and nextsteps.made_by(job("assemble")) is None
              and nextsteps.made_by(job("sound")) == {"id": None, "name": None, "said": "MMAudio made the sound; the picture is the source video's"}
              and models.facts(job("sound", fps=16))["fps"] == 16
              and nextsteps.made_by(job("video", model="retired")) == {"id": "retired", "name": None, "said": "retired"}),
    ]
    models.use(models.only("ltx"))
    gone, old = steps(img), steps(job("video", model="retired", size="16:9", res="720p"))
    out.append(check("next steps: a step whose Model is not on this Mac says which one it needs, in a few words",
                     gone["edit_region"]["why"] == gone["edit_all"]["why"] == "Needs FLUX Klein, not installed yet"
                     and gone["variation"]["why"] == gone["restyle"]["why"] == "Needs WAI-illustrious, not installed yet"
                     and gone["animate"]["ok"] and gone["element"]["ok"]
                     and old["variation"]["ok"] is False and "retired" in old["variation"]["why"] and old["variation"]["sizes"] == []))
    models.use(models.only("flux"))
    out.append(check("next steps: making a clip longer needs LTX-2.5, whichever Model made the clip",
                     steps(vid)["extend"]["why"] == "Needs LTX-2.5, not installed yet"))
    models.use(models.only("ltx"))
    out.append(check("next steps: adding sound needs MMAudio, and the queue refuses it with where to read how to add it",
                     steps(vid)["sound"]["why"] == "Needs MMAudio, not installed yet" and models.missing("sound") == "mmaudio"
                     and "HANDOFF.md" in models.message("mmaudio") and models.engine(job("sound")) == "sound"
                     and models.engine(job("sound")) != models.engine(job("extend"))))
    models.use(models.everything)
    return out


def film_checks(videos):
    """A Film from one prompt, with stand-ins: Outline, cast and places, Storyboard, the pause, a redraw, video, the join."""
    out = []

    def until(fid, statuses, timeout=120):
        end = time.time() + timeout
        while time.time() < end:
            f = call(f"/api/films/{fid}")
            if f["status"] in statuses:
                return f
            time.sleep(0.3)
        raise TimeoutError(f"film {fid} stayed {f['status']}: {f.get('error')}")

    try:
        f = until(call("/api/films", {"prompt": "a hero finds a lantern", "seconds": 8})["id"], ("review", "failed"))
        shots = f["scenes"][0]["shots"] if f["scenes"] else []
        all_jobs = call("/api/jobs")["jobs"]
        mine = {j["params"]["film"]["key"]: j for j in all_jobs if (j["params"].get("film") or {}).get("id") == f["id"]}
        start, end = mine.get("start:0.0", {}), mine.get("end:0.1", {})
        srefs = (start.get("runner_inputs") or {}).get("image", {}).get("refs", [])
        erefs = (end.get("runner_inputs") or {}).get("image", {}).get("refs", [])
        out.append(check("film: the Outline, cast, places and Storyboard are made, then it waits for approval",
                         f["status"] == "review" and f["counts"]["frames"] == [3, 3] and f["counts"]["videos"] == [0, 2]
                         and f["cast"][0]["url"] and f["places"][0]["url"] and shots[0]["start_url"] and shots[1]["end_url"]
                         and not any(k.startswith("video") for k in mine), json.dumps(f["counts"]) + f.get("error", "")))
        out.append(check("film: a first frame is drawn from the cast and place pictures, a last frame from its first frame",
                         len(srefs) == 2 and srefs[0].endswith(mine["cast:0"]["result"]["file"]) and srefs[1].endswith(mine["place:0"]["result"]["file"])
                         and erefs and erefs[0].endswith(mine["start:0.1"]["result"]["file"])
                         and "<ref_image_0>" in start["run"]["prompt"] and "a test person in a grey coat" in start["run"]["prompt"],
                         json.dumps([srefs, erefs])))
        wf = next((w for w in call("/api/jobs")["workflows"] if w["id"] == f["id"]), {})
        out.append(check("film: its Jobs form one Workflow with every step planned", wf.get("total") == 9 and wf.get("done") == 6, json.dumps(wf)[:300]))
        old = shots[0]["start_url"]
        call(f"/api/films/{f['id']}/redraw", {"scene": 0, "shot": 0, "which": "start", "caption": "Hero waits at the right."})
        f = until(f["id"], ("review", "failed"))
        out.append(check("film: a Storyboard frame can be drawn again from a new caption",
                         f["status"] == "review" and f["scenes"][0]["shots"][0]["start_url"] not in (None, old)
                         and f["scenes"][0]["shots"][0]["start"] == "Hero waits at the right."
                         and http_error(lambda: call(f"/api/films/{f['id']}/redraw", {"scene": 9, "shot": 0}))[0] == 404, f.get("error", "")))
        shot_url = f"/api/films/{f['id']}/shot"
        flagged = call(shot_url, {"scene": 0, "shot": 0, "action": "Hero holds still, causing the gate to open."})["scenes"][0]["shots"][0]
        f = call(shot_url, {"scene": 0, "shot": 0, "action": "Hero runs to the gate.", "camera": "pan left"})
        s0 = f["scenes"][0]["shots"][0]
        out.append(check("film: the Storyboard says which planning rules a Shot breaks as it reads now, and stops saying so once it is changed",
                         len(flagged.get("faults") or []) == 2 and s0.get("faults") == [],
                         json.dumps([flagged.get("faults"), s0.get("faults")])))
        out.append(check("film: a Shot's action and camera can be changed at the Storyboard, and nothing is made for it yet",
                         f["status"] == "review" and (s0["action"], s0["camera"], s0["seconds"]) == ("Hero runs to the gate.", "pan left", 2)
                         and s0["start_url"] and f["counts"]["videos"] == [0, 2] and f["cameras"] and f["shot_seconds"] == [2, 5]
                         and http_error(lambda: call(shot_url, {"scene": 0, "shot": 0, "camera": "spin"}))[0] == 400
                         and http_error(lambda: call(shot_url, {"scene": 0, "shot": 0, "seconds": 6}))[0] == 400
                         and http_error(lambda: call(shot_url, {"scene": 0, "shot": 0}))[0] == 400
                         and http_error(lambda: call(shot_url, {"scene": 9, "shot": 0, "seconds": 3}))[0] == 404, json.dumps(s0)[:300]))
        longer = call(shot_url, {"scene": 0, "shot": 0, "seconds": 4})
        f = call(shot_url, {"scene": 0, "shot": 0, "seconds": 2})
        from studio import films as film_rules
        one = {"settings": {"video_model": "ltx"}, "outline": {"scenes": [{"shots": [{}]}]}}
        out.append(check("film: a Shot's length follows the Film (a story Shot is 2 to 5 s, a Film of one Shot 4 s to its model's longest)",
                         (longer["scenes"][0]["seconds"], longer["counts"]["seconds"], longer["settings"]["seconds"]) == (6, 6, 6)
                         and longer["status"] == "review" and longer["counts"]["videos"] == [0, 2] and f["settings"]["seconds"] == 4
                         and film_rules.shot_seconds(one) == [4, 20]
                         and film_rules.shot_seconds(dict(one, settings={"video_model": "wan"})) == [4, 5], json.dumps(longer["settings"])))
        ending = lambda model: {"settings": {"video_model": model}, "given": [], "outline": {
            "cast": [], "places": [{"name": "a hill"}], "scenes": [{"title": "t", "place": 0, "shots": [{"cast": [], "end": "the lantern is lit"}]}]}}
        keys = lambda model: [st["key"] for st in film_rules.step_list(ending(model))]
        # a Film stored before this rule, on a Model that takes no last frame, with an ending in its Outline
        old_film = dict(ending("wan5b"), id="old", name="Old", prompt="x", status="review", error="", created=0, updated=0, video=None,
                        steps={}, given_places={}, given={}, approved=False, brief=None)
        old_film["outline"].update(title="t", logline="l", look="k")
        old_film["outline"]["scenes"][0].update(summary="s", seconds=4, light="day")
        old_film["outline"]["scenes"][0]["shots"][0].update(seconds=4, size="16:9", camera="static", start="a", action="b")
        old_film["settings"].update(seconds=4, size="16:9", res="480p", fps=24, quality="draft", auto=False)
        stored = film_rules.film_view(old_film)
        out.append(check("film: a last frame is drawn only for a video model that can end on one, and the Film says whether a Shot can have an ending",
                         "end:0.0" in keys("ltx") and "end:0.0" in keys("wan") and "end:0.0" not in keys("wan5b")
                         and keys("wan5b") == ["place:0", "start:0.0", "video:0.0", "fx:0.0", "part:0.0-0.0", "amb:0.0-0.0", "join"]
                         and film_rules.takes_end(ending("ltx")) and not film_rules.takes_end(ending("wan5b")) and f.get("can_end") is True
                         and stored["counts"]["frames"] == [0, 1] and stored["scenes"][0]["shots"][0]["end"] == ""
                         and stored["scenes"][0]["shots"][0]["end_state"] is None and stored["can_end"] is False,
                         json.dumps(keys("wan5b"))))
        call(f"/api/films/{f['id']}/approve", {})
        f = until(f["id"], ("done", "failed"))
        film_file = videos / (f["video"] or "/x").rsplit("/", 1)[-1]
        vjob = next(j for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}) == {"id": f["id"], "key": "video:0.1"})
        vin = (vjob.get("runner_inputs") or {}).get("video", {})
        out.append(check("film: approved, each Shot renders from its frames and the Film is joined",
                         f["status"] == "done" and film_file.is_file() and 3.5 <= duration(film_file) <= 4.6
                         and vin.get("start_image") and vin.get("end_image") and vin.get("prompt", "").endswith("One continuous, seamless shot."),
                         f"{f['status']} {f.get('error')} {json.dumps(vin)}"))
        was = [(sh["start_url"], sh["end_url"], sh["video_url"]) for sh in f["scenes"][0]["shots"]]
        was_film = f["video"]
        call(shot_url, {"scene": 0, "shot": 1, "action": "Hero laughs.", "seconds": 3})
        f = until(f["id"], ("done", "failed"))
        now = [(sh["start_url"], sh["end_url"], sh["video_url"]) for sh in f["scenes"][0]["shots"]]
        v2 = [j for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}) == {"id": f["id"], "key": "video:0.1"}]
        newest = max(v2, key=lambda j: j["created"])
        out.append(check("film: changing one finished Shot remakes only that Shot's video and the join",
                         f["status"] == "done" and now[0] == was[0] and now[1][:2] == was[1][:2] and now[1][2] not in (None, was[1][2])
                         and f["video"] not in (None, was_film) and len(v2) == 2
                         and newest["run"]["prompt"].startswith("Hero laughs. The camera slowly pushes in.") and newest["params"]["seconds"] == "3"
                         and f["scenes"][0]["seconds"] == 5 and 4.5 <= duration(videos / f["video"].rsplit("/", 1)[-1]) <= 5.6,
                         f"{f['status']} {f.get('error')} {json.dumps([was, now])}"))
        film_before_same = f["video"]
        same = call(shot_url, {"scene": 0, "shot": 1, "action": "Hero laughs.", "seconds": 3})
        call(f"/api/films/{f['id']}/redraw", {"scene": 0, "shot": 1, "which": "end", "caption": ""})
        f = until(f["id"], ("done", "failed"))
        last = max((j for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}) == {"id": f["id"], "key": "video:0.1"}),
                   key=lambda j: j["created"])
        sh1 = f["scenes"][0]["shots"][1]
        out.append(check("film: a change that changes nothing remakes nothing, and a Shot's last frame can be taken away",
                         same["status"] == "done" and same["video"] == film_before_same
                         and f["status"] == "done" and sh1["end"] == "" and sh1["end_url"] is None and sh1["start_url"] == now[1][0]
                         and last["params"]["end_image"] is None and sh1["video_url"] != now[1][2]
                         and http_error(lambda: call(f"/api/films/{f['id']}/redraw", {"scene": 0, "shot": 1, "which": "end"}))[0] == 400,
                         f"{same['status']} {f['status']} {f.get('error')} {json.dumps(sh1)[:300]}"))
        took = lambda: [j for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}) == {"id": f["id"], "key": "video:0.0"}]
        n_before, moved = len(took()), [sh["check"] for sh in f["scenes"][0]["shots"]]
        call(shot_url, {"scene": 0, "shot": 0, "action": "Hero stands. [[freeze the test video]]"})
        f = until(f["id"], ("done", "failed"))
        stuck0, n_frozen = f["scenes"][0]["shots"][0]["check"], len(took()) - n_before
        call(shot_url, {"scene": 0, "shot": 0, "action": "Hero runs to the gate."})
        f = until(f["id"], ("done", "failed"))
        out.append(check("film: a Shot whose video stands still is taken again once by itself, then the Film goes on and says so; a moving Shot is left alone",
                         all(c == {"retaken": False, "flag": ""} for c in moved) and n_frozen == 2 and stuck0["retaken"] is True
                         and "stands still" in stuck0["flag"] and f["status"] == "done" and f["scenes"][0]["shots"][0]["check"] == {"retaken": False, "flag": ""},
                         json.dumps([moved, n_frozen, stuck0, f["status"], f["scenes"][0]["shots"][0]["check"]])))
        small_extend = http_error(lambda: call(f"/api/films/{f['id']}/extend", {"scene": 0, "shot": 0, "seconds": 2}))
        big = until(call("/api/films", {"prompt": "a hero finds a lantern", "seconds": 8, "res": "720p", "auto": True})["id"], ("done", "failed"))
        b0 = [(sh["start_url"], sh["video_url"], sh["seconds"]) for sh in big["scenes"][0]["shots"]]
        call(f"/api/films/{big['id']}/take-again", {"scene": 0, "shot": 1})
        took = until(big["id"], ("done", "failed"))
        b1 = [(sh["start_url"], sh["video_url"], sh["seconds"]) for sh in took["scenes"][0]["shots"]]
        call(f"/api/films/{big['id']}/extend", {"scene": 0, "shot": 0, "seconds": 2})
        grew = until(big["id"], ("done", "failed"))
        b2 = [(sh["start_url"], sh["video_url"], sh["seconds"]) for sh in grew["scenes"][0]["shots"]]
        out.append(check("film: a finished Shot can be taken again or made longer, and the Film is joined again around it",
                         big["status"] == "done" and big["scenes"][0]["shots"][0]["extend"] == {"ok": True, "why": ""}
                         and f["scenes"][0]["shots"][0]["extend"]["ok"] is False and "720p" in f["scenes"][0]["shots"][0]["extend"]["why"]
                         and "Change the Shot's length instead" in f["scenes"][0]["shots"][0]["extend"]["why"]
                         and small_extend == (400, f["scenes"][0]["shots"][0]["extend"]["why"]) and "can_extend" not in big
                         and took["status"] == "done" and b1[0] == b0[0] and b1[1][0] == b0[1][0] and b1[1][1] not in (None, b0[1][1])
                         and took["video"] not in (None, big["video"])
                         and grew["status"] == "done" and b2[1] == b1[1] and b2[0][1] not in (None, b1[0][1]) and b2[0][2] == b1[0][2] + 2
                         and grew["counts"]["seconds"] == big["counts"]["seconds"] + 2 and grew["settings"]["seconds"] == grew["counts"]["seconds"]
                         and grew["video"] not in (None, took["video"])
                         and 5.5 <= duration(videos / grew["video"].rsplit("/", 1)[-1]) <= 6.6
                         and http_error(lambda: call(f"/api/films/{big['id']}/take-again", {"scene": 3, "shot": 0}))[0] == 404,
                         f"{big['status']} {took['status']} {grew['status']} {grew.get('error')} {json.dumps([b0, b1, b2])} {small_extend}"))
        call(f"/api/films/{big['id']}/extend", {"scene": 0, "shot": 1, "seconds": 2, "prompt": "[[fail the test video]]"})
        kept = until(big["id"], ("done", "failed"))
        b3 = [(sh["start_url"], sh["video_url"], sh["seconds"]) for sh in kept["scenes"][0]["shots"]]
        stale = {"steps": {"video:0.0": {"job": "not-a-job", "tries": 1, "was": {"job": "j1", "file": "a.mp4"}}}}
        film_rules.keep_takes(stale)
        out.append(check("film: a Shot that could not be made longer keeps the video it had, also after a restart, and no Shot outgrows its Model",
                         kept["status"] == "done" and b3 == b2 and "could not be made longer" in kept["error"] and kept["video"]
                         and stale["steps"]["video:0.0"] == {"job": "j1", "tries": 1, "file": "a.mp4"}
                         and http_error(lambda: call(f"/api/films/{big['id']}/extend", {"scene": 0, "shot": 0, "seconds": 19}))[0] == 400
                         and call(f"/api/films/{big['id']}/shot", {"scene": 0, "shot": 0, "action": "Hero waves."})["scenes"][0]["shots"][0]["seconds"] == b2[0][2],
                         f"{kept['status']} {kept.get('error')} {json.dumps([b2, b3, stale])}"))
        until(big["id"], ("done", "failed"))
        made_big = big["id"]
        sf = until(call("/api/films", {"prompt": "a hero finds a lantern", "seconds": 8, "res": "320p", "video_model": "dasiwa", "auto": True,
                                       "collections": ["Smoke films"]})["id"], ("done", "failed"))
        sjobs = [j for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}).get("id") == sf["id"]]
        sjoin = next((j for j in sjobs if j["type"] == "assemble" and j["params"]["film"]["key"] == "join"), {})
        sfx = [j for j in sjobs if j["type"] == "sound" and j["params"]["film"]["key"].startswith("fx:")]
        samb = [j for j in sjobs if j["type"] == "sound" and j["params"]["film"]["key"].startswith("amb:")]
        sstems = (sjoin.get("result") or {}).get("stems") or {}
        sfile = Path(tempfile.mkdtemp()) / "film.mp4"
        if sf.get("video"):
            sfile.write_bytes(urllib.request.urlopen(BASE + sf["video"], timeout=60).read())
        sstreams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(sfile)],
                                  capture_output=True, text=True).stdout.split() if sfile.exists() else []
        quiet = until(call("/api/films", {"prompt": "a hero finds a lantern", "seconds": 8, "res": "320p", "video_model": "dasiwa", "auto": True,
                                          "sound": False})["id"], ("done", "failed"))
        loud = call("/api/films", {"prompt": "a hero finds a lantern", "seconds": 8, "auto": True})  # LTX-2.5 has its own sound
        out.append(check("film: a Film whose video Model is silent has its sound mixed from layers when it is joined (effects for each Shot, a bed for each part), with each layer kept as a stem, unless sound is turned off; its Generations go into its Collections",
                         sf["status"] == "done" and sf["sound"] and len(sfx) == sf["counts"]["shots"] and len(samb) >= 1
                         and all(j["status"] == "done" and j["params"]["film"].get("silent") for j in sfx + samb)
                         and all(j["params"]["prompt"] for j in sfx + samb) and "ambience" in samb[0]["params"]["prompt"]
                         and len(sjoin["params"]["layers"]["fx"]) == len(sfx) and len(sjoin["params"]["layers"]["ambience"]) == len(samb)
                         and sf["video"].endswith(sjoin["result"]["file"]) and not sjoin["params"]["film"].get("silent")
                         and set(sstems) == {"effects", "ambience"} and all(Path(v).is_file() for v in sstems.values())
                         and "audio" in sstreams and "video" in sstreams
                         and all(j.get("collections") == ["Smoke films"] for j in sjobs if j["type"] != "outline") and sf["collections"] == ["Smoke films"]
                         and quiet["status"] == "done" and not quiet["sound"] and not loud["sound"],
                         json.dumps([sf.get("status"), sf.get("error"), len(sfx), len(samb), sstems, sstreams, quiet.get("status"), quiet.get("sound"), loud.get("sound")])))
        call(f"/api/films/{loud['id']}/stop", {})
        sp = until(call("/api/films", {"prompt": "a hero finds a lantern", "seconds": 8, "script": True, "auto": True})["id"], ("script", "failed"))
        sp_jobs = [j for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}).get("id") == sp["id"] and j["type"] != "outline"]
        first = sp["scenes"][0]["shots"][0]
        edited = call(f"/api/films/{sp['id']}/script", {"cast": [{"index": 0, "spec": "a tall hero in a red scarf"}] if sp["cast"] and not sp["cast"][0]["given"] else [],
                                                       "shots": [{"scene": 0, "shot": 0, "start": "The hero stands at a gate.", "action": "The hero opens the gate."}]})
        early = http_error(lambda: call(f"/api/films/{sp['id']}/approve", {}))
        empty = http_error(lambda: call(f"/api/films/{sp['id']}/script", {"shots": [{"scene": 0, "shot": 0, "start": "  "}]}))
        going = call(f"/api/films/{sp['id']}/script/approve", {})
        late = http_error(lambda: call(f"/api/films/{sp['id']}/script", {"shots": [{"scene": 0, "shot": 0, "start": "x"}]}))
        sdone = until(sp["id"], ("done", "failed"))
        out.append(check("film: a Film asked to wait at its script draws nothing until the script is approved, and takes changes to its words until then",
                         sp["status"] == "script" and sp_jobs == [] and sp["counts"]["frames"][0] == 0 and first["start"] != "The hero stands at a gate."
                         and edited["scenes"][0]["shots"][0]["start"] == "The hero stands at a gate." and edited["scenes"][0]["shots"][0]["action"] == "The hero opens the gate."
                         and (not sp["cast"] or sp["cast"][0]["given"] or edited["cast"][0]["spec"] == "a tall hero in a red scarf")
                         and early[0] == 400 and "script first" in early[1] and empty[0] == 400 and going["status"] in ("drawing", "review", "rendering", "done")
                         and late[0] == 400 and sdone["status"] == "done" and sdone["scenes"][0]["shots"][0]["start"] == "The hero stands at a gate.",
                         json.dumps([sp["status"], len(sp_jobs), early, empty, going.get("status"), late, sdone.get("status"), sdone.get("error")])))
        # the stand-in planner writes 8 s Films, so a long one is built here and its steps are read
        from studio import films as fparts
        shot5 = lambda: {"cast": [], "seconds": 5, "end": ""}
        longf = {"id": "long", "name": "Long", "status": "rendering", "settings": {"video_model": "dasiwa", "image_model": "flux", "sound": True},
                 "given": {}, "given_places": {}, "steps": {}, "video": None,
                 "outline": {"cast": [], "places": [{"name": "P", "spec": "p"}],
                             "scenes": [{"title": "A", "place": 0, "shots": [shot5() for _ in range(8)]}, {"title": "B", "place": 0, "shots": [shot5() for _ in range(2)]}]}}
        lsteps = {s["key"]: s for s in fparts.step_list(longf)}
        cut = fparts.sound_parts(longf)
        longf["steps"] = {k: {"job": "j", "file": "f", "tries": 1} for k in lsteps}
        fparts.make_again(longf, ["video:0.7", "join"])
        left = sorted(k for k in longf["steps"] if k.startswith(("part:", "amb:")))
        out.append(check("film: a long silent Film gets a bed for each part, a scene or less each, and a remade Shot takes only its own effects and its part's bed with it",
                         cut == [[f"0.{i}" for i in range(6)], ["0.6", "0.7"], ["1.0", "1.1"]]
                         and lsteps["part:0.6-0.7"]["deps"] == ["video:0.6", "video:0.7"] and lsteps["amb:0.6-0.7"]["deps"] == ["part:0.6-0.7"]
                         and lsteps["fx:0.3"]["deps"] == ["video:0.3"]
                         and [d for d in lsteps["join"]["deps"] if d.startswith("amb:")] == ["amb:0.0-0.5", "amb:0.6-0.7", "amb:1.0-1.1"]
                         and sum(d.startswith("fx:") for d in lsteps["join"]["deps"]) == 10 and fparts.last_step(longf) == "join"
                         and left == ["amb:0.0-0.5", "amb:1.0-1.1", "part:0.0-0.5", "part:1.0-1.1"] and "fx:0.7" not in longf["steps"] and "fx:0.6" in longf["steps"]
                         and fparts.in_part("amb:0.0-0.5", "0.3") and not fparts.in_part("part:0.0-0.5", "0.6")
                         and fparts.heard({"sound": "a cup set down", "action": "x"}) == "a cup set down" and fparts.heard({"action": "she pours"}) == "she pours",
                         json.dumps([cut, list(lsteps)[-6:], left])))
        call(f"/api/films/{loud['id']}/stop", {})
        g = call("/api/films", {"prompt": "a second test film", "seconds": 70, "auto": True})
        call(f"/api/films/{g['id']}/stop", {})
        stopped = call(f"/api/films/{g['id']}")
        call(f"/api/films/{g['id']}/resume", {})
        g = until(g["id"], ("done", "failed"), 240)
        out.append(check("film: stop keeps what is made, resume finishes it, and auto skips the pause",
                         stopped["status"] == "stopped" and g["status"] == "done" and len(g["scenes"]) == 2 and g["counts"]["videos"] == [4, 4],
                         f"{stopped['status']} {g['status']} {g.get('error')}"))
        made = []

        def settled(body):  # a Film once its Outline is written: its settings and what was read in the prompt
            made.append(call("/api/films", body)["id"])
            return until(made[-1], ("review", "failed"))

        vague = settled({"prompt": "a hero finds a lantern"})
        said = settled({"prompt": "a 40 second vertical film about a hero and a lantern, storybook look"})
        chips = settled({"prompt": "a 40 second vertical film about a hero and a lantern", "seconds": 8, "size": "1:1"})
        story = settled({"prompt": "a minute later the hero crosses the town square, portrait in hand"})
        out.append(check("film: a prompt alone is enough, and what it states about length, shape and look is used",
                         (vague["settings"]["seconds"], vague["settings"]["size"]) == (20, "16:9") and vague["brief"]["seconds"] is None
                         and (said["settings"]["seconds"], said["settings"]["size"]) == (40, "9:16")
                         and (said["brief"]["seconds"], said["brief"]["shape"], said["brief"]["look"]) == (40, "9:16", "storybook"),
                         json.dumps([vague["settings"], vague["brief"], said["settings"], said["brief"]])))
        out.append(check("film: what the Creator sets beats the prompt, and time inside the story is not the film's length",
                         (chips["settings"]["seconds"], chips["settings"]["size"]) == (8, "1:1") and chips["brief"]["seconds"] == 40
                         and (story["settings"]["seconds"], story["settings"]["size"]) == (20, "16:9"),
                         json.dumps([chips["settings"], story["settings"], story["brief"]])))
        from studio import outline as planning
        anime = settled({"prompt": "an anime film about a hero and a lantern"})
        studio = settled({"prompt": "a Pixar-style film about a hero and a lantern"})
        prompts = planning.STORY_SYSTEM + planning.SCENES_SYSTEM + planning.SHOTS_SYSTEM
        out.append(check("film: the medium comes from the prompt, and no planner prompt assumes animation",
                         anime["brief"]["medium"] == "anime" and "anime" in anime["outline"]["look"].lower()
                         and "animated film" not in prompts and "drawing style" not in prompts
                         and planning.keep_stated("Soft greens and gold, lit from the left.", {"medium": "live action", "look": "shot on 35 mm"})
                         .startswith("Live action, shot on 35 mm.")
                         and planning.keep_stated("Live action, shot on 35 mm, soft greens.", {"medium": "live action", "look": "shot on 35 mm"})
                         == "Live action, shot on 35 mm, soft greens.", json.dumps([anime["brief"], anime["outline"]])))
        look = studio["outline"]["look"].lower()
        out.append(check("film: a studio named for its style becomes a description of that style, never the name",
                         "pixar" not in look and "3d animated feature" in look and "pixar" not in json.dumps(studio["brief"]).lower()
                         and "ghibli" not in planning.describe_style("like a Studio Ghibli film, soft and green").lower()
                         and "hand-painted" in planning.describe_style("like a Studio Ghibli film, soft and green")
                         and planning.describe_style("watercolour, muted") == "watercolour, muted", json.dumps([studio["brief"], look])))
        from studio import films as film_rules
        moment = settled({"prompt": "one continuous shot, an 8 second clip: a hero lifts a lantern"})
        out.append(check("film: a prompt for one moment makes a Film of one Shot of that length",
                         moment["status"] == "review" and (moment["counts"]["shots"], moment["counts"]["seconds"], len(moment["scenes"])) == (1, 8, 1)
                         and moment["brief"]["one_moment"] is True and moment["shot_seconds"] == [4, 20]
                         and moment["scenes"][0]["shots"][0]["seconds"] == 8, json.dumps([moment["counts"], moment["brief"]])))
        fox = settled({"prompt": "a fox finds a lantern in the snow"})
        fjobs = {j["params"]["film"]["key"]: j["run"]["prompt"] for j in call("/api/jobs")["jobs"]
                 if (j["params"].get("film") or {}).get("id") == fox["id"] and j.get("run")}
        words = " ".join(fjobs.get(k, "") for k in ("cast:0", "start:0.0", "end:0.1")).lower()
        person = film_rules.cast_prompt({"outline": {"look": "L"}}, {"name": "Ada", "kind": "person", "spec": "a tall woman"})
        old_cast = film_rules.cast_prompt({"outline": {"look": "L"}}, {"name": "Ada", "spec": "a tall woman"})
        out.append(check("film: a character that is not a person is drawn as what it is, and people are still adults",
                         fox["cast"][0].get("kind") == "animal" and fjobs.get("cast:0") and "start:0.0" in fjobs
                         and not re.search(r"\b(adult|person|people|arms relaxed)\b", words) and "natural stance" in fjobs["cast:0"]
                         and "exactly 1 character is" in words
                         and "one adult" in person and person == old_cast
                         and "Every person is an adult" in planning.STORY_SYSTEM, json.dumps(fjobs)[:600]))
        pic = str(next((APP / ".test" / "library" / "images").glob("*.png")))
        els = [call("/api/elements", {"name": n, "kind": k, "image": pic}) for n, k in (("Kit", "character"), ("Harbor", "location"), ("Lamp", "prop"))]
        try:
            own = settled({"prompt": "@Kit carries @Lamp across @Harbor at night"})
            ojobs = {j["params"]["film"]["key"]: j for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}).get("id") == own["id"]}
            refs = (ojobs.get("start:0.0", {}).get("run") or {}).get("refs", [])
            by = {e["name"]: e["image"] for e in els}
            lamp = next((c for c in own["cast"] if c["name"] == "Lamp"), {})
            out.append(check("film: a saved character, location and prop each join the Film with their own picture",
                             own["status"] == "review" and not any(k.startswith(("cast:", "place:")) for k in ojobs)
                             and set(refs) == set(by.values()) and len(refs) == 3 and refs[-1] == by["Harbor"]
                             and [pl["name"] for pl in own["places"]] == ["Harbor"] and "local-file" in (own["places"][0]["url"] or "")
                             and lamp.get("kind") == "object" and "local-file" in (lamp.get("url") or "")
                             and "@" not in ojobs["start:0.0"]["run"]["prompt"], json.dumps([refs, own["places"], own["cast"]])[:600]))
            sp = ojobs["start:0.0"]["run"]["prompt"]
            call_delete(f"/api/elements/{els[2]['id']}")
            out.append(check("film: a saved prop is called an object, a saved place is shown by its picture alone, and their pictures outlive the Element",
                             "Lamp (the object shown in <ref_image_1>)" in sp and "Kit (the character shown in <ref_image_0>)" in sp
                             and "the Creator's own place" not in sp and own["places"][0]["url"] == "/api/local-file?path=" + urllib.parse.quote(by["Harbor"])
                             and Path(by["Lamp"]).is_file() and Path(by["Harbor"]).is_file(), sp[:400]))
        finally:
            for e in els:
                http_error(lambda e=e: call_delete(f"/api/elements/{e['id']}"))  # one of them is already deleted
        for fid in made + [made_big]:
            call_delete(f"/api/films/{fid}")
        out.append(check("film: bad requests are refused",
                         http_error(lambda: call("/api/films", {"prompt": " "}))[0] == 400
                         and http_error(lambda: call("/api/films", {"prompt": "x", "seconds": 2}))[0] == 400
                         and http_error(lambda: call("/api/films", {"prompt": "x", "res": "320p"}))[0] == 400
                         and http_error(lambda: call("/api/films/nope"))[0] == 404))
        kept = [j["id"] for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}).get("id") == g["id"]]
        gone = call_delete(f"/api/films/{g['id']}")
        after = {j["id"] for j in call("/api/jobs")["jobs"]}
        out.append(check("film: a Film can be deleted, and what it made stays in the Library",
                         gone == {"ok": True} and http_error(lambda: call(f"/api/films/{g['id']}"))[0] == 404
                         and g["id"] not in [x["id"] for x in call("/api/films")["films"]] and kept and set(kept) <= after
                         and http_error(lambda: call_delete(f"/api/films/{g['id']}"))[0] == 404, str(gone)))
    except Exception as e:  # noqa: BLE001 - a broken step is one failed check, not a crashed run
        out.append(check("film checks ran to the end", False, repr(e)))
    return out


def upload_file(path):
    """POST a file to /api/upload as the page does (multipart); returns the stored upload's path."""
    boundary = "smoketestboundary"
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{Path(path).name}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n").encode() + Path(path).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(BASE + "/api/upload", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["path"]


def manage_checks(results):
    """Changing and removing what the Creator made by hand: an upload, an Element, a Collection."""
    quote = urllib.parse.quote
    img = wait(call("/api/image", {"prompt": "a picture to manage"})[0]["id"])  # its own image: earlier checks move theirs
    picture = Path(call(f"/api/image-path/{img['id']}")["path"])
    up = upload_file(picture)
    listed = [u["path"] for u in call("/api/uploads")]
    call_delete("/api/uploads?path=" + quote(up))
    results.append(check("an upload can be deleted: it leaves the list and goes to the Trash", up in listed
                         and up not in [u["path"] for u in call("/api/uploads")] and not Path(up).exists()
                         and any(f.name.endswith("_" + Path(up).name) for f in (APP / ".test" / "trash").iterdir()), up))
    results.append(check("deleting an upload that is not there, or a file that is not an upload, is a 404",
                         http_error(lambda: call_delete("/api/uploads?path=" + quote(up)))[0] == 404
                         and http_error(lambda: call_delete("/api/uploads?path=" + quote(str(picture))))[0] == 404 and picture.exists()))
    keep = upload_file(picture)
    held = call("/api/image", {"prompt": "uses the upload", "refs": [keep]})[0]
    busy = http_error(lambda: call_delete("/api/uploads?path=" + quote(keep))) if call(f"/api/jobs/{held['id']}")["status"] != "done" else (400, "")
    wait(held["id"])
    call_delete("/api/uploads?path=" + quote(keep))
    results.append(check("an upload the queue is using is kept until that Job has finished", busy[0] == 400 and not Path(keep).exists(), str(busy)))

    a = call("/api/elements", {"name": "Mgmika", "kind": "character", "image": str(picture)})
    b = call("/api/elements", {"name": "Mgharbor", "kind": "location", "image": str(picture)})
    ch = call(f"/api/elements/{a['id']}", {"name": "@Mgmiko", "kind": "prop"}, method="PATCH")
    names = {e["name"]: e for e in call("/api/elements")}
    results.append(check("an Element can be renamed and change type, keeping its image",
                         ch["name"] == "Mgmiko" and ch["kind"] == "prop" and ch["image"] == a["image"] and "Mgmika" not in names
                         and names["Mgmiko"]["id"] == a["id"], str(ch)))
    results.append(check("an Element cannot take another Element's name, an invalid name or an unknown type",
                         http_error(lambda: call(f"/api/elements/{a['id']}", {"name": "mgharbor"}, method="PATCH")) == (400, "@mgharbor already exists.")
                         and http_error(lambda: call(f"/api/elements/{a['id']}", {"name": "two words"}, method="PATCH"))[0] == 400
                         and http_error(lambda: call(f"/api/elements/{a['id']}", {"kind": "vehicle"}, method="PATCH"))[0] == 400
                         and http_error(lambda: call("/api/elements/nope", {"name": "X"}, method="PATCH"))[0] == 404))
    other = upload_file(picture)
    sw = call(f"/api/elements/{a['id']}", {"image": other}, method="PATCH")
    results.append(check("an Element's image can be replaced: it takes a private copy and the old copy goes to the Trash",
                         sw["image"] not in (a["image"], other) and Path(sw["image"]).exists() and not Path(a["image"]).exists()
                         and sw["name"] == "Mgmiko" and Path(other).exists(), str(sw)))
    for e in (a, b):
        call_delete(f"/api/elements/{e['id']}")
    results.append(check("deleting an Element also moves its private image copy to the Trash",
                         not Path(sw["image"]).exists() and not Path(b["image"]).exists()))
    call_delete("/api/uploads?path=" + quote(other))

    before = call(f"/api/jobs/{img['id']}").get("collections") or []
    call(f"/api/jobs/{img['id']}/collections", {"names": ["Alpha", "Beta"]})
    r1 = call("/api/collections/rename", {"name": "alpha", "to": " Gamma "})
    after1 = call(f"/api/jobs/{img['id']}")["collections"]
    r2 = call("/api/collections/rename", {"name": "Gamma", "to": "beta"})
    after2 = call(f"/api/jobs/{img['id']}")["collections"]
    results.append(check("a Collection can be renamed everywhere, and renaming onto another merges the two",
                         r1 == {"name": "Gamma", "changed": 1} and after1 == ["Gamma", "Beta"] and r2["changed"] == 1 and after2 == ["beta"],
                         f"{r1} {after1} {r2} {after2}"))
    gone = call_delete("/api/collections?name=Beta")
    results.append(check("a Collection can be removed: what was in it stays, and an unknown name is a 404",
                         gone == {"changed": 1} and call(f"/api/jobs/{img['id']}")["collections"] == []
                         and http_error(lambda: call_delete("/api/collections?name=Beta"))[0] == 404
                         and http_error(lambda: call("/api/collections/rename", {"name": "Nope", "to": "X"}))[0] == 404
                         and http_error(lambda: call("/api/collections/rename", {"name": "Nope", "to": "  "}))[0] == 400, str(gone)))
    call(f"/api/jobs/{img['id']}/collections", {"names": before})

    born = call("/api/image", {"prompt": "filed as it is queued", "count": 2, "collections": ["Shorts", " shorts ", ""]})
    vid = wait(call("/api/video", {"prompt": "a filed clip", "seconds": "2", "collections": ["Shorts"]})[0]["id"])
    longer = call(f"/api/jobs/{vid['id']}/extend", {"seconds": 2})
    heard = wait(call(f"/api/jobs/{vid['id']}/sound", {"prompt": "@Mira humming, rain on the window"})["id"])
    vids = APP / ".test" / "library" / "videos"
    src_file, heard_file = vids / vid["result"]["file"], vids / heard["result"]["file"]
    frames = lambda f: subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                                      "stream=nb_read_packets,codec_name,width,height", "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout
    results.append(check("Add sound makes a new Generation with the source's picture, frame for frame, and a new sound track; the source is unchanged",
                         heard["status"] == "done" and heard["type"] == "sound" and heard["params"]["sound_of"] == vid["id"]
                         and heard_file != src_file and src_file.is_file() and frames(heard_file) == frames(src_file) != ""
                         and "audio" in probe(heard_file)["types"] and heard.get("collections") == ["Shorts"]
                         and heard["params"]["description"] == "@Mira humming, rain on the window" and "@" not in heard["params"]["prompt"]
                         and heard["runner_inputs"]["sound"]["sound_source"] == str(src_file)
                         and [s["step"] for s in call(f"/api/jobs/{heard['id']}")["next"]] == []
                         and "sound" in [s["step"] for s in call(f"/api/jobs/{vid['id']}")["next"]]
                         and call("/api/estimate", {"requests": [{"kind": "sound", "settings": {"seconds": 5}}]})["seconds"][0] > 0
                         and http_error(lambda: call(f"/api/jobs/{img['id']}/sound", {}))[0] == 400
                         and http_error(lambda: call(f"/api/jobs/{heard['id']}/sound", {}))[0] == 400
                         and http_error(lambda: call(f"/api/jobs/{vid['id']}/sound", {"prompt": "[[fail the test video]]"}))[0] is None,
                         f"{heard['status']} {heard.get('error')} {frames(heard_file)!r} {frames(src_file)!r}"))
    plain = call("/api/image", {"prompt": "not filed"})[0]
    results.append(check("a new Generation can be queued straight into Collections, an Extend joins its source's, and params stay clean",
                         [j.get("collections") for j in born] == [["Shorts"], ["Shorts"]] and vid.get("collections") == ["Shorts"]
                         and longer.get("collections") == ["Shorts"] and "collections" not in plain
                         and not any("collections" in j["params"] for j in born + [vid, plain]), str([j.get("collections") for j in born])))
    for j in born + [longer, plain]:
        wait(j["id"])
    call_delete("/api/collections?name=Shorts")


def main():
    os.environ["STUDIO_TEST"] = "1"  # this process imports studio modules too: they must read the test config, not write the real one
    shutil.rmtree(APP / ".test", ignore_errors=True)
    real_cfg = APP / "config.json"
    real_before = real_cfg.read_bytes() if real_cfg.exists() else None
    results = config_checks() + comfyui_checks()
    sys.path.insert(0, str(APP))
    import install_test
    import setup_test
    results += setup_test.run()
    import models_test
    results += models_test.run()
    import estimates_test
    results += estimates_test.run()
    results += admission_checks()
    results += next_step_checks()
    results += install_test.run()
    results += checks.run_file(APP / "ltx_test.py")
    results += checks.run_file(APP / "queue_test.py")
    results += checks.run_file(APP / "films_test.py")
    srv = start_server()
    try:
        test_cfg = APP / ".test" / "config.json"
        results.append(check("test config written when missing", test_cfg.is_file()))
        sys.path.insert(0, str(APP))
        import config
        cfg = config.load(test_cfg)
        results.append(check("test mode locations stay in .test", all(v.is_relative_to((APP / ".test").resolve()) for v in cfg.values()
                                                                      if isinstance(v, Path)), str(cfg)))
        images, videos = cfg["images"], cfg["videos"]
        img = wait(call("/api/image", {"prompt": "a test cube", "size": "16:9"})[0]["id"])
        results.append(check("image job", img["status"] == "done", img.get("error", "")))
        results += guard_checks()
        from studio.flux import image_graph
        dg = image_graph({"size": "16:9", "quality": "draft", "prompt": "x"}, 1, ["a.png"])
        fg = image_graph({"size": "16:9", "quality": "fast", "prompt": "x"}, 1, ["a.png"])
        results.append(check("Draft image quality: smaller, fewer steps, half-size references",
                             (dg["106"]["inputs"]["width"], dg["106"]["inputs"]["height"], dg["107"]["inputs"]["steps"],
                              dg["17"]["inputs"]["resolution.megapixels"]) == (896, 512, 8, 0.5)
                             and (fg["106"]["inputs"]["width"], fg["107"]["inputs"]["steps"], fg["17"]["inputs"]["resolution.megapixels"]) == (1344, 16, 1.0)
                             and wait(call("/api/image", {"prompt": "a test cube", "quality": "draft"})[0]["id"])["params"]["quality"] == "draft"
                             and http_error(lambda: call("/api/image", {"prompt": "a test cube", "quality": "tiny"}))[0] == 400))
        ng = image_graph({"size": "16:9", "quality": "fast", "model": "noobai", "prompt": "1girl, solo"}, 1, ["a.png"])
        nj = wait(call("/api/image", {"prompt": "@Foxy on a hill", "model": "noobai"})[0]["id"])
        results.append(check("NoobAI-XL image model: its own text-only graph, and reference images are refused",
                             ng["101"]["class_type"] == "CheckpointLoaderSimple" and "17" not in ng and ng["107"]["inputs"]["steps"] == 28
                             and ng["104"]["inputs"]["text"].startswith("masterpiece") and (ng["106"]["inputs"]["width"], ng["106"]["inputs"]["height"]) == (1344, 768)
                             and nj["status"] == "done" and nj["params"]["model"] == "noobai" and nj["run"]["refs"] == [] and "<ref_image" not in nj["run"]["prompt"]
                             and http_error(lambda: call("/api/image", {"prompt": "x", "model": "noobai", "refs": [__file__]}))[0] == 400
                             and http_error(lambda: call("/api/image", {"prompt": "x", "model": "other"}))[0] == 400
                             and any(m["id"] == "noobai" for m in call("/api/options")["image_models"]), json.dumps(nj.get("run"))))
        rg = image_graph({"size": "16:9", "quality": "fast", "model": "realvis", "prompt": "a hiker on a trail"}, 1, ["a.png"])
        rj = wait(call("/api/image", {"prompt": "a hiker on a trail", "model": "realvis", "style": "cinematic"})[0]["id"])
        results.append(check("RealVisXL image model: a photorealistic checkpoint from text only, with the Look in its prompt",
                             rg["101"]["inputs"]["ckpt_name"].startswith("RealVisXL") and rg["104"]["inputs"]["text"] == "a hiker on a trail"
                             and (rg["107"]["inputs"]["steps"], rg["107"]["inputs"]["sampler_name"]) == (30, "dpmpp_2m") and "17" not in rg
                             and rj["status"] == "done" and rj["params"]["model"] == "realvis" and rj["run"]["refs"] == []
                             and "photorealistic" in rj["run"]["prompt"]
                             and http_error(lambda: call("/api/image", {"prompt": "x", "model": "realvis", "refs": [__file__]}))[0] == 400
                             and any(m["id"] == "realvis" for m in call("/api/options")["image_models"]), json.dumps(rj.get("run"))))
        og = image_graph({"size": "16:9", "quality": "fast", "model": "obsession", "prompt": "1woman, solo"}, 1, ["a.png"])
        oj = wait(call("/api/image", {"prompt": "@Foxy on a hill", "model": "obsession", "style": "shounen"})[0]["id"])
        ocode, owhy = http_error(lambda: call("/api/image", {"prompt": "1girl, child, park", "model": "obsession"}))
        from studio.flux import ANIMA_UNETS, SPLIT_MODELS
        from studio.models import MODELS, refused_word as anima_refusal
        results.append(check("One obsession image model: three files, text only, its own settings, and a prompt that names a child is refused",
                             (og["101"]["class_type"], og["102"]["class_type"], og["103"]["class_type"]) == ("UNETLoader", "CLIPLoader", "VAELoader")
                             and og["101"]["inputs"]["unet_name"].startswith("One obsession") and "17" not in og
                             and (og["107"]["inputs"]["steps"], og["107"]["inputs"]["cfg"], og["107"]["inputs"]["sampler_name"]) == (30, 4.0, "er_sde")
                             and image_graph({"size": "1:1", "quality": "draft", "model": "obsession", "prompt": "x"}, 1)["107"]["inputs"]["steps"] == 20
                             and og["104"]["inputs"]["text"] == "masterpiece, best quality, 1woman, solo" and "child" in og["105"]["inputs"]["text"]
                             and (og["106"]["inputs"]["width"], og["106"]["inputs"]["height"]) == (1344, 768)
                             and oj["status"] == "done" and oj["params"]["model"] == "obsession" and oj["run"]["refs"] == []
                             and http_error(lambda: call("/api/image", {"prompt": "x", "model": "obsession", "refs": [__file__]}))[0] == 400
                             and http_error(lambda: call("/api/image", {"prompt": "x", "model": "obsession", "style": "photo"}))[0] == 400
                             and ocode == 400 and "adult characters only" in owhy and "child" in owhy
                             and anima_refusal("1woman, childhood friend, baby blue dress") is None and anima_refusal("Little Girl, park") == "little girl"
                             and all(MODELS[m].get("adults_only") for m in list(ANIMA_UNETS) + list(SPLIT_MODELS))  # every such Model has the rule
                             and call("/api/image", {"prompt": "1girl, child, park", "model": "noobai"})[0]["type"] == "image",
                             f"{json.dumps(oj.get('run'))} | {ocode} {owhy}"))
        wg, kg = (image_graph({"size": "16:9", "quality": "fast", "model": m, "prompt": "a hiker"}, 1) for m in ("wai", "fineporn"))
        cans = {m["id"]: m["can"] for m in call("/api/options")["image_models"]}
        results.append(check("WAI-illustrious is one SDXL checkpoint with its own settings; FinePorn is a Krea 2 model on text encoders and VAEs already here",
                             wg["101"]["inputs"]["ckpt_name"].startswith("WAI") and wg["104"]["inputs"]["text"].startswith("masterpiece")
                             and (wg["107"]["inputs"]["cfg"], wg["107"]["inputs"]["sampler_name"]) == (6.0, "euler_ancestral") and "child" in wg["105"]["inputs"]["text"]
                             and (kg["102"]["inputs"]["type"], kg["103"]["inputs"]["vae_name"], kg["106"]["class_type"]) == ("krea2", og["103"]["inputs"]["vae_name"], "EmptyLatentImage")
                             and kg["102"]["inputs"]["clip_name"] == image_graph({"size": "1:1", "quality": "fast", "prompt": "x"}, 1)["102"]["inputs"]["clip_name"]
                             and (kg["107"]["inputs"]["steps"], kg["107"]["inputs"]["cfg"], kg["107"]["inputs"]["scheduler"]) == (12, 1.0, "beta")
                             and kg["104"]["inputs"]["text"] == "a hiker" and (kg["106"]["inputs"]["width"], kg["106"]["inputs"]["height"]) == (1344, 768)
                             and (cans["wai"]["draws"], cans["obsession"]["draws"], cans["fineporn"]["draws"]) == ("anime", "anime", "photos") and "tags" not in cans["fineporn"]
                             and all(wait(call("/api/image", {"prompt": "a hiker on a trail", "model": m})[0]["id"])["status"] == "done" for m in ("wai", "fineporn"))
                             and http_error(lambda: call("/api/image", {"prompt": "a child in a park", "model": "fineporn"}))[0] == 400
                             and http_error(lambda: call("/api/image", {"prompt": "x", "model": "fineporn", "style": "shounen"}))[0] == 400
                             and http_error(lambda: call("/api/image", {"prompt": "x", "model": "lustify"}))[0] == 400,
                             json.dumps(cans.get("fineporn"))))
        # Looks: a plain Photo, and each image model offered (and held to) the Looks it can draw
        looks = {m["id"]: m["can"]["looks"] for m in call("/api/options")["image_models"]}
        pj = wait(call("/api/image", {"prompt": "a hiker on a trail", "style": "photo"})[0]["id"])
        back = call("/api/recipe/parse", {"text": call(f"/api/jobs/{pj['id']}/recipe")["recipe"]})
        results.append(check("the Photo Look: first in the list, in FLUX Klein's prompt as a sentence, and kept by a Recipe",
                             call("/api/options")["styles"][:2] == ["photo", "cinematic"] and pj["status"] == "done"
                             and " Style: Photograph, photorealistic" in pj["run"]["prompt"]
                             and (back.get("request") or back).get("style") == "photo", json.dumps(pj.get("run")) + json.dumps(back)[:300]))
        aj = wait(call("/api/image", {"prompt": "a hiker on a trail.", "model": "noobai", "style": "shounen", "color": "warm"})[0]["id"])
        rp = wait(call("/api/image", {"prompt": "a hiker on a trail", "model": "realvis", "style": "photo"})[0]["id"])
        code, why = http_error(lambda: call("/api/image", {"prompt": "x", "model": "noobai", "style": "cinematic"}))
        results.append(check("each image model says which Looks it draws, takes them as tags, and refuses the others by name",
                             looks["flux"] is None and "shounen" in looks["noobai"] and "photo" not in looks["noobai"]
                             and looks["realvis"] == ["photo", "cinematic"]
                             and aj["run"]["prompt"].startswith("a hiker on a trail, shounen action anime style") and "Style:" not in aj["run"]["prompt"]
                             and rp["run"]["prompt"].startswith("a hiker on a trail, photograph, photorealistic")
                             and code == 400 and "NoobAI-XL draws anime only" in why and "modern-anime" in why
                             and http_error(lambda: call("/api/image", {"prompt": "x", "model": "realvis", "style": "pixel-art"}))[0] == 400
                             and call("/api/image", {"prompt": "x", "model": "noobai", "style": "auto"})[0]["type"] == "image",
                             f"{aj['run']['prompt']} | {rp['run']['prompt']} | {why}"))
        offered = {m["id"]: m["can"]["qualities"] for m in call("/api/options")["image_models"]}
        results.append(check("each image model says which qualities it offers (in test mode, all of them), and each kind has its default Model",
                             offered["flux"] == ["draft", "fast", "max"] and offered["realvis"] == ["draft", "fast", "max"]
                             and call("/api/options")["default"] == {"image": "flux", "video": "ltx"}
                             and call("/api/options")["limits"] == {"count": [1, 4], "prompt": 4000, "clip_seconds": [1, 20],
                                                                    "film_seconds": [4, 10800]}, json.dumps(offered)))
        asked = call("/api/estimate", {"requests": [{"kind": "image", "settings": {"model": "flux", "quality": "max"}},
                                                    {"kind": "video", "settings": {"model": "h3", "seconds": "5", "res": "320p", "quality": "draft"}},
                                                    {"kind": "plan"}]})
        waiting = call("/api/video", {"prompt": "a slow river", "seconds": "4"})[0]
        listed = next(j for j in call("/api/jobs")["jobs"] if j["id"] == waiting["id"])
        finished = wait(waiting["id"])
        results.append(check("the studio says how long things take: settings not queued yet when asked, and each waiting or running Job",
                             len(asked["seconds"]) == 3 and asked["seconds"][2] == 25 and all(isinstance(s, int) and s > 0 for s in asked["seconds"])
                             and http_error(lambda: call("/api/estimate", {"requests": [{"kind": "image"}] * 65}))[0] == 400
                             and (listed["status"] not in ("queued", "running") or listed.get("expected", 0) > 0)
                             and "expected" not in next(j for j in call("/api/jobs")["jobs"] if j["id"] == finished["id"]),
                             json.dumps(asked) + " " + json.dumps({k: listed.get(k) for k in ("status", "expected")})))
        # every model comes with how to use it and examples in its own way of reading; Improve rewrites for the chosen model
        guides = {m["id"]: m["guide"] for m in call("/api/options")["image_models"] + call("/api/options")["video_models"]}
        from studio.llm import ENHANCE_SYSTEM, enhance_system
        ej = wait(call("/api/enhance", {"prompt": "a fox in snow", "kind": "image", "model": "noobai"})["id"])
        results.append(check("each model says how to get the best from it, with examples, and Improve rewrites for the chosen model",
                             all(len(g["how"]) >= 3 and len(g["examples"]) >= 3 for g in guides.values()) and {"flux", "noobai", "realvis", "wai", "obsession", "fineporn", "ltx", "wan", "wan5b"} <= set(guides)
                             and "1woman" in guides["noobai"]["examples"][0] and "photo" in guides["realvis"]["examples"][0]
                             and not any(w in " ".join(guides["wan"]["examples"] + guides["wan5b"]["examples"]).lower() for w in ("sound", "says", "music"))
                             and ej["status"] == "done" and ej["params"]["model"] == "noobai"
                             and "tags" in enhance_system({"kind": "image", "model": "noobai"})
                             and "no sound" in enhance_system({"kind": "video", "model": "wan"})
                             and "no sound" in enhance_system({"kind": "video", "model": "wan5b"})
                             and enhance_system({"kind": "video", "model": "ltx"}) == ENHANCE_SYSTEM["video"]
                             and enhance_system({"kind": "image", "model": ""}) == ENHANCE_SYSTEM["image"],
                             json.dumps({k: len(g["examples"]) for k, g in guides.items()})))
        from studio.wan import wan_frames, wan_graph
        wstart = str(images / img["result"]["file"])
        wp = {"size": "16:9", "res": "480p", "quality": "draft", "seconds": "2"}
        wd, wf = wan_graph(wp, 1, "x", "a.png", "b.png"), wan_graph(dict(wp, quality="final"), 1, "x", "a.png")
        wj = wait(call("/api/video", {"prompt": "a test clip", "seconds": "2", "model": "wan", "image": wstart})[0]["id"])
        fj = call("/api/video", {"prompt": "she turns", "model": "wan", "image": wstart, "fps": 30, "seconds": "3", "res": "480p"})[0]
        results.append(check("a Wan 2.2 clip is stored at Wan's own 16 frames a second whatever is asked; LTX-2.5 keeps the rate asked and refuses others",
                             fj["params"]["fps"] == 16 and "changes" not in fj
                             and http_error(lambda: call("/api/video", {"prompt": "x", "fps": 16}))[0] == 400
                             and call("/api/video", {"prompt": "x", "fps": 30})[0]["params"]["fps"] == 30, json.dumps(fj["params"])))
        results.append(check("Wan 2.2 video model: start frame required, 4-step preview and full final graphs",
                             (wan_frames("2"), wan_frames("auto"), wan_frames("5")) == (33, 81, 81)
                             and wd["i2v"]["class_type"] == "WanFirstLastFrameToVideo" and wd["i2v"]["inputs"]["length"] == 33
                             and wd["h"]["inputs"]["steps"] == 4 and wd["h"]["inputs"]["end_at_step"] == 2 and "lh" in wd
                             and wf["i2v"]["class_type"] == "WanImageToVideo" and wf["h"]["inputs"]["steps"] == 20 and "lh" not in wf
                             and wj["status"] == "done" and wj["params"]["model"] == "wan"
                             and http_error(lambda: call("/api/video", {"prompt": "x", "model": "wan"}))[0] == 400
                             and http_error(lambda: call("/api/video", {"prompt": "x", "model": "wan", "image": wstart, "seconds": "8"}))[0] == 400
                             and http_error(lambda: call("/api/video", {"prompt": "x", "model": "other"}))[0] == 400
                             and any(m["id"] == "wan" for m in call("/api/options")["video_models"]), wj.get("error", "")))
        dp, df = wan_graph(dict(wp, model="dasiwa"), 1, "x", "a.png", "b.png"), wan_graph(dict(wp, model="dasiwa", quality="final"), 1, "x", "a.png")
        dj = wait(call("/api/video", {"prompt": "she turns and smiles", "seconds": "2", "model": "dasiwa", "image": wstart, "res": "320p"})[0]["id"])
        sv = wait(call("/api/video", {"prompt": "she turns and smiles", "seconds": "2", "model": "dasiwa", "image": wstart, "res": "320p", "sound": True,
                                      "collections": ["Smoke sound"]})[0]["id"])
        deadline, scopy = time.time() + 60, None
        while time.time() < deadline and not (scopy and scopy["status"] in ("done", "failed")):
            scopy = next((j for j in call("/api/jobs")["jobs"] if j["type"] == "sound" and j["params"].get("sound_of") == sv["id"]), None)
            time.sleep(0.3)
        lv = wait(call("/api/video", {"prompt": "a fox runs", "seconds": "2", "sound": True})[0]["id"])  # LTX-2.5 has its own sound
        time.sleep(1)
        results.append(check("a silent clip asked for with sound is given its soundtrack once it is done, in the same Collections; a clip that has sound is left alone",
                             bool(scopy) and scopy["status"] == "done" and scopy.get("collections") == ["Smoke sound"]
                             and not any(j["type"] == "sound" and j["params"].get("sound_of") in (lv["id"], dj["id"]) for j in call("/api/jobs")["jobs"])
                             and "soundedIds" in (APP / "static" / "js" / "feed.js").read_text(), json.dumps(scopy)[:300]))
        dcode, dwhy = http_error(lambda: call("/api/video", {"prompt": "a child waves", "model": "dasiwa", "image": wstart}))
        results.append(check("Wan 2.2 DaSiWa video model: its own two files in Wan 2.2's graph, no speed LoRAs or guidance, adults only",
                             dp["uh"]["inputs"]["unet_name"].startswith("DaSiWa") and "HIGH" in dp["uh"]["inputs"]["unet_name"] and "LOW" in dp["ul"]["inputs"]["unet_name"]
                             and dp["clip"]["inputs"]["clip_name"] == wd["clip"]["inputs"]["clip_name"] and dp["vae"]["inputs"]["vae_name"] == wd["vae"]["inputs"]["vae_name"]
                             and "lh" not in dp and "lh" not in df and dp["sh"]["inputs"]["model"] == ["uh", 0]
                             and (dp["h"]["inputs"]["steps"], dp["h"]["inputs"]["cfg"], dp["h"]["inputs"]["end_at_step"]) == (4, 1.0, 2)
                             and (df["h"]["inputs"]["steps"], df["h"]["inputs"]["cfg"], df["h"]["inputs"]["end_at_step"]) == (8, 1.0, 4)
                             and dp["i2v"]["class_type"] == "WanFirstLastFrameToVideo" and "lh" in wd
                             and dj["status"] == "done" and dj["params"]["model"] == "dasiwa"
                             and http_error(lambda: call("/api/video", {"prompt": "x", "model": "dasiwa"}))[0] == 400
                             and dcode == 400 and "adult characters only" in dwhy and "child" in dwhy
                             and call("/api/video", {"prompt": "a child waves", "seconds": "2", "model": "wan", "image": wstart})[0]["type"] == "video"
                             and "adult characters only" in http_error(lambda: call("/api/films", {"prompt": "a child lifts a lantern", "video_model": "dasiwa"}))[1]
                             and any(m["id"] == "dasiwa" and m["can"]["start"] == "required" for m in call("/api/options")["video_models"]),
                             f"{dj.get('error', '')} | {dcode} {dwhy}"))
        from studio import flux as flux_mod
        freed, real_free = [], flux_mod.comfy_free
        flux_mod.comfy_free = lambda: freed.append(1)
        flux_mod._held["model"] = None
        for m in ("flux", "flux", "dasiwa", "dasiwa", "h3", "flux"):
            flux_mod.comfy_make_room(m)
        flux_mod.comfy_free, flux_mod._held["model"] = real_free, None
        results.append(check("ComfyUI is asked to unload before a Job for a different Model, and not between Jobs for the same one", len(freed) == 3, str(len(freed))))
        real_wait, said = flux_mod._comfy_wait, ""
        flux_mod._comfy_wait = lambda *a, **k: (_ for _ in ()).throw(ConnectionResetError("no close frame received or sent"))
        try:
            flux_mod.comfy_wait({"id": "x"}, {}, None)
        except RuntimeError as e:
            said = str(e)
        flux_mod._comfy_wait = real_wait
        results.append(check("when ComfyUI is gone in the middle of a Job, the error says it stopped and that memory is the likely cause",
                             said == flux_mod.COMFY_GONE and "ran out of memory" in said, said))
        from studio.h3 import h3_frames, h3_graph
        hp = dict(wp, model="h3")
        hg, hr = h3_graph(hp, 7, "a woman waves"), h3_graph(dict(hp, quality="final"), 7, "a woman waves", "ref.png")
        hj = wait(call("/api/video", {"prompt": "a woman waves from a pier", "seconds": "5", "model": "h3", "res": "480p", "look_image": wstart})[0]["id"])
        results.append(check("MiniMax H3 video model: sound and picture in one pass, a look reference as <Picture 1>, no start frame, adults only",
                             (h3_frames("5"), h3_frames("2"), h3_frames("auto"), h3_frames("10")) == (124, 56, 124, 243)
                             and hg["clip"]["inputs"]["type"] == "minimax" and hg["u"]["inputs"]["unet_name"].startswith("dasiwa_minimax_h3")
                             and (hg["r2v"]["inputs"]["width"], hg["r2v"]["inputs"]["height"], hg["r2v"]["inputs"]["length"]) == (864, 480, 56)
                             and hg["r2v"]["inputs"]["prompt"] == "a woman waves" and "ref" not in hg and "ref_images.ref_image_0" not in hg["r2v"]["inputs"]
                             and hr["r2v"]["inputs"]["ref_images.ref_image_0"] == ["ref", 0] and hr["ref"]["inputs"]["image"] == "ref.png"
                             and hr["r2v"]["inputs"]["prompt"].startswith("Use <Picture 1>") and hr["r2v"]["inputs"]["prompt"].endswith("a woman waves")
                             and h3_graph(hp, 7, "<Picture 1> waves", "ref.png")["r2v"]["inputs"]["prompt"] == "<Picture 1> waves"
                             and (hg["sigmas"]["inputs"]["steps"], hr["sigmas"]["inputs"]["steps"], hg["noise"]["inputs"]["noise_seed"]) == (4, 8, 7)
                             and hg["vid"]["inputs"]["audio"] == ["adec", 0] and hg["adec"]["inputs"]["vae"] == ["avae", 0] and hg["guide"]["class_type"] == "BasicGuider"
                             and hj["status"] == "done" and hj["params"]["model"] == "h3"
                             and http_error(lambda: call("/api/video", {"prompt": "x", "model": "h3", "image": wstart}))[0] == 400
                             and http_error(lambda: call("/api/video", {"prompt": "x", "model": "h3", "seconds": "12"}))[0] == 400
                             and "adult characters only" in http_error(lambda: call("/api/video", {"prompt": "a child waves", "model": "h3"}))[1]
                             and "cannot make a Film" in http_error(lambda: call("/api/films", {"prompt": "a fox lifts a lantern", "video_model": "h3"}))[1]
                             and any(m["id"] == "h3" and m["can"]["sound"] and not m["can"]["start"] for m in call("/api/options")["video_models"]),
                             hj.get("error", "")))
        wdj = wait(call("/api/video", {"prompt": "a test clip", "seconds": "2", "model": "wan", "res": "320p", "image": wstart})[0]["id"])
        results.append(check("Draft video size: Wan 2.2 only",
                             wan_graph(dict(wp, res="320p"), 1, "x", "a.png")["i2v"]["inputs"]["width"] == 576
                             and wdj["status"] == "done" and wdj["params"]["res"] == "320p"
                             and http_error(lambda: call("/api/video", {"prompt": "x", "res": "320p"}))[0] == 400, wdj.get("error", "")))
        from studio.wan import wan5b_frames, wan5b_graph
        qd, qt = wan5b_graph(dict(wp, res="320p"), 1, "x", "a.png"), wan5b_graph(dict(wp, quality="final"), 1, "x")
        qj = wait(call("/api/video", {"prompt": "a test clip", "seconds": "2", "model": "wan5b", "res": "320p"})[0]["id"])
        results.append(check("Wan 2.2 5B quick-test model: from text or a start frame, a 4-step preview with its speed LoRA",
                             (wan5b_frames("2"), wan5b_frames("auto")) == (49, 121)
                             and qd["lat"]["class_type"] == "Wan22ImageToVideoLatent" and qd["lat"]["inputs"]["start_image"] == ["start", 0]
                             and (qd["lat"]["inputs"]["width"], qd["k"]["inputs"]["steps"], qd["k"]["inputs"]["cfg"]) == (576, 4, 1.0) and "l" in qd
                             and "start" not in qt and "start_image" not in qt["lat"]["inputs"] and qt["k"]["inputs"]["steps"] == 20 and "l" not in qt
                             and qj["status"] == "done" and qj["params"]["model"] == "wan5b" and qj["params"]["res"] == "320p"
                             and http_error(lambda: call("/api/video", {"prompt": "x", "model": "wan5b", "end_image": wstart}))[0] == 400
                             and http_error(lambda: call("/api/video", {"prompt": "x", "model": "wan5b", "seconds": "8"}))[0] == 400
                             and http_error(lambda: call("/api/video", {"prompt": "x", "model": "wan5b", "res": "1080p"}))[0] == 400
                             and any(m["id"] == "wan5b" for m in call("/api/options")["video_models"]), qj.get("error", "")))
        ahead = [call("/api/video", {"prompt": "a test clip", "seconds": "3"})[0]["id"] for _ in range(3)]
        last = call("/api/image", {"prompt": "a test cube"})[0]["id"]
        call(f"/api/jobs/{last}/cancel", {})
        cj = wait(last)
        results.append(check("Cancel takes a waiting Job out of the queue, and the Jobs ahead of it still finish",
                             cj["status"] == "cancelled" and not cj.get("result") and all(wait(i)["status"] == "done" for i in ahead),
                             cj.get("status", "")))
        vid = wait(call("/api/video", {"prompt": "a test clip", "seconds": "2"})[0]["id"])
        results.append(check("video job", vid["status"] == "done", vid.get("error", "")))
        vin = (vid.get("runner_inputs") or {}).get("video") or {}
        results.append(check("video records its runner inputs", "a test clip" in vin.get("prompt", "") and vin.get("seconds") == "2"
                             and vin.get("frames") == 49 and vin.get("start_image") is None and vin.get("end_image") is None, json.dumps(vin)))
        # Extend: a new, longer Generation that starts with the original; the original is kept
        est = call(f"/api/jobs/{vid['id']}/extend/estimate", {"seconds": 2})
        results.append(check("extend estimate", est.get("total", 0) > 0, str(est)))
        ext = wait(call(f"/api/jobs/{vid['id']}/extend", {"seconds": 2, "prompt": "the clip goes on"})["id"])
        src = APP / ".test" / "library" / "videos" / vid["result"]["file"]
        out = APP / ".test" / "library" / "videos" / ((ext.get("result") or {}).get("file") or "x")
        dur = duration(out) if out.is_file() else 0
        results.append(check("extend makes a new, longer Generation and keeps the original",
                             ext["status"] == "done" and ext["id"] != vid["id"] and 3.5 <= dur <= 4.6 and src.is_file()
                             and any(x["id"] == vid["id"] for x in call("/api/jobs")["jobs"]),
                             f"status={ext['status']} error={ext.get('error')} duration={dur}"))
        xin = (ext.get("runner_inputs") or {}).get("extend") or {}
        results.append(check("extend records its source and length", xin.get("extend_source") == str(src)
                             and xin.get("extend_seconds") == 2 and "the clip goes on" in xin.get("prompt", ""), json.dumps(xin)))
        busy = call("/api/video", {"prompt": "a test clip", "seconds": "2", "count": 2})[-1]  # queued behind the first
        refused = []
        for target in (img["id"], busy["id"], "no-such-job"):
            try:
                call(f"/api/jobs/{target}/extend", {"seconds": 2})
                refused.append(False)
            except urllib.error.HTTPError as err:
                refused.append(err.code == 400)
        results.append(check("extend refuses an image, an unfinished job and an unknown job", all(refused), str(refused)))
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
        for _ in range(40):  # noted just after the Job is done, off the queue
            if r.get("freeze"):
                break
            time.sleep(0.25)
            r = call("/api/jobs")["jobs"]
            r = next(j for j in r if j["id"] == d["id"])["result"]
        results.append(check("a finished video is checked for frozen stretches: the stand-in Director video is one still image",
                             (r.get("freeze") or {}).get("longest", 0) >= 2.5 and r["freeze"]["total"] == r["freeze"]["longest"],
                             json.dumps(r.get("freeze"))))
        retry_checks(results, brief, pl, images)
        scene_id, assembly_id, scene_shots = scene_checks(results, brief, d)
        scene_entries, scene_assemblies = scene_edit_checks(results, scene_id, scene_shots, brief)

        c = call(f"/api/jobs/{img['id']}/collections", {"names": ["Tests", "tests", " Picks "]})
        results.append(check("collections dedupe", c["collections"] == ["Tests", "Picks"], str(c)))
        e = call("/api/director/estimate", brief)
        results.append(check("estimate", e["total"] > 0, str(e)))
        workflow_checks(results, brief, pl)
        results += film_checks(videos)  # after the workflow checks: a Film is a Workflow too

        # the server reports the name Backlot
        opts = call("/api/options")
        h = call("/api/health")
        title = call("/openapi.json")["info"]["title"]
        api_paths = call("/openapi.json")["paths"]
        with urllib.request.urlopen(BASE + "/", timeout=30) as r:
            page = r.read().decode()
        results.append(check("Film is the one way to start planned video: no Director tab, and the Director routes stay, marked as the old way",
                             'data-m="film"' in page and 'data-m="director"' not in page and 'id="dfields"' in page
                             and all(api_paths[f"/api/director/{x}"]["post"].get("deprecated") is True for x in ("plan", "estimate", "render"))
                             and not api_paths["/api/films"]["post"].get("deprecated")
                             and "film" in opts["setup"]["messages"], str(sorted(api_paths)[:3])))
        results.append(check("server reports the name Backlot", opts.get("name") == "Backlot" and h.get("name") == "Backlot"
                             and title == "Backlot", f"options={opts.get('name')} health={h} title={title}"))

        # what a script or an agent needs: one Job by id, the guide, a 404 that points at it, a schema that names values
        results.append(check("the job list says in which order the waiting Jobs will run", call("/api/jobs").get("queue") == []))
        one = call(f"/api/jobs/{img['id']}")
        results.append(check("one Job can be read by its id", one["id"] == img["id"] and one["status"] == "done"
                             and one["result"]["url"].startswith("/files/images/"), str(one)[:200]))
        results.append(check("an unknown Job id is a 404 with a plain reason",
                             http_error(lambda: call("/api/jobs/nope")) == (404, "No such Job.")))
        with urllib.request.urlopen(BASE + "/api/help") as r:
            guide = r.read().decode()
        results.append(check("the guide is served at /api/help", guide.startswith("# Drive Backlot from a script or an agent")
                             and "/api/jobs/{id}" in guide and "result.url" in guide, guide[:120]))
        code, detail = http_error(lambda: call("/api/no-such-route"))
        results.append(check("an address that does not exist says where the guide is", code == 404 and "/api/help" in (detail or ""), str(detail)))
        api = call("/openapi.json")
        shapes = api["components"]["schemas"]
        import tomllib
        released = tomllib.loads((APP / "pyproject.toml").read_text())["project"]["version"]
        results.append(check("the schema says which version is running", api["info"]["version"] == released,
                             f"{api['info']['version']} != {released}"))
        results.append(check("the schema names the allowed values, the Job and what the main routes answer",
                             shapes["SceneShotReq"]["properties"]["join"]["enum"] == ["cut", "continue"]
                             and "ref" in shapes["ImageReq"]["properties"]["size"]["enum"]
                             and shapes["Job"]["properties"]["status"]["enum"] == ["queued", "running", "done", "failed", "cancelled"]
                             and api["paths"]["/api/video"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]["items"]
                             == {"$ref": "#/components/schemas/Job"}, json.dumps(shapes.get("Job"))[:200]))

        # what each model can do is stated once (presets) and both the page's controls and the refusals follow it
        vcan = {m["id"]: m["can"] for m in opts["video_models"]}
        ican = {m["id"]: m["can"] for m in opts["image_models"]}
        results.append(check("each model says what it can take and make",
                             vcan["ltx"]["sound"] and vcan["ltx"]["look"] and vcan["ltx"]["max_seconds"] == 20 and "1080p" in vcan["ltx"]["sizes"]
                             and vcan["wan"]["start"] == "required" and vcan["wan"]["end"] and not vcan["wan"]["sound"]
                             and vcan["wan5b"]["start"] == "optional" and not vcan["wan5b"]["end"] and vcan["wan5b"]["max_seconds"] == 5
                             and ican["flux"]["refs"] == 10 and ican["noobai"]["refs"] == 0, json.dumps(vcan)))
        frame = str(images / img["result"]["file"])
        tries = {"wan without a start frame": {"model": "wan"}, "wan5b with an end frame": {"model": "wan5b", "end_image": frame},
                 "wan5b with a look reference": {"model": "wan5b", "look_image": frame}, "wan5b longer than it makes": {"model": "wan5b", "seconds": "6"},
                 "wan at 1080p": {"model": "wan", "image": frame, "res": "1080p"}}
        refused = {k: http_error(lambda b=b: call("/api/video", dict({"prompt": "x", "seconds": "2"}, **b))) for k, b in tries.items()}
        results.append(check("a video request beyond what its model can do is refused in a sentence that names the model",
                             all(code == 400 and "Wan 2.2" in (detail or "") for code, detail in refused.values()), json.dumps(refused)))

        # UI overhaul features: camera presets, enhance prompt, area (mask) edit
        results.append(check("options list cameras and speed effects", "orbit" in opts.get("cameras", []) and "slowmo" in opts["tempos"], str(opts.get("cameras"))))
        cam = wait(call("/api/video", {"prompt": "a test clip", "seconds": "2", "camera": "orbit", "tempo": "slowmo"})[0]["id"])
        run_prompt = (cam.get("run") or {}).get("prompt", "")
        results.append(check("camera and speed reach the video prompt", cam["status"] == "done" and "orbits around" in run_prompt
                             and "slow motion" in run_prompt, run_prompt))
        en = wait(call("/api/enhance", {"prompt": "a fox in snow", "kind": "image"})["id"])
        results.append(check("enhance job", en["status"] == "done" and "a fox in snow" in en["result"]["text"], en.get("error", "")))
        from studio import flux as fx
        rg = fx.image_graph({"model": "wai", "size": "16:9", "quality": "fast", "prompt": "a fox", "strength": 0.35}, 1, over_name="layout.png")
        sg = fx.image_graph({"model": "fineporn", "size": "16:9", "quality": "fast", "prompt": "a fox"}, 1, over_name="layout.png")
        plain = fx.image_graph({"model": "wai", "size": "16:9", "quality": "fast", "prompt": "a fox"}, 1)
        results.append(check("a redraw starts a text-only Model from a picture, scaled to its size, and changes it by the strength asked",
                             "106" not in rg and rg["107"]["inputs"]["latent_image"] == ["o3", 0] and rg["107"]["inputs"]["denoise"] == 0.35
                             and rg["o3"]["inputs"]["vae"] == ["101", 2] and sg["o3"]["inputs"]["vae"] == ["103", 0]
                             and sg["107"]["inputs"]["denoise"] == 0.5 and rg["o2"]["inputs"]["width"] == fx.IMAGE_SIZES["16:9"][0]
                             and plain["107"]["inputs"]["denoise"] == 1.0 and "o1" not in plain, str(rg["107"])))
        lg = fx.image_graph({"model": "wai", "size": "16:9", "quality": "fast", "prompt": "a fox", "strength": 0.6}, 1,
                            over_name="layout.png", like_names=["cast0.png", "cast1.png"])
        og = fx.image_graph({"model": "wai", "size": "16:9", "quality": "fast", "prompt": "a fox"}, 1, over_name="layout.png", like_names=[])
        r2 = fx.image_graph({"model": "fineporn", "size": "16:9", "quality": "draft", "prompt": "x"}, 1, prompt="a baker", read_names=["place.png", "baker.png"])
        r1 = fx.image_graph({"model": "fineporn", "size": "16:9", "quality": "fast", "prompt": "x", "read_as": "same"}, 1, read_names=["frame.png"])
        from studio import films as fr
        was_ready = fx.reads_ready
        fx.reads_ready = lambda m: m == "fineporn"  # as on a Mac with the add-on: FinePorn reads, and draws the Shots of any other style
        try:
            borrowed = (fr.reader("wai"), fr.reader("fineporn"), fr.reader("flux"))
            anime_words = fr.reads_step({"settings": {"image_model": "wai"}, "given": {"A": "a.png"}, "given_places": {"P": "p.png"},
                                         "outline": {"look": "soft light", "cast": [{"name": "A", "spec": "a"}], "places": [{"name": "P", "spec": "p"}]}},
                                        {"place": 0, "light": "noon"}, {"cast": ["A"], "size": "medium", "start": "A waves.", "end": ""}, "start", "0.0")[0]
        finally:
            fx.reads_ready = was_ready
        results.append(check("a style whose Model reads no pictures has its Shots drawn by one that does, told to keep the anime look",
                             borrowed == ("fineporn", "fineporn", None) and fr.reader("wai") is None and "anime illustration" in anime_words, str(borrowed) + anime_words))
        was_reads = fr.reads
        fr.reads = lambda film: film["settings"].get("image_model") == "fineporn"
        try:
            fake = {"settings": {"image_model": "fineporn", "redraw": 0.5, "video_model": "ltx"}, "given": {}, "given_places": {},
                    "outline": {"cast": [{"name": "A", "spec": "a"}, {"name": "B", "spec": "b"}], "places": [{"name": "P", "spec": "p"}],
                                "scenes": [{"title": "T", "place": 0, "shots": [{"cast": ["A", "B"], "end": ""}, {"cast": ["A"], "end": ""}, {"cast": [], "end": ""}]}]}}
            keys = [s["key"] for s in fr.step_list(fake)]
            no_redraw = fr.redraw_strength(fake)
            again = {"settings": fake["settings"], "given": {}, "given_places": {}, "outline": {"cast": fake["outline"]["cast"], "places": fake["outline"]["places"],
                     "scenes": [{"title": "T", "place": 0, "shots": [{"cast": ["A", "B"], "end": ""}, {"cast": ["B", "A"], "end": ""}, {"cast": ["A"], "end": ""}]}]}}
            later = {s["key"]: s["deps"] for s in fr.step_list(again)}
            anchors = [fr.anchor(again["outline"]["scenes"][0], n) for n in range(3)]
        finally:
            fr.reads = was_reads
        results.append(check("a Model that reads pictures draws a Shot straight from its place and cast: the place pinned, the person placed in it, one person a pass",
                             r2["p"]["inputs"]["ref_position"].startswith("beside") and r2["p"]["inputs"]["ref_position_a"].startswith("aligned")
                             and r2["p"]["inputs"]["source_image_b"] == ["r1", 0] and r2["104"]["inputs"]["image_b"] == ["r1", 0]
                             and r2["106"]["inputs"]["width"] == 896 and r2["107"]["inputs"]["steps"] == 8 and r2["104"]["inputs"]["prompt"] == "a baker"
                             and r1["p"]["inputs"]["ref_position"].startswith("aligned") and "source_image_b" not in r1["p"]["inputs"]
                             and r1["107"]["inputs"]["steps"] == 10
                             and "layout:0.0" in keys and "layout:0.1" not in keys and "layout:0.2" not in keys and no_redraw == 0
                             and anchors == [None, 0, 0] and later["start:0.1"] == ["start:0.0"] and later["start:0.2"] == ["start:0.0"] and "layout:0.1" not in later  # a later Shot with the same people starts from the scene's first frame
                             and "castlayout:0" in keys and not fx.reads_ready("wai") and not fx.reads_ready("flux")
                             and "comfyui-krea2edit" in __import__("comfyui").ADDONS, str(keys)))
        import comfyui as comfy_mod
        cu = comfy_mod.ComfyUI({"comfyui": "/nowhere", "comfyui_python": "python", "comfyui_port": 1, "images": "/tmp", "models": "/tmp"},
                               Path(tempfile.mkdtemp()), enabled=False)
        results.append(check("likeness: an SDXL redraw is held to its layout's outlines and follows the cast's pictures, through the one add-on ComfyUI may load",
                             lg["c1"]["inputs"]["image"] == ["o2", 0] and lg["107"]["inputs"]["positive"] == ["c4", 0]
                             and lg["107"]["inputs"]["model"] == ["i3", 0] and lg["i3"]["inputs"]["image"] == ["b1", 0]
                             and lg["i3"]["inputs"]["model"] == ["101", 0] and lg["s0"]["class_type"] == "ResizeAndPadImage"
                             and "i3" not in og and og["107"]["inputs"]["positive"] == ["c4", 0] and og["107"]["inputs"]["model"] == ["101", 0]
                             and not fx.likeness_ready("obsession") and not fx.likeness_ready("flux")
                             and "--disable-all-custom-nodes" in cu.command() and "--whitelist-custom-nodes" not in cu.command()
                             and "ipadapter" in comfy_mod.MODEL_FOLDERS, str(lg["107"])))
        rf = call("/api/films", {"prompt": "A fox crosses a frozen river.", "seconds": 10, "image_model": "wai", "redraw": 0.5})
        for _ in range(120):
            rf = call(f"/api/films/{rf['id']}")
            if rf["status"] in ("review", "failed", "stopped"):
                break
            time.sleep(1)
        fj = [j for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}).get("id") == rf["id"] and j["type"] == "image"]
        by = {j["params"]["film"]["key"].split(":")[0]: j for j in fj}
        results.append(check("a Film with its own image Model and a redraw: that Model draws the cast and places and redraws each Shot frame over FLUX Klein's layout",
                             rf["status"] == "review" and by["cast"]["params"]["model"] == by["place"]["params"]["model"] == "wai"
                             and by["castlayout"]["params"]["model"] == "flux" and by["cast"]["params"]["strength"] == 0.55
                             and Path(by["cast"]["params"]["over"]).name == by["castlayout"]["result"]["file"] and not by["place"]["params"].get("over")
                             and by["layout"]["params"]["model"] == "flux" and by["layout"]["params"]["refs"]
                             and by["start"]["params"]["model"] == "wai" and by["start"]["params"]["strength"] == 0.5
                             and not by["start"]["params"]["refs"] and "ref_image" not in by["start"]["params"]["prompt"]
                             and len(by["start"]["params"]["likeness"]) == len(by["layout"]["params"]["refs"]) - 1
                             and Path(by["start"]["params"]["over"]).name == by["layout"]["result"]["file"]
                             and all(sh["start_url"] for sc in rf["scenes"] for sh in sc["shots"]), rf.get("error", "")))
        # Adjust: one Shot's redraw strength and kept layout, a character drawn again with the Shots that show it
        def film_jobs(key):
            return [j for j in call("/api/jobs")["jobs"] if (j["params"].get("film") or {}) == {"id": rf["id"], "key": key}]
        def settle(fid):
            for _ in range(120):
                v = call(f"/api/films/{fid}")
                if v["status"] in ("review", "failed", "stopped"):
                    return v
                time.sleep(1)
            return v
        lay_before = len(film_jobs("layout:0.0"))
        call(f"/api/films/{rf['id']}/redraw", {"scene": 0, "shot": 0, "which": "start", "strength": 0.35, "keep_layout": True})
        kept = settle(rf["id"])
        last = sorted(film_jobs("start:0.0"), key=lambda j: j["created"])[-1]
        kcode, kwhy = http_error(lambda: call(f"/api/films/{rf['id']}/redraw", {"scene": 0, "shot": 0, "which": "start", "caption": "other words", "keep_layout": True}))
        scode, swhy = http_error(lambda: call(f"/api/films/{rf['id']}/redraw", {"scene": 0, "shot": 0, "which": "start", "strength": 5}))
        results.append(check("Adjust a Shot frame: its own redraw strength, and only the redraw made again when the layout is kept",
                             kept["status"] == "review" and last["params"]["strength"] == 0.35 and len(film_jobs("layout:0.0")) == lay_before
                             and kept["scenes"][0]["shots"][0]["redraw"] == 0.35 and kept["style"] == {"model": "wai", "name": "WAI-illustrious", "draws": "anime", "redraw": 0.5, "reads": False}
                             and kcode == 400 and kwhy == "New words need a new layout. Redraw it without keeping the layout."
                             and scode == 400 and "0.2" in swhy, f"{kwhy} {swhy}"))
        cast_before, starts_before = len(film_jobs("cast:0")), len(film_jobs("start:0.0"))
        call(f"/api/films/{rf['id']}/part", {"kind": "cast", "index": 0, "spec": "a small red fox with a white tail tip"})
        parted = settle(rf["id"])
        pcode, pwhy = http_error(lambda: call(f"/api/films/{rf['id']}/part", {"kind": "cast", "index": 9}))
        results.append(check("Adjust a character: its picture is drawn again from the new words, and so is every Shot that shows it",
                             parted["status"] == "review" and parted["cast"][0]["spec"] == "a small red fox with a white tail tip"
                             and parted["cast"][0]["given"] is False and len(film_jobs("cast:0")) == cast_before + 1
                             and len(film_jobs("start:0.0")) == starts_before + (parted["cast"][0]["name"] in parted["scenes"][0]["shots"][0]["cast"])
                             and pcode == 404, pwhy))
        base = wait(call("/api/image", {"prompt": "a fox in snow", "size": "16:9"})[0]["id"])
        ed = call(f"/api/jobs/{base['id']}/edit", {"instruction": "at night", "model": "wai", "strength": 0.65})
        for _ in range(60):
            after = call(f"/api/jobs/{base['id']}")
            if len(after.get("versions") or []) > 1:
                break
            time.sleep(0.5)
        mcode, mwhy = http_error(lambda: call(f"/api/jobs/{base['id']}/edit", {"instruction": "x", "model": "wai", "mask": "data:image/png;base64,AAAA"}))
        rcode, rwhy = http_error(lambda: call(f"/api/jobs/{base['id']}/edit", {"instruction": "x", "model": "wai", "strength": 0.05}))
        results.append(check("Adjust a picture: another image Model redraws the whole of it over itself as its next version, and cannot change one painted part",
                             ed["params"]["model"] == "wai" and ed["params"]["strength"] == 0.65 and ed["params"]["prompt"].startswith("at night. a fox in snow")
                             and Path(ed["params"]["over"]).name == base["result"]["file"] and ed["params"]["size"] == "16:9"
                             and len(after.get("versions") or []) == 2
                             and mcode == 400 and "cannot change one painted part" in mwhy and rcode == 400 and "light touch" in rwhy, f"{mwhy} {rwhy}"))
        ef = wait(call("/api/enhance", {"prompt": "a fox crosses a frozen river", "kind": "film", "seconds": 30})["id"])
        from studio.llm import enhance_system as film_system
        from studio.outline import shot_count
        results.append(check("Improve tells a Film idea more fully, for the Film's length and its number of Shots, and adds nothing of its own",
                             ef["status"] == "done" and "a fox crosses a frozen river" in ef["result"]["text"]
                             and ef["params"]["seconds"] == 30
                             and f"about 30 seconds made as about {shot_count(30)} shots" in film_system({"kind": "film", "seconds": 30})
                             and "about 20 seconds" in film_system({"kind": "film"})
                             and "invent no new character" in film_system({"kind": "film"}), ef.get("error", "")))
        from studio.llm import ENHANCE_SYSTEM, ENHANCE_TAGS, enhance_system
        et = wait(call("/api/enhance", {"prompt": "a fox in snow", "kind": "image", "model": "noobai"})["id"])
        results.append(check("Improve writes tags for an image model that reads tags, sentences for the others",
                             et["status"] == "done" and et["params"]["model"] == "noobai"
                             and enhance_system({"kind": "image", "model": "noobai"}) == ENHANCE_TAGS["anime"]
                             and enhance_system({"kind": "image", "model": "realvis"}) == ENHANCE_TAGS["photos"]
                             and enhance_system({"kind": "image", "model": "flux"}) == ENHANCE_SYSTEM["image"]
                             and enhance_system({"kind": "image"}) == ENHANCE_SYSTEM["image"]
                             and enhance_system({"kind": "video", "model": "ltx"}) == ENHANCE_SYSTEM["video"]
                             and "No sounds" in enhance_system({"kind": "video", "model": "wan"})  # a silent model is not asked for sounds
                             and http_error(lambda: call("/api/enhance", {"prompt": "x", "kind": "image", "model": "other"}))[0] == 400,
                             et.get("error", "")))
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
        # the id an edit was answered with can still be read once the edit has become a version
        read = call(f"/api/jobs/{ed['id']}")
        results.append(check("a finished edit is read by the id it was answered with",
                             read["status"] == "done" and read["edit_of"] == img["id"]
                             and read["result"]["url"] == root["result"]["url"] and "edit_id" not in read["result"]
                             and http_error(lambda: call("/api/jobs/no-such-id"))[0] == 404,
                             str(read)[:300]))
        ups = call("/api/uploads")
        results.append(check("masks hidden from uploads", not any("/mask_" in u["path"] for u in ups), str(ups)[:200]))
        results.append(check("test uploads stay in .test", Path(mask).resolve().is_relative_to(cfg["library"]), mask))
        try:
            call(f"/api/jobs/{img['id']}/edit", {"instruction": "x", "mask": "data:image/jpeg;base64,AAAA"})
            results.append(check("bad mask rejected", False, "accepted a JPEG mask"))
        except urllib.error.HTTPError as err:
            results.append(check("bad mask rejected", err.code == 400, str(err.code)))

        results += recipe_checks(img, d, brief, pl)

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
                             and rin.get("refs") == [str(APP / ".test" / "library" / "images" / before)], json.dumps(rin)[:400]))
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
        listed = call("/api/scenes")["scenes"]
        back = next((x for x in listed if x["id"] == scene_id), {})
        results.append(check("scene survives a restart", [x["shot"] for x in back.get("entries", [])] == scene_entries
                             and back.get("assemblies") == scene_assemblies and scene_assemblies[0] == assembly_id
                             and back.get("collections") == ["Stories", "Foxes"]
                             and call(f"/api/scenes/{scene_id}")["name"] == "Fox tale", json.dumps(listed)[:400]))
        manage_checks(results)
        shutil.rmtree(moved, ignore_errors=True)
    finally:
        stop_server(srv)
    results += launcher_checks()
    after = real_cfg.read_bytes() if real_cfg.exists() else None
    results.append(check("test mode leaves the real config alone", after == real_before))
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
