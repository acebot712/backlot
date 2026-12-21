# 12: Setup installs its own tools

**What to build:** Setup installs everything Backlot needs to run inside Backlot's own folder: uv, a static ffmpeg, Backlot's Python environments, headless ComfyUI and the LTX runner. It needs no Homebrew, system Python or administrator rights, and running it again only fills in what is missing.

**Blocked by:** 10, 11

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Setup works on a Mac without Homebrew or a system Python
- [ ] No administrator password is asked for
- [ ] Nothing is written outside Backlot's folder except where the config points
- [ ] Running setup twice changes nothing the second time
- [ ] A failed step stops with a plain message and a suggested fix
