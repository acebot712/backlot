"""Tests for setup's dry run: fake machine facts, a fake model folder and a fake license checker; no network, no models.

Run on its own: uv run python setup_test.py
smoke_test.py also runs these checks.
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

from setup import manifest  # noqa: E402
from setup.__main__ import main as setup_main  # noqa: E402
from setup.machine import MachineFacts  # noqa: E402
from setup import models, tools  # noqa: E402
from setup.plan import build_plan, render  # noqa: E402

GIB = 1024 ** 3


def main(argv, **kw):
    """setup's command line, with the finish (smoke test, start, one image, PATH) left out unless a test passes one."""
    kw.setdefault("finish", lambda *a: None)
    return setup_main(argv, **kw)
FLUX_REPO = "black-forest-labs/flux-3-image-klein-comfy"


def mac(memory_gb, free=900 * 10 ** 9, apple_silicon=True):
    return MachineFacts(system="macos", arch="arm64" if apple_silicon else "x86_64", apple_silicon=apple_silicon,
                        memory_bytes=memory_gb * GIB, os_version="15.3", free_bytes=int(free), disk_path=Path("/"))


class FakeChecker:
    """Answers license access from a dict and records which repos were asked about."""
    def __init__(self, answers=None, default="granted"):
        self.answers, self.default, self.asked = answers or {}, default, []

    def __call__(self, repo):
        self.asked.append(repo)
        return self.answers.get(repo, self.default)


def sparse(path, size):
    """A file of the given length that takes no real disk space."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(size)


def snapshot(root):
    """Every file and folder under root with its size and modification time."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            st = p.lstat()
            out[str(p.relative_to(root))] = (st.st_size, st.st_mtime_ns)
    return out


