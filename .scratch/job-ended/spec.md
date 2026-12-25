# Job ended: owners hear, and stop their own Jobs

From the architecture review of 2026-12-23 (candidate 5), built 2026-12-24. The other half of that candidate, testing
the Outline cleaning with canned planner replies, was already done by the Film work (`outline_checks`).

## Problem

`pipeline.after_done` decided by hand who heard about a finished Job, by each owner's marker (`scene`,
`scene_extend`, `edit_of`, `film`); failures and cancellations reached Films only, by a second route. A Film could
not stop its own Jobs: cancelling lived in `pipeline`, which imports `films`, so `films.stop` and `films.delete`
returned Job ids for the web route to cancel. Three prompt builders each wrote "Name (the kind shown in
<ref_image_N>)".

## Decisions (settled with the owner)

1. The queue keeps listeners (`jobs.on_ended`). Every Job that ends, whether done, failed or cancelled, is announced
   to each, and each decides whether the Job is its own. Scenes, Edits, Films and the still-picture check listen.
2. Every listener hears every outcome. Scenes and Edits act only on success, as before.
3. `jobs.cancel` replaces `pipeline.cancel`; the one step that needs the image engine is a hook `pipeline.py` sets.
   A Film cancels its own Jobs in `films.stop` and `films.delete`.
4. `films.py` gets the smallest change that uses this, reviewed by the Film session before it is merged.
5. `presets.pictured(name, kind, k)` is the one wording for naming a reference picture.
