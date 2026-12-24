# 05: Change a Shot's action, camera and length at the Storyboard

**What to build:** At the Storyboard each Shot shows its action, camera move and length, and the Creator can change them as well as the frame captions. Only what depends on the change is made again: a new action, camera or length remakes that Shot's video and the join; a new first frame also remakes its last frame.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/film-first/spec.md`

- [ ] API accepts action, camera (one of the known moves) and seconds for one Shot
- [ ] Changing them before approval costs nothing; after rendering it remakes only that Shot's video and the join
- [ ] The page offers the fields on each Storyboard Shot
- [ ] Smoke test: other Shots' steps keep their files after one Shot is revised
