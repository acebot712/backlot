"""Backlot setup from the command line.

  uv run python -m setup --dry-run [--profile images|full] [--models-dir PATH] [--json] [--offline]

--dry-run checks this Mac and prints the install plan; nothing is downloaded or changed. Model storage comes
from config.json (read, never written here) unless --models-dir is given. --offline skips the license check.
Exit code: 0 when the install could go ahead, 1 when something would stop it (unsupported machine, short disk).
"""
import argparse
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent

from . import machine, manifest  # noqa: E402
from .plan import HubAccessChecker, build_plan, render  # noqa: E402


def locations(app_dir):
    """Backlot's locations as the server would see them, worked out without writing config.json."""
    if str(app_dir) not in sys.path:
        sys.path.insert(0, str(app_dir))
    import config
    return config.load(Path(app_dir) / "config.json", write=False)


def main(argv=None, facts=None, check_access=None, hf_cache=None, app_dir=None):
    ap = argparse.ArgumentParser(prog="python -m setup", description="Check this Mac and plan Backlot's install.")
    ap.add_argument("--dry-run", action="store_true", help="check and print the plan; change nothing")
    ap.add_argument("--profile", choices=sorted(manifest.PROFILES), help="install profile (default: recommended for this Mac)")
    ap.add_argument("--models-dir", help="where the models go (default: models in config.json)")
    ap.add_argument("--json", action="store_true", help="print the plan as JSON")
    ap.add_argument("--offline", action="store_true", help="do not ask Hugging Face about license access")
    args = ap.parse_args(argv)
    if not args.dry_run:
        print("Only --dry-run is available so far: it checks this Mac and prints the plan without changing anything.",
              file=sys.stderr)
        return 2
    app_dir = Path(app_dir or APP)
    if args.models_dir:
        models_dir, locs = Path(args.models_dir).expanduser().resolve(), None
    else:
        locs = locations(app_dir)
        models_dir = locs["models"]
    facts = facts or machine.gather(models_dir)
    if check_access is None and not args.offline:
        check_access = HubAccessChecker()
    plan = build_plan(facts, models_dir, profile=args.profile, hf_cache=hf_cache, check_access=check_access, locations=locs)
    print(json.dumps(plan.to_dict(), indent=2) if args.json else render(plan))
    return 0 if plan.ready else 1


if __name__ == "__main__":
    sys.exit(main())
