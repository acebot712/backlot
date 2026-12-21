# 04: Remove

**What to build:** On an image, the Creator paints over an object and presses Remove without writing anything. The area is filled with what plausibly belongs behind it, and the result becomes a new version of the same Generation with undo and redo. Builds on the existing Region edit.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Remove is offered next to Region edit and needs no description
- [ ] The result is a new version; undo returns the previous one
- [ ] Outside the painted area the image is unchanged
- [ ] An empty or unreadable painted area is refused with a plain message
- [ ] Smoke test covers Remove becoming a version and undo
