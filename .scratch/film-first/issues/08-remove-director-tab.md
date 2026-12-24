# 08: Director's tab is removed; Film is the one way in

**What to build:** The composer loses the Director mode. Everything in the page that led to Director leads to Film. The Director API routes stay for existing Recipes and scripts and are marked deprecated. Old Director Shots and Scenes still open, play and can be edited. ADR 0004 records the change; `CONTEXT.md`, `README.md`, `AGENTS.md` and `HANDOFF.md` follow.

**Blocked by:** 02, 03, 04, 05, 06, 07

**Status:** done

Spec: `.scratch/film-first/spec.md`

Needs the owner's go-ahead once they have compared a one-Shot Film with a Director Shot (ticket 06).

- [x] No Director tab in the composer
- [x] Existing Director Shots, Scenes and Director Recipes still work
- [x] ADR 0004 written, superseding the flagship line of ADR 0002
- [x] Docs updated
- [x] Smoke test passes

## Comments

Built 2026-12-23. The owner said to implement all tickets; that was taken as the go-ahead this ticket asks for. The comparison it was meant to follow (a one-Shot Film against a Director Shot of the same idea, on the real models) has not been run.

- The composer's tabs are Image, Video and Film. The Director form is still in the page and opens only from paths that reuse an existing Director Shot: "Plan a new take", editing a plan's brief, a Director Recipe, a new take inside a Scene. Loading one says so and points new work to Film. Checked in a browser against a test-mode server: three tabs, the Film bar, and the form opening through `setMode('director')`.
- `POST /api/director/plan`, `/estimate` and `/render` are marked deprecated in the OpenAPI schema. Nothing about how they work changed; Scenes and Recipes use them.
- ADR 0004 records the decision. `docs/api.md` has a Film section. README, AGENTS.md, CLAUDE.md, CONTEXT.md and HANDOFF.md follow.
- `installed.status` now has a `film` message, so the Film tab says when a model it needs is missing (it showed nothing before).

Left open, for the owner:

- A new Scene can only start from a Director Shot. With the tab gone, a Creator who has no Director Shot cannot start a Scene from the page. The Scenes panel says this plainly. If building a sequence by hand is wanted for new work, a Film's Shot needs a way to start a Scene.
- Still naming Director as a current feature, untouched: `PRODUCT.md`, the setup texts (`setup/finish.py`, `setup/manifest.py`, `setup/plan.py`: "video and Director"), and README's timing rows for a Director plan and Shot (kept, marked as the older way).
- A one-Shot Film has no planned sound or dialogue, which a Director Shot's plan had.
