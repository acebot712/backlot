# 02: The planner writes only actions that body can do, and gives a cause and its effect a Shot each

**What to build:** Two rules for `SHOTS_SYSTEM` and `ONE_SYSTEM` in `studio/outline.py`, with a check in `plan_test.py` on the wording.

**Blocked by:** None (can start immediately)

**Status:** ready-for-human

Spec: `.scratch/film-craft/spec.md`

1. The action is something the character's own body can do, by its kind: an animal uses its mouth, nose and paws the way that animal does, and does not lift, carry or hold things like a person unless the idea says it is that sort of story. Where the idea asks for something the body cannot do ("the fox lifts the lantern"), the planner stages the nearest thing it can ("the fox closes its jaws on the lantern's ring and raises its head").
2. A contact and what it causes are two Shots: the Shot with the touch, grab or lift ends on the contact; the next Shot shows the result. Today "ONE action per shot" lets "lifts the lantern with its nose, causing the trees behind it to ignite in a soft wave" through as one action.

Evidence: Timing test 2, Shot 2 (the fox stands still; neither the lift nor the wave of light happens). Higgsfield: a contact gets "its own shot of 1.5 s or more ... with before, contact and after", and "one readable event" per shot.

- [x] Both rules in the Shot prompts, in the planner's plain style
- [ ] The Timing test prompt, planned again, gives a contact Shot and a result Shot, with an action a fox can do
- [ ] One real Film checked by eye

## Comments

Triage, 2026-12-24, by the Film session (the one that built `.scratch/film-first/`): ready-for-agent, first in line. Mine to build.

The evidence is right and I saw both faults myself. In the second real Film the planner softened "lifts it" to "nudges it with its nose" and the Shot still did nothing; in the last one-Shot Film the fox never reached the lantern. A third rule belongs with these two, from Director's check list, which the one-Shot prompt already quotes but the story Shots do not: a character can reach what it touches from where the first frame puts it.

Changes to the ticket as written:

- The check does not go in `plan_test.py`. That file is an old one-off script that talks to a ComfyUI on port 8188, not a test. The rule wording is asserted in `outline_checks` in `smoke_test.py`, which already runs the real `run_outline` with canned planner replies.
- Rule 2 (a contact and its result are two Shots) can be written into `SHOTS_SYSTEM` only. `ONE_SYSTEM` plans exactly one Shot, so there it cannot be followed; that case is ticket 03.
- A prompt rule is a request, not a guarantee, with a 9B planner. Ticket 09's checks are what make it stick. Build 02 and the first two checks of 09 together.
- Second box: "planned again" means the real planner, one outline, under a minute. Third box: one real Film, about 15 minutes, needs the owner's queue.

Built, 2026-12-24, by the Film session (commit "A Film's plan is checked by rule before anything is drawn"). Smoke test 361 of 361 on the working tree, 359 of 359 on a clean copy of the commit.

- `SHOTS_SYSTEM` has four new rules: a contact and what it causes are two shots; an action is one that character's own body can do; a character can reach what it touches; every shot has motion and none asks for stillness. `ONE_SYSTEM` has the body, reach and motion rules (one Shot cannot split a cause from its effect), and its "quiet hold" and "quiet beat" wording is gone.
- The wording is asserted in `plan_fault_checks` in `smoke_test.py`.
- Left for a person, hence ready-for-human: the two real-model boxes. Planning the Timing test prompt again is one Outline, under a minute. One real Film is about 15 minutes. Both need the owner's queue and a restart of Backlot to load the new code.
