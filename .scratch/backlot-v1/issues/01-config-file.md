# 01: One config file for all locations

**What to build:** Every location Backlot uses (the Library and job list, image and video outputs, model storage, the LTX runner) comes from one config file with sensible defaults under Backlot's folder, instead of paths written into the code. An existing install keeps working: on first start without a config, Backlot writes one with today's locations.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] No location is hard-coded to the Creator's home folder outside the config defaults
- [ ] Starting with no config on an existing install writes one with the current locations, and all existing Generations, Elements and Collections still open
- [ ] Model storage can be pointed at another folder (for example an external drive) by editing the config
- [ ] Test mode still keeps its own separate state
- [ ] Smoke test passes
