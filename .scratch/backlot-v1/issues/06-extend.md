# 06: Extend

**What to build:** On a finished video, the Creator chooses how many seconds to add and optionally what happens in them. Backlot shows a time estimate, then makes a new, longer Generation that starts with the original clip unchanged. The original is kept.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Extend is offered on finished videos with a length and optional description
- [ ] An estimate is shown before it runs
- [ ] The result is a new Generation longer than the original by the requested length; the original still exists
- [ ] It runs through the queue like any other job
- [ ] Smoke test asserts the recorded extend source and length and the longer result
