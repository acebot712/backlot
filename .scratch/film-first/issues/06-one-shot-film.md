# 06: One moment makes a one-Shot Film

**What to build:** When the brief says the prompt is one moment, the Film is a single Shot planned with Director's staging rules (ending first, the first frame shows the state before the action, one action, one camera move), as long as the video model allows. This is what Director does today, reached from the Film prompt.

**Blocked by:** 02

**Status:** ready-for-human

Spec: `.scratch/film-first/spec.md`

- [x] A one-moment prompt gives one Shot, with a last frame when the ending must be exact
- [x] Its length may reach the video model's longest clip
- [x] The staging rules from `director_system.txt` are in the one-Shot prompt
- [x] Smoke test: one-moment brief gives a Film with one Shot and no story step
- [ ] Real check against a Director Shot of the same idea, both kept for the owner to compare

## Comments

Built 2026-12-23 on stand-ins and canned planner replies. The real check against a Director Shot of the same idea is still open, and ticket 08 was built without it at the owner's instruction to implement every ticket.

- `outline.ONE_SYSTEM` plans the whole thing in one call (title, look, cast, place, the Shot): Director's five planning steps in short form and its check list. Left out on purpose: sound and dialogue sections, since a Film's video prompt is motion and camera only (ADR 0003).
- A Film is one Shot when the prompt is one moment and the length fits the video Model's longest clip (`outline.is_one_shot`); otherwise it is a story. The planner decides "one moment"; a few wordings that can mean nothing else decide it outright ("one continuous shot", "a single take", "in one take", "one-shot film"). "A single shot" alone does not, since it can be a gunshot.
- The Shot's action may be up to 900 characters (timed beats for the whole length); a story Shot's stays at 400.
- The last frame is the end of the camera move with the earned change, as Director has it.
- A moment may have no one in it, and uses only the first saved location named.
