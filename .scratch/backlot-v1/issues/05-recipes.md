# 05: Recipes: copy and paste back

**What to build:** The Creator copies the Recipe of any Generation (image, video, Director Shot including its Plan) as human-readable text, and pastes a Recipe back into Backlot to refill every field and setting. Elements are named, never embedded; images the Creator supplied appear as placeholders; no file paths appear. Missing Elements load with a warning; invalid text is rejected with a reason.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Copy Recipe is available on every finished Generation
- [ ] A copied Recipe pasted back yields the same request (prompt, settings, Presets, seed, Elements, Plan)
- [ ] A Recipe naming an Element the Creator does not have loads and lists the missing Element
- [ ] Malformed or unknown-version text is rejected with a plain reason and changes nothing
- [ ] A Recipe contains no file paths
- [ ] Smoke test covers round trip, missing Element and rejection
