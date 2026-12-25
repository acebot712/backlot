# 03: A one-moment Film longer than one action is a chain of short Shots, not one clip with timed beats

**What to build:** `ONE_SYSTEM` writes a one-Shot Film's action as timed beats covering the whole length ("0-2s ...", "2-5s ..."). On LTX-2.5 at Preview the beats were not followed: in One shot test 2 the fox never reached the lantern and the lantern lit by itself. Higgsfield's hosted model follows a timed shot list; the local models here have not.

**Blocked by:** 01, 04

**Status:** needs-info

Spec: `.scratch/film-craft/spec.md`

For a one-moment Film whose action has more than one beat, plan one Shot per beat (2 to 5 s each, the Shot rules of a story Film) with no change of place, light or camera setup, and make each Shot start where the one before ended (ticket 04). Keep the single clip with timed beats only for a video Model that ticket 01 shows following them.

- [ ] A one-moment prompt with two or three beats becomes that many Shots in one place
- [ ] The cut between them does not jump (depends on ticket 04)
- [ ] "One continuous shot" asked for by the Creator still reads as one moment in the Film's record and on the Storyboard

## Comments

Triage, 2026-12-24, by the Film session (the one that built `.scratch/film-first/`): needs-info: it waits on ticket 01 (does any local Model follow timed beats) and on the choice in ticket 04.

I agree with the diagnosis. My own re-run of the one-Shot Film showed the same thing: the beats were written well and the clip ignored them. But this ticket reverses something decided two days ago, so it needs the owner, not only a build:

- ADR 0004 and ticket 06 of film-first say a prompt that is one moment becomes a Film of one Shot, as long as the video Model allows. Under this ticket it becomes several Shots joined. If the join is exact (ticket 04, option C in my note there) the Creator still sees one unbroken moment, and that is the bar: no visible cut. If the join shows, "one continuous shot" has been broken and the Creator should be told it is a sequence.
- Director made single takes of 5 s with a first and a last frame on LTX-2.5 and they held. So the limit is length and number of beats, not "one Shot". A middle course: keep one Shot when the moment is one action (up to about 5 s), and chain only when the planner writes more than one beat.
- Before building: one real one-moment Film at Final, to see whether Preview is the reason the beats were dropped (ticket 01's third box answers this).

2026-12-24 (model and image session): a second case, with a person. "People check on LTX" was read as one moment and planned as one 12 s Shot with five timed beats, from a prompt that lists three steps. The clip dissolved the woman from the sink to the table. Details in ticket 01. Worth checking why `read_brief` called it one moment: the prompt has a colon and a list of steps, no "one shot" wording.

2026-12-24 (Film session): one part built at the owner's yes, commit b01bb4c. A prompt the planner only reads as one moment is one Shot up to 5 seconds and a story of Shots when longer; a prompt that says "one continuous shot" outright keeps its one Shot. ADR 0004 carries the change. Smoke test 364 of 364 on the working tree, 362 of 362 on a clean copy. Not run on the real planner. The rest of this ticket (Shots that meet without a visible cut) is not built, and the owner has since stopped work on the remaining film-craft tickets.
