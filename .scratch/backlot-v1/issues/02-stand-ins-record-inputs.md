# 02: Test stand-ins record what the real runner would get

**What to build:** In test mode, every stand-in job (image, video, extend, plan) records on the job what the real runner would have received: start image, end image, extend source and length, references and prompt. Tests can then assert behaviour such as Joins and Extend through the API alone.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Each stand-in job exposes its runner inputs through the job list
- [ ] An existing Director render in test mode shows its start frame as the video's start image and its final frame as the end image
- [ ] Smoke test asserts at least one recorded input and passes
