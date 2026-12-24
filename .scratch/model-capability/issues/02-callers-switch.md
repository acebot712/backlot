# 02: Callers ask the Model module

**What to build:** Routes, Films, Recipes, the queue, `runners.py`, the planner prompts and `GET /api/options` ask
`models.py`. `installed.py`, the transitional names in `presets.py`, `api.image_offer`, `flux.model_installed`,
`wan.installed` and `CAN_LEAST` are removed; Model file names move to `model_files.py` so each record names its files.
No behaviour change beyond refusal order.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/model-capability/spec.md`

- [ ] No Model id literal decides behaviour outside `models.py` on the server
- [ ] No `TEST_MODE or installed` outside the probe
- [ ] Smoke test keeps one refusal per route; the installed subprocess check and the direct-import checks move to `models_test.py`
- [ ] Smoke test passes

## Comments
