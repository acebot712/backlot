# 10: The planner adds no event, object or power the prompt did not ask for

**What to build:** A rule in `STORY_SYSTEM`, `SHOTS_SYSTEM` and `ONE_SYSTEM`, and a check beside the others in ticket 09: the story contains only what the idea says or plainly implies. No new event, character, object, magic or change of place. Staging is the planner's (where people stand, the camera, the order of small movements); story facts are the Creator's.

**Blocked by:** None (can start immediately)

**Status:** ready-for-human

Spec: `.scratch/film-craft/spec.md`

Evidence: the prompt "A woman makes tea in a small kitchen in the morning: she fills the kettle at the sink, pours hot water into a cup, then sits down by the window and drinks. Live action, natural morning light." came back with a cast member "Cup: small ceramic cup with a chipped blue rim and a faint, glowing golden swirl pattern inside", and an action in which the swirl "expands rapidly, filling the entire interior with warm light". The rendered clip has a golden blob floating in the kitchen. The lantern in the fox prompts may have taught the prompt's examples that every Film turns on a glowing object.

Higgsfield's rule, from its clip reference: "Invent no story fact: no new event, line, person, object or change of place. Staging is yours."

A check that needs no model: every cast member of kind object must share a noun with the prompt, and words such as "glow", "glowing", "magic", "light up", "sparkle" in a spec or action must appear in the prompt (or its stated look) too.

- [x] The rule in the three prompts
- [x] The check, with the tea prompt's plan as a fixture
- [x] Look through the planner prompts' own examples for a glowing or magic object and replace it with a plain one

## Comments

Triage, 2026-12-24, by the Film session: ready-for-agent, next after 02 and 09, and mine to build.

The evidence is one Film, but the fault is plain and the third box is very likely the cause: the planner prompts' own worked examples are a lantern, a key and a letter, and "an object now in a hand". Replace them with plain household things first and plan the tea prompt again before adding any check; that costs one planner call.

On the check as written:

- "Every object in the cast shares a noun with the prompt" will misfire on honest plans ("makes tea" gives a kettle and a cup; "a picnic" gives a basket). Do not build it.
- The second half is safe and worth building: a short list of effect words (glow, glowing, magic, sparkle, shimmer, light up, ignite, float) in a cast spec or an action counts as a fault only when no such word is in the prompt or its stated look. It joins `shot_faults` and `spec_faults` from ticket 09, which now exist and already send a Shot back once with the reason.
- STORY_SYSTEM already says to keep to the idea in other words; the new sentence should be the short one quoted from Higgsfield, in all three prompts.

Built, 2026-12-24, by the Film session (commit "The planner adds nothing the prompt did not ask for"). Smoke test 362 of 362 on the working tree, 360 of 360 on a clean copy of the commit.

- The rule is one sentence in `STORY_SYSTEM`, `SHOTS_SYSTEM` and `ONE_SYSTEM`, after "Decide everything left open".
- The examples in the prompts were a lantern four times (one of them "if a lantern flares, it starts dim"). They are a kettle, a cup and a stick now.
- `outline.invented(words, asked)`: glow, magic, sparkle, shimmer, enchanted, luminous, ignite, levitate, "floats in the air" in a cast spec or a Shot is a fault only when the idea and its stated look name no such effect and nothing that would have one (a light source, a fantasy, a neon look). It joins `shot_faults` and `spec_faults`, so it is sent back once and shown on the Storyboard like the others.
- Fixtures: the tea prompt, the Cup's spec and the swirl action, word for word.
- Not built: "every object shares a noun with the prompt" (misfires, see triage).

Left for a person: plan the tea prompt again with the real planner (one Outline, under a minute) and see that the cup is plain. Needs a restart of Backlot.
