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
        no_dry = io.StringIO()
        with contextlib.redirect_stdout(no_dry), contextlib.redirect_stderr(no_dry):
            code = main([], facts=mac(48), check_access=FakeChecker(), hf_cache=cache, app_dir=app)
        results.append(check("setup: without --dry-run nothing runs yet", code != 0 and snapshot(tmp) == before, no_dry.getvalue()))

        # the real machine module reads this Mac without changing anything
        from setup import machine
        real = machine.gather(tmp)
        results.append(check("setup: real machine facts are readable", real.memory_bytes > 0 and real.free_bytes > 0 and real.system,
                             str(real)))
    return results


def _check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    return ok


if __name__ == "__main__":
    res = run(_check)
    print(f"{sum(res)}/{len(res)} passed")
    sys.exit(0 if all(res) else 1)
