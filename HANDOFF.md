# Backlot handoff

Updated 2026-12-21. Model setup, measured timings and commands below the app layer: `tools/legacy/model-setup-notes.md` (local only, not in git: historical notes from the first manual setup; paths in it predate the move into this folder).

## Where things are
- Repo: `~/Projects/backlot`, pushed to the public GitHub repo `acebot712/backlot`.
- Everything lives inside the repo folder (all git-ignored): `library/` (jobs, Elements, Scenes, uploads, images, videos), `models/` (LTX-2.5, the Qwen planner, FLUX Klein files in ComfyUI's folder layout), `tools/` (uv, ffmpeg, ComfyUI with its venv, the LTX runner, and `tools/legacy/` for the old test scripts). Symlinks at the old locations (`~/video-gen/studio`, `~/video-gen/models`, `~/video-gen/outputs`, `~/video-gen/ltx-2-mlx`, `~/ComfyUI-Shared/output`) point back here.
- `server.py` is only the entry point (`python server.py`, same env vars and ports); the server lives in `studio/` (layers, lowest first, in `studio/__init__.py`):
  - `settings.py` config, test mode, port, folders; `errors.py` `Refused` (a refused request, answered as an HTTP error); `storage.py` atomic JSON saves; `media.py` result dicts, output names, ffprobe/sips, the Trash.
  - `elements.py` Elements and @mentions; `presets.py` sizes, Presets, `preset_text`, `resolve`, `check_video_settings`.
  - `jobs.py` Job store, queue, `jobs.json`, `update`/`enqueue`/`record_inputs`, worker loop.
  - Runners: `flux.py` (images via ComfyUI), `ltx.py` (video, Extend), `llm.py` (planner, Enhance), `assembly.py` (ffmpeg). `standins.py` holds every test-mode fake; `runners.py` picks real or stand-in once.
  - Domain: `director.py`, `extend.py`, `edits.py` (versions, undo/redo), `library.py` (uploads, masks, Collections, delete/Trash), `scenes.py`, `recipes.py`.
  - `pipeline.py` runner table, after-done hooks, Cancel, Quit; `api.py` the FastAPI app and thin routes.
- `static/index.html` (single-page UI, vanilla JS), `planner.py` + `director_system.txt` (shot planner), `backlot.py` (the `backlot` command: `uv run backlot`, `uv run backlot stop`, `uv run backlot status`, or `bin/backlot` from anywhere; `start.sh` / `stop.sh` are thin wrappers around it). The hand-built Dock app was removed on 2026-12-21: Backlot runs from the command line (see the v1 spec).
- Runtime data, not in git: `jobs.json`, `elements.json`, `uploads/`, `backlot.log` (was `studio.log`), `backlot-8765.pid`, `.venv/`.
- Locations: `config.json` in the repo folder (not in git; see `config.py` for the keys). Written on first start with the defaults under Backlot's own folder; a key missing from an older file gets its default, and every key already there is read as it is (the old migration that wrote this Mac's pre-config locations is gone: every install already has its config.json). Test mode uses `.test/config.json` with everything under `.test/`.
- ComfyUI (images): Backlot runs its own ComfyUI headless (`comfyui.py`), started when the first image job needs it and stopped on Quit or `backlot stop` (through the server's shutdown); Comfy Desktop is not opened, quit or changed. Config keys `comfyui` (the ComfyUI code), `comfyui_python` and `comfyui_port` (8190, so it never collides with Comfy Desktop's 8188). An existing install runs Comfy Desktop's ComfyUI code with its `.venv` Python, read-only. Everything ComfyUI writes goes to Backlot's folders: images to the config's `images`, its input, temp, user settings, database, log and the extra model paths file to `.comfyui/` in the Library. Models are read from the config's `models` (ComfyUI folder names: `diffusion_models/`, `text_encoders/`, `vae/`, ...) as well as ComfyUI's own `models/`. `uv run python comfyui_check.py` starts it once on a spare port, checks that it answers and lists the FLUX files, and stops it (no weights loaded). Test mode never starts it.
- Restart only when the queue is idle: `curl -s http://127.0.0.1:8765/api/jobs` (count queued/running), then `bin/backlot stop` and `bin/backlot` (stop quits through `/api/quit` and falls back to killing only this folder's server process).
- Install for a new Creator: `curl -fsSL https://raw.githubusercontent.com/acebot712/backlot/master/install.sh | bash` (install.sh: Apple Silicon check, code tarball into ~/Backlot, pinned uv from `setup/uv.pin`, then `bin/backlot setup`, which ends with the self-check in `setup/finish.py`). `backlot setup [--profile full]`, `backlot update` and `backlot uninstall` are handled by `bin/backlot`. install.sh refuses a git checkout, so this repo is never overwritten by an update; here use `git pull` and `bin/backlot setup`.

## Director mode (built and tested end to end)
- Director mode in the composer: Who / Where / What fields (`@elements` work), presets, aspect, resolution, length, quality.
- "Plan shot" queues a `plan` job at the FRONT of the queue (runs next, never alongside FLUX or LTX). `planner.py` runs Qwen 3.5 9B 8-bit through mlx-lm in the ltx-2-mlx venv (`~/video-gen/models/qwen3.5-9b-mlx-8bit`), ~19 s, lenient JSON parse with one retry; unparsed replies land in the Motion field for manual editing.
- Plan card: editable title, camera move, start frame, final frame, motion, plus res/quality selects and a render-time estimate (from measured runs) instead of credits. "Approve and render" queues a `director` job: FLUX start frame (element images as refs), FLUX final frame (start frame + element images as refs), then LTX with start frame at 0 and final frame as `last ... guide`. One card shows the video plus both frames.
- Measured: 480p 16:9 5 s draft render 365 s. Frames with references take ~2 min each, longer than the 75 s the estimate assumes; adjust `estimate()` after a few more runs.
- Planner prompt (`director_system.txt`) rewritten from Higgsfield Anime Studio's direction guides (summarized, not copied): ending first, a planted clue, start frame shows only the "before" state, motion as SOUND / SETTING / CHARACTERS / LOOK / timed ACTION beats / TALK, one staging approach by action type (movement, contact, quiet people, light and weather, change of reality). Re-test: before/after now reads clearly (dim lanterns to lit forest).
- Fixed after that test: the final FLUX frame copied the start frame's pose (lantern stayed on the ground, so the video lifted it and put it back). Rewording the prompt did not help (verified). The fix: the final frame no longer gets the start frame as a reference at all; identity comes from the Element images, style from the shared style text and seed. Verified with a real render (89 s): the final frame now shows the payoff (Foxy holding the lantern high, forest lit) with the same character and style.

## Testing (user rule: tiny models or stubs for code tests)
- `uv run python smoke_test.py`: starts a `STUDIO_TEST=1` server on port 8766 with its own state in `.test/` (a fresh job list and a copy of the elements, never the real files), replaces FLUX, LTX and the planner with instant ffmpeg stand-ins and a canned plan, and drives image, video, plan, Director render, collections and estimate. About 2 s, 6 checks.
- For planner JSON format checks set `STUDIO_PLANNER_MODEL` to a tiny MLX model. Candidate: `mlx-community/Qwen3.5-0.8B-4bit` (0.65 GB). Not downloaded yet; ask first.
- Use the full models only for real quality checks the user wants to see.

## Also added this session
- Templates gallery on the Image tab (12 starting points, photo ones ask for a photo as `<ref_image_0>`). No preview thumbnails yet.
- Library search. Results: search, sort (newest, oldest, liked first, longest render), collections ("Add to..." on any result, filter by collection).

## UI overhaul (branch `ui-overhaul`)
- Layout: top bar (All / Images / Videos / Liked, search, ComfyUI status, Queue with live progress, Assets, Quit), a feed grouped by day in a masonry grid, and a composer docked at the bottom with three modes: Image, Video, Director.
- Tiles show only the media; hover gives like, animate, variation and a More menu. Failed and cancelled jobs shrink to a small tile with Retry, Edit prompt and Dismiss. Running jobs show stage, progress, elapsed and time left. Shot plans are compact until "Review" expands the editor.
- Viewer (click any result): large media, arrow keys to browse, L to like, Esc to close; prompt with copy, settings, seed, Director frames, version undo/redo, edit box, and all actions.
- Area edit ("Select area" in the viewer): paint a mask; `/api/jobs/{id}/edit` takes `mask` (PNG data URL, saved as `uploads/mask_*.png`); the FLUX edit is pasted back over the original only inside the mask with `LoadImageMask` + `ImageScale` + `ImageCompositeMasked`. Verified on a real image (2026-12-21): pixels outside the mask are identical to the original, and the requested candle appeared inside it. FLUX redraws the whole masked area, so other details inside it shift slightly. The UI feathers mask edges; a hard-edged mask leaves a faint seam.
- Enhance prompt: `/api/enhance` queues an `enhance` job at the front of the queue; it runs `planner.py` with `raw: true` (no JSON retry) and a rewrite system prompt; the UI swaps the text in with Undo and then deletes the job. Verified on the real model: about 7 s once the model is warm, and it kept every detail of the idea.
- Camera moves (Higgsfield-style, 14 presets with animated diagrams) and speed effects (slow motion, speed ramp, timelapse) are new presets: `camera` in `Presets` (`studio/api.py`), `CAMERAS` and extra `TEMPOS` in `studio/presets.py`. Director passes the camera to the planner as a requested move.
- Time estimates on the Generate button and in the queue come from the median of your own past runs, with fixed fallbacks.
- Drop or paste images onto the composer: image mode adds references, video mode fills start, end, then look.
- `smoke_test.py` covers cameras, enhance, area edit, mask validation: 12 checks.

## Higgsfield
- The full Higgsfield connector (`mcp.higgsfield.ai/mcp`) works in new and forked sessions. Paid generations need the owner's approval. Its `/anime-studio` reference guides are free to read with `get_preset_instructions` and were the source for the planner rewrite.
- Taken from their model catalog into the planner prompt: genre-driven camera grammar (Cinema Studio genres), one move per shot, optional slow-motion beat at the payoff.

## Other sessions
- The "Local studio app UI/UX overhaul" session rebuilt `static/index.html` and added the server endpoints above on branch `ui-overhaul`. Coordinate before two sessions edit `static/index.html` or the server (`studio/`) at once.

## Backlog
- Template thumbnails (generate one sample each with FLUX).
- Planner prompt tuning (see above); 1080p Director timing and memory not measured yet.
- ChatGPT Images parity: resize/outpaint, point edits (`CreateBoundingBoxes`, `Flux3LayoutPrompt`), remove brush, transparent background, sketch, looping GIFs, prompt sharing. Video: extend/retake (LTX `extend`/`retake`), stitching, trim editor. (Area edit and enhance prompt are done.)
- Upscale and background removal: ComfyUI has the nodes (`ImageUpscaleWithModel`, `RemoveBackground`) but no model files are installed; each needs a download first (ask).
- Higgsfield Anime Studio extras: script import into scenes and episodes, clips up to 45 s (LTX tested to 5 s; cap is 20 s).
