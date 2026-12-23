"""Backlot setup from the command line.

  uv run python -m setup [--dry-run] [--profile images|full] [--models-dir PATH] [--skip-image-check] [--json] [--offline] [--yes]
  (or bin/backlot setup ..., which runs it with Backlot's own uv)

--dry-run checks this Mac and prints the install plan, tools and models; nothing is downloaded or changed, and
config.json is read but never written. Model storage comes from config.json unless --models-dir is given.
--offline skips the license check (dry run only).

The profile is remembered in config.json ("profile"), so running setup again without --profile keeps what was
installed (an images install stays images even on a Mac that could run full), and --profile full adds video later.

Without --dry-run, setup first prints what it is about to do (the download, the disk it needs, the Hugging Face account
the licenses ask for) and, in a terminal, asks before starting; --yes skips the question, and so does running without
a terminal. Then it installs the tools (setup/tools.py: uv, ffmpeg and ffprobe, Backlot's Python environment,
headless ComfyUI and the LTX runner with their environments) into Backlot's folder, skipping what is already there,
then gets the profile's models (setup/models.py): license pages and Hugging Face sign-in where needed, then each
model from the Hugging Face cache or with Hugging Face's downloader, resuming partial files. --models-dir on a real
install is saved as "models" in config.json, so Backlot finds the models there (an external drive works).
Then it finishes (setup/finish.py): the smoke test, Backlot started, one real image unless --skip-image-check, the
page opened, and the backlot command put on PATH.
A failed step stops setup with a plain message and a suggested fix; Ctrl+C stops it and the next run carries on.

Exit code: 0 when the install could go ahead (dry run) or everything is in place; 1 when something stops it
(unsupported machine, short disk, a failed step, a cancel).
"""
import argparse
import json
import shlex
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent

from . import machine, manifest  # noqa: E402
from . import finish as finishing, models, tools  # noqa: E402
from .plan import HubAccessChecker, build_plan, render, summary  # noqa: E402


def _config(app_dir):
    """Backlot's config module (config.py in Backlot's folder; setup is not part of the installed project)."""
    if str(app_dir) not in sys.path:
        sys.path.insert(0, str(app_dir))
    import config
    return config


def config_file(app_dir):
    return Path(app_dir) / "config.json"


def locations(app_dir, write=False):
    """Backlot's locations as the server would see them; config.json is only written when write is True."""
    return _config(app_dir).load(config_file(app_dir), write=write)


def save_models_dir(app_dir, models_dir):
    """Record model storage in config.json (written already by locations(write=True)), keeping every other key."""
    config = _config(app_dir)
    saved = config.read(config_file(app_dir)).get("models")
    if saved and Path(saved).expanduser().resolve() == Path(models_dir).resolve():
        return False
    return config.set_key(config_file(app_dir), "models", str(models_dir))


def saved_profile(app_dir):
    """The profile the last install chose, or None."""
    profile = _config(app_dir).read(config_file(app_dir)).get("profile")
    return profile if profile in manifest.PROFILES else None


def save_profile(app_dir, profile):
    _config(app_dir).set_key(config_file(app_dir), "profile", profile)


