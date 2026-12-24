# 01: The Model module and its tests, no behaviour change

**What to build:** `studio/models.py` with one record per Model and the interface in the spec, and `models_test.py`
testing it in-process. The old functions (`presets.image_can` and friends, `installed.*`, `jobs.engine`) call into it.
Nothing the Creator or the API sees changes.

**Blocked by:** None

**Status:** ready-for-agent

Spec: `.scratch/model-capability/spec.md`

- [x] `studio/models.py` imports without `settings.py`
- [x] Probe adapters: disk (in `installed.py` for now), everything present, a named set
- [x] `models_test.py` runs with `uv run python models_test.py` and no environment variable
- [x] Smoke test passes unchanged

## Comments

Built 2026-12-23, not committed yet. `studio/models.py` holds one record per Model and `admit`, `offer`, `loads`,
`engine`, `facts`, `use`, plus `status`, `message` and `missing`. `installed.py` is now the files-on-disk probe and keeps
its old function names, which call the module. `presets.py` answers the moved names (`image_can`, `IMAGE_MODELS` and the
rest) through a module `__getattr__`, because `api.py` still imports them from there; `presets.py` no longer imports
`elements` at the top, so `models.py` loads without `settings.py`. `jobs.engine` is `models.engine`.
`admit` and `offer` are tested but no route calls them yet (step 2). `api.image_offer` still holds its own copy of the
Best detail rule until then. `api.py`, `flux.py` and `smoke_test.py` were left alone because they hold uncommitted Film
work, so `smoke_test.py` does not run `models_test.py` yet.
Found while building: an Outline Job is never checked for the planner model (added to the spec and to issue 03).
models_test.py: 28/28. Smoke test: 259/259.
