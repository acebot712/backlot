# 02: The prompt is read for what the Creator stated

**What to build:** Before the story is written, one planner call reads the prompt and returns the brief: length, shape, medium, look, light, camera, pacing, and whether it is one moment. The Film uses what was stated and decides the rest. The Film bar's chips start at Auto and override the prompt only when set. `POST /api/films` works with just a prompt and returns the brief on the Film.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/film-first/spec.md`

- [x] `{"prompt": "..."}` alone starts a Film
- [x] A length in the prompt sets the Film's length; a chip set by the Creator beats it; with neither, a story is 20 s
- [x] A shape in the prompt (vertical, widescreen, square) sets the size
- [x] Stated light, camera and pacing appear in the story and Shot prompts as requirements
- [x] The Film view carries `brief`, and the page shows what was read
- [x] Smoke test: canned brief in the stand-in, precedence of chip over prompt over default
- [ ] Real planner tried on five fixed prompts, results in this file

## Comments

Built 2026-12-23, stand-ins only so far. The real planner has not read a prompt yet, so the last box stays open.

- `studio/outline.py`: `BRIEF_SYSTEM` and `read_brief` (one planner call before the story; a reply that cannot be read does not stop the Film), `stated(prompt)` (length and shape read by pattern, for wordings that cannot mean anything else; it wins over the planner's reading), `clean_brief`, `settle(asked, brief)` (the Creator's setting, else the prompt, else 20 s and 16:9; 5 s for one moment) and `stated_lines` (the stated medium, look, light, camera and pacing, added to the story brief and to every later call).
- `run_outline` returns `brief`, `seconds` and `size` with the Outline; `films.job_ended` puts them on the Film. `settings.seconds` and `settings.size` are null until then.
- `POST /api/films`: `seconds` and `size` are optional (null is Auto). The Film view has `brief`.
- Page: the Film bar's shape and length chips start at Auto; the Films panel shows "From your prompt: ..." under the look.
- Not done here: the stated medium is passed on but the system prompts still say "animated film" (ticket 03); `one_moment` only shortens the default length to 5 s (ticket 06 plans the single Shot).

Follow-up, same day: `run_outline` reused the name `brief` for the story prompt, so the real path returned that text as the Film's brief. Found in review of tickets 03 and 09 and fixed there.

First real reading, 2026-12-23: from "A small red fox finds a glowing lantern in a snowy pine forest at dusk, lifts it, and the trees around it light up one by one. Hand-painted storybook style." the planner returned medium "hand-painted", look "storybook style", nothing for length, shape, light, camera or pacing, and one_moment false. All correct. The look sentence began "Hand-painted storybook style". Four of the five fixed prompts are still to try.
