"""The backlot command: starts, stops and reports on Backlot's server.

  backlot           start Backlot if it is not running, wait until it answers, open the page
                    (when it is already running, just open the page; never a second copy)
  backlot stop      quit cleanly through the server (cancels work, frees model memory); safe when not running
  backlot restart   stop it if it is running, then start it again, to load changed code; cancels work, does not open
                    the page
  backlot status    say whether Backlot is running; exit code 0 when running, 1 when not
  backlot image "what to draw" [--out FILE]      make one image, wait for it and save it (starts Backlot if needed)
  backlot video "what happens" [--out FILE]      the same for a video
  backlot jobs      list the latest Jobs: id, kind, status, file
  backlot help      every command, in one screen (setup, update and uninstall are handled by bin/backlot)

Options: --port N (talk to and start the server on another port; default 8765 or BACKLOT_PORT), --no-open (do not
open the browser; also BACKLOT_NO_OPEN=1). With STUDIO_TEST=1 it drives a test-mode server (port 8766 or
STUDIO_TEST_PORT, state in .test/), which is how the smoke test checks this command without touching the real Library.

Run it with `uv run backlot` from Backlot's folder, or with bin/backlot from anywhere.
"""
import argparse
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

import config

NAME = "Backlot"
APP_DIR = Path(__file__).resolve().parent
SERVER = APP_DIR / "server.py"
READY_TIMEOUT = 60  # seconds to wait for a fresh server to answer
STOP_TIMEOUT = 15   # seconds to wait for a clean quit before the fallback


def test_mode():
    return config.test_mode_and_port()[0]


def default_port():
    return config.test_mode_and_port()[1]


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
    """What the server on port says about itself, or None when nothing answers."""
    try:
        return request(port, "/api/health")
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


def start(port, no_open):
    h = health(port)
    if h:
        print(f"{NAME} is already running.")
        open_page(port, no_open)
        return 0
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


ASK_FIRST = """Not done: Backlot is running, and to {command} it cancels whatever is being made or waiting.
That may be work of the person at this Mac or of another assistant session using the same Backlot, and neither
knows of the other's. Ask the person whether their work is idle, ask every other session that uses Backlot,
and wait for each answer. Then run it again with --asked:

    backlot {command} --asked"""


def unasked(port, typed=None):
    """Whether stopping the server on port needs asking first: a real Backlot is running there (not test mode, which
    holds nobody's work) and the command was not typed by a person at a terminal. A person sees their own page; a
    program does not see what another session queued a minute ago, and on 2026-12-31 a restart on one "it is idle"
    cancelled three clips of another session's."""
    typed = sys.stdin.isatty() if typed is None else typed
    h = health(port)
    return bool(h) and not h.get("test") and not typed


def stop(port, again=False):
    """again: Backlot is started again straight after (a restart), so a rented machine that is on is kept."""
    h = health(port)
    pids = {p for p in (read_pid(port), (h or {}).get("pid")) if p}
    if not h and not any(is_our_server(p) for p in pids):
        pid_file(port).unlink(missing_ok=True)
        print(f"{NAME} is not running.")
        return 0
    if h:
        try:
            request(port, "/api/quit?again=true" if again else "/api/quit", method="POST")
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


HELP = """Backlot: a private image and video studio on this Mac.

  backlot                 start Backlot and open it in your browser
  backlot stop            quit and free the memory (cancels anything rendering)
  backlot restart         stop and start again, to load changed code (cancels anything rendering; a program must
                          ask first and say so with --asked)
  backlot status          is it running?

  backlot image "a red fox asleep on a stack of old books" --out fox.png
  backlot video "waves rolling onto a beach at sunset" --seconds 4 --out waves.mp4
                          make one thing from the command line: waits, saves the file, prints its path
                          (backlot image --help and backlot video --help list the options)
  backlot jobs            the latest Jobs: id, kind, status, file

  backlot setup           run setup again: fills in what is missing; --profile full adds video; --dry-run only shows the plan
  backlot update          get the latest version; your Library and models stay
  backlot uninstall       remove Backlot's tools; asks separately about your models and your Library

Options for any of the first six: --port N (default 8765, or BACKLOT_PORT), --no-open.
Scripts and agents: see docs/api.md in Backlot's folder, or /api/help on a running Backlot."""
POLL_SECONDS = 2


