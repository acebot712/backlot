"""Tests of who may stop or restart Backlot without asking (backlot.py, unasked): a person at a terminal, yes; a program,
only once it says it has asked. Stop and start are stand-ins here, so no Backlot is stopped or started by this file.

Run on its own: uv run python restart_test.py
"""
import contextlib
import io
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

import backlot  # noqa: E402


def run():
    results, calls = [], []
    real = {"stop": backlot.stop, "start": backlot.start, "health": backlot.health, "unasked": backlot.unasked}
    backlot.stop = lambda port, again=False: calls.append(("stop", again)) or 0
    backlot.start = lambda port, no_open=False: calls.append(("start",)) or 0

    def go(argv, answers, typed):
        """main(argv) against a server that answers `answers`, as typed by a person (True) or run by a program."""
        calls.clear()
        backlot.health = lambda port: answers
        backlot.unasked = lambda port, t=None: real["unasked"](port, typed)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = backlot.main(argv)
        return code, list(calls), said.getvalue()

    live = {"name": "Backlot", "pid": 1, "port": 8765, "test": False}
    again = [("stop", True), ("start",)]
    try:
        code, did, said = go(["restart"], live, False)
        results.append(check("restart: a program is refused on a running Backlot, nothing is stopped, and it is told to ask the person and every other session first",
                             code == 2 and not did and "backlot restart --asked" in said and "every other session" in said, f"{code} {did} {said}"))
        code, did, said = go(["stop"], live, False)
        results.append(check("restart: the same for stop", code == 2 and not did and "backlot stop --asked" in said, f"{code} {did}"))
        code, did, said = go(["restart", "--asked"], live, False)
        results.append(check("restart: a program that says it has asked restarts it", did == again, str(did)))
        code, did, said = go(["restart"], live, True)
        results.append(check("restart: a person at a terminal is not held back", did == again, str(did)))
        code, did, said = go(["restart"], dict(live, test=True), False)
        results.append(check("restart: test mode holds nobody's work, so it is not held back", did == again, str(did)))
        code, did, said = go(["restart"], None, False)
        results.append(check("restart: with no Backlot running there is nothing to ask about", did == again, str(did)))
    finally:
        backlot.stop, backlot.start, backlot.health, backlot.unasked = real["stop"], real["start"], real["health"], real["unasked"]
    return results


if __name__ == "__main__":
    checks.main(run)
