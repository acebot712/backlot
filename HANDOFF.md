# Local Studio handoff

Updated 2026-12-21. Model setup, measured timings and commands below the app layer: `~/ComfyUI-Installs/ComfyUI/HANDOFF-local-image-video-setup.md`.

## The user
- Wants the best local setup for a 16" M5 Pro MacBook Pro (48 GB), using the hardware fully.
- Short, direct replies. No em or en dashes anywhere (code, docs, chat).
- Lets the agent work autonomously, but confirm before deleting things, purchases, downloads or anything outward-facing.

## Where things are
- Repo: `~/Projects/local-studio` (local git, no remote; do not push to GitHub). `~/video-gen/studio` is a symlink to it.
- `server.py` (FastAPI queue, ComfyUI and LTX runners, Director pipeline), `static/index.html` (single-page UI, vanilla JS), `planner.py` + `director_system.txt` (shot planner), `start.sh` / `stop.sh`, Dock app `~/Applications/Local Studio.app` runs `start.sh`.
- Runtime data, not in git: `jobs.json`, `elements.json`, `uploads/`, `studio.log`, `.venv/`.
- Restart only when the queue is idle: `curl -s http://127.0.0.1:8765/api/jobs` (count queued/running), then `pkill -f "$HOME/Projects/local-studio/.venv/bin/python server.py"` and `~/Projects/local-studio/start.sh`.

## Director mode (built and tested end to end)
- Video tab, model chip "✦ Director": Who / Where / What fields (`@elements` work), presets, aspect, resolution, length, quality.
- "Plan shot" queues a `plan` job at the FRONT of the queue (runs next, never alongside FLUX or LTX). `planner.py` runs Qwen 3.5 9B 8-bit through mlx-lm in the ltx-2-mlx venv (`~/video-gen/models/qwen3.5-9b-mlx-8bit`), ~19 s, lenient JSON parse with one retry; unparsed replies land in the Motion field for manual editing.
- Plan card: editable title, camera move, start frame, final frame, motion, plus res/quality selects and a render-time estimate (from measured runs) instead of credits. "Approve and render" queues a `director` job: FLUX start frame (element images as refs), FLUX final frame (start frame + element images as refs), then LTX with start frame at 0 and final frame as `last ... guide`. One card shows the video plus both frames.
- Measured: 480p 16:9 5 s draft render 365 s. Frames with references take ~2 min each, longer than the 75 s the estimate assumes; adjust `estimate()` after a few more runs.
- Known quality issue: the planner's start frame sometimes already contains the payoff (e.g. lanterns already lit), so the final frame differs little. Fix by tightening `director_system.txt` (start frame must show the "before" state) and re-testing.

## Also added this session
- Templates gallery on the Image tab (12 starting points, photo ones ask for a photo as `<ref_image_0>`). No preview thumbnails yet.
- Library search. Results: search, sort (newest, oldest, liked first, longest render), collections ("Add to..." on any result, filter by collection).

## Higgsfield
- Read-only connector only in that session. The user added the full connector (`mcp.higgsfield.ai/mcp`, `/anime-studio`) mid-session; it loads in a new session. Their balance was 0 credits on the free plan, so ask before any paid generation.
- Taken from their model catalog into the planner prompt: genre-driven camera grammar (Cinema Studio genres), one move per shot, optional slow-motion beat at the payoff.

## Other sessions
- A "Local studio app UI/UX overhaul" session worked in the old folder (it only made `*.pre-overhaul.*` backups, no edits). Its cwd now resolves through the symlink. Coordinate before both edit `static/index.html`.

## Backlog
- Template thumbnails (generate one sample each with FLUX).
- Planner prompt tuning (see above); 1080p Director timing and memory not measured yet.
- ChatGPT Images parity: resize/outpaint, point edits (`CreateBoundingBoxes`, `Flux3LayoutPrompt`), remove brush, transparent background, sketch, looping GIFs, prompt sharing. Video: extend/retake (LTX `extend`/`retake`), stitching, trim editor.
- Higgsfield Anime Studio extras: script import into scenes and episodes, clips up to 45 s (LTX tested to 5 s; cap is 20 s).
