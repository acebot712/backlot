# 08: Continue Join

**What to build:** When adding a Shot to a Scene, the Creator can choose Continue instead of Cut. A Continue Shot starts exactly on the previous Shot's final frame, without rendering a new start frame, and Director plans it knowing what happened in the previous Shot (its final frame and motion), so continuity is planned.

**Blocked by:** 07

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Each added Shot offers Continue or Cut
- [ ] A Continue Shot's video uses the previous Shot's final frame as its start image and no new start frame is rendered
- [ ] The planner brief for a Continue or Cut Shot includes the previous Shot's final frame and motion
- [ ] A Continue Shot's Plan describes the existing start frame rather than inventing a new one
- [ ] Smoke test asserts the recorded start image for Continue and a fresh start frame for Cut