def run(report):
    """Runs every check; report(name, ok, detail) prints one (smoke_test.py passes its own). Returns the results."""
    def check(name, ok, detail=""):
        return bool(report(name, bool(ok), detail))
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        models, cache = tmp / "models", tmp / "hf-cache"
        models.mkdir()
        cache.mkdir()

        def plan(facts, **kw):
            kw.setdefault("check_access", FakeChecker())
            return build_plan(facts, models, hf_cache=cache, **kw)

        p = plan(mac(16))
        ids = [m.model.id for m in p.models]
        results.append(check("setup: 16 GB gets the images profile", p.supported and p.recommended == "images" and p.profile == "images"
                             and ids == manifest.PROFILES["images"], f"{p.recommended} {ids}"))
        results.append(check("setup: images profile is about 20 GB", 19e9 < p.download_bytes < 21e9, str(p.download_bytes)))
        results.append(check("setup: never lists the FLUX base model or the prompt upsampler",
                             not any("base" in f.path or "upsampler" in f.path for m in manifest.MODELS.values() for f in m.files)))

        p = plan(mac(48))
        results.append(check("setup: 48 GB gets the full profile", p.recommended == "full" and p.profile == "full"
                             and [m.model.id for m in p.models] == manifest.PROFILES["full"], p.recommended))
        results.append(check("setup: full profile is about 105 GB", 100e9 < p.download_bytes < 110e9, str(p.download_bytes)))
        results.append(check("setup: 32 GB is enough for full", plan(mac(32)).recommended == "full"))

        p = plan(mac(64, apple_silicon=False))
        text = render(p)
        results.append(check("setup: Intel Mac gets the Apple Silicon message", not p.supported and p.models == []
                             and "v1 needs an Apple Silicon Mac" in text, text[:300]))
        linux = MachineFacts(system="linux", arch="x86_64", apple_silicon=False, memory_bytes=64 * GIB, os_version="6.8",
                             free_bytes=10 ** 12, disk_path=Path("/"))
        results.append(check("setup: other platforms get the same message", "v1 needs an Apple Silicon Mac" in render(plan(linux))))

        p = plan(mac(16), profile="full")
        results.append(check("setup: choosing full on 16 GB warns", p.profile == "full" and any("32 GB" in w for w in p.warnings),
                             str(p.warnings)))

        # present files: one at its destination, one in the Hugging Face cache, one half downloaded
        flux = manifest.MODELS["flux-klein"].files[0]
        sparse(models / flux.path, flux.size)
        vae = manifest.MODELS["flux-vae"].files[0]
        sparse(cache / "models--black-forest-labs--flux-3-image-klein-comfy" / "snapshots" / "abc123" / vae.path, vae.size)
        enc = manifest.MODELS["flux-text-encoder"].files[0]
        sparse(models / enc.path, enc.size // 2)
        planner = manifest.MODELS["planner"]
        for f in planner.files:
            sparse(models / "qwen3.5-9b-mlx-8bit" / f.path, f.size)
        p = plan(mac(48))
        st = {m.model.id: m.state for m in p.models}
        results.append(check("setup: file at its destination counts as present", st["flux-klein"] == "present", str(st)))
        results.append(check("setup: file in the Hugging Face cache counts as present", st["flux-vae"] == "present"
                             and p.model("flux-vae").files[0].state == "in_cache", str(st)))
        results.append(check("setup: half-downloaded file is not present", st["flux-text-encoder"] == "partial"
                             and p.model("flux-text-encoder").download_bytes == enc.size - enc.size // 2, str(st)))
        results.append(check("setup: whole model folder counts as present", st["planner"] == "present", str(st)))
        full = sum(manifest.MODELS[i].size for i in manifest.PROFILES["full"])
        expected = full - flux.size - vae.size - planner.size - enc.size // 2
        results.append(check("setup: download total leaves out what is present", p.download_bytes == expected
                             and p.disk_needed_bytes == expected, f"{p.download_bytes} != {expected}"))
        text = render(p)
        results.append(check("setup: plan lists each model with size and status", all(m.model.name in text for m in p.models)
                             and "present" in text and "missing" in text and "GB" in text, text))

        # licenses: only gated models that still need downloading are checked
        chk = FakeChecker({FLUX_REPO: "missing"})
        p = plan(mac(48), check_access=chk)
        lic = {m.model.repo: m for m in p.licenses_needed}
        results.append(check("setup: missing gated access is listed with its license page", FLUX_REPO in lic
                             and lic[FLUX_REPO].model.license_url in render(p)
                             and lic[FLUX_REPO].model.license_url.startswith("https://huggingface.co/"), str(list(lic))))
        results.append(check("setup: granted access is not listed", not any("ltx" in r for r in lic), str(list(lic))))
        results.append(check("setup: open models are never checked", "mlx-community/Qwen3.5-9B-8bit" not in chk.asked, str(chk.asked)))
        results.append(check("setup: each gated repo is asked about once", chk.asked.count(FLUX_REPO) == 1, str(chk.asked)))
        p = plan(mac(48), check_access=FakeChecker(default="not_signed_in"))
        results.append(check("setup: not signed in lists every gated license", len({m.model.repo for m in p.licenses_needed}) == 2
                             and "sign in" in render(p).lower(), render(p)))

        # disk
        p = plan(mac(48, free=50 * 10 ** 9))
        text = render(p)
        results.append(check("setup: short disk warns", p.disk_short and "not enough free disk" in text.lower(), text[-400:]))
        results.append(check("setup: enough disk does not warn", not plan(mac(48)).disk_short))

        # the command line: nothing on disk changes, and no config is written
        app = tmp / "app"
        app.mkdir()
        fresh = tmp / "fresh-models"  # does not exist yet
        before = snapshot(tmp)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["--dry-run", "--models-dir", str(models)], facts=mac(48), check_access=FakeChecker({FLUX_REPO: "missing"}),
                        hf_cache=cache, app_dir=app)
            code2 = main(["--dry-run", "--profile", "images", "--models-dir", str(fresh)], facts=mac(16), check_access=FakeChecker(),
                         hf_cache=cache, app_dir=app)
            code3 = main(["--dry-run", "--json"], facts=mac(16), check_access=FakeChecker(), hf_cache=cache, app_dir=app)
        after = snapshot(tmp)
        printed = out.getvalue()
        results.append(check("setup: dry run changes nothing on disk", before == after and not fresh.exists()
                             and not (app / "config.json").exists(), str(set(after) ^ set(before))))
        results.append(check("setup: dry run prints the plan", code == 0 and code2 == 0 and code3 == 0 and "Dry run" in printed
                             and "Licenses to accept" in printed, printed[:500]))
        js = json.loads(printed[printed.index("{"):])
        results.append(check("setup: --json gives the plan as data", js["profile"] == "images"
                             and js["models_dir"] == str((app / "models").resolve()) and len(js["models"]) == 3, str(js)[:300]))
        with contextlib.redirect_stdout(io.StringIO()):
            intel = main(["--dry-run", "--models-dir", str(models)], facts=mac(64, apple_silicon=False), check_access=FakeChecker(),
                         hf_cache=cache, app_dir=app)
        results.append(check("setup: unsupported machine exits with an error code", intel != 0))
        before = snapshot(tmp)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = main([], facts=mac(64, apple_silicon=False), check_access=FakeChecker(), hf_cache=cache, app_dir=app,
                        fetch=lambda u, d: 1 / 0, run=lambda c, w, e: 1 / 0)
        results.append(check("setup: install on an unsupported machine stops before changing anything",
                             code == 1 and snapshot(tmp) == before and "Apple Silicon" in out.getvalue(), out.getvalue()[-300:]))
        # the real machine module reads this Mac without changing anything
        from setup import machine
        real = machine.gather(tmp)
        results.append(check("setup: real machine facts are readable", real.memory_bytes > 0 and real.free_bytes > 0 and real.system,
                             str(real)))
    with no_real_hub():
        results += tool_checks(check)
        results += model_checks(check)
        results += profile_checks(check)
    results += finish_checks(check)
    return results


# ---- the tool steps: fake downloads and a fake uv, a real (temporary) filesystem --------------------------------

def _tar(path, files):
    import tarfile
    with tarfile.open(path, "w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            t.addfile(info, io.BytesIO(data))


def _zip(path, files):
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)


@contextlib.contextmanager
def fake_artifacts(folder):
    """Small stand-in archives for every pinned download, with the pins pointing at their checksums."""
    folder.mkdir(parents=True, exist_ok=True)
    made = {
        "UV": ("uv.tar.gz", _tar, {"uv-aarch64-apple-darwin/uv": b"#!/bin/sh\n", "uv-aarch64-apple-darwin/uvx": b"#!/bin/sh\n"}),
        "FFMPEG": ("ffmpeg.zip", _zip, {"ffmpeg": b"ffmpeg"}),
        "FFPROBE": ("ffprobe.zip", _zip, {"ffprobe": b"ffprobe"}),
        "COMFYUI": ("comfy.tar.gz", _tar, {"ComfyUI-abc/main.py": b"# main\n", "ComfyUI-abc/requirements.txt": b"torch\n"}),
        "LTX": ("ltx.tar.gz", _tar, {"ltx-2-mlx-abc/pyproject.toml": b"[project]\n", "ltx-2-mlx-abc/uv.lock": b"version = 1\n",
                                     "ltx-2-mlx-abc/.python-version": b"3.11\n"}),
    }
    saved, served = {}, {}
    for const, (name, maker, files) in made.items():
        path = folder / name
        maker(path, files)
        old = getattr(tools, const)
        saved[const] = old
        url = f"https://example.invalid/{const.lower()}/{name}"
        setattr(tools, const, tools.Artifact(old.name, old.version, url, tools.sha256(path), path.stat().st_size, "test"))
        served[url] = path.read_bytes()
    try:
        yield served
    finally:
        for const, old in saved.items():
            setattr(tools, const, old)


class FakeNet:
    def __init__(self, served, broken=False, corrupt=False):
        self.served, self.broken, self.corrupt, self.urls = served, broken, corrupt, []

    def __call__(self, url, dest):
        self.urls.append(url)
        if self.broken:
            raise OSError("network is unreachable")
        Path(dest).write_bytes(b"not the file" if self.corrupt else self.served[url])


class FakeUv:
    """Stands in for uv: makes the files a real uv would (a venv with the right packages) and records each call."""
    def __init__(self, fail_on=None):
        self.calls, self.fail_on = [], fail_on

    def __call__(self, cmd, cwd, env):
        args = [str(c) for c in cmd[1:]]
        self.calls.append((cmd, Path(cwd), env))
        if self.fail_on and self.fail_on in args:
            return 1, "error: Failed to download `torch==2.15.0`\n  Caused by: connection reset"
        def venv(root, *packages, scripts=()):
            root = Path(root)
            (root / "bin").mkdir(parents=True, exist_ok=True)
            (root / "bin" / "python").write_text("")
            for name in scripts:
                (root / "bin" / name).write_text("")
            for pkg in packages:
                (root / "lib" / "python3.13" / "site-packages" / pkg).mkdir(parents=True, exist_ok=True)
        if args[0] == "sync":
            if (Path(cwd) / ".python-version").exists():
                venv(Path(cwd) / ".venv", "mlx_lm", "ltx_pipelines_mlx", scripts=("ltx-2-mlx",))
            else:
                venv(Path(cwd) / ".venv", "fastapi", "uvicorn")
        elif args[0] == "venv":
            venv(args[-1])
        elif args[:2] == ["pip", "install"]:
            venv(Path(args[args.index("--python") + 1]).parent.parent, "torch")
        return 0, "ok"


def tool_checks(check):
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        home = tmp / "home"  # stands in for the Creator's home: nothing may appear here
        home.mkdir()
        base_env = {"HOME": str(home), "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin", "UV_CACHE_DIR": str(home / "c")}
        app = tmp / "app"
        app.mkdir()
        cache = tmp / "hf-cache"
        cache.mkdir()

        def outside(root):
            return {k: v for k, v in snapshot(root).items() if not k.startswith("app")}

        def setup_cli(argv, net, uv):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(argv, facts=mac(48), check_access=FakeChecker(), hf_cache=cache, app_dir=app, fetch=net, run=uv,
                            base_env=base_env, download=FakeHub())
            return code, out.getvalue(), err.getvalue()

        with fake_artifacts(tmp / "served") as served:
            # dry run: every tool step is listed with what, where, why and how setup tells it is done
            code, text, _ = setup_cli(["--dry-run", "--offline"], FakeNet(served), FakeUv())
            ids = ["uv", "ffmpeg", "backlot-env", "comfyui", "comfyui-env", "ltx", "ltx-env"]
            locs = {k: app / v for k, v in (("comfyui", "tools/ComfyUI"), ("comfyui_python", "tools/ComfyUI/.venv/bin/python"),
                                             ("ltx_runner", "tools/ltx-2-mlx"))}
            steps = tools.check_tools(app, locs)
            results.append(check("setup tools: the plan lists every tool step in order", [s.id for s in steps] == ids
                                 and all(s.what and s.where and s.why and s.check and not s.done for s in steps), str([s.id for s in steps])))
            results.append(check("setup tools: the dry run shows the tools with where, why and the done check",
                                 code == 0 and "Tools (" in text and all(s.what in text and s.why in text for s in steps)
                                 and "tools/ComfyUI" in text and "ltx-2-mlx" in text and not (app / "tools").exists(), text[:600]))
            p = build_plan(mac(48), app / "models", hf_cache=cache, check_access=FakeChecker(), tools=steps)
            p0 = build_plan(mac(48), app / "models", hf_cache=cache, check_access=FakeChecker())
            results.append(check("setup tools: tool downloads and room are counted in the totals",
                                 p.download_bytes == p0.download_bytes + sum(s.download_bytes for s in steps)
                                 and p.disk_needed_bytes == p0.disk_needed_bytes + sum(s.disk_bytes for s in steps)
                                 and {t["id"] for t in p.to_dict()["tools"]} == set(ids)))

            # a failing step stops with a plain message and a fix; the steps before it stay, the ones after do not run
            before_out = outside(tmp)
            net, uv = FakeNet(served), FakeUv(fail_on="pip")
            code, out, err = setup_cli([], net, uv)
            results.append(check("setup tools: a failed step stops setup with a message and a fix", code == 1
                                 and "Setup stopped at: ComfyUI's Python environment" in err and "What to try:" in err
                                 and "internet connection" in err and "Failed to download" in err, err))
            results.append(check("setup tools: steps before the failure stay, later ones do not run",
                                 (app / "tools/bin/uv").exists() and (app / "tools/ComfyUI/main.py").exists()
                                 and not (app / "tools/ltx-2-mlx").exists()
                                 and not any("ltx" in u for u in net.urls), str(net.urls)))
            results.append(check("setup tools: the failed command's output is kept in a log",
                                 "Failed to download" in (app / "tools/logs/comfyui-env.log").read_text()))

            # running again fills in what is missing, and only that
            net, uv = FakeNet(served), FakeUv()
            code, out, err = setup_cli([], net, uv)
            ran = [c[0] for c in uv.calls]
            results.append(check("setup tools: running again finishes the rest", code == 0 and "Tools are ready" in out
                                 and len(net.urls) == 1 and "ltx" in net.urls[0]
                                 and [str(c[1]) for c in ran] == ["pip", "sync"], f"{net.urls} {ran} {err}"))
            results.append(check("setup tools: everything is in place", all((app / f).exists() for f in (
                "tools/bin/uv", "tools/bin/uvx", "tools/bin/ffmpeg", "tools/bin/ffprobe", ".venv/bin/python",
                "tools/ComfyUI/main.py", "tools/ComfyUI/.venv/bin/python", "tools/ltx-2-mlx/uv.lock",
                "tools/ltx-2-mlx/.venv/bin/ltx-2-mlx", "config.json"))
                and all(os.access(app / "tools/bin" / b, os.X_OK) for b in ("uv", "ffmpeg", "ffprobe"))
                and not (app / "tools/downloads").exists() and not (app / "tools/staging").exists()))
            cfg = json.loads((app / "config.json").read_text())
            results.append(check("setup tools: config.json points at the installed ComfyUI and LTX runner",
                                 cfg["comfyui"] == "tools/ComfyUI" and cfg["ltx_runner"] == "tools/ltx-2-mlx", str(cfg)))
            results.append(check("setup tools: each environment asks uv for its pinned Python",
                                 [str(a) for a in ran[-1][1:]] == ["sync", "--frozen", "--python", tools.LTX_PYTHON]
                                 and tools.LTX_PYTHON == "3.11", str(ran[-1])))
            envs = [c[2] for c in uv.calls]
            t = str(app / "tools")
            results.append(check("setup tools: uv keeps its cache and Python builds in tools/ and uses only its own Python",
                                 envs and all(e["UV_CACHE_DIR"].startswith(t) and e["UV_PYTHON_INSTALL_DIR"].startswith(t)
                                              and e["UV_PYTHON_BIN_DIR"].startswith(t)
                                              and e["UV_PYTHON_PREFERENCE"] == "only-managed" and e["UV_NO_CONFIG"] == "1"
                                              and "homebrew" not in e["PATH"] and "/usr/local" not in e["PATH"] for e in envs)))
            results.append(check("setup tools: no administrator rights are asked for", not any(
                "sudo" in " ".join(map(str, c[0])) or str(c[0][0]) != str(app / "tools/bin/uv") for c in uv.calls)))
            results.append(check("setup tools: nothing is written outside Backlot's folder", outside(tmp) == before_out
                                 and not any(home.iterdir()), str(set(outside(tmp)) ^ set(before_out))))

            # a second run changes nothing
            before_all = snapshot(tmp)
            net, uv = FakeNet(served), FakeUv()
            code, out, err = setup_cli([], net, uv)
            results.append(check("setup tools: running setup twice changes nothing the second time", code == 0
                                 and net.urls == [] and uv.calls == [] and snapshot(tmp) == before_all
                                 and "nothing changed" in out and out.count(": already installed") == len(ids),
                                 str({k for k in set(snapshot(tmp)) | set(before_all) if snapshot(tmp).get(k) != before_all.get(k)})))

            # models through the command line: the token stays out of stdout, stderr and every log, even in an error
            vae = app / "models" / manifest.MODELS["flux-vae"].files[0].path
            vae.unlink()
            old_env = os.environ.get("HF_TOKEN")
            os.environ["HF_TOKEN"] = TOKEN
            try:
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main([], facts=mac(48), check_access=FakeChecker(), hf_cache=cache, app_dir=app, fetch=FakeNet(served),
                                run=FakeUv(), base_env=base_env,
                                download=FakeHub(error=RuntimeError(f"403 Forbidden, token {TOKEN} / hf_abcdefghijklmnop")))
            finally:
                if old_env is None:
                    os.environ.pop("HF_TOKEN", None)
                else:
                    os.environ["HF_TOKEN"] = old_env
            logs = "".join(f.read_text() for f in (app / "tools/logs").glob("*.log"))
            results.append(check("setup models: a failed download stops with a fix, and the token is in no output or log",
                                 code == 1 and "Setup stopped at: downloading FLUX VAE" in err.getvalue()
                                 and "What to try:" in err.getvalue() and "did not finish" in logs
                                 and not any(TOKEN in t or "hf_abcdefghijklmnop" in t for t in (out.getvalue(), err.getvalue(), logs)),
                                 out.getvalue()[-300:] + err.getvalue() + logs[-300:]))

            # Ctrl+C while waiting on a license page: a plain message, and the next run picks up
            def interrupt(seconds):
                raise KeyboardInterrupt
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = main([], facts=mac(48), check_access=FlipChecker({FLUX_REPO: ["missing"]}), hf_cache=cache, app_dir=app,
                            fetch=FakeNet(served), run=FakeUv(), base_env=base_env, download=FakeHub(), open_page=lambda u: None,
                            sleep=interrupt)
            results.append(check("setup models: Ctrl+C cancels with a plain message", code == 1 and "Setup cancelled" in out.getvalue()
                                 and "picks up where" in out.getvalue() and not vae.exists(), out.getvalue()[-400:]))

            # model storage on another drive, set with --models-dir: saved in config.json, models land there
            ext = tmp / "Volumes" / "T7" / "Backlot models"
            hub = FakeHub()
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = main(["--profile", "images", "--models-dir", str(ext)], facts=mac(48), check_access=FakeChecker(),
                            hf_cache=cache, app_dir=app, fetch=FakeNet(served), run=FakeUv(), base_env=base_env, download=hub)
                code2 = main(["--dry-run", "--json", "--offline"], facts=mac(48), hf_cache=cache, app_dir=app)
            cfg = json.loads((app / "config.json").read_text())
            js = json.loads(out.getvalue()[out.getvalue().index("{\n"):])
            results.append(check("setup models: model storage on another drive is saved in config.json and used", code == 0
                                 and code2 == 0 and cfg["models"] == str(ext) and js["models_dir"] == str(ext)
                                 and all((ext / f.path).stat().st_size == f.size for f in manifest.MODELS["flux-klein"].files)
                                 and {c[2] for c in hub.calls} == {ext} and "Models are ready" in out.getvalue(),
                                 out.getvalue()[-600:]))
            cfg["models"] = "models"  # back to the folder the rest of the checks expect
            (app / "config.json").write_text(json.dumps(cfg))

            # tools that are already there (an existing install's ComfyUI and LTX runner) are detected and left alone
            app2 = tmp / "app2"
            app2.mkdir()
            comfy, ltx = tmp / "existing" / "ComfyUI", tmp / "existing" / "ltx-2-mlx"
            (comfy / ".venv/bin").mkdir(parents=True)
            (comfy / "main.py").write_text("")
            (comfy / ".venv/bin/python3").write_text("")
            (comfy / ".venv/lib/python3.13/site-packages/torch").mkdir(parents=True)
            (ltx / ".venv/bin").mkdir(parents=True)
            for f in ("pyproject.toml", "uv.lock", ".venv/bin/ltx-2-mlx"):
                (ltx / f).write_text("")
            (ltx / ".venv/lib/python3.11/site-packages/mlx_lm").mkdir(parents=True)
            (app2 / "config.json").write_text(json.dumps({"comfyui": str(comfy), "comfyui_python": str(comfy / ".venv/bin/python3"),
                                                          "ltx_runner": str(ltx)}))
            existing = snapshot(tmp / "existing")
            net, uv = FakeNet(served), FakeUv()
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = main([], facts=mac(48), check_access=FakeChecker(), hf_cache=cache, app_dir=app2, fetch=net, run=uv,
                            base_env=base_env, download=FakeHub())
            results.append(check("setup tools: an existing ComfyUI and LTX runner are detected and skipped", code == 0
                                 and not any("comfy" in u or "ltx" in u for u in net.urls)
                                 and [str(c[0][1]) for c in uv.calls] == ["sync"] and snapshot(tmp / "existing") == existing
                                 and not (app2 / "tools/ComfyUI").exists(), out.getvalue()))

            # download problems: a corrupt file is thrown away, a dropped connection says what to do
            for name, net, words in (("corrupt", FakeNet(served, corrupt=True), "checksum"),
                                     ("offline", FakeNet(served, broken=True), "internet connection")):
                app3 = tmp / f"app-{name}"
                app3.mkdir()
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    code = main([], facts=mac(48), check_access=FakeChecker(), hf_cache=cache, app_dir=app3, fetch=net,
                                run=FakeUv(), base_env=base_env)
                leftovers = [p.name for p in (app3 / "tools").rglob("*") if p.is_file()]
                results.append(check(f"setup tools: a {name} download stops with a fix and leaves no file behind", code == 1
                                     and words in out.getvalue() and "What to try:" in out.getvalue() and leftovers == []
                                     and len(net.urls) == 1, out.getvalue() + str(leftovers)))

            # a folder in the way is not overwritten
            app4 = tmp / "app4"
            (app4 / "tools/ComfyUI").mkdir(parents=True)
            (app4 / "tools/ComfyUI/notes.txt").write_text("mine")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = main([], facts=mac(48), check_access=FakeChecker(), hf_cache=cache, app_dir=app4, fetch=FakeNet(served),
                            run=FakeUv(), base_env=base_env)
            results.append(check("setup tools: a folder in ComfyUI's place is left alone with a fix",
                                 code == 1 and (app4 / "tools/ComfyUI/notes.txt").read_text() == "mine"
                                 and "Move that folder" in out.getvalue() and "comfyui in config.json" in out.getvalue(), out.getvalue()))
    results.append(check("setup tools: pinned downloads carry SHA-256 checksums", all(
        len(a.sha256) == 64 and a.url.startswith("https://") and a.size > 0
        for a in (tools.UV, tools.FFMPEG, tools.FFPROBE, tools.COMFYUI, tools.LTX))))
    results.append(check("setup tools: ComfyUI's constraints file is there", tools.COMFYUI_CONSTRAINTS.is_file()
                         and "torch==" in tools.COMFYUI_CONSTRAINTS.read_text()))
    return results


# ---- model steps: a fake Hugging Face (downloader, access checker, sign-in, browser) ------------------------------

SIZES = {(m.repo, f.path): f.size for m in manifest.MODELS.values() for f in m.files}
TOKEN = "tok-NOT-A-REAL-TOKEN-5551234"  # deliberately not hf_-shaped, so only exact-token redaction catches it


@contextlib.contextmanager
def no_real_hub():
    """Make sure no test reaches the real Hugging Face, the real login or the real browser."""
    def refuse(*a, **k):
        raise AssertionError("a test reached the real Hugging Face downloader, login or browser")

    class Refuse:
        __call__ = staticmethod(refuse)
    saved = models.HubDownloader, models.hub_sign_in, models.webbrowser
    models.HubDownloader, models.hub_sign_in = Refuse, refuse
    models.webbrowser = type("NoBrowser", (), {"open": staticmethod(refuse)})
    try:
        yield
    finally:
        models.HubDownloader, models.hub_sign_in, models.webbrowser = saved


class FakeHub:
    """Stands in for hf_hub_download(local_dir=...): writes sparse files where the real one would, keeping a partial
    file in Hugging Face's own .incomplete layout (computed with huggingface_hub's own helper) and resuming from it.
    drop: a repo path whose first attempt stops halfway with a dropped connection. error: raised for every file."""
    def __init__(self, drop=None, error=None, events=None):
        self.calls, self.resumed, self.drop, self.error = [], {}, drop, error
        self.events = events if events is not None else []

    def __call__(self, repo, path, dest_dir, progress):
        from huggingface_hub._local_folder import get_local_download_paths
        self.calls.append((repo, path, Path(dest_dir)))
        self.events.append(("download", path))
        if self.error:
            raise self.error
        size = SIZES[(repo, path)]
        paths = get_local_download_paths(Path(dest_dir), path)
        part = paths.incomplete_path("etag0")
        start = part.stat().st_size if part.exists() else 0
        if start:
            self.resumed[path] = start
        progress(start)
        if path == self.drop and not start:
            with open(part, "ab") as f:
                f.truncate(size // 2)
            progress(size // 2)
            raise ConnectionError("Connection reset by peer")
        for quarter in (1, 2, 3, 4):
            n = max(start, size * quarter // 4)
            with open(part, "ab") as f:
                f.truncate(n)
            progress(n)
        part.replace(paths.file_path)
        return paths.file_path


class FlipChecker:
    """License access that changes over time: answers[repo] is the list of answers to give, the last one repeating."""
    def __init__(self, answers, events=None, default="granted"):
        self.answers, self.default, self.asked = {k: list(v) for k, v in answers.items()}, default, []
        self.events = events if events is not None else []

    def __call__(self, repo):
        self.asked.append(repo)
        seq = self.answers.get(repo)
        state = (seq.pop(0) if len(seq) > 1 else seq[0]) if seq else self.default
        self.events.append(("check", state))
        return state


class FakeClock:
    def __init__(self, step=10.0):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


def model_checks(check):
    results = []
    images = [f for i in manifest.PROFILES["images"] for f in manifest.MODELS[i].files]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        cache = tmp / "hf-cache"
        cache.mkdir()
        log = tmp / "logs" / "models.log"

        def install(models_dir, checker=None, hub=None, profile="images", sleep=None, sign_in=None, tokens=None, hf_cache=None):
            opened, slept, signed = [], [], []
            checker = checker or FakeChecker()
            p = build_plan(mac(48), models_dir, profile=profile, hf_cache=hf_cache or cache, check_access=checker)
            buf = io.StringIO()
            out = models.Output(stream=buf, log_path=log, tokens=tokens)
            stop = None
            try:
                models.install_models(p, out=out, check_access=checker, download=hub or FakeHub(), open_page=opened.append,
                                      sleep=sleep or slept.append, clock=FakeClock(),
                                      sign_in=sign_in or (lambda: signed.append(1) or TOKEN))
            except (models.Stop, KeyboardInterrupt) as e:
                stop = e
            return {"plan": p, "text": buf.getvalue(), "stop": stop, "opened": opened, "slept": slept, "signed": signed}

        # gated access missing: the right page opens, setup explains the click and waits until access flips
        events = []
        hub = FakeHub(events=events)
        chk = FlipChecker({FLUX_REPO: ["missing", "missing", "missing", "granted"]}, events)
        r = install(tmp / "m1", chk, hub)
        first_download = next(i for i, e in enumerate(events) if e[0] == "download")
        granted_at = events.index(("check", "granted"))
        results.append(check("setup models: missing license access opens the license page",
                             r["opened"] == [manifest.FLUX_LICENSE] and manifest.FLUX_LICENSE in r["text"], r["opened"]))
        results.append(check("setup models: the click is explained in plain words, with a way to cancel",
                             'click "Agree and access repository"' in r["text"] and "Ctrl+C" in r["text"], r["text"][:800]))
        results.append(check("setup models: setup waits until access works, then downloads", r["stop"] is None
                             and len(r["slept"]) == 2 and granted_at < first_download and len(hub.calls) == len(images)
                             and "Access granted" in r["text"], f"{events} {r['stop']}"))

        # cancelling while waiting stops cleanly and downloads nothing
        hub = FakeHub()

        def cancel_on_second(seconds, n=[0]):
            n[0] += 1
            if n[0] == 2:
                raise KeyboardInterrupt
        r = install(tmp / "m2", FlipChecker({FLUX_REPO: ["missing"]}), hub, sleep=cancel_on_second)
        results.append(check("setup models: Ctrl+C while waiting for the license cancels without downloading",
                             isinstance(r["stop"], KeyboardInterrupt) and hub.calls == [], str(r["stop"])))

        # not signed in: Hugging Face's own login runs once, explained; then access is checked again
        r = install(tmp / "m3", FlipChecker({FLUX_REPO: ["not_signed_in", "not_signed_in", "granted"]}))
        results.append(check("setup models: not signed in runs Hugging Face's own sign-in once, explained",
                             r["signed"] == [1] and "Hugging Face's own sign-in" in r["text"] and r["stop"] is None
                             and "never sees, prints or stores it" in r["text"], r["text"][:800]))
        r = install(tmp / "m3b", FlipChecker({FLUX_REPO: ["not_signed_in"]}))
        results.append(check("setup models: a sign-in that does not take stops with a fix instead of looping",
                             isinstance(r["stop"], models.Stop) and r["signed"] == [1] and "auth login" in r["stop"].fix,
                             str(r["stop"])))

        # present and cached models are skipped: nothing at its destination or in the cache is downloaded again
        m4 = tmp / "m4"
        klein, enc, vae = (manifest.MODELS[i].files[0] for i in ("flux-klein", "flux-text-encoder", "flux-vae"))
        sparse(m4 / klein.path, klein.size)
        repo_dir = cache / "models--black-forest-labs--flux-3-image-klein-comfy"
        blob = repo_dir / "blobs" / "0123abcd"
        sparse(blob, vae.size)
        link = repo_dir / "snapshots" / "abc123" / vae.path
        link.parent.mkdir(parents=True)
        link.symlink_to(os.path.relpath(blob, link.parent))
        (repo_dir / "refs").mkdir()
        (repo_dir / "refs" / "main").write_text("abc123")
        hub = FakeHub()
        before_klein = (m4 / klein.path).stat().st_mtime_ns
        r = install(m4, hub=hub)
        results.append(check("setup models: models already present are not downloaded again",
                             [c[1] for c in hub.calls] == [enc.path] and (m4 / klein.path).stat().st_mtime_ns == before_klein
                             and "already here" not in r["text"].split("FLUX 3 Klein")[0], str(hub.calls)))
        results.append(check("setup models: a model in the Hugging Face cache is reused, not downloaded",
                             (m4 / vae.path).stat().st_size == vae.size and (m4 / vae.path).stat().st_ino == blob.stat().st_ino
                             and "from the Hugging Face cache" in r["text"] and r["stop"] is None, r["text"]))
        hub = FakeHub()
        r = install(m4, hub=hub)
        results.append(check("setup models: a second run downloads nothing", hub.calls == [] and r["text"].count("already here") == 3,
                             r["text"]))
        # the same cache file onto another drive (where a hard link is impossible) is copied instead
        real_link = models.os.link
        models.os.link = lambda a, b: (_ for _ in ()).throw(OSError(18, "Cross-device link"))
        try:
            m5 = tmp / "Volumes" / "Backup Drive" / "Backlot models"
            hub = FakeHub()
            r = install(m5, hub=hub)
        finally:
            models.os.link = real_link
        results.append(check("setup models: a cached model is copied when model storage is on another drive",
                             (m5 / vae.path).stat().st_size == vae.size and (m5 / vae.path).stat().st_ino != blob.stat().st_ino
                             and vae.path not in [c[1] for c in hub.calls] and r["stop"] is None, r["text"]))

        # model storage on another drive: every file lands there, nothing anywhere else
        ext = tmp / "Volumes" / "T7" / "models"
        hub = FakeHub()
        r = install(ext, hub=hub, hf_cache=tmp / "empty-cache")
        results.append(check("setup models: model storage on an external folder works", r["stop"] is None
                             and all((ext / f.path).stat().st_size == f.size for f in images)
                             and all(c[2] == ext for c in hub.calls), str(hub.calls)))

        # images profile: only the FLUX files, never the video, the planner, the base model or the prompt upsampler
        results.append(check("setup models: the images profile never fetches full-profile files",
                             sorted(c[1] for c in hub.calls) == sorted(f.path for f in images)
                             and {c[0] for c in hub.calls} == {FLUX_REPO}
                             and not any("base" in c[1] or "upsampler" in c[1] for c in hub.calls), str(hub.calls)))

        # progress: each model shows its size, how far along it is and the time left
        results.append(check("setup models: each model shows size, progress and time left",
                             "FLUX 3 Klein (distilled)  11.1 GB" in r["text"] and "8.9 GB of 8.9 GB  100%  done" in r["text"]
                             and re.search(r"GB of 11\.1 GB\s+\d+%\s+(about \d+ min left|less than a minute left)", r["text"]),
                             r["text"]))

        # an interrupted download resumes: the partial file is kept, the plan sees it and the next run continues it
        m6 = tmp / "m6"
        hub = FakeHub(drop=enc.path)
        r = install(m6, hub=hub, hf_cache=tmp / "empty-cache")
        p = build_plan(mac(48), m6, profile="images", hf_cache=tmp / "empty-cache", check_access=FakeChecker())
        fc = p.model("flux-text-encoder").files[0]
        results.append(check("setup models: a dropped download stops with a plain message and keeps the partial file",
                             isinstance(r["stop"], models.Stop) and "run setup again" in r["stop"].fix
                             and "resumes" in r["stop"].fix and fc.state == "partial" and fc.have_bytes == enc.size // 2,
                             f"{r['stop']} {fc}"))
        hub2 = FakeHub()
        r = install(m6, hub=hub2, hf_cache=tmp / "empty-cache")
        results.append(check("setup models: rerunning resumes the partial download", r["stop"] is None
                             and hub2.resumed == {enc.path: enc.size // 2} and "resuming after" in r["text"]
                             and (m6 / enc.path).stat().st_size == enc.size, f"{hub2.resumed} {r['text'][:400]}"))

        # the token never appears in output or logs, even when the downloader or the login hands it back
        old_env = os.environ.get("HF_TOKEN")
        os.environ["HF_TOKEN"] = TOKEN
        try:
            log.unlink(missing_ok=True)
            bad = RuntimeError(f"401 Client Error for url with Authorization: Bearer {TOKEN} (also hf_abcdefghijklmnop)")
            r = install(tmp / "m7", FlipChecker({FLUX_REPO: ["not_signed_in", "not_signed_in", "granted"]}), FakeHub(error=bad))
            shown = r["text"] + str(r["stop"].message) + r["stop"].fix
            logged = log.read_text()
        finally:
            if old_env is None:
                os.environ.pop("HF_TOKEN", None)
            else:
                os.environ["HF_TOKEN"] = old_env
        results.append(check("setup models: the token never appears in output or logs",
                             TOKEN not in r["text"] and TOKEN not in logged and "hf_abcdefghijklmnop" not in r["text"]
                             and r["signed"] == [1] and "Sign in to Hugging Face" in logged and "signed in" in r["stop"].fix,
                             r["text"][-500:] + logged[-300:]))
        results.append(check("setup models: redact() removes the known token and token-shaped text",
                             models.redact(f"a {TOKEN} b hf_ZZZZZZZZZZZZ c", [TOKEN]) == "a hf_*** b hf_*** c"))

        # the stand-in bar matches what huggingface_hub hands its tqdm_class (resumed bytes arrive as initial)
        from huggingface_hub.utils.tqdm import _create_progress_bar
        seen = []
        group = models._BarGroup(seen.append)

        class Bar(models._Bar):
            def __init__(self, *a, **kw):
                super().__init__(group, *a, **kw)
        with _create_progress_bar(cls=Bar, log_level=20, name="huggingface_hub.http_get", total=100, initial=40,
                                  desc="x", unit="B", unit_scale=True) as bar:
            bar.update(25)
            bar.update(35)
        results.append(check("setup models: the progress bridge reads huggingface_hub's progress bar, resumed bytes included",
                             seen == [40, 65, 100], str(seen)))
    return results


# ---- the profile: remembered, so a rerun keeps it, and --profile full adds video later --------------------------

def profile_checks(check):
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        app, cache, home = tmp / "app", tmp / "hf-cache", tmp / "home"
        for d in (app, cache, home):
            d.mkdir()
        base_env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
        with fake_artifacts(tmp / "served") as served:
            def setup(*argv):
                hub = FakeHub()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = main(list(argv), facts=mac(48), check_access=FakeChecker(), hf_cache=cache, app_dir=app,
                                fetch=FakeNet(served), run=FakeUv(), base_env=base_env, download=hub)
                return code, {c[0] for c in hub.calls}, json.loads((app / "config.json").read_text()).get("profile")

            flux = {manifest.MODELS[i].repo for i in manifest.PROFILES["images"]}
            video = {manifest.MODELS[i].repo for i in manifest.PROFILES["full"]} - flux
            first = setup("--profile", "images")
            again = setup()
            full = setup("--profile", "full")
            after = setup()
        results.append(check("setup profile: an images install on a 48 GB Mac fetches only the images models and remembers it",
                             first == (0, flux, "images"), str(first)))
        results.append(check("setup profile: rerunning setup without --profile keeps images (no video download)",
                             again == (0, set(), "images"), str(again)))
        results.append(check("setup profile: --profile full switches an images install to full, fetching only the video models",
                             full == (0, video, "full"), str(full)))
        results.append(check("setup profile: after the switch, a rerun stays full and fetches nothing", after == (0, set(), "full"),
                             str(after)))
    return results


# ---- the finish: self-check, start, one real image, open, PATH ---------------------------------------------------

class FakeLauncher:
    """Stands in for the backlot module: records start and open instead of running a server or a browser."""
    def __init__(self, events, start_code=0):
        self.events, self.start_code = events, start_code

    def default_port(self):
        return 9999

    def start(self, port, no_open):
        self.events.append(("start", port, no_open))
        return self.start_code

    def open_page(self, port, no_open):
        self.events.append(("open", port, no_open))


class FakeApi:
    """Backlot's API for the one-image check: the job is queued once, then ends as given (writing its image when done)."""
    def __init__(self, events, images, status="done", error=None):
        self.events, self.images, self.status, self.error, self.polls = events, Path(images), status, error, 0

    def __call__(self, port, path, body=None, method=None):
        self.events.append(("api", method or ("POST" if body is not None else "GET"), path))
        if path == "/api/image":
            return [{"id": "j1"}]
        if path == "/api/jobs":
            self.polls += 1
            if self.polls == 1:
                return {"jobs": [{"id": "j1", "status": "running"}]}
            job = {"id": "j1", "status": self.status, "error": self.error}
            if self.status == "done":
                (self.images / "check.png").write_bytes(b"png")
                job["result"] = {"file": "check.png"}
            return {"jobs": [job]}
        return {"ok": True}


def finish_checks(check):
    from setup import finish as fin
    from setup import __main__ as setup_cli
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        app, home, images, models_dir = tmp / "app", tmp / "home", tmp / "images", tmp / "models"
        for d in (app / "bin", home, images, models_dir):
            d.mkdir(parents=True)
        (app / "bin" / "backlot").write_text("#!/bin/bash\n")
        plan = build_plan(mac(16), models_dir, check_access=FakeChecker(), hf_cache=tmp / "no-cache")
        local_bin = home / ".local" / "bin"
        env = {"HOME": str(home), "PATH": f"{local_bin}:/usr/bin:/bin", "SHELL": "/bin/zsh"}

        def smoke_ok(cmd, cwd, e):
            events.append(("smoke", Path(cmd[-1]).name, e.get("STUDIO_TEST_PORT"), e["PATH"].split(":")[0], "STUDIO_TEST" in e))
            return 0, "PASS one\nPASS two\n2/2 passed\n"

        def finish(run=smoke_ok, api=None, skip=False, ask=None, environ=None, start_code=0):
            said = []
            try:
                fin.finish(app, plan, {"images": images}, skip_image_check=skip, run=run, launcher=FakeLauncher(events, start_code),
                           call=api or FakeApi(events, images), ask=ask or (lambda q: 1 / 0), env=environ or env,
                           sleep=lambda s: None, say=lambda *a: said.append(" ".join(str(x) for x in a)))
                return None, "\n".join(said)
            except models.Stop as e:
                return e, "\n".join(said)

        events = []
        stop, said = finish()
        kinds = [e[0] if e[0] != "api" else e[1] + " " + e[2] for e in events]
        smoke = events[0]
        results.append(check("setup finish: smoke test, then start, then one image, then open the page, in that order",
                             stop is None and kinds == ["smoke", "start", "POST /api/image", "GET /api/jobs", "GET /api/jobs",
                                                        "DELETE /api/jobs/j1", "open"], str(kinds)))
        results.append(check("setup finish: the smoke test runs in test mode on a spare port with Backlot's own tools first",
                             smoke[1] == "smoke_test.py" and smoke[2] not in (None, "8765", "8766")
                             and smoke[3] == str(app / "tools" / "bin") and not smoke[4] and "2/2 passed" in said
                             and (app / "tools" / "logs" / "self-check.log").read_text().endswith("2/2 passed\n"), str(smoke)))
        results.append(check("setup finish: Backlot starts without opening the browser until the checks pass",
                             ("start", 9999, True) in events and events[-1] == ("open", 9999, False), str(events)))
        results.append(check("setup finish: the check image and its job are removed again", not (images / "check.png").exists()
                             and "removed" in said, said))
        link = local_bin / "backlot"
        results.append(check("setup finish: with ~/.local/bin on PATH the backlot command is linked there, no profile touched",
                             link.is_symlink() and link.resolve() == (app / "bin" / "backlot").resolve()
                             and not (home / ".zshrc").exists(), said))
        results.append(check("setup finish: an images install says how to add video later", "backlot setup --profile full" in said, said))

        events = []
        stop, said = finish(skip=True)
        results.append(check("setup finish: --skip-image-check makes no image", stop is None and not any(e[0] == "api" for e in events)
                             and "skipped" in said, str(events)))

        events = []
        stop, said = finish(run=lambda c, w, e: (1, "PASS a\nFAIL image job: boom\n1/2 passed\n"))
        results.append(check("setup finish: a failing smoke test stops setup with the failure and a fix, before starting",
                             stop is not None and "FAIL image job: boom" in stop.message and "self-check.log" in stop.fix
                             and not any(e[0] == "start" for e in events), str(stop and stop.message)))

        events = []
        stop, said = finish(api=FakeApi(events, images, status="failed", error="ComfyUI ran out of memory"))
        results.append(check("setup finish: a failing check image stops with the reason and how to skip it",
                             stop is not None and "ran out of memory" in stop.message and "--skip-image-check" in stop.fix
                             and not any(e[0] == "open" for e in events), str(stop and stop.message)))

        events = []
        stop, _ = finish(start_code=1)
        results.append(check("setup finish: Backlot not starting stops setup", stop is not None and stop.what == "Starting Backlot"))

        # ~/.local/bin not on PATH: print the exact line; change the profile only on yes
        link.unlink()
        other = dict(env, PATH="/usr/bin:/bin")
        events = []
        stop, said = finish(skip=True, ask=lambda q: False, environ=other)
        line = f'export PATH="{app / "bin"}:$PATH"'
        results.append(check("setup finish: without ~/.local/bin on PATH it prints the line and edits nothing on No",
                             line in said and not (home / ".zshrc").exists() and not link.exists(), said))
        (home / ".zshrc").write_text("alias ll='ls -l'")
        finish(skip=True, ask=lambda q: True, environ=other)
        finish(skip=True, ask=lambda q: True, environ=other)
        zshrc = (home / ".zshrc").read_text()
        results.append(check("setup finish: on Yes it adds the line to the profile once, keeping what was there",
                             zshrc.startswith("alias ll='ls -l'\n") and zshrc.count(line) == 1, zshrc))
        local_bin.mkdir(parents=True, exist_ok=True)
        link.write_text("someone else's backlot")
        stop, said = finish(skip=True, environ=dict(env, SHELL="/bin/fish"))
        results.append(check("setup finish: a backlot file of someone else's in ~/.local/bin is left alone",
                             link.read_text() == "someone else's backlot" and line in said, said))

        # through setup's command line: --skip-image-check reaches the finish, and a failed finish exits 1 with a fix
        seen = []

        def fake_finish(app_dir, done_plan, locs, skip_image_check=False, say=print):
            seen.append(skip_image_check)
            raise models.Stop("Self-check", "The smoke test failed: x", "Run setup again.")
        saved = setup_cli.finishing.finish
        setup_cli.finishing.finish = fake_finish
        try:
            app2 = tmp / "app2"
            app2.mkdir()
            sparse_models = app2 / "models"
            for i in manifest.PROFILES["images"]:
                for f in manifest.MODELS[i].files:
                    sparse(sparse_models / f.path, f.size)
            err = io.StringIO()
            with fake_artifacts(tmp / "served") as served, contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(err), no_real_hub():
                code = setup_main(["--profile", "images", "--skip-image-check"], facts=mac(16), check_access=FakeChecker(),
                                  hf_cache=tmp / "no-cache", app_dir=app2, fetch=FakeNet(served), run=FakeUv(),
                                  base_env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
        finally:
            setup_cli.finishing.finish = saved
        results.append(check("setup finish: setup passes --skip-image-check on, and a failed self-check exits 1 with a fix",
                             code == 1 and seen == [True] and "Setup stopped at: Self-check" in err.getvalue()
                             and "What to try: Run setup again." in err.getvalue(), err.getvalue()[-400:]))
    return results


def _check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    return ok


if __name__ == "__main__":
    res = run(_check)
    print(f"{sum(res)}/{len(res)} passed")
    sys.exit(0 if all(res) else 1)
