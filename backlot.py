"""The backlot command: starts, stops and reports on Backlot's server.

  backlot           start Backlot if it is not running, wait until it answers, open the page
                    (when it is already running, just open the page; never a second copy)
  backlot stop      quit cleanly through the server (cancels work, frees model memory); safe when not running
  backlot status    say whether Backlot is running; exit code 0 when running, 1 when not

Options: --port N (talk to and start the server on another port), --no-open (do not open the browser;
also BACKLOT_NO_OPEN=1). With STUDIO_TEST=1 it drives a test-mode server (port 8766 or STUDIO_TEST_PORT,
state in .test/), which is how the smoke test checks this command without touching the real Library.

Run it with `uv run backlot` from Backlot's folder, or with bin/backlot from anywhere.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

NAME = "Backlot"
APP_DIR = Path(__file__).resolve().parent
SERVER = APP_DIR / "server.py"
READY_TIMEOUT = 60  # seconds to wait for a fresh server to answer
STOP_TIMEOUT = 15   # seconds to wait for a clean quit before the fallback


def test_mode():
    return os.environ.get("STUDIO_TEST") == "1"


def default_port():
    return int(os.environ.get("STUDIO_TEST_PORT", "8766")) if test_mode() else 8765


def state_dir():
    """Where the pid file and log live: Backlot's folder, or .test/ in test mode so tests never touch real state."""
    d = APP_DIR / ".test" if test_mode() else APP_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def pid_file(port):
    return state_dir() / f"backlot-{port}.pid"


def log_file():
    return state_dir() / "backlot.log"


def request(port, path, method="GET", timeout=2):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=b"" if method == "POST" else None)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def health(port):
    """What the server on port says about itself, or None when nothing answers.

    A server from before /api/health existed still counts as running when its job list answers."""
    try:
        return request(port, "/api/health")
    except urllib.error.HTTPError as err:
        if err.code != 404:
            return None
    except Exception:
        return None
    try:
        request(port, "/api/jobs")
        return {"name": NAME, "pid": None}
    except Exception:
        return None


def process_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def is_our_server(pid):
    """True only for a live process running this checkout's server.py, so the fallback never kills anything else."""
    if not pid or not process_alive(pid):
        return False
    out = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout
    return str(SERVER) in out


def read_pid(port):
    try:
        return int(pid_file(port).read_text().strip())
    except (OSError, ValueError):
        return None


def open_page(port, no_open):
    url = f"http://127.0.0.1:{port}"
    if no_open or os.environ.get("BACKLOT_NO_OPEN") == "1":
        print(f"{NAME} is at {url}")
        return
    print(f"Opening {url}")
    webbrowser.open(url)


# Model services. Today the image model runs in the Comfy Desktop app, started here and quit by the server on
# stop when Backlot was the one that opened it (the .opened-comfy flag). Ticket 10 replaces this with a headless
# ComfyUI inside Backlot's own folder; this function is the one place to change.
COMFY_FLAG = APP_DIR / ".opened-comfy"


def start_model_services():
    if test_mode():
        return  # test mode uses instant stand-ins and must never start or touch the real model services
    try:
        urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=2)
        return
    except Exception:
        pass
    if sys.platform == "darwin" and subprocess.run(["open", "-g", "-a", "Comfy Desktop"]).returncode == 0:
        COMFY_FLAG.touch()


def start(port, no_open):
    h = health(port)
    if h:
        print(f"{NAME} is already running.")
        open_page(port, no_open)
        return 0
    start_model_services()
    env = dict(os.environ)
    if test_mode():
        env["STUDIO_TEST_PORT"] = str(port)
    else:
        env["BACKLOT_PORT"] = str(port)
    with open(log_file(), "ab") as log:
        proc = subprocess.Popen([sys.executable, str(SERVER)], cwd=APP_DIR, env=env, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    pid_file(port).write_text(f"{proc.pid}\n")
    print(f"Starting {NAME}...")
    end = time.time() + READY_TIMEOUT
    while time.time() < end:
        if health(port):
            print(f"{NAME} is running.")
            open_page(port, no_open)
            return 0
        if proc.poll() is not None:
            pid_file(port).unlink(missing_ok=True)
            print(f"{NAME} could not start. The end of {log_file()}:", file=sys.stderr)
            print("\n".join(log_file().read_text(errors="replace").splitlines()[-20:]), file=sys.stderr)
            return 1
        time.sleep(0.25)
    print(f"{NAME} did not answer within {READY_TIMEOUT} seconds; see {log_file()}", file=sys.stderr)
    return 1


def stop(port):
    h = health(port)
    pids = {p for p in (read_pid(port), (h or {}).get("pid")) if p}
    if not h and not any(is_our_server(p) for p in pids):
        pid_file(port).unlink(missing_ok=True)
        print(f"{NAME} is not running.")
        return 0
    if h:
        try:
            request(port, "/api/quit", method="POST")
        except Exception:
            pass
        end = time.time() + STOP_TIMEOUT
        while time.time() < end and (health(port) or any(is_our_server(p) for p in pids)):
            time.sleep(0.25)
    for pid in pids:  # fallback when the server did not answer or did not exit: only Backlot's own server process
        if is_our_server(pid):
            os.kill(pid, signal.SIGTERM)
            for _ in range(20):
                if not process_alive(pid):
                    break
                time.sleep(0.25)
            if is_our_server(pid):
                os.kill(pid, signal.SIGKILL)
    pid_file(port).unlink(missing_ok=True)
    if health(port):
        print(f"{NAME} is still answering on port {port}; it was not started from this folder.", file=sys.stderr)
        return 1
    print(f"{NAME} stopped.")
    return 0


def status(port):
    h = health(port)
    if h:
        pid = h.get("pid")
        print(f"{NAME} is running at http://127.0.0.1:{port}" + (f" (pid {pid})" if pid else ""))
        return 0
    print(f"{NAME} is not running.")
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="backlot", description="Start, stop or check Backlot.")
    ap.add_argument("command", nargs="?", default="start", choices=["start", "stop", "status"])
    ap.add_argument("--port", type=int, default=None, help="port of Backlot's server (default 8765)")
    ap.add_argument("--no-open", action="store_true", help="do not open the page in the browser")
    args = ap.parse_args(argv)
    port = args.port or default_port()
    if args.command == "stop":
        return stop(port)
    if args.command == "status":
        return status(port)
    return start(port, args.no_open)


if __name__ == "__main__":
    sys.exit(main())
