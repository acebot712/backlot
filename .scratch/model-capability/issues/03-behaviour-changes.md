# 03: The behaviour changes, one commit each

**What to build:**

1. Fixed frame rate (spec decision 5). `models_test.py` gains the check that every record agrees with what `admit` accepts.
2. Server-side quality downgrade with `changes` on the Job (decisions 6 and 15); the page's downgrade is deleted.
3. Films checked like `POST /api/video`, no Storyboard last frame for a Model that takes none, and an Outline Job
   checked for the planner (decision 9).
4. The page: default Model from `/api/options`, `MODEL_SUB` built from `can` (decision 11).

**Blocked by:** 02

**Status:** ready-for-human

Spec: `.scratch/model-capability/spec.md`

- [x] A Wan 2.2 request at any frame rate is accepted and stored at 16; Extend and Details read the true rate
- [x] `POST /api/image` at Best detail without the base model runs at Quick and says so
- [x] A Film on Wan 2.2 5B draws no last frames; a refused step shows its sentence
- [x] Smoke test passes

## Comments

Built 2026-12-24 on branch `ticket/model-capability-03` (three commits), not merged.
1 and 2, one commit (they share `models.admit` and the routes): `admit` returns the params as they will run. A
single-rate Model's clip is stored at its own rate with no sentence; a rate LTX-2.5 does not make is refused from its
record. Best detail without the base model becomes Quick with a sentence. `enqueue` takes `changes` and the Job
carries them; `POST /api/image`, `POST /api/video` and Edits pass them. Extend reads the source's true rate through
`models.facts`. Page: `actions.js` no longer downgrades; `api.js` shows any Job's `changes` once per request, wherever
it was started; Details lists them as "Changed for you". The composer's own "quality set to Quick" in `fit()` stays:
it keeps the picker on a choice the Model offers.
3: `films.queue_step` passes each Shot's video through `models.admit`; `step_list` plans a last frame only where the
video Model takes one, the Outline's endings are cleared for a Model that takes none, a Shot cannot be given an ending
there (`can_end` in the Film view, and the button is hidden), and a refused step stops the Film with the refusal's own
sentence. `create_film` and the queue check the planner and FLUX Klein up front.
4: each record has an `about` line, sent in `/api/options`; the composer's `MODEL_SUB` and its `'flux'`/`'ltx'`
literals are gone (it reads `default`). The five "which Model made this Job" helpers in actions, details, viewer and
jobs still hold ids: they wait for the next-steps work.
After rebasing onto the DaSiWa and H3 commit (004f14a): the Film guard for adults-only video Models is gone, since Film
clips pass `admit`; `create_film` also applies the word rule to the Creator's own prompt. A Model that takes no start
frame (MiniMax H3) cannot make a Film and is refused there with that reason. Both new Models have their `about` line.
An older stored Film on a Model that takes no last frame no longer counts or shows one (the Film session's catch).
Checked in a browser on a test-mode server: the Model picker shows the lines from the server, the default Models
load, and a `changes` sentence is shown once for a two-copy request. Not run: the real server.
models_test.py: 42/42. Smoke test: 326/326, on port 8781.
