# 02: Callers ask the Model module

**What to build:** Routes, Films, Recipes, the queue, `runners.py`, the planner prompts and `GET /api/options` ask
`models.py`. `installed.py`, the transitional names in `presets.py`, `api.image_offer`, `flux.model_installed`,
`wan.installed` and `CAN_LEAST` are removed; Model file names move to `model_files.py` so each record names its files.
No behaviour change beyond refusal order.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/model-capability/spec.md`

- [x] No Model id literal decides behaviour outside `models.py` on the server, except inside the runners' own graphs (`flux.image_graph`, `wan.run_video`)
- [x] No `TEST_MODE or installed` outside the probe
- [x] The direct-import checks moved to `models_test.py`, which the smoke test now runs; the installed subprocess check is slimmed to the disk probe
- [ ] Part two, after the Anima Models are on master: file names move to `model_files.py`, each record names its files, the disk probe moves into `models.py`, and `installed.py`, `flux.model_installed` and `wan.installed` go
- [x] Smoke test passes

## Comments

Part one built 2026-12-24 in the worktree `.claude/worktrees/model-capability`, on top of the Film commits.
`POST /api/image`, `POST /api/video` and `POST /api/films` call `models.admit`; `GET /api/options` is `models.offer()`
plus `models.status()` and now names the default Model of each kind; the queue calls `models.require`; `runners.py`
picks the video runner from the record's `runner`; Improve and `presets.resolve` choose by ability (`sound`, `start`,
`elements`, `refs`), not by id. Gone: the transitional names in `presets.py`, `CAN_LEAST`, `api.image_offer`,
`edits.edit_quality`, and the old functions in `installed.py`, which is now only the files-on-disk probe.
New: `studio/looks.py` holds the Looks table, so `presets.py` and `models.py` can both read it without importing each
other.
Seen by a caller: refusals come in a slightly different order when a request breaks two rules; a Film on a Model that
cannot make its size is refused with that Model's own sentence ("Wan 2.2 makes clips of up to 5 seconds, at ...")
instead of "makes Shots at 720p or smaller"; a missing optional Model is now also refused at the queue, not only at
the route. An Outline Job is still not checked (issue 03).
Part two waits for the Anima session's commit: it is editing `flux.py`, where the file names are.
models_test.py: 32/32. Smoke test (which now includes it): 296/296.
