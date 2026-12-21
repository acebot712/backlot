# 10: Headless ComfyUI inside Backlot

**What to build:** Backlot runs ComfyUI itself, headless, in its own environment and on a local port, starting it when an image is needed and stopping it on quit. The Comfy Desktop app is no longer needed, and models are read from Backlot's model storage.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Image Generations, Edits and Director frames work with Comfy Desktop closed or uninstalled
- [x] ComfyUI starts automatically when needed and stops with `backlot stop`
- [x] Models are read from the configured model storage
- [x] Existing Comfy Desktop installs are not modified
- [x] Status in the page reflects Backlot's own ComfyUI

## Comments

Done on branch ticket/10.

- New module `comfyui.py`: one headless ComfyUI process that Backlot owns. `ensure()` starts it if `/system_stats` does not answer (the job shows "Starting ComfyUI") and waits up to 180 s; `stop()` stops it (SIGTERM to its process group, then SIGKILL) only if this Backlot started it. `shutdown()` (Quit, `stop.sh`) and exit (`atexit`, also when the server is stopped by a signal) call `stop()`. The `open -a "Comfy Desktop"` path, the quit-Comfy-Desktop path and the `.opened-comfy` flag are gone from `server.py` and `start.sh`.
- Launch: `<comfyui_python> <comfyui>/main.py --listen 127.0.0.1 --port <comfyui_port> --output-directory <images> --input-directory <state>/input --temp-directory <state>/temp --user-directory <state>/user --extra-model-paths-config <state>/extra_model_paths.yaml --disable-auto-launch --disable-all-custom-nodes`, cwd `<state>`, `PYTHONDONTWRITEBYTECODE=1` so no `.pyc` lands in the ComfyUI folder, log in `<state>/comfyui.log`. `<state>` is `.comfyui/` in the Library. The extra model paths file is rewritten on every start from the config's `models` (ComfyUI folder names: `diffusion_models` + `unet`, `text_encoders` + `clip`, `vae`, `checkpoints`, `loras`, ...; `is_default: true`). ComfyUI also still reads its own `models/` folder.
- Config keys (`config.py`): `comfyui` (default `tools/ComfyUI`; existing install `~/ComfyUI-Installs/ComfyUI/ComfyUI`), `comfyui_python` (default `tools/ComfyUI/.venv/bin/python`; existing install `~/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/bin/python3`), `comfyui_port` (8190 for both). A config written before these keys existed gets them written in: today's values for an existing install, defaults for a new one. `comfyui_python` is not resolved through its final link, because a venv Python must be run through the venv link. Note: the spec suggested `standalone-env/bin/python3` for existing installs, but that Python has no torch; Comfy Desktop itself runs ComfyUI with the `.venv` built on it, so that is what the migration writes. Ticket 12 must install ComfyUI and its venv at the default paths (or write its own paths into the config).
- Status: `/api/jobs` still returns `comfy`, now `True` only when Backlot's ComfyUI answers on its port; `static/index.html` is unchanged ("ComfyUI off · opens for images" stays accurate).
- Test mode: `ComfyUI(enabled=False)` never starts a process or calls ComfyUI (no more requests to port 8188 from the test server). Smoke test: 32/32 (`STUDIO_TEST_PORT=8810`), new checks for the config keys and migration, the launch command and its folders, the extra model paths file, the refusal in test mode, and a test server whose config points at a ComfyUI that would leave a marker if launched (it never is, and the status reports off).
- Verified by hand, once: `uv run python comfyui_check.py` (existing-install locations, port 8190, temp state, images and model storage). ComfyUI 0.49.3 started headless from Comfy Desktop's code with its `.venv` Python while Comfy Desktop was running on 8188 (untouched); `/system_stats` answered (mps); `/object_info/UNETLoader` listed `flux3-image-klein-bf16.safetensors` and `backlot-probe-flux3-image-klein-bf16.safetensors`, a link in the temporary model storage that ComfyUI can only find through the extra model paths file; then it stopped and port 8190 was free again. `find ~/ComfyUI-Installs/ComfyUI -newer <marker>` found nothing written. No weights loaded, no prompt queued.
- Not verified: a real image, Edit or Director frame through Backlot's ComfyUI (not allowed in this session), so the first box stays open until a real render with Comfy Desktop closed. `backlot stop` does not exist yet; today `stop.sh` reaches the same `shutdown()`.
