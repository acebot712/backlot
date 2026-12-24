# 01: Land Film as it stands and time one real Film

**What to build:** The Films work in the working tree (`studio/films.py`, `studio/outline.py`, `static/js/films.js`, ADR 0003 and its hunks in the shared files) is committed on its own, with the smoke test passing on that commit alone. Then one short real Film (about 10 s, 480p, Preview) is made end to end, with a neutral prompt, and its timings and any faults are written into `HANDOFF.md`.

**Blocked by:** None (can start immediately)

**Status:** done

Spec: `.scratch/film-first/spec.md`

Needs the owner: the other session's in-flight work must be committed first so the Films hunks can be told apart, and the real run needs the queue.

- [x] Films code committed, smoke test passes on a clean copy of that commit
- [x] One real Film finished: time for the Outline, each frame, each video and the join recorded
- [x] Faults found on the real run listed as new tickets or fixed

## Comments

Films landed as 55bf934 (2026-12-23). Its hunks turned out to be separable by file from the model-capability refactor that was in flight in the same tree; only `CONTEXT.md` was mixed, and the Model entry was left out. A clean copy of the staged tree passed the smoke test, 259 of 259. The real run is still to do and needs the owner's queue.

Real run, 2026-12-23: "A small red fox finds a glowing lantern in a snowy pine forest at dusk, lifts it, and the trees around it light up one by one. Hand-painted storybook style." 10 s, 16:9, 480p, Preview, LTX-2.5, no pause. Finished in 776 s (12.9 min): Outline 42 s (1 scene, 2 Shots of 5 s); cast picture 118 s (first FLUX Klein load); place picture 87 s; first frames 69 s and 75 s (Draft, with references); videos 193 s and 189 s; join 3 s. About 4.4 minutes per 5 s Shot once the cast and places exist, so roughly 55 minutes for a one-minute Film.

What worked: the story followed the prompt, the stated style became the look, and the fox and the forest stayed the same across both Shots and the cut.

Faults seen:
- The fox was drawn as a person-shaped animal (upright, boots, gloves, scarf). `cast_prompt` asks for "one adult ... standing, facing the camera, arms relaxed" and `counted` says "people". Ticket 09.
- Shot 2 drifted: the lantern floated up out of the fox's hands and the fox sank out of frame during the push in. One camera move plus an action that also moves the subject through the frame. Noted on ticket 05 (the Creator needs to be able to fix one Shot's action and camera) and for the Shot rules in ticket 06.
- "Light up one by one" became one wave of light. The Shot rule "one action per Shot" flattens a sequence; left as is.

Second real run, same prompt and settings, after tickets 02, 03 and 09: 1185 s (19.8 min) against 776 s. The extra time: reading the prompt (Outline 51 s against 42 s), a second cast picture (the lantern, 91 s), a last frame for Shot 2 (112 s), and first frames at about 118 s each against 70 s, since each now has three reference pictures. Videos about 220 s each. Shot 2 no longer drifts: it has a last frame, and the fox and lantern stay in place while the trees light up. The fox does not lift the lantern as the prompt asked; the planner had it nudge the lantern with its nose.
