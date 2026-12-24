# 02: The prompt is read for what the Creator stated

**What to build:** Before the story is written, one planner call reads the prompt and returns the brief: length, shape, medium, look, light, camera, pacing, and whether it is one moment. The Film uses what was stated and decides the rest. The Film bar's chips start at Auto and override the prompt only when set. `POST /api/films` works with just a prompt and returns the brief on the Film.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/film-first/spec.md`

- [ ] `{"prompt": "..."}` alone starts a Film
- [ ] A length in the prompt sets the Film's length; a chip set by the Creator beats it; with neither, a story is 20 s
- [ ] A shape in the prompt (vertical, widescreen, square) sets the size
- [ ] Stated light, camera and pacing appear in the story and Shot prompts as requirements
- [ ] The Film view carries `brief`, and the page shows what was read
- [ ] Smoke test: canned brief in the stand-in, precedence of chip over prompt over default
- [ ] Real planner tried on five fixed prompts, results in this file
