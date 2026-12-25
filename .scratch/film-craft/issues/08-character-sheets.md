# 08: A character is a sheet with more than one view

**What to build:** HANDOFF already lists "character sheets with more than one view" as not built. Higgsfield's rule is "a character reference is a sheet, never a face alone": a face picture and an outfit picture first, then one sheet made from both, and only the sheet goes into clips. A Film here draws one cast picture ("standing, facing the camera"), so a Shot from behind or in profile has nothing to go on.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

Spec: `.scratch/film-craft/spec.md`

Draw each character's sheet with FLUX Klein from its cast picture: front, three-quarter, profile and back on one plain background, the same clothes. Use the sheet as the character's reference for first frames. The bundled `generate-artifact` skill already makes character sheets this way.

- [ ] A sheet per character, drawn after the cast picture and shown on the Storyboard
- [ ] First frames take the sheet as the reference
- [ ] One Film with a Shot from behind compared before and after

## Comments

Triage, 2026-12-24, by the Film session (the one that built `.scratch/film-first/`): ready-for-agent, but only as a test first, and after 02, 05 and 04.

The gap is real (a Shot from behind has no reference). Two reasons not to build it straight in:

- A sheet is one picture with the character four times on it. Higgsfield's own warning quoted in the spec applies: "a second description is drawn as a second version". FLUX Klein given a four-view sheet as the reference for "exactly 1 character" may draw several. This has to be seen before it is wired in.
- Cost. A Storyboard frame took about 70 s with two reference pictures and about 115 s with three. The sheet replaces the cast picture, so the count per frame stays the same, but each character costs one more drawing (about 90 to 120 s) before the Storyboard starts.

Test: one character, its cast picture and a sheet drawn from it, then the same three first frames (front, profile, from behind) drawn from each. About 10 minutes. If the sheet wins from behind and does not multiply the character, build it. A character that is not a person needs its own views (an animal: side, front, back, from above).
