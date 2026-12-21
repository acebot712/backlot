"""Tests for install.sh, `backlot update` and `backlot uninstall`, run as the Creator would run them (bash, piped
like `curl ... | bash`) against a local stand-in for GitHub: file:// tarballs of Backlot's code and of a fake uv whose
checksum matches the pin. Everything happens in a temporary HOME and install folder. No network, no models and no real
setup: the fake uv only records how it was called, so these checks stop where setup would begin.

Run on its own: uv run python install_test.py
smoke_test.py also runs these checks.
"""
import hashlib
import io
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent
# The files a fake Backlot release needs: the scripts under test and what they look for.
CODE = ["install.sh", "bin/backlot", "setup/uninstall.sh", "setup/uv.pin", "backlot.py", "config.py", "model_files.py"]
FAKE_UV = """#!/bin/sh
echo "uv $*" >> "$BACKLOT_TEST_LOG"
"""


def _tar(path, files, top):
    with tarfile.open(path, "w:gz") as t:
        for name, (data, mode) in files.items():
            info = tarfile.TarInfo(f"{top}/{name}")
            info.size, info.mode = len(data), mode
            t.addfile(info, io.BytesIO(data))


class FakeGitHub:
    """file:// tarballs standing in for GitHub: Backlot's code (a chosen version) and the uv release it pins."""

    def __init__(self, root):
        self.root = root
        root.mkdir(parents=True)
        self.uv = root / "uv-aarch64-apple-darwin.tar.gz"
        _tar(self.uv, {"uv": (FAKE_UV.encode(), 0o755), "uvx": (FAKE_UV.encode(), 0o755)}, "uv-aarch64-apple-darwin")
        self.source = root / "master.tar.gz"

    def release(self, version, uv_sha=None, extra=None, drop=()):
        """Write the code tarball: this folder's scripts, a pin pointing at the fake uv, and a version marker."""
        files = {}
        for rel in CODE:
            if rel in drop:
                continue
            p = APP / rel
            files[rel] = (p.read_bytes(), 0o755 if os.access(p, os.X_OK) else 0o644)
        sha = uv_sha or hashlib.sha256(self.uv.read_bytes()).hexdigest()
        pin = f"version=0.0.0-test\nurl={self.uv.as_uri()}\nsha256={sha}\nsize={self.uv.stat().st_size}\npython=3.13\n"
        files["setup/uv.pin"] = (pin.encode(), 0o644)
        files[f"code-{version}.txt"] = (version.encode(), 0o644)
        for name, data in (extra or {}).items():
            files[name] = (data.encode(), 0o644)
        _tar(self.source, files, "backlot-master")


