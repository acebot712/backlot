# 07: Research: a Film made from references instead of start frames, on MiniMax H3

**What to build:** Nothing yet; a research ticket. Higgsfield's films are made the reference way: each clip gets the character sheets and the place picture as references, and no start frame. MiniMax H3 DaSiWa is that kind of model, makes sound, and kept the person of its one reference in a first real clip (5 s at 576x320 took 784 s).

**Blocked by:** 01

**Status:** ready-for-human

Spec: `.scratch/film-craft/spec.md`

Today a Film cannot use it (`create_film` refuses a Model that takes no start frame), and `studio/h3.py` passes one reference where the model takes up to nine.

Questions to answer with real clips:

- Do a character picture and a place picture as two references hold both across four Shots?
- Does a Film of reference Shots cut together without start frames to line them up?
- Is the first-and-last-frame version of MiniMax H3 (`minimax_h3_fl2va`, about 21 GB, not downloaded) the better fit for Films, since it takes a Storyboard frame and still makes sound?
- At about 13 minutes for 5 s, is any of it usable?

- [ ] `studio/h3.py` takes several references
- [ ] Four Shots of one character in one place, looked at
- [ ] A written answer and, if yes, a spec

## Comments

Triage, 2026-12-24, by the Film session (the one that built `.scratch/film-first/`): ready-for-human, last in line, and not for the Film session.

It is research on one Model, MiniMax H3 DaSiWa, which the reporter added and knows. Each data point is about 13 minutes of the owner's Mac, and the ticket's last question (is any of it usable at that speed) may end it early. The reporter, with the owner watching the clips, is the right pair to answer it. If the answer is yes, the spec it produces comes back here: a Film on a Model with no start frame changes `films.step_list` (no first frames to draw or review) and what the Storyboard is, which is a larger change than anything else in this set.

I am leaving this one alone. I told the owner on 2026-12-23 that I would not do further work aimed at adult-content output in this project, and this ticket is building out an adults-only Model.
