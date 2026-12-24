# Next steps: the studio says what a Generation can do next

From the architecture review of 2026-12-23 (candidate 3), built 2026-12-24 on top of
`.scratch/request-admission/`.

## Problem

The viewer worked out, for each step, whether it was available and what to say if not, mirroring server refusals
with nothing tying the two together. "Which Model made this Job" was worked out in four page files.

## Decisions (settled with the owner)

1. The server states, for a finished Generation, which Model made it and each Next step with whether it is available
   and why not, plus what a step offers (Looks, sizes, who does it, the Scene to open). Labels, icons and clicks stay
   in the page.
2. One rule, two uses: each step's owner has one function that answers "why not, or nothing", used by its refusal
   and by the offer: `edits.cannot_edit`, `extend.cannot_extend`, `scenes.cannot_start`, `recipes.cannot_copy`.
   Whether the Model a step needs is installed comes from `models.here`, as the queue's own check does.
3. Served: `made_by` on every Job in `GET /api/jobs` (no disk read); `next` on `GET /api/jobs/{id}`, which the viewer
   asks when it opens a Generation and when that Job changes.
4. `studio/nextsteps.py` puts the list together and holds no rule of its own. Next step is a term in `CONTEXT.md`.
5. Steps that are only page actions (bring it to life, make it a character, start from this idea) are in the list,
   always available, so it is complete for a script.
6. The page's own copies go: `nextSteps`' rules, `madeBy`, `modelOf`, `sizesOf`, `modelLabel`, `canExtend`,
   `hasRecipe`. Left: the time estimates in `jobs.js` (the estimates candidate) and `canReuse` (a page action with no
   server rule).
