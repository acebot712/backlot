# 04: Remove

**What to build:** On an image, the Creator paints over an object and presses Remove without writing anything. The area is filled with what plausibly belongs behind it, and the result becomes a new version of the same Generation with undo and redo. Builds on the existing Region edit.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] Remove is offered next to Region edit and needs no description
- [x] The result is a new version; undo returns the previous one
- [x] Outside the painted area the image is unchanged
- [x] An empty or unreadable painted area is refused with a plain message
- [x] Smoke test covers Remove becoming a version and undo

## Comments

- Server and tests only; the page is not wired yet. To Remove, the page calls `POST /api/jobs/{id}/edit` with `{"mask": "data:image/png;base64,..."}` (same mask as Region edit: image size, white = remove) and no `instruction` (or an empty one). The version records instruction "Remove"; undo and redo are the existing `/undo` and `/redo`.
- No description and no mask is refused with 400 "Describe the edit, or paint over something to remove it."; a non-PNG or unreadable mask is refused as before. An all-black (nothing painted) PNG is not detected server-side, so the page should keep Remove disabled until something is painted; that criterion stays open.
- Outside the painted area: Remove uses the existing mask composite in `image_graph`, which pastes model pixels back only where the mask is white. The smoke test checks the mask and removal prompt reach the runner, not output pixels.

UI criteria completed by the page work on master (commits b98f4a3 and 2b0e2f4), checked by the UI session against an isolated test-mode copy.
