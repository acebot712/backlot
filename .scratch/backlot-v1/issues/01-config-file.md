# 01: One config file for all locations

**What to build:** Every location Backlot uses (the Library and job list, image and video outputs, model storage, the LTX runner) comes from one config file with sensible defaults under Backlot's folder, instead of paths written into the code. An existing install keeps working: on first start without a config, Backlot writes one with today's locations.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] No location is hard-coded to the Creator's home folder outside the config defaults
- [x] Starting with no config on an existing install writes one with the current locations, and all existing Generations, Elements and Collections still open
- [x] Model storage can be pointed at another folder (for example an external drive) by editing the config
- [x] Test mode still keeps its own separate state
- [x] Smoke test passes

## Comments

Done on branch ticket/01. New `config.py` reads `config.json` in Backlot's folder (keys: library, images, videos, models, ltx_runner, ltx_model, planner_model; model names resolve inside `models`), writing it on first start: today's locations for an existing install, folders under Backlot's folder for a new one. `server.py` and `planner.py` take every location from it; the server passes the planner model in STUDIO_PLANNER_MODEL.
Test mode now has its own `.test/config.json` and a fully separate Library (jobs, Elements, uploads) under `.test/`; it no longer copies the real Elements. Smoke test: 21/21, with new checks for migration, defaults, moving model storage (unit level), test isolation and a relocated image folder (API level).
