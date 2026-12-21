# 14: One-command install, self-check, update and uninstall

**What to build:** A new Creator pastes one command from the README; it fetches Backlot, runs setup end to end, runs a self-check (the smoke test plus a one-image check on the images profile) and opens Backlot in the browser. `backlot update` updates without touching the Library. `backlot uninstall` removes Backlot's tools and asks separately before deleting models and the Library. The Creator can rerun setup later to add the video models.

**Blocked by:** 03, 13

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] One copyable command installs and opens Backlot
- [x] Setup ends with a passing self-check before opening the page
- [x] Rerunning setup can switch an images install to full
- [x] `backlot update` keeps Generations, Elements, Collections and settings
- [x] `backlot uninstall` asks separately for models and for the Library, and keeps both unless confirmed

## Comments

Done on branch ticket/14.

The README install command (the README itself is ticket 17):

    curl -fsSL https://raw.githubusercontent.com/acebot712/backlot/master/install.sh | bash

With options: `curl -fsSL https://raw.githubusercontent.com/acebot712/backlot/master/install.sh | bash -s -- --profile images --models-dir "/Volumes/T7/Backlot models"`.

install.sh options: `--dir PATH` (default ~/Backlot, or `BACKLOT_DIR`); everything else goes to setup: `--profile images|full`, `--models-dir PATH`, `--skip-image-check` (also `--dry-run`, `--offline`). For tests only: `BACKLOT_SOURCE_URL` (the code tarball, file:// works) and `BACKLOT_MACHINE` ("Darwin arm64").

What install.sh does (bash 3.2, no git, Homebrew, Python or sudo): checks for an Apple Silicon Mac before downloading anything (Rosetta counts as Apple Silicon); refuses a git checkout (so the dev repo is never overwritten), a non-empty folder that is not Backlot, and a folder whose Backlot is running (pid file alive: "quit it first with backlot stop"); downloads the master tarball; copies the code in, removing only code files that an earlier install put there (listed in `.backlot-files`, git-ignored) and the new code dropped; never writes or removes library/, models/, tools/, config.json, .venv or .test; fetches uv into tools/bin from `setup/uv.pin` (the one pin: setup/tools.py reads the same file; a checksum mismatch stops and nothing is used; an existing tools/bin/uv is kept); then runs `bin/backlot setup` with the options, on /dev/tty when there is one (piped from curl, stdin is the script). The whole script is one function called on the last line, so an update that rewrites install.sh while it runs is safe.

Commands added to `bin/backlot` (the shell shim, because update and uninstall replace or remove the Python environment):
- `backlot setup [options]`: rerun setup with Backlot's own uv. The first run makes .venv with the Python pinned in setup/uv.pin (`python=3.13`; without it uv picked 3.15). tools.BACKLOT_PYTHON now reads that pin too.
- `backlot update [options]`: runs the folder's install.sh on itself: latest master, same keep rules, setup again (which only fills gaps).
- `backlot uninstall` (`setup/uninstall.sh`): quits Backlot if running; asks "Delete the downloaded models in ... (size)?" and "Delete your Library in ... (size)?", both [y/N], before deleting anything; removes tools/, .venv, .test/, pid files, backlot.log and the ~/.local/bin/backlot link if it points here; deletes models and the Library only on yes, at the places config.json names (read with Backlot's own config.py while .venv still exists; defaults otherwise), never Backlot's folder itself, a folder holding it, HOME or /; prints Removed and Kept (code, config.json, whatever was not confirmed) and points at any shell profile line that still adds Backlot to PATH. A ComfyUI or runner outside Backlot's folder is left alone.

Setup's end (`setup/finish.py`, called by install() after the models, failures reported like any step: "Setup stopped at: Self-check" with what to try): the smoke test with Backlot's Python, tools/bin first on PATH and a spare test port (output in tools/logs/self-check.log; prints "N/N passed"), then `backlot.start` without opening the browser, then one real image (1:1, fixed seed) through the running server when the images models are installed, unless `--skip-image-check`; the check image and its job are removed again; then the page opens; then PATH: a link in ~/.local/bin when that folder is on the Creator's own PATH (bin/backlot keeps it as BACKLOT_USER_PATH before adding its own folders); otherwise the exact `export PATH=...` line, and the shell profile (~/.zshrc or ~/.bash_profile) is edited only after a yes on a terminal, once. An existing non-link ~/.local/bin/backlot is left alone. An images install ends with "To add video and Director later: backlot setup --profile full".

Profile switching: the chosen profile is saved in config.json ("profile"; documented in config.py, not read by the server) before downloads start, and setup without --profile uses it, so a rerun or an update of an images install on a 48 GB Mac stays images, and `backlot setup --profile full` switches (an interrupted switch resumes as full).

Verified by test (smoke test 184/184 with `STUDIO_TEST_PORT=8815`; was 149): new `install_test.py` (17 checks, run by smoke_test.py): install.sh piped through bash -s like curl, against file:// tarballs of this folder's scripts and of a fake uv whose checksum matches the pin, in a temporary HOME: a fresh install lays out ~/Backlot, fetches and checks the pinned uv and calls `uv run ... python -m setup --profile images`; nothing lands in HOME outside the folder and the temp files are gone; a rerun keeps library/, models/, tools/, config.json and does not fetch uv again; `backlot update` brings new files, removes a dropped one, keeps the Creator's things and untracked files, passes options to setup; refusals for a git checkout, a foreign folder and a running Backlot; Linux and Intel Mac stop early with nothing written; a uv with the wrong checksum is not used; uninstall No/No keeps models and Library and removes tools, .venv and the link; Yes/Yes deletes models on an external folder named in config.json and the Library; Yes on an older layout whose Library is Backlot's folder never deletes the folder. setup_test.py 87 checks (18 new): the profile is remembered, a rerun keeps images, `--profile full` fetches only the video models, then stays full; finish runs smoke test, start, image, open in order, the smoke test in test mode on a spare port with tools/bin first, the check image removed, ~/.local/bin link, no profile edit on No, one added line on Yes, a foreign file left alone, `--skip-image-check`, a failing smoke test, a failing image and a server that does not start each stop setup with a fix; setup passes --skip-image-check through and a failed finish exits 1. `bash -n` and shellcheck are clean on install.sh, bin/backlot and setup/uninstall.sh.

Verified by hand: install.sh piped through bash with `env -i` and a throwaway HOME and folder in the scratchpad, against a tarball of this worktree, with `--dry-run --offline --profile images`: it downloaded the real uv 0.14.0 from GitHub, checked its SHA-256, fetched Python 3.13.18 into tools/python, made .venv and printed the plan; then `bin/backlot update --dry-run --offline` and `bin/backlot uninstall` (No, No) on that folder. HOME stayed empty; the folder was deleted afterwards. The finish was run against a test-mode server on a spare port: the smoke test through finish (184/184), start, and the one-image check end to end over the real API with the stand-in (made, then job and file removed).

Not verified: a full real install (tools, licenses, models, a real FLUX check image, the browser opening) was not run, because it downloads model weights; that is ticket 16 on a clean account. `curl` from raw.githubusercontent.com works only once install.sh is on master. Python note: dev checkouts are unaffected (the pinned Python is only used when .venv does not exist yet).