def run(report):
    def check(name, ok, detail=""):
        return bool(report(name, bool(ok), detail))
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        home, work, log = tmp / "home", tmp / "tmpdir", tmp / "uv-calls.log"
        home.mkdir()
        work.mkdir()
        gh = FakeGitHub(tmp / "github")
        env = {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": str(work), "BACKLOT_TEST_LOG": str(log),
               "BACKLOT_SOURCE_URL": gh.source.as_uri(), "BACKLOT_MACHINE": "Darwin arm64", "LC_ALL": "C"}
        script = (APP / "install.sh").read_text()

        def pipe_install(*args, machine="Darwin arm64", **extra_env):
            """install.sh fed through stdin, as `curl -fsSL .../install.sh | bash -s -- ARGS` runs it."""
            log.write_text("")
            e = dict(env, BACKLOT_MACHINE=machine, **extra_env)
            r = subprocess.run(["bash", "-s", "--", *args], input=script, env=e, capture_output=True, text=True, timeout=120)
            return r.returncode, r.stdout + r.stderr, log.read_text()

        def backlot(folder, *args, answers=""):
            log.write_text("")
            r = subprocess.run([str(folder / "bin" / "backlot"), *args], input=answers, env=env, capture_output=True,
                               text=True, timeout=120)
            return r.returncode, r.stdout + r.stderr, log.read_text()

        # a fresh install into the default folder, ~/Backlot
        gh.release("v1")
        code, out, calls = pipe_install("--profile", "images")
        folder = home / "Backlot"
        uv = folder / "tools" / "bin" / "uv"
        results.append(check("install: a fresh install lays out ~/Backlot and reaches setup",
                             code == 0 and (folder / "backlot.py").is_file() and (folder / "code-v1.txt").is_file()
                             and os.access(folder / "bin" / "backlot", os.X_OK) and os.access(uv, os.X_OK)
                             and (folder / "tools" / "bin" / "uvx").is_file()
                             and f"uv run --quiet --project {folder} --python 3.13 python -m setup --profile images" in calls,
                             out + calls))
        results.append(check("install: the pinned uv is the one fetched, checked and used",
                             uv.read_text() == FAKE_UV and "uv 0.0.0-test" in out, out))
        listed = (folder / ".backlot-files").read_text().split()
        results.append(check("install: it records which code files it put there", "backlot.py" in listed
                             and "code-v1.txt" in listed and not any(f.startswith(("library", "models", "tools")) for f in listed),
                             str(listed)))
        results.append(check("install: nothing lands outside the install folder, and its temporary files are gone",
                             sorted(p.name for p in home.iterdir()) == ["Backlot"] and not any(work.iterdir()),
                             f"{list(home.iterdir())} {list(work.iterdir())}"))

        # the Creator's things, then a rerun of the same command: resumes, keeps them, does not fetch uv again
        mine = {"library/jobs.json": '{"jobs": []}', "library/images/a.png": "png", "models/vae/x.safetensors": "weights",
                "config.json": '{"models": "models"}', "tools/logs/models.log": "log", "notes.txt": "my own file"}
        for rel, text in mine.items():
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_text(text)
        gh.uv.rename(gh.uv.with_suffix(".gone"))  # a second uv download would now fail
        code, out, calls = pipe_install("--dir", str(folder))
        gh.uv.with_suffix(".gone").rename(gh.uv)
        results.append(check("install: rerunning it resumes setup and keeps the Library, models, tools and settings",
                             code == 0 and all((folder / r).read_text() == t for r, t in mine.items())
                             and "uv: already installed" in out and "python -m setup" in calls, out))

        # backlot update: new code replaces the old, the Creator's things stay, setup runs again with the options given
        gh.release("v2", extra={"setup/new_module.py": "# new"})
        (folder / "backlot.py").write_text("# an older backlot.py\n")
        code, out, calls = backlot(folder, "update", "--skip-image-check")
        results.append(check("update: new code arrives and a file the new code dropped is removed",
                             code == 0 and (folder / "code-v2.txt").is_file() and not (folder / "code-v1.txt").exists()
                             and (folder / "setup" / "new_module.py").is_file()
                             and (folder / "backlot.py").read_text() == (APP / "backlot.py").read_text(), out))
        results.append(check("update: keeps library/, models/, tools/, config.json and files it did not put there",
                             all((folder / r).read_text() == t for r, t in mine.items()), out))
        results.append(check("update: reruns setup, passing options through",
                             "python -m setup --skip-image-check" in calls and "Updating Backlot" in out, out + calls))

        # places it refuses to write
        checkout = tmp / "checkout"
        (checkout / ".git").mkdir(parents=True)
        (checkout / "backlot.py").write_text("mine")
        code, out, _ = pipe_install("--dir", str(checkout))
        results.append(check("install: refuses to overwrite a git checkout", code == 1 and "git checkout" in out
                             and (checkout / "backlot.py").read_text() == "mine" and not (checkout / "tools").exists(), out))
        other = tmp / "photos"
        other.mkdir()
        (other / "cat.jpg").write_text("cat")
        code, out, _ = pipe_install("--dir", str(other))
        results.append(check("install: refuses a folder that is not Backlot's", code == 1 and "not a Backlot folder" in out
                             and sorted(p.name for p in other.iterdir()) == ["cat.jpg"], out))
        pid = folder / "backlot-8765.pid"
        pid.write_text(f"{os.getpid()}\n")  # a live process: Backlot counts as running
        code, out, _ = pipe_install("--dir", str(folder))
        pid.unlink()
        results.append(check("install: stops while Backlot is running and says how to quit it", code == 1 and "backlot stop" in out
                             and (folder / "code-v2.txt").is_file(), out))

        # unsupported computers stop before anything is downloaded or written
        stops = []
        for machine in ("Linux x86_64", "Darwin x86_64"):
            target = tmp / ("intel" if "Darwin" in machine else "linux")
            code, out, calls = pipe_install("--dir", str(target), machine=machine)
            stops.append(code == 1 and "Apple Silicon" in out and not target.exists() and not calls)
        results.append(check("install: a computer that is not an Apple Silicon Mac stops early with a plain message", all(stops),
                             str(stops)))

        # a uv download that does not match its pin is thrown away
        gh.release("v1", uv_sha="0" * 64)
        bad = tmp / "bad-uv"
        code, out, calls = pipe_install("--dir", str(bad))
        results.append(check("install: a uv that fails its checksum is not used", code == 1 and "checksum" in out
                             and not (bad / "tools" / "bin" / "uv").exists() and not calls, out))
        gh.release("v2", extra={"setup/new_module.py": "# new"})

        # uninstall, answering No twice: tools go, models and Library stay
        link = home / ".local" / "bin" / "backlot"
        link.parent.mkdir(parents=True)
        link.symlink_to(folder / "bin" / "backlot")
        (folder / ".venv" / "bin").mkdir(parents=True)
        code, out, _ = backlot(folder, "uninstall", answers="n\n\n")
        results.append(check("uninstall: No and No removes the tools and keeps the models and the Library",
                             code == 0 and not (folder / "tools").exists() and not (folder / ".venv").exists()
                             and not link.is_symlink() and (folder / "models" / "vae" / "x.safetensors").is_file()
                             and (folder / "library" / "jobs.json").is_file() and (folder / "config.json").is_file()
                             and out.count("[y/N]") == 2, out))
        results.append(check("uninstall: says what was kept", "Kept:" in out and "(your Library)" in out
                             and f"{folder / 'models'} (models)" in out, out))

        # uninstall, answering Yes twice, with model storage on another drive (read from config.json by Backlot's config.py)
        (folder / "tools" / "bin").mkdir(parents=True)
        (folder / ".venv" / "bin").mkdir(parents=True)
        (folder / ".venv" / "bin" / "python").symlink_to(sys.executable)
        drive = tmp / "external" / "Backlot models"
        (drive / "vae").mkdir(parents=True)
        (drive / "vae" / "y.safetensors").write_text("weights")
        (folder / "config.json").write_text(f'{{"models": "{drive}"}}')
        code, out, _ = backlot(folder, "uninstall", answers="y\nyes\n")
        results.append(check("uninstall: Yes and Yes deletes the models (where config.json keeps them) and the Library",
                             code == 0 and not drive.exists() and not (folder / "library").exists()
                             and (folder / "models").is_dir() and not (folder / "tools").exists()
                             and (folder / "config.json").is_file() and (folder / "notes.txt").is_file(), out))

        # an older layout keeps the Library in Backlot's folder itself: Yes must not delete the folder
        (folder / ".venv" / "bin").mkdir(parents=True)
        (folder / ".venv" / "bin" / "python").symlink_to(sys.executable)
        (folder / "jobs.json").write_text("{}")
        (folder / "config.json").write_text('{"library": ".", "images": "library/images", "videos": "library/videos"}')
        code, out, _ = backlot(folder, "uninstall", answers="y\ny\n")
        results.append(check("uninstall: never deletes Backlot's own folder, even when the Library is that folder",
                             code == 0 and (folder / "backlot.py").is_file() and (folder / "jobs.json").is_file()
                             and "left" in out, out))
    return results


def _check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    return ok


if __name__ == "__main__":
    res = run(_check)
    print(f"{sum(res)}/{len(res)} passed")
    sys.exit(0 if all(res) else 1)
