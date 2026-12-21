"""Backlot setup from the command line.

  uv run python -m setup [--dry-run] [--profile images|full] [--models-dir PATH] [--json] [--offline]

--dry-run checks this Mac and prints the install plan, tools and models; nothing is downloaded or changed, and
config.json is read but never written. Model storage comes from config.json unless --models-dir is given.
--offline skips the license check.

Without --dry-run, setup installs the tools (setup/tools.py: uv, ffmpeg and ffprobe, Backlot's Python environment,
headless ComfyUI and the LTX runner with their environments) into Backlot's folder, skipping what is already there.
Model downloads come in a later step. A failed step stops setup with a plain message and a suggested fix.

Exit code: 0 when the install could go ahead (dry run) or the tools are in place; 1 when something stops it
(unsupported machine, short disk, a failed step).
"""
import argparse
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent

from . import machine, manifest  # noqa: E402
from . import tools  # noqa: E402
from .plan import HubAccessChecker, build_plan, render  # noqa: E402


def locations(app_dir, write=False):
    """Backlot's locations as the server would see them; config.json is only written when write is True."""
    if str(app_dir) not in sys.path:
        sys.path.insert(0, str(app_dir))
    import config
    return config.load(Path(app_dir) / "config.json", write=write)


def main(argv=None, facts=None, check_access=None, hf_cache=None, app_dir=None, fetch=None, run=None, base_env=None):
    ap = argparse.ArgumentParser(prog="python -m setup", description="Check this Mac and plan Backlot's install.")
    ap.add_argument("--dry-run", action="store_true", help="check and print the plan; change nothing")
    ap.add_argument("--profile", choices=sorted(manifest.PROFILES), help="install profile (default: recommended for this Mac)")
    ap.add_argument("--models-dir", help="where the models go (default: models in config.json)")
    ap.add_argument("--json", action="store_true", help="print the plan as JSON")
    ap.add_argument("--offline", action="store_true", help="do not ask Hugging Face about license access")
    args = ap.parse_args(argv)
    app_dir = Path(app_dir or APP).resolve()
    cfg = locations(app_dir)
    if args.models_dir:
        models_dir, locs = Path(args.models_dir).expanduser().resolve(), None
    else:
        locs, models_dir = cfg, cfg["models"]
    facts = facts or machine.gather(models_dir)
    if check_access is None and not args.offline and args.dry_run:
        check_access = HubAccessChecker()
    plan = build_plan(facts, models_dir, profile=args.profile, hf_cache=hf_cache, check_access=check_access, locations=locs,
                      tools=tools.check_tools(app_dir, cfg))
    if args.dry_run or not plan.ready:
        print(json.dumps(plan.to_dict(), indent=2) if args.json else render(plan, dry_run=args.dry_run))
        if not args.dry_run:
            print("Nothing was installed.", file=sys.stderr)
        return 0 if plan.ready else 1
    return install(app_dir, plan, fetch=fetch, run=run, base_env=base_env)


def install(app_dir, plan, fetch=None, run=None, base_env=None):
    """Install the tool steps that are not done yet. Model downloads come in a later step."""
    print("Backlot setup.", "", "Tools", sep="\n")
    try:
        cfg = locations(app_dir, write=True)  # fix the locations in config.json before anything is put there
        ran = tools.install_tools(app_dir, cfg, fetch=fetch, run=run, base_env=base_env,
                                  say=lambda m: print(m, flush=True))
    except tools.SetupFailed as e:
        print(f"\nSetup stopped at: {e.step.what}\n{e.message}\nWhat to try: {e.fix}", file=sys.stderr)
        return 1
    print("", "Tools are ready." if ran else "Tools were already installed; nothing changed.", sep="\n")
    left = [m for m in plan.models if m.state != "present"]
    if left:
        print(f"Models are not downloaded by this version of setup yet ({len(left)} still needed, "
              f"{sum(m.download_bytes for m in left) / 1e9:.1f} GB). "
              "See them with: uv run python -m setup --dry-run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
