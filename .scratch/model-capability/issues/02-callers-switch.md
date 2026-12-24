# 02: Callers ask the Model module

**What to build:** Routes, Films, Recipes, the queue, `runners.py`, the planner prompts and `GET /api/options` ask
`models.py`. `installed.py`, the transitional names in `presets.py`, `api.image_offer`, `flux.model_installed`,
`wan.installed` and `CAN_LEAST` are removed; Model file names move to `model_files.py` so each record names its files.
No behaviour change beyond refusal order.

**Blocked by:** 01

**Status:** ready-for-human

Spec: `.scratch/model-capability/spec.md`

- [x] No Model id literal decides behaviour outside `models.py` on the server, except inside the runners' own graphs (`flux.image_graph`, `wan.run_video`)
- [x] No `TEST_MODE or installed` outside the probe
- [x] The direct-import checks moved to `models_test.py`, which the smoke test now runs; the installed subprocess check is slimmed to the disk probe
- [x] Part two, after the image Models were on master: file names move to `model_files.py`, each record names its files, the disk probe moves into `models.py`, and `installed.py`, `flux.model_installed` and `wan.installed` go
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

Part two built 2026-12-24, after rebasing onto master b17d6fd (ten Film and queue commits, then the image Models).
Carried over: WAI-illustrious, One obsession and FinePorn are records in `models.py` with their guides. The rule that
an unfiltered Model is never given a prompt naming a child moved from `flux.prompt_refusal` and the route into
`models.admit`: the two Models carry `adults_only`, the word list is `models.REFUSED_WORDS`, and the smoke test checks
that every id in `flux.ANIMA_UNETS` and `flux.SPLIT_MODELS` has the flag, so a new Model of those families cannot miss it.
File names: every optional Model's files are named in `model_files.py` (`FILES`), which `flux.py` and `wan.py` import
for their graphs; each record carries its `files`. `models.on_disk(storage, ltx, planner)` is the real server's probe,
chosen in `runners.py` beside the runners. Gone: `installed.py`, `flux.model_installed`, `wan.installed`.
`outline.py` and `films.py` ask `models.can("video", ...)` for the longest clip (three lines, agreed with the Film session).
Not run: the real server. Test mode cannot reach the real graphs or the on-disk probe's wiring in `runners.py`; an
undefined-name scan of the changed files is clean, and `on_disk` itself is tested against temporary folders.
models_test.py: 38/38. Smoke test (which includes it): 318/318, on port 8781.
