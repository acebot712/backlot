# 06: The Film the Creator keeps is not made at Preview

**What to build:** Every Film so far was made at 480p Preview, the cheapest setting, and judged as the Film. Higgsfield makes every clip at the chosen quality "directly, with no draft and no final". On this Mac Preview is the right way to check a plan, so keep it for that and say so:

**Blocked by:** 01

**Status:** needs-info

Spec: `.scratch/film-craft/spec.md`

- the Storyboard and the finished Film say which quality and size they were made at, in plain words ("a quick preview");
- one button makes the kept Film again at Final, Shot by Shot from the same frames, with the expected time shown first.

Ticket 01 measures whether Final and 720p change what the owner saw. If they do not, close this.

- [ ] The measurement from ticket 01
- [ ] The label, and the Make final step with its time

## Comments

Triage, 2026-12-24, by the Film session (the one that built `.scratch/film-first/`): needs-info for the "Make final" half, which waits on ticket 01's third box. The label half is ready now and small.

- Ready now: say on the Storyboard and on the finished Film what it was made at, in plain words. The Film already stores `settings.quality` and `settings.res`.
- Waiting: "Make it again at Final". Nothing is known about Final on this Mac for a Film: the README states only Preview timings, and LTX-2.5's built-in figures already read low for 480p Preview (about half as long again in the real runs). The new estimator (`studio/estimates.py`) can price it per Shot once there is one measured Final clip.
- When it is built, it is `films.make_again` over every `video:` step with the quality changed, then the join. Frames are kept.

2026-12-24 (model and image session), the measurement this waited on, from ticket 01: Final at 480p took 5.6 times Preview and did not look clearly better; 720p Preview took 2.3 times and did. So the keeper pass should be "make it again larger, at Preview", not "make it again at Final". Note the limit set the same day: Wan 2.2 DaSiWa is offered at 320p only on this Mac.
