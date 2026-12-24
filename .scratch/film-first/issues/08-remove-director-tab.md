# 08: Director's tab is removed; Film is the one way in

**What to build:** The composer loses the Director mode. Everything in the page that led to Director leads to Film. The Director API routes stay for existing Recipes and scripts and are marked deprecated. Old Director Shots and Scenes still open, play and can be edited. ADR 0004 records the change; `CONTEXT.md`, `README.md`, `AGENTS.md` and `HANDOFF.md` follow.

**Blocked by:** 02, 03, 04, 05, 06, 07

**Status:** ready-for-human

Spec: `.scratch/film-first/spec.md`

Needs the owner's go-ahead once they have compared a one-Shot Film with a Director Shot (ticket 06).

- [ ] No Director tab in the composer
- [ ] Existing Director Shots, Scenes and Director Recipes still work
- [ ] ADR 0004 written, superseding the flagship line of ADR 0002
- [ ] Docs updated
- [ ] Smoke test passes
