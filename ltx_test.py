"""Tests for the video runner's watch on a stalled render (studio/ltx.py), on shell commands in place of the model.
This Python, with a state folder of its own; nothing rendered.

Run on its own: uv run python ltx_test.py
smoke_test.py also runs these checks.
"""
import json
import os
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported


def _stall():
    import sys, tempfile, time
    from pathlib import Path
    from studio import ltx
    ltx.update = lambda *a, **k: None
    ltx.STALL_SECONDS = 1
    ltx.LTX_DIR = ltx.VIDEO_DIR = Path(tempfile.mkdtemp())  # its own folder: nothing else clears it mid-check
    job = {"id": "stalltest"}
    t = time.time()
    try:
        ltx.run_ltx(job, ["sh", "-c", "echo started; sleep 60"], "stall_test.mp4", "", (0, 1)); print("NO ERROR")
    except RuntimeError as e:
        print("SILENT", round(time.time() - t), str(e).splitlines()[0])
    try:
        ltx.run_ltx(job, ["sh", "-c", "for i in 1 2 3 4 5 6; do echo tick; sleep 0.5; done; exit 3"], "stall_test2.mp4", "", (0, 1))
    except RuntimeError as e:
        print("CHATTY", str(e).splitlines()[0])


def stall_checks():
    """The video runner stops a process that goes silent and fails the Job; one that keeps printing is left alone.
    Runs the real run_ltx on shell commands (no model) in a test-mode Python of its own, saving nothing."""
    r = checks.captured(_stall)
    lines = {x.split(" ", 1)[0]: x for x in r.stdout.splitlines() if x}
    silent, chatty = lines.get("SILENT", ""), lines.get("CHATTY", "")
    return [check("a silent video process is stopped and fails as stalled", "stopped making progress" in silent
                  and int((silent.split() + ["99", "99"])[1]) < 20, r.stdout + r.stderr[-400:]),
            check("a video process that keeps printing is not taken as stalled", "exit 3" in chatty, r.stdout + r.stderr[-400:])]


def run():
    return stall_checks()


if __name__ == "__main__":
    checks.main(run)