def send(port, path, body=None, timeout=30):
    """POST body as JSON (or GET when body is None) and return the parsed answer. A refusal is raised as Refusal with
    the server's own sentence."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read() or b"{}").get("detail")
        except ValueError:
            detail = None
        if isinstance(detail, list):  # a missing or mistyped field
            detail = "; ".join(f"{'.'.join(str(x) for x in d.get('loc', [])[1:])}: {d.get('msg', '')}" for d in detail)
        raise Refusal(detail or f"Backlot answered {e.code}.") from None


class Refusal(Exception):
    """Backlot would not run the request; the message is its own sentence."""


def image_file(path, what):
    f = Path(path).expanduser().resolve()
    if not f.is_file():
        raise Refusal(f"{what} not found: {path}")
    return str(f)


def make(kind, a):
    """Queue one image or video, wait for it, save the file. Returns the exit code."""
    port = a.port or default_port()
    body = {"prompt": a.prompt, "size": a.size, "quality": a.quality, "seed": a.seed}
    try:
        if kind == "image":
            body["refs"] = [image_file(r, "Reference image") for r in a.ref]
        else:
            body.update(res=a.res, seconds=str(a.seconds))
            if a.start:
                body["image"] = image_file(a.start, "Start frame")
            if a.end:
                body["end_image"] = image_file(a.end, "End frame")
        if not health(port):
            with contextlib.redirect_stdout(sys.stderr):  # stdout stays the file path (or the Job with --json)
                if start(port, no_open=True):
                    return 1
        job = send(port, f"/api/{kind}", body)[0]
    except Refusal as e:
        print(str(e), file=sys.stderr)
        return 1
    live = sys.stderr.isatty()
    last = None
    try:
        while job["status"] in ("queued", "running"):
            line = f"{job.get('stage') or job['status']} {round((job.get('progress') or 0) * 100)}%"
            if line != last and (live or last is None):
                print(("\r\033[K" + line) if live else line, end="" if live else "\n", file=sys.stderr, flush=True)
            last = line
            time.sleep(POLL_SECONDS)
            job = send(port, f"/api/jobs/{job['id']}")
    except KeyboardInterrupt:
        try:
            send(port, f"/api/jobs/{job['id']}/cancel", {})
        except Exception:
            pass
        print("\nCancelled.", file=sys.stderr)
        return 130
    if live:
        print("\r\033[K", end="", file=sys.stderr)
    if job["status"] != "done":
        print(f"The {kind} did not finish ({job['status']}): {(job.get('error') or 'no reason given').splitlines()[0]}", file=sys.stderr)
        return 1
    result = job["result"]
    out = Path(a.out).expanduser() if a.out else Path(result["file"])
    if out.is_dir():
        out = out / result["file"]
    if not out.suffix:
        out = out.with_suffix(Path(result["file"]).suffix)
    out.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{result['url']}", timeout=120) as r, open(out, "wb") as f:
        shutil.copyfileobj(r, f)
    print(json.dumps(dict(job, saved=str(out.resolve())), indent=1) if a.json else out.resolve())
    return 0


def list_jobs(port, count=15):
    if not health(port):
        print(f"{NAME} is not running.")
        return 1
    for j in send(port, "/api/jobs")["jobs"][:count]:
        what = (j.get("result") or {}).get("file") or (j.get("error") or "").splitlines()[0:1] or ""
        print(f"{j['id']}  {j['type']:<9}{j['status']:<10}{what if isinstance(what, str) else what[0]}")
    return 0


def make_parser(kind):
    ap = argparse.ArgumentParser(prog=f"backlot {kind}", description=f"Make one {kind}, wait for it and save the file. "
                                 "The file's path is printed; progress goes to the terminal.")
    ap.add_argument("prompt", help="what to draw" if kind == "image" else "what happens, and what is heard")
    ap.add_argument("--out", "-o", help="where to save it: a file or a folder (default: the current folder, Backlot's own name)")
    ap.add_argument("--size", default="1:1" if kind == "image" else "16:9", choices=["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"],
                    help="shape (default %(default)s)")
    ap.add_argument("--seed", type=int, default=-1, help="a number repeats a result (default: a new one each time)")
    if kind == "image":
        ap.add_argument("--quality", default="fast", choices=["draft", "fast", "max"], help="draft is small and quick (default fast)")
        ap.add_argument("--ref", action="append", default=[], metavar="IMAGE", help="a reference image; repeat for up to 10")
    else:
        ap.add_argument("--quality", default="draft", choices=["draft", "final"], help="final is much slower and more photoreal (default draft)")
        ap.add_argument("--res", default="720p", choices=["480p", "720p", "1080p"], help="size (default 720p)")
        ap.add_argument("--seconds", default="4", help="length, 1 to 20, or auto (default 4)")
        ap.add_argument("--start", metavar="IMAGE", help="start on this picture")
        ap.add_argument("--end", metavar="IMAGE", help="arrive at this picture")
    ap.add_argument("--json", action="store_true", help="print the finished Job as JSON instead of the path")
    ap.add_argument("--port", type=int, default=None, help="port of Backlot's server (default 8765, or BACKLOT_PORT)")
    ap.add_argument("--no-open", action="store_true", help=argparse.SUPPRESS)  # accepted everywhere; nothing opens here
    return ap


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] in ("help", "--help", "-h"):
        print(HELP)
        return 0
    if argv and argv[0] in ("image", "video"):
        return make(argv[0], make_parser(argv[0]).parse_args(argv[1:]))
    if argv and argv[0] == "jobs":
        ap = argparse.ArgumentParser(prog="backlot jobs", description="List the latest Jobs.")
        ap.add_argument("--port", type=int, default=None)
        ap.add_argument("--no-open", action="store_true", help=argparse.SUPPRESS)
        return list_jobs(ap.parse_args(argv[1:]).port or default_port())
    ap = argparse.ArgumentParser(prog="backlot", description="Start, stop or check Backlot. `backlot help` lists every command.")
    ap.add_argument("command", nargs="?", default="start", choices=["start", "stop", "restart", "status"])
    ap.add_argument("--port", type=int, default=None, help="port of Backlot's server (default 8765, or BACKLOT_PORT)")
    ap.add_argument("--no-open", action="store_true", help="do not open the page in the browser")
    ap.add_argument("--asked", action="store_true", help="for a program that stops or restarts Backlot: it has asked whoever may have work in it")
    args = ap.parse_args(argv)
    port = args.port or default_port()
    if args.command in ("stop", "restart") and not args.asked and unasked(port):
        print(ASK_FIRST.format(command=args.command))
        return 2
    if args.command == "stop":
        return stop(port)
    if args.command == "restart":   # the page stays where it is open: reload it there
        return stop(port, again=True) or start(port, True)
    if args.command == "status":
        return status(port)
    return start(port, args.no_open)


if __name__ == "__main__":
    sys.exit(main())
