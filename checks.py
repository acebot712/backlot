"""The check helper every test file shares (smoke_test.py, setup_test.py, install_test.py)."""
import sys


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
