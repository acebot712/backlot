# 12: Setup installs its own tools

**What to build:** Setup installs everything Backlot needs to run inside Backlot's own folder: uv, a static ffmpeg, Backlot's Python environments, headless ComfyUI and the LTX runner. It needs no Homebrew, system Python or administrator rights, and running it again only fills in what is missing.

**Blocked by:** 10, 11

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] Setup works on a Mac without Homebrew or a system Python
- [x] No administrator password is asked for
- [x] Nothing is written outside Backlot's folder except where the config points
- [x] Running setup twice changes nothing the second time
- [x] A failed step stops with a plain message and a suggested fix

## Comments

Done on branch ticket/12.

What setup now does: `uv run python -m setup` (no `--dry-run`) installs the tools; `--dry-run` lists them. New module `setup/tools.py`:
- `check_tools(app_dir, locations)` returns one `ToolCheck` per step, in install order, each with what, where, why, how setup tells it is done (`check`), whether it is (`done`), and rough download and disk sizes. Read only.
- `install_tools(...)` runs the steps that are not done, re-checks each one afterwards, and raises `SetupFailed(step, message, fix)` at the first failure; finished steps stay. Downloading (`fetch(url, dest)`) and running commands (`run(cmd, cwd, env) -> (code, output)`) are injectable.
- Steps: `uv` (tools/bin/uv, uvx), `ffmpeg` (tools/bin/ffmpeg, ffprobe), `backlot-env` (`uv sync --frozen --no-dev --python 3.13` in Backlot's folder), `comfyui` (code at config `comfyui`), `comfyui-env` (`uv venv --python 3.13` at the venv holding `comfyui_python`, then `uv pip install -r requirements.txt -c setup/comfyui-constraints.txt`), `ltx` (code at config `ltx_runner`), `ltx-env` (`uv sync --frozen --python 3.11` there, which gives `ltx-2-mlx` and mlx_lm for the planner).
- Every uv command runs with `UV_CACHE_DIR`, `UV_PYTHON_INSTALL_DIR`, `UV_PYTHON_BIN_DIR`, `UV_TOOL_DIR` under tools/, `UV_PYTHON_PREFERENCE=only-managed` (never a system Python), `UV_NO_CONFIG=1`, and a PATH of tools/bin plus /usr/bin:/bin (no Homebrew). No git (source archives instead), no installer scripts, no sudo. Command output goes to tools/logs/<step>.log.
- Downloads go to tools/downloads/*.part, are checked against SHA-256 and deleted after unpacking. A checksum mismatch or network error deletes the partial file and says what to do. A non-empty folder where ComfyUI or the runner should go is never overwritten: setup stops and suggests moving it or pointing config.json elsewhere.
- Already-installed detection: an existing install whose config points at Comfy Desktop's ComfyUI and ~/video-gen/ltx-2-mlx counts those as done and never touches them.
- The real install writes config.json first (`config.load(write=True)`) so the locations are fixed before anything lands there. Model downloads are not done (ticket 13); setup says how many are still needed.
- `Plan` gained `tools` (listed by `render()` in a Tools section and by `to_dict()`), and the tools' download and room now count in `download_bytes` and `disk_needed_bytes` (`extra_bytes` is derived from them).
- `bin/backlot`: when tools/bin/uv exists, tools/bin goes first on PATH and uv's cache and Python dir point into tools/, so the server finds this ffmpeg, ffprobe and uv (and `uv run` for LTX and the planner uses them). Without tools/ nothing changes.

Sources and pinned versions:
- uv 0.14.0: https://github.com/astral-sh/uv/releases/download/0.14.0/uv-aarch64-apple-darwin.tar.gz, 14.8 MB, sha256 9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 (from the release's .sha256). The release tarball, not Astral's install script, because the script writes to ~/.local/bin and edits shell profiles.
- ffmpeg and ffprobe 9.1, static macOS arm64, from Martin Riedl's FFmpeg build server (https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1/ffmpeg.zip and ffprobe.zip, 28.6 MB and 28.5 MB, sha256 1f66e9a6... and 6ef2df5f..., from the server's .sha256 files). ffmpeg.org's only macOS link, evermeet.cx, builds for Intel only.
- ComfyUI 0.49.3 (what Comfy Desktop runs here; commit a75193d3fb7218b5bc53d8be6f2542a6cbcc5def, github.com/Comfy-Org/ComfyUI), GitHub source archive, 13.2 MB, sha256 84b3aeda... recorded from two separate downloads (GitHub publishes none for source archives; if GitHub ever regenerates the archive, setup stops with the checksum message). Python 3.13. `setup/comfyui-constraints.txt` pins every package to the versions in Comfy Desktop's working .venv (torch 2.15.0, torchvision 0.29.2, av 19.0.2, transformers 5.27.1 ...), read from its dist-info folder names only.
- ltx-2-mlx 0.18.0 (github.com/dgrauet/ltx-2-mlx, MIT; commit fb838fbdde30b8f93b6bdf27099528946181c524, the one in ~/video-gen/ltx-2-mlx, on origin/main), source archive 6.3 MB, sha256 0dabc8dd... recorded the same way. Its uv.lock pins all dependencies; Python 3.11 as its .python-version says.

Ran for real, once, into a throwaway folder (/private/tmp/backlot-real, a copy of this branch, since deleted): exit 0 in 71 s. Every step ran; afterwards `check_tools` reported all seven done, so a second run makes no download and runs no command (the unit tests prove that path). Results: `uv --version` 0.14.0; ffmpeg and ffprobe 9.1 run; ComfyUI's Python 3.13.18 imports torch 2.15.0 with MPS available; the LTX env imports mlx_lm and ltx_pipelines_mlx; Backlot's env imports fastapi. Sizes on disk: tools/ 4.6 GB (ComfyUI venv 1.9 GB, uv cache 2.2 GB, ltx-2-mlx with venv 337 MB, ffmpeg+ffprobe+uv 155 MB, Python builds 63 MB), Backlot .venv 12 MB. Total download roughly 1.3 GB (uv's cache of downloaded archives: 2.1 GB unpacked). Nothing appeared in ~/.local/bin or ~/.local/share/uv; the only new entries in ~/.cache/uv were from a `uv sync` in this worktree that ran at the same time (Backlot's editable build), none from the throwaway install. No model weights were downloaded and nothing was rendered. Note: that run made the LTX env with Python 3.13 (uv did not follow the runner's .python-version under UV_NO_CONFIG); it imported fine, but setup now passes `--python 3.11` explicitly to match the dev Mac. That one change was not rerun for real.

Tests: setup_test.py 48 checks (20 new for tools, with fake archives, a fake network and a fake uv on a real temporary folder): the plan lists the tool steps in order with where/why/check; the dry run shows them and creates nothing; totals include them; a failing uv step stops with the step name, the error and "What to try", keeps earlier steps and skips later ones, and keeps a log; running again does only the rest; a second run makes no download, no command and no file change; uv's env keeps everything in tools/ and has no Homebrew on PATH; only tools/bin/uv is ever run (no sudo); nothing changes outside the app folder or in a fake home; an existing ComfyUI and LTX runner are detected and left untouched; a corrupt or failed download stops with a fix and leaves no file; a folder in ComfyUI's place is not overwritten; an unsupported Mac stops before anything is written. Smoke test 115/115 (`STUDIO_TEST_PORT=8812`).

Open points: the first box ("works on a Mac without Homebrew or a system Python") is met by design and the real run used no Homebrew or system Python, but the dev Mac has both installed; ticket 16 (clean account) is the real proof. Running setup itself still needs some Python to start `python -m setup`; ticket 14's bootstrap script should fetch uv first and run setup with it. Updates of an already-installed tool (a newer ComfyUI or runner) are not handled: present means done.

