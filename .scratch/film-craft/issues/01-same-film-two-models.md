# 01: Make the same Film on LTX-2.5 and on Wan 2.2 DaSiWa and compare

**What to build:** Nothing. Run the Timing test prompt ("A small red fox finds a glowing lantern in a snowy pine forest at dusk, lifts it, and the trees around it light up one by one. Hand-painted storybook style.", 10 s, 16:9, 480p, Preview, no pause) on Wan 2.2 DaSiWa and set it beside the LTX-2.5 runs, so the split between "the model" and "the plan" rests on one like-for-like pair.

**Blocked by:** None (in progress)

**Status:** needs-info

Spec: `.scratch/film-craft/spec.md`

- [ ] The DaSiWa Film finished, with its time for the Outline, each frame and each video
- [ ] Eight frames of each Film looked at: does each Shot do its action, do the fox and the place hold across the cut
- [ ] The same Shot made once at Final and once at 720p on LTX-2.5, to see how much is the Preview setting
- [ ] The result written here, and the other tickets re-ranked by it

## Comments

2026-12-24: started as Film 0f8151e6 ("Fox on DaSiWa"). Planning took 32 s and both frames 168 s. The first clip was still rendering after 17 minutes with the Mac about 22 GB into swap: 864x480 for 5 s is at the edge of what Wan 2.2 DaSiWa does in 48 GB, where 576x320 for 4 s took about 330 s. ComfyUI was not stopped by macOS this time (`flux.comfy_make_room` unloaded FLUX Klein first). Result to follow.

Triage, 2026-12-24, by the Film session (the one that built `.scratch/film-first/`): stays needs-info, waiting on the reporter's run. Three things to settle while it runs.

- It may not be able to be like for like. LTX-2.5 starts at 480p and the reporter's own figures put Wan 2.2 DaSiWa at 480p for 5 s at the edge of this Mac (17 minutes into one clip, 22 GB in swap). If the 480p clip does not finish, say so here and compare LTX-2.5 at 480p with DaSiWa at 320p, naming the size difference as a confound.
- The third box (the same Shot at Final and at 720p on LTX-2.5) is a separate measurement from the model comparison and is what ticket 06 waits for. It needs no DaSiWa. Do it first: two takes of Timing test 2's Shot 1, about 10 minutes.
- What I already measured on LTX-2.5 at 480p Preview is in `.scratch/film-first/issues/01-land-and-measure-film.md` and `06-one-shot-film.md`: four real Films with their timings and what each showed. The spec's table agrees with what I saw frame by frame.

2026-12-24, later: the 864x480 run did not finish. Its first 5 s clip was still rendering after 26 minutes with the Mac 34 GB into swap, so I stopped the Film. On this Mac Wan 2.2 DaSiWa is a 576x320 model; LTX-2.5 starts at 480p, so the two can only be compared across sizes.

Same prompt at 576x320 (Film c81fad1b, "Fox on DaSiWa, Draft size"): finished in 1636 s (27.3 min). Outline 152 s, three frames about 320 s, clip 1 about 425 s, clip 2 about 650 s, each 5 s. The Mac was still clearing swap from the stopped run, so these are upper figures.

What eight frames show:
- Shot 1 ("takes three steps forward toward the lantern, stops to sniff the ground, and then gently uses its nose to nudge the lantern upright"): the fox, on four legs, walks to the lantern, lowers its head and touches it with its nose. The action happens, the fox keeps its shape, nothing floats or doubles. This is the Shot LTX-2.5 at Preview got right too (Timing test 2, Shot 1).
- Shot 2 ("lifts the lantern higher into the air, causing the warm golden light to expand outward and cause the nearby pine trees to glow one by one until the entire forest is brightly lit"): the fox stands with the lantern at its mouth and hardly moves; a second lantern hangs on a tree behind it, already there in the first frame; the trees pick up a faint glow. The lift does not happen.

Reading: a single action the body can do is carried out on either model. The overloaded Shot fails on both, and here the second lantern was drawn into the Storyboard frame before any video ran. That points at tickets 02 and 09 first, and it is the third plan in a row where the planner wrote an action plus its consequences as one Shot, after the "ONE action" rule.

Still to do: one LTX-2.5 Shot at Preview, Final and 720p; and, as the Film session suggested, one Film of people doing ordinary things on LTX-2.5.

2026-12-24, the two LTX-2.5 runs (from the model and image session).

One Shot three ways, same start frame and seed, 4 s, a woman on a pier turns to the camera and smiles while the camera pushes in:

| Setting | Time | Frames |
|---|---|---|
| 480p Preview | 165 s | Clean; the action happens. |
| 480p Final | 927 s (5.6 times) | The same action, more hair movement, some streaked strands. Not clearly better. |
| 720p Preview | 387 s (2.3 times) | The same action, visibly finer detail. |

So Final is not where the faults are, and 720p Preview is the better use of time (see ticket 06). A person doing one plain action is clean on LTX-2.5 at Preview.

A Film of a person doing ordinary things (Film "People check on LTX", 12 s, 480p Preview, prompt: "A woman makes tea in a small kitchen in the morning: she fills the kettle at the sink, pours hot water into a cup, then sits down by the window and drinks. Live action, natural morning light."): 1138 s. The result is the worst of all: the woman splits into two women, one fading at the sink while another appears at the table, bodies go transparent, legs fade out, a golden blob floats in the room, and a stove appears in the counter. None of that is the subject; it is the plan:

- It was planned as ONE Shot of 12 s with five timed beats ("0-3s", "3-5s", "5-8s", "8-10s", "10-12s"), though the prompt lists three steps. Ticket 03.
- It was given an exact last frame in a different part of the room (she ends "on the window seat" after starting "at the sink"). LTX-2.5 got from the first frame to the last by dissolving her out in one place and in at the other. The rule says the last frame keeps "the same framing and camera position as start, with only that one change"; here the one change was the person crossing the room. This matters for ticket 04's option C.
- The planner invented a magic object: the cast has "Cup: small ceramic cup with a chipped blue rim and a faint, glowing golden swirl pattern inside", and the action has the swirl that "expands rapidly, filling the entire interior with warm light". The prompt asked for live action and natural morning light and never mentions it. New ticket 10.
- The cast spec has a held object in it again ("holding a silver kettle"), after the at-rest rule.

Reading across all the runs: a Shot with one action the body can do comes out right on either model at Preview; every bad Film has a plan that asks for more than that. The subject (an animal with an object) made it harder, but an ordinary person in an ordinary kitchen failed worse on a worse plan.
