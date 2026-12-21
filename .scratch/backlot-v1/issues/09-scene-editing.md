# 09: Scene editing and organizing

**What to build:** The Creator manages Scenes: names them, sees Shots in order with their Joins, reorders or removes Shots, replaces a Shot with a new take (warned when that breaks the Continue of the next Shot), extends the last Shot, deletes a Scene with a choice to keep its Shots, and finds Scenes through search, filters and Collections.

**Blocked by:** 08

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] A Scene can be named and shows its Shots in order with their Joins
- [ ] Reordering or removing Shots changes the next assembly
- [ ] Replacing a Shot before a Continue returns a warning before it happens
- [ ] The last Shot can be extended
- [ ] Deleting a Scene asks whether its Shots go to the Trash too
- [ ] Scenes appear in search, filters and Collections
- [ ] Smoke test covers reorder, the replace warning and delete
