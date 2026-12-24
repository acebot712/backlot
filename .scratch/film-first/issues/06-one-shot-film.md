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

Real run, 2026-12-23: "One continuous shot, 8 seconds: a small red fox noses a dark lantern in a snowy pine forest at dusk, and it lights up. Hand-painted storybook style." at 480p Preview on LTX-2.5, length and shape left to the prompt. One Scene, one Shot of 8 s with a last frame, in 725 s (12.1 min): Outline 39 s in two planner calls, cast picture 120 s, place 85 s, first frame 69 s, last frame 72 s, video 337 s, join 3 s. The brief read seconds 8, one_moment true and the medium. The action came back as three timed beats covering the 8 s, and the video follows them: the fox noses the lantern, it lights, the fox draws back. The look held.

Fault seen: the planner wrote the fox's cast spec as "standing on hind legs holding a wooden lantern", so its reference picture is an upright fox holding a lit lantern, and the Shot shows that (the story path in ticket 09's real check gave a fox on four legs and made the lantern its own cast member). The first frame also shows the lantern faintly lit, against the "before" rule. Both planner prompts now say a cast spec describes the character alone and at rest, and that an object the story turns on is its own cast member. Not yet re-run.

Still open: the same idea as a Director Shot, for the owner to compare.

Re-run after the cast rule, same prompt and settings, 2026-12-23: 991 s (16.5 min). The planner now gave two cast members, the fox (animal, "standing on all fours") and the lantern (object, "unlit and cold"), each with its own reference picture. The fox is on four legs throughout, the first frame shows the lantern dark, and it lights in the middle of the Shot as the beats say. The extra 4.4 minutes are the lantern's picture (103 s) and frames that take about 115 s each with three references.

What is still off: the fox walks towards the lantern but never reaches it, so the lantern lights without the nose touching it. The first frame put them too far apart for 8 seconds of walking. Director's check list asks "Can each character reach what they touch from where they stand?"; the planner did not apply it here.
