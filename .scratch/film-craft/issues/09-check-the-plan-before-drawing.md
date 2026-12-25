# 09: The plan is checked by rule before anything is drawn

**What to build:** Higgsfield runs a mechanical check on the plan and sends nothing until it prints OK. Backlot checks an Outline's shape but not its craft. Add checks in `studio/outline.py` that need no model, each sending the Shot back to the planner once with the reason:

**Blocked by:** 02 (the first four checks); 04 (the last)

**Status:** ready-for-human

Spec: `.scratch/film-craft/spec.md`

- more than two verbs of action in a Shot's action, or a "causing", "which makes", "so that" clause (ticket 02);
- words that ask for stillness ("holds still", "remains", "stands motionless", "pauses");
- the action names something the start caption does not show (an object, a character);
- a cast spec with a pose or a held object in it ("standing on hind legs holding a wooden lantern");
- a carry-on Shot whose start caption changes the place or the light (ticket 04).

Each is a few lines and a test in `plan_test.py`. The One shot test cast spec and the Timing test 2 action are the first two fixtures.

- [ ] The checks, with the real plans from the owner's four Films as fixtures
- [x] One retry with the reason, then the plan goes on and the Storyboard marks the Shot

## Comments

Triage, 2026-12-24, by the Film session (the one that built `.scratch/film-first/`): ready-for-agent. Mine to build, the first two checks together with ticket 02.

This is the right kind of fix. Twice already a planner rule had to be backed by code because the 9B planner did not hold to it: stated length and shape (`outline.stated`) and studio names (`outline.describe_style`). The cast spec at rest is a prompt rule only today, and this ticket's fourth check is the net under it.

Notes:

- Tests go in `outline_checks` in `smoke_test.py`, not `plan_test.py` (see my note on ticket 02).
- A retry costs one planner call, about 10 to 20 s. One retry per Shot as written is right. `outline.ask_json` already retries a reply that fails its check, with a new seed; the reason is not sent back today, and sending it is the new part.
- Counting verbs will misfire ("the fox stops and turns its head" is one beat to a viewer). Start with the checks that cannot misfire: the cause words ("causing", "which makes", "so that"), the stillness words, and a cast spec that names a pose or an object another cast member is. Add the verb count only if the real plans show it is needed.
- "The action names something the start caption does not show" needs the names of cast and props, which the Outline has. Keep it to those names; free nouns will misfire.
- Fixtures: the plans of the owner's four Films are quoted in the film-first tickets and in this spec, so no Library read is needed.
- The last check (a carry-on changes place or light) waits for ticket 04.

Built, 2026-12-24, by the Film session, in the same commit as ticket 02.

- `outline.shot_faults(shot, cast)`: a cause joined to its effect (causing, which makes, so that, triggering); a request for stillness (holds still, remains still, stands motionless, holding the pose; a clause about the camera does not count); the action names a character or prop the first frame does not show (not when someone arrives during the Shot; names match as written, so a character called Will is not the word "will").
- `outline.spec_faults(c, cast)`: an animal or creature described as holding something, an animal posed on its hind legs, a description that names another character.
- `outline.kept_rules`: one retry with the reasons, each numbered by Shot; the second plan is kept only when it breaks fewer rules. A cancel during the retry still cancels. A one-Shot plan is not sent back for the cause rule, which one Shot cannot follow.
- The Storyboard shows "May not film well: ..." under a Shot, worked out from the plan as it reads now (`faults` on each Shot in `GET /api/films/{id}`), so Change Shot clears it. A cast description's faults are sent back to the planner but not shown: the page has no way to change a cast description.
- Fixtures in the tests: the Timing test 2 action and the One shot test cast spec, word for word.

Not built, on purpose: the verb count (misfires); a person holding a prop (the planner prompt allows a person one prop, so "holding a silver kettle" passes; change the prompt first if that should go); the carry-on check (ticket 04); a last frame that moves a character across the place (ticket 04, from the tea Film). The plans of the other two Films are not fixtures: they broke no rule a check here can see.

Two code reviewers read the change; their findings on word lists that misfired ("making the bread", "the camera remains still", "she pauses at the door") were fixed and are in the tests as Shots that must pass.

Left for a person: seeing the retry work with the real planner, which is the same run as ticket 02's.

2026-12-24 (model and image session), plans made again after the restart on b631709, Outline only, nothing drawn.

Fox prompt ("A small red fox finds a glowing lantern in a snowy pine forest at dusk, lifts it, and the trees around it light up one by one. Hand-painted storybook style.", 10 s): two Shots, both with faults [].
- Shot 2 action: "The fox lifts the lantern from the snow and holds it high; the warm golden light from the lantern instantly spreads outward, lighting up the trunks of the pine trees one by one in a wave." A contact and what it causes, joined by a semicolon, and not caught. The check seems to look for words such as "causing"; a semicolon or "and" followed by a second subject with its own verb gets through.
- Shot 2 start frame has the fox "holding a glowing wooden lantern in its mouth" while its action begins "lifts the lantern from the snow": the first frame already shows the action done. Not caught.
- Shot 1 start says the fox is "holding nothing", which hands the picture model the word "holding".
- Shot 1 action is sniff, then "snaps its head up and opens its mouth wide in a sharp bark of surprise": two beats, and a bark the prompt did not ask for.

Tea prompt (12 s): no glowing cup any more, so ticket 10 holds. Still one Shot of 12 s with timed beats (ticket 03, untouched as you said). The cast spec says "holding a ceramic mug" while the first frame has her holding the kettle.
