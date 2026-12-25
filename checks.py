"""The check helper every test file shares (smoke_test.py, setup_test.py, install_test.py)."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import traceback
import types


def check(name, ok, detail=""):
    """Print PASS or FAIL for one check (with detail when it fails) and return whether it passed."""
    ok = bool(ok)
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    return ok


def main(run):
    """Run a test file's checks on their own: print the tally and exit 0 only when every check passed."""
    results = run()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


def own_state():
    """For a test file that loads studio code itself: test mode, with a temporary folder for its state (settings.py
    STUDIO_TEST_DIR), so it never shares .test/ with a test server. Call before importing anything from studio."""
    os.environ["STUDIO_TEST"] = "1"
    os.environ["STUDIO_TEST_DIR"] = tempfile.mkdtemp(prefix="backlot-test-")


def captured(scenario):
    """Run scenario() and return what it printed, as .stdout and .stderr. A fault in it lands in .stderr as a traceback,
    as it would from a Python of its own."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            scenario()
        except Exception:  # noqa: BLE001 - reported through stderr, like a failed process
            traceback.print_exc()
    return types.SimpleNamespace(stdout=out.getvalue(), stderr=err.getvalue())


def run_file(path, timeout=300):
    """Run a test file in a Python of its own, print its PASS and FAIL lines, and return whether each check passed. A
    file that printed no result counts as one failed check, with the end of what it said."""
    env = {k: v for k, v in os.environ.items() if k != "STUDIO_TEST_DIR"}
    r = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=timeout, env=env)
    lines = [x for x in r.stdout.splitlines() if x.startswith(("PASS ", "FAIL "))]
    for x in lines:
        print(x)
    return [x.startswith("PASS ") for x in lines] or [check(f"{os.path.basename(str(path))} ran its checks", False, (r.stdout + r.stderr)[-600:])]
