# 03: Backlot name and the backlot command

**What to build:** Backlot is called Backlot everywhere the Creator sees it: page, browser tab and header. The Creator starts it with `backlot`, which starts the server (and its model services) and opens the page, or just opens the page when it is already running. `backlot stop` quits it cleanly and frees memory. These replace the old start and stop scripts.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] Page title and header read Backlot (left to the session redesigning `static/index.html`, which owns the page)
- [x] `backlot` starts Backlot and opens the browser; running it again does not start a second copy
- [x] `backlot stop` cancels running work, frees model memory and exits; it is safe when nothing is running
- [x] Existing Generations, Elements, Collections and jobs still appear after the rename
- [x] Smoke test checks the options or page report the name Backlot

## Comments

- `backlot.py` is the command (`uv run backlot [stop|status] [--port N] [--no-open]`, entry point in pyproject; `bin/backlot` is the shim for PATH; `start.sh`/`stop.sh` call it). Comfy Desktop handling lives only in `start_model_services()` for ticket 10 to replace. The server reports the name at `/api/health`, `/api/options` and the OpenAPI title; a test server no longer interrupts or frees the real ComfyUI on quit.
- No data locations changed, so the Library, Elements, Collections and jobs load as before; the log is now `backlot.log`.
- Checked with `uv sync` then `STUDIO_TEST_PORT=8803 uv run python smoke_test.py` (32/32, including the launcher run on a spare port).

UI criteria completed by the page work on master (commits b98f4a3 and 2b0e2f4), checked by the UI session against an isolated test-mode copy.
