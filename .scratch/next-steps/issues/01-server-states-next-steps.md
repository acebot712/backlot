# 01: The server states a Generation's Next steps

**What to build:** `studio/nextsteps.py`, one "why not" function per step owner, `made_by` on every Job, `next` on
`GET /api/jobs/{id}`, and the viewer, Details, the Scene page and the feed labels reading them.

**Blocked by:** `.scratch/request-admission/issues/01` (built, not merged)

**Status:** ready-for-human

Spec: `.scratch/next-steps/spec.md`

- [x] Each step's refusal and its offer call the same function
- [x] No Model id literal decides a Next step or a Model label in the page (estimates in `jobs.js` apart)
- [x] `next_step_checks` in the smoke test calls the module directly
- [x] Smoke test passes

## Comments

Built 2026-12-24 on branch `ticket/next-steps`, on top of `ticket/request-admission`.
Found while building: the viewer offered "Make it longer" on an assembled Scene film, which the server always
refused (`extend.EXTEND_FROM` has no `assemble`). The step is no longer listed for it.
A reason longer than one sentence is given whole in `detail` and by its first sentence in `why`: the size refusal for
Extend is two sentences and did not fit under a button. The button shows `why`; hovering shows `detail`.
`scenes.scene_view` carries `extend: {ok, why}` for the Scene's last Shot, so the Scene page no longer repeats the
size rule. `GET /api/options` carries `recipe_kinds`.
Seen by the Creator: an unavailable step's line now reads as the server says it ("Needs FLUX Klein, not installed
yet", "This video can't be made longer at its size.") where the page had its own wording; an Edit on a picture with an
Edit in progress is refused before an empty instruction is, where it was the other way round.
Checked in a browser on a test-mode server: the viewer's steps for an image, a video, a Director Shot, a longer video
and an assembled film; no console errors. Not run: the real server.
Smoke test: 340/340, on port 8781.
