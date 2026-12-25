# 05: A finished Shot is checked, and a frozen or wrong one is flagged before the Film is joined

**What to build:** A video result already carries `freeze` (`longest`, `total`). Use it, and two cheap file checks, when a Film's Shot finishes:

**Blocked by:** None (can start immediately)

**Status:** ready-for-human

Spec: `.scratch/film-craft/spec.md`

- frozen: most of the Shot is one held picture (Timing test 2, Shot 2);
- no motion where the action names one: the mean frame difference over the Shot is under a floor;
- wrong shape or length against the request.

A flagged Shot is taken again once by itself with a new seed; if the second take is also flagged, the Film goes on, and the Storyboard marks the Shot with the reason and a Take again button. No vision model: HANDOFF lists "several candidates per Shot with a vision check" as not built, and this is the part of it that needs none.

Higgsfield measures every landed file (duration within half a second, shape within 2 percent) and lists the "frozen shot" as a risky pattern to fix in the prompt: "the eyes or hands rest on something named, or the camera pushes in slowly. Never 'holds still'."

- [ ] The three checks, on stand-ins and on the four real Films' Shots (Timing test 2 Shot 2 must be flagged)
- [x] One automatic retake, then a visible mark with the reason
- [x] The Shot prompt rule: never ask for stillness, a hold or a pause (built with ticket 02)

## Comments

Triage, 2026-12-24, by the Film session (the one that built `.scratch/film-first/`): ready-for-agent, second in line. Mine to build.

Worth doing: the frozen Shot in Timing test 2 went into the joined Film unremarked, and the measure to catch it is already taken.

Notes for whoever builds it:

- `result.freeze` is written by a separate thread a moment after the Job is marked done (`pipeline.note_freeze`, moved off the queue on 2026-12-23), so `films.job_ended` cannot read it from the result. The Film's check must call `media.freeze_check` itself, or wait for it.
- An automatic retake costs a whole clip: about 3 to 6 minutes on LTX-2.5 at 480p, far more on Wan. One retake per Shot, as written, is the right cap. Make it something the Creator can turn off on the Film bar, on by default.
- The third box (never ask for stillness) is a planner rule: move it to ticket 02. It contradicts a line now in `ONE_SYSTEM`, taken from Director: "keep the last 1 to 2 seconds for the reaction and a quiet hold". That line goes.
- "Wrong shape or length" will fire on Wan clips unless the frame rate is taken from the Model (16 fps): compare seconds, not frames.
- The Storyboard already has "Take again" per Shot (film-first ticket 07); the mark with the reason is the new part.
- Fixtures: the four real Films' clips are in the owner's Library, which agents do not read without being asked. Either the owner says yes for those four files, or the check is tuned on stand-in clips (a still image as video is frozen by construction).

Built in part, 2026-12-24, by the Film session (commit "A Film looks at each Shot's finished video"). Smoke test 363 of 363 on the working tree, 361 of 361 on a clean copy of the commit.

- `films.shot_trouble`: a Shot is flagged when `media.freeze_check` finds its picture standing still for half its length or more. It runs when the Shot's Job ends, before the Film moves on.
- A flagged Shot is taken again once by itself (the step is forgotten, so the next take has a new seed). If that take is flagged too, the Film goes on, and the Shot's `check` (`{"flag", "retaken"}` in `GET /api/films/{id}`) carries the sentence the Storyboard shows. Change Shot, Redraw and Take again clear it.
- In test mode a Film's stand-in Shot now moves (noise over the first frame), and `[[freeze the test video]]` in a Shot's action makes it a held picture, which is how the check is tested.

Not built:

- The other two checks. "No motion" is the same measure as frozen (the mean difference between frames under a floor). "Wrong shape or length" has had no case in any run so far; it waits for one.
- A switch to turn the retake off. A retake costs one more clip (about 3 to 6 minutes on LTX-2.5 at 480p, about 7 on Wan 2.2 DaSiWa), once per frozen Shot at most.
- The half-length threshold is a first guess and is not tuned on real clips. The first box (the four real Films' Shots, Timing test 2 Shot 2 must be flagged) needs the owner to say yes to reading those four files, or to watch one real Film with a frozen Shot go through. Hence ready-for-human.
