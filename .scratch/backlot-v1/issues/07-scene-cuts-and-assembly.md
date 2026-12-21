# 07: Scene with Cuts, assembled into one video

**What to build:** The Creator starts a Scene from a Director Shot, writes what happens next, and adds Shots joined by a Cut (new angle, same Elements and look, own start and final frames). Each new Shot goes through Plan review as usual. The Creator assembles the Scene into one video that keeps each Shot's sound; it becomes a Generation and the originals stay. This is the tracer bullet for Scenes, Cuts only.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] A Scene can be started from any finished Director Shot
- [ ] Adding a Shot asks only what happens next; who, where, Elements and Presets carry over
- [ ] Each new Shot shows its Plan for approval before rendering
- [ ] Assembling produces one video whose length is the sum of its Shots, with sound, as a new Generation
- [ ] Original Shots are unchanged after assembling
- [ ] A Scene survives restarting Backlot
- [ ] Smoke test covers a two-Shot Cut Scene and its assembly
