"""Backlot setup from the command line.

  uv run python -m setup [--dry-run] [--profile images|full] [--models-dir PATH] [--json] [--offline]

--dry-run checks this Mac and prints the install plan, tools and models; nothing is downloaded or changed, and
config.json is read but never written. Model storage comes from config.json unless --models-dir is given.
--offline skips the license check (dry run only).

Without --dry-run, setup installs the tools (setup/tools.py: uv, ffmpeg and ffprobe, Backlot's Python environment,
headless ComfyUI and the LTX runner with their environments) into Backlot's folder, skipping what is already there,
then gets the profile's models (setup/models.py): license pages and Hugging Face sign-in where needed, then each
model from the Hugging Face cache or with Hugging Face's downloader, resuming partial files. --models-dir on a real
install is saved as "models" in config.json, so Backlot finds the models there (an external drive works).
A failed step stops setup with a plain message and a suggested fix; Ctrl+C stops it and the next run carries on.

Exit code: 0 when the install could go ahead (dry run) or everything is in place; 1 when something stops it
(unsupported machine, short disk, a failed step, a cancel).
"""
import argparse
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent

from . import machine, manifest  # noqa: E402
from . import models, tools  # noqa: E402
from .plan import HubAccessChecker, build_plan, render  # noqa: E402


def locations(app_dir, write=False):
    """Backlot's locations as the server would see them; config.json is only written when write is True."""
    if str(app_dir) not in sys.path:
        sys.path.insert(0, str(app_dir))
    import config
    return config.load(Path(app_dir) / "config.json", write=write)


def save_models_dir(app_dir, models_dir):
    """Record model storage in config.json (written already by locations(write=True)), keeping every other key."""
    path = Path(app_dir) / "config.json"
    raw = json.loads(path.read_text()) if path.exists() else {}
    if raw.get("models") and Path(raw["models"]).expanduser().resolve() == Path(models_dir).resolve():
        return False
    raw["models"] = str(models_dir)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(raw, indent=2) + "\n")
    tmp.replace(path)
    return True


def main(argv=None, facts=None, check_access=None, hf_cache=None, app_dir=None, fetch=None, run=None, base_env=None,
         download=None, sign_in=None, open_page=None, sleep=None, clock=None):
    ap = argparse.ArgumentParser(prog="python -m setup", description="Check this Mac and plan Backlot's install.")
    ap.add_argument("--dry-run", action="store_true", help="check and print the plan; change nothing")
    ap.add_argument("--profile", choices=sorted(manifest.PROFILES), help="install profile (default: recommended for this Mac)")
    ap.add_argument("--models-dir", help="where the models go (default: models in config.json)")
    ap.add_argument("--json", action="store_true", help="print the plan as JSON")
    ap.add_argument("--offline", action="store_true", help="do not ask Hugging Face about license access")
    args = ap.parse_args(argv)
    app_dir = Path(app_dir or APP).resolve()
    cfg = locations(app_dir)
    if args.offline and not args.dry_run:
        ap.error("--offline works with --dry-run only: installing needs Hugging Face")
    if args.models_dir:
        models_dir = Path(args.models_dir).expanduser().resolve()
        # LTX and the planner follow model storage, unless config.json gives them full paths of their own
        locs = {k: cfg[k] for k in ("ltx_model", "planner_model") if Path(cfg[k]).parent != Path(cfg["models"])} or None
    else:
        locs, models_dir = cfg, cfg["models"]
    facts = facts or machine.gather(models_dir)
    if check_access is None and not args.offline:
        check_access = HubAccessChecker()
    plan = build_plan(facts, models_dir, profile=args.profile, hf_cache=hf_cache, check_access=check_access, locations=locs,
                      tools=tools.check_tools(app_dir, cfg))
    if args.dry_run or not plan.ready:
        print(json.dumps(plan.to_dict(), indent=2) if args.json else render(plan, dry_run=args.dry_run))
        if not args.dry_run:
            print("Nothing was installed.", file=sys.stderr)
        return 0 if plan.ready else 1
    return install(app_dir, plan, models_dir=Path(args.models_dir).expanduser().resolve() if args.models_dir else None,
                   fetch=fetch, run=run, base_env=base_env, check_access=check_access, download=download,
                   sign_in=sign_in, open_page=open_page, sleep=sleep, clock=clock)


def install(app_dir, plan, models_dir=None, fetch=None, run=None, base_env=None, **model_kw):
    """Install the tool steps that are not done yet, then the plan's model steps."""
    out = models.Output(log_path=tools.tools_dir(app_dir) / "logs" / "models.log")
    try:
        out.say("Backlot setup.")
        out.say()
        out.say("Tools")
        cfg = locations(app_dir, write=True)  # fix the locations in config.json before anything is put there
        if models_dir and save_models_dir(app_dir, models_dir):
            out.say(f"  Model storage set to {models_dir} in config.json")
        ran = tools.install_tools(app_dir, cfg, fetch=fetch, run=run, base_env=base_env, say=out.say)
        out.say("Tools are ready." if ran else "Tools were already installed; nothing changed.")
        out.say()
        fetched = models.install_models(plan, out=out, **model_kw)
    except tools.SetupFailed as e:
        _stopped(out, e.step.what, e.message, e.fix, log=False)  # the tool steps keep their own logs
        return 1
    except models.Stop as e:
        _stopped(out, e.what, e.message, e.fix)
        return 1
    except KeyboardInterrupt:
        out.say()
        out.say("Setup cancelled. Nothing is lost: finished downloads stay, and running setup again picks up where "
                "this one stopped (partial downloads resume).")
        return 1
    out.say()
    out.say("Models are ready." if fetched else "Models were already in place; nothing downloaded.")
    return 0


def _stopped(out, what, message, fix, log=True):
    if log:
        out.start_log()
    err = models.Output(stream=sys.stderr, log_path=out.log_path if log else None, tokens=out.tokens)
    err._logging = log  # the header is already written
    err.say()
    err.say(f"Setup stopped at: {what}")
    err.say(message)
    err.say(f"What to try: {fix}")


if __name__ == "__main__":
    sys.exit(main())
