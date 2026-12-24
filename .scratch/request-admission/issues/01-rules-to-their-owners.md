# 01: Request rules move from the routes to their owners

**What to build:** `generations.make`, `films.check_start` inside `films.create`, `scenes.plan_next_shot`,
`llm.queue_enhance`, request shapes in `schemas.py`, one home per limit and `limits` in `/api/options`.

**Blocked by:** None

**Status:** ready-for-human

Spec: `.scratch/request-admission/spec.md`

- [x] `POST /api/image`, `/api/video`, `/api/films`, `/api/enhance` and `/api/scenes/{id}/shots` are parse-and-call
- [x] Recipes call `presets.check_image_settings` instead of restating it
- [x] No limit is written twice on the server; the composer reads count and Film length from `limits`
- [x] `admission_checks` in the smoke test calls each function directly
- [x] Smoke test passes

## Comments

Built 2026-12-24 on branch `ticket/request-admission`, one commit: the pieces all meet in `api.py`, so splitting it
by route would have meant five commits that each leave the file half moved.
`api.py` went from 779 to 522 lines: 25 request shapes moved to `schemas.py` unchanged, and the rule blocks of
five routes moved to their owners with the same sentences. `api.filed` is `library.filed`.
Seen by a caller: `POST /api/image` checks the count before the Model, where it used to check it last, so a request
that breaks both rules is told about the count. Nothing else changes; every existing smoke check passes unchanged.
The existing HTTP refusal checks were left as they are, not thinned: they are other sessions' checks and cost little.
Checked in a browser on a test-mode server: the count stepper stops at the server's limits and the page loads with no
errors. Not run: the real server.
models_test.py: 42/42. Smoke test: 332/332, on port 8781.
