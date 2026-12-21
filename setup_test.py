"""Tests for setup's dry run: fake machine facts, a fake model folder and a fake license checker; no network, no models.

Run on its own: uv run python setup_test.py
smoke_test.py also runs these checks.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

from setup import manifest  # noqa: E402
from setup.__main__ import main  # noqa: E402
from setup.machine import MachineFacts  # noqa: E402
from setup import tools  # noqa: E402
from setup.plan import build_plan, render  # noqa: E402

GIB = 1024 ** 3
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
    results += tool_checks(check)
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
                            base_env=base_env)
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
                            base_env=base_env)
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


def _check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    return ok


if __name__ == "__main__":
    res = run(_check)
    print(f"{sum(res)}/{len(res)} passed")
    sys.exit(0 if all(res) else 1)
