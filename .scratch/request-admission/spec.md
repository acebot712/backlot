# Request admission: rules live with what they are about

From the architecture review of 2026-12-23 (candidate 2), built 2026-12-24 after the Model work
(`.scratch/model-capability/`) had already taken the Model rules out of the routes.

## Problem

What makes a request valid lived in route handlers, so only an HTTP call could reach the rules, Recipes restated the
image rules, and the same limits were written in several files and in the page.

## Decisions (settled with the owner)

1. One domain function per thing the Creator starts, callable without HTTP; routes parse and call.
2. Homes: `studio/generations.py` for images and videos (`make`), `films.create` for a Film (`check_start`),
   `scenes.plan_next_shot` for a Scene's next Shot, `llm.queue_enhance` for an Improve.
3. `refactor/principles` (ten commits from 2026-12-21, 82 behind master) is retired, not rebased. Taken from it: request
   shapes in `studio/schemas.py` and the Scene shot rules in `scenes.py`. Its branch and worktree are left for the owner.
4. Each limit has one home beside its owner and is sent in `GET /api/options` as `limits`: `generations.COUNT`,
   `presets.PROMPT_MAX`, `presets.CLIP_SECONDS`, `outline.MIN_SECONDS` and `MAX_SECONDS`; the quality names are
   `presets.IMAGE_QUALITIES` and `VIDEO_QUALITIES`.
5. Jobs the studio builds itself (a Film's frames and clips, an Edit, an Extend, an assembly) do not pass through
   `generations.make`; they call the queue, and `models.admit` where a Model rule matters.
6. Tests: the functions are called in-process inside the smoke test (`admission_checks`), in test mode. The
   "studio instance" seam that would let them be tested anywhere is not part of this.

## Out of scope

The server stating a Generation's next steps (candidate 3), the Job-ended notification (candidate 5), the instance
seam (candidate 6). `media.result_path` from `refactor/principles` was not taken: nothing here needed it.
