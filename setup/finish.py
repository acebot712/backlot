"""The end of setup: check that Backlot works, start it, open the page and put the backlot command on PATH.

finish() runs after the tools and models are in place:
  1. the smoke test, in test mode with no models (stand-ins for FLUX, LTX and the planner, its own port and folder),
     so the code, the server, ffmpeg and Backlot's environment are proven before anything real runs;
  2. starts Backlot (or finds it running);
  3. one real image, when the images models are installed and --skip-image-check was not given: a small FLUX image
     through the running server, which proves ComfyUI, its environment and the models; the check image and its job
     are removed afterwards, so the Library is as it was;
  4. opens the page;
  5. the backlot command: a link in ~/.local/bin when that folder is on the Creator's PATH; otherwise the exact line
     to add, and a profile is changed only when the Creator says yes.
A failing check raises models.Stop, which setup reports like any other step (what failed, why, what to try).

Commands, the server, HTTP calls and questions go through injectable functions so tests can replace them.
"""
import json
import os
import socket
import sys
import time
import urllib.request
from pathlib import Path

from . import manifest, models, tools

CHECK_PROMPT = "A small red cube on a white table, soft daylight"
IMAGE_TIMEOUT = 15 * 60  # the first image loads the models from disk and starts ComfyUI


def spare_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def smoke_test(app_dir, run=None, say=print):
    """Run smoke_test.py with Backlot's own Python and tools; output goes to tools/logs/self-check.log."""
    app = Path(app_dir)
    env = dict(os.environ, STUDIO_TEST_PORT=str(spare_port()),
               PATH=f"{tools.tools_dir(app) / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    env.pop("STUDIO_TEST", None)
    say("  Smoke test (test mode, no models)")
    code, out = (run or tools.default_run)([sys.executable, app / "smoke_test.py"], app, env)
    log = tools.tools_dir(app) / "logs" / "self-check.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(out or "")
    lines = (out or "").strip().splitlines()
    if code != 0:
        failed = [line for line in lines if line.startswith("FAIL ")][:5]
        raise models.Stop("Self-check", "The smoke test failed:\n" + "\n".join(failed or lines[-5:]),
                          f"Run setup again. If it fails the same way, report it with {log}.")
    say(f"    {lines[-1] if lines else 'passed'}")


def http(port, path, body=None, method=None, timeout=30):
    """Call Backlot's API on this Mac; JSON in, JSON out."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers={"Content-Type": "application/json"},
                                 data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def image_check(port, images_dir, call=http, sleep=time.sleep, clock=time.time, say=print):
    """Make one real image through the running Backlot, then remove it and its job."""
    say("  One real image (FLUX Klein through ComfyUI; the first one loads the models, so it takes a minute or two)")
    started = clock()
    job = call(port, "/api/image", {"prompt": CHECK_PROMPT, "size": "1:1", "seed": 1})[0]
    while True:
        j = next((x for x in call(port, "/api/jobs")["jobs"] if x["id"] == job["id"]), None)
        if j is None or j["status"] in ("done", "failed", "cancelled"):
            break
        if clock() - started > IMAGE_TIMEOUT:
            raise models.Stop("Self-check", f"The check image did not finish within {IMAGE_TIMEOUT // 60} minutes.",
                              "Backlot is running: try an image on the page, and see backlot.log. "
                              "To finish setup without this check, run it again with --skip-image-check.")
        sleep(2)
    file = Path(images_dir) / ((j or {}).get("result") or {}).get("file", "")
    if not j or j["status"] != "done" or not file.is_file() or file.stat().st_size == 0:
        why = (j or {}).get("error") or "it finished without an image file"
        raise models.Stop("Self-check", f"The check image failed: {why}",
                          "Backlot is running: try an image on the page, and see backlot.log. "
                          "To finish setup without this check, run it again with --skip-image-check.")
    call(port, f"/api/jobs/{j['id']}", method="DELETE")
    file.unlink(missing_ok=True)
    say(f"    made in {clock() - started:.0f} s; the check image was removed again")


def _same(a, b):
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def put_on_path(app_dir, env=None, ask=None, say=print):
    """Make `backlot` work in any new Terminal window. Never edits a shell profile unless ask() says yes."""
    env = os.environ if env is None else env
    home = Path(env.get("HOME") or Path.home())
    command = Path(app_dir) / "bin" / "backlot"
    path = [p for p in (env.get("BACKLOT_USER_PATH") or env.get("PATH", "")).split(":") if p]
    if any(_same(Path(p) / "backlot", command) for p in path):
        say("  The backlot command is on your PATH.")
        return
    local_bin = home / ".local" / "bin"
    link = local_bin / "backlot"
    if any(_same(p, local_bin) for p in path) and (link.is_symlink() or not link.exists()):
        local_bin.mkdir(parents=True, exist_ok=True)  # on the Creator's PATH already, so making it changes nothing else
        link.unlink(missing_ok=True)
        link.symlink_to(command)
        say(f"  The backlot command is ready: {link} links to {command}.")
        return
    line = f'export PATH="{command.parent}:$PATH"'
    shell = Path(env.get("SHELL", "")).name
    profile = {"zsh": home / ".zshrc", "bash": home / ".bash_profile"}.get(shell)
    say("  To use the backlot command in new Terminal windows, add this line to your shell profile"
        + (f" ({profile})" if profile else "") + ":")
    say(f"    {line}")
    if profile and ask and ask(f"  Add it to {profile} now?"):
        text = profile.read_text() if profile.exists() else ""
        if line not in text:
            with open(profile, "a") as f:
                f.write(("" if not text or text.endswith("\n") else "\n") + f"# Backlot\n{line}\n")
        say(f"  Added. Open a new Terminal window to use it. Until then: {command}")
    else:
        say(f"  Until then, run it as {command}")


def ask_terminal(question):
    """Yes only when the Creator types it; no terminal means no."""
    if not sys.stdin.isatty():
        return False
    try:
        return input(question + " [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def finish(app_dir, plan, cfg, skip_image_check=False, run=None, launcher=None, call=http, ask=ask_terminal, env=None,
           sleep=time.sleep, clock=time.time, say=print):
    """Self-check, start, open, PATH. launcher is the backlot module (start, open_page, default_port)."""
    if launcher is None:
        if str(app_dir) not in sys.path:
            sys.path.insert(0, str(app_dir))
        import backlot as launcher
    say("Self-check")
    smoke_test(app_dir, run=run, say=say)
    port = launcher.default_port()
    if launcher.start(port, no_open=True) != 0:
        raise models.Stop("Starting Backlot", "Backlot did not start.", f"See {Path(app_dir) / 'backlot.log'}, then run setup again.")
    images = set(manifest.PROFILES["images"]) <= {m.model.id for m in plan.models}
    if skip_image_check:
        say("  One real image: skipped (--skip-image-check)")
    elif images:
        image_check(port, cfg["images"], call=call, sleep=sleep, clock=clock, say=say)
    say("Self-check passed.")
    say()
    launcher.open_page(port, no_open=False)
    put_on_path(app_dir, env=env, ask=ask, say=say)
    if plan.profile == "images":
        say("  To add video and Director later: backlot setup --profile full")
