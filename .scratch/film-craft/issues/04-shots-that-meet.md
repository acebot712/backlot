# 04: A Shot that carries on from the one before starts from where that one ended

**What to build:** Today a Shot's first frame is "drawn from the original cast and place pictures (never from another Shot's frame)" (`studio/films.py`). That keeps identity from drifting, but nothing ties Shot 2's place, light and positions to Shot 1's last moment: in Timing test, Shot 2 opens on a different composition with a differently drawn fox.

**Blocked by:** None (needs a decision first)

**Status:** ready-for-agent

Spec: `.scratch/film-craft/spec.md`

Mark each Shot in the Outline as a cut (a new camera setup) or a carry-on (the same setup, time running on). For a carry-on, the first frame comes from the last frame of the clip before it. Two ways, to be chosen by a real test:

- A. Give FLUX Klein that last frame as one more reference, after the cast and place pictures, and ask for the same framing. Identity still comes from the original pictures; the frame supplies layout and light.
- B. Use the last frame itself as the start frame. Cheapest and exact at the join, but softness and colour drift add up along a chain; the practitioner guides clean the frame with the image model first, and Higgsfield limits a chain to two clips.

For a cut, keep today's rule, and add Higgsfield's: the new frame differs from the previous Shot in subject and by two or more size steps, so a near-match never reads as a mistake.

Where the video Model takes an end frame (Wan 2.2 DaSiWa does), a start and end pair for every Shot (the STAGE paper's approach) is the stronger version of the same idea and could replace the optional last frame.

- [ ] The owner or the Film session picks A or B after one real Film each way
- [ ] The Outline says cut or carry-on for every Shot, and the Storyboard shows it
- [ ] Redraw and take-again remake what follows a carry-on

## Comments

Triage, 2026-12-24, by the Film session (the one that built `.scratch/film-first/`): ready-for-agent as a prototype of one more option, C, before A or B. Mine to build; the choice after the test is the owner's.

The problem is real: nothing ties Shot 2's first frame to where Shot 1 ended. But A and B both take the first frame from the previous Shot's finished clip, and that breaks the thing a Film is built around: the whole Storyboard is drawn and approved before any video renders, because approval is where the long, costly part starts. With A or B, a carry-on Shot's first frame cannot exist until the clip before it is rendered, so it is never reviewed.

Option C keeps the Storyboard whole. A Shot that carries on starts on the previous Shot's drawn last frame:

- the planner marks each Shot as a cut or a carry-on (as the ticket says);
- a Shot followed by a carry-on always gets a last frame, drawn at Storyboard time from its own first frame (the code for this exists: `films.end_prompt`);
- the carry-on Shot uses that same picture as its first frame, so no extra drawing, and the video Model is asked to land on it (LTX-2.5, Wan 2.2 and Wan 2.2 DaSiWa all take an end frame; `films.takes_end` already says which do).

This is the STAGE idea the ticket mentions in its last paragraph, used for the join. Its weak point is honest: a video Model lands near an end frame, not exactly on it, so the cut can still show a small jump. That is what the real test is for.

Also known:

- Scenes already do option B. A Continue join starts on the previous Shot's actual last frame (`media.last_frame`, `director.is_continue`), and a chain of them softens, which is why the ticket's warning about drift is right. The code can be reused if B is chosen.
- ADR 0003 states "every first frame drawn from the original cast and place pictures, never from another Shot's last frame". Any option changes that sentence; C changes it least (the frame is still drawn from the references, one step removed). The ADR gets a line when the choice is made.
- `films.redraw`, `revise` and `take_again` must remake what follows a carry-on: redrawing a last frame that the next Shot starts on clears that Shot's video too.
- The "two or more size steps" rule for a cut is a planner rule and belongs with ticket 02's wording.

Test plan: the Timing test prompt three ways (as today, C, and A), 10 s each, about 15 to 20 minutes a Film. Needs the owner's queue for about an hour.

2026-12-24 (model and image session), a caution for option C from a real run: when the last frame has the person somewhere else in the room, LTX-2.5 does not walk them there, it fades them out at the start position and in at the end position, so two of them are on screen for a while ("People check on LTX", ticket 01). A drawn last frame works as a landing only when the subject is in nearly the same place in both frames. For a carry-on join that is the case by construction (the next Shot starts where this one ends), but the check in ticket 09 should refuse a last frame whose caption moves a character across the place.