def main(argv=None, facts=None, check_access=None, hf_cache=None, app_dir=None, fetch=None, run=None, base_env=None,
         download=None, sign_in=None, open_page=None, sleep=None, clock=None, finish=None, confirm=None):
    ap = argparse.ArgumentParser(prog="python -m setup", description="Check this Mac and plan Backlot's install.")
    ap.add_argument("--dry-run", action="store_true", help="check and print the plan; change nothing")
    ap.add_argument("--profile", choices=sorted(manifest.PROFILES), help="install profile (default: recommended for this Mac)")
    ap.add_argument("--models-dir", help="where the models go (default: models in config.json)")
    ap.add_argument("--skip-image-check", action="store_true", help="finish without making one real image")
    ap.add_argument("--json", action="store_true", help="print the plan as JSON")
    ap.add_argument("--offline", action="store_true", help="do not ask Hugging Face about license access")
    ap.add_argument("--yes", "-y", action="store_true", help="do not ask before starting the downloads")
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
    plan = build_plan(facts, models_dir, profile=args.profile or saved_profile(app_dir), hf_cache=hf_cache,
                      check_access=check_access, locations=locs, tools=tools.check_tools(app_dir, cfg))
    if args.dry_run or not plan.ready:
        print(json.dumps(plan.to_dict(), indent=2) if args.json else render(plan, dry_run=args.dry_run))
        if not args.dry_run:
            print("Nothing was installed.", file=sys.stderr)
        return 0 if plan.ready else 1
    print(summary(plan))
    print()
    if not args.yes and (confirm or _ask_to_continue)() is False:
        print("Nothing was installed. Run setup again when you are ready.", file=sys.stderr)
        return 1
    if finish is None:
        def finish(app, done_plan, locs, say):
            finishing.finish(app, done_plan, locs, skip_image_check=args.skip_image_check, say=say)
    return install(app_dir, plan, models_dir=Path(args.models_dir).expanduser().resolve() if args.models_dir else None,
                   fetch=fetch, run=run, base_env=base_env, check_access=check_access, download=download,
                   sign_in=sign_in, open_page=open_page, sleep=sleep, clock=clock, finish=finish)


def _ask_to_continue():
    """Ask before the downloads start, when someone is there to answer. Without a terminal (a script, an agent) the
    install goes ahead: None. False only when the Creator says no."""
    if not sys.stdin.isatty():
        return None
    try:
        return input("Continue? [Y/n] ").strip().lower() not in ("n", "no")
    except EOFError:
        return None


def resume_command(app_dir):
    """The command that carries setup on, by its full path: `backlot` is only on PATH once setup has finished."""
    return f"{shlex.quote(str(Path(app_dir) / 'bin' / 'backlot'))} setup"


def install(app_dir, plan, models_dir=None, fetch=None, run=None, base_env=None, finish=None, **model_kw):
    """Install the tool steps that are not done yet, then the plan's model steps, then finish(app_dir, plan, cfg, say):
    the self-check, start and PATH (setup/finish.py)."""
    out = models.Output(log_path=tools.tools_dir(app_dir) / "logs" / "models.log")
    try:
        out.say("Backlot setup.")
        out.say()
        out.say("Tools")
        cfg = locations(app_dir, write=True)  # fix the locations in config.json before anything is put there
        if models_dir and save_models_dir(app_dir, models_dir):
            out.say(f"  Model storage set to {models_dir} in config.json")
        save_profile(app_dir, plan.profile)  # before the downloads, so a stopped switch to full resumes as full
        ran = tools.install_tools(app_dir, cfg, fetch=fetch, run=run, base_env=base_env, say=out.say)
        out.say("Tools are ready." if ran else "Tools were already installed; nothing changed.")
        out.say()
        fetched = models.install_models(plan, out=out, **model_kw)
        out.say()
        out.say("Models are ready." if fetched else "Models were already in place; nothing downloaded.")
        out.say()
        if finish:
            finish(app_dir, plan, cfg, out.say)
    except tools.SetupFailed as e:
        _stopped(out, e.step.what, e.message, e.fix, log=False, resume=resume_command(app_dir))  # the tool steps keep their own logs
        return 1
    except models.Stop as e:
        _stopped(out, e.what, e.message, e.fix, resume=resume_command(app_dir))
        return 1
    except KeyboardInterrupt:
        out.say()
        out.say("Setup cancelled. Nothing is lost: finished downloads stay, and running setup again picks up where "
                "this one stopped (partial downloads resume).")
        out.say(f"To carry on: {resume_command(app_dir)}")
        return 1
    return 0


def _stopped(out, what, message, fix, log=True, resume=None):
    err = out.on_stream(sys.stderr, log=log)
    err.say()
    err.say(f"Setup stopped at: {what}")
    err.say(message)
    err.say(f"What to try: {fix}")
    if resume:
        err.say(f"To carry on: {resume}   (what is already installed is kept)")


if __name__ == "__main__":
    sys.exit(main())
