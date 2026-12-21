# 02: Test stand-ins record what the real runner would get

**What to build:** In test mode, every stand-in job (image, video, extend, plan) records on the job what the real runner would have received: start image, end image, extend source and length, references and prompt. Tests can then assert behaviour such as Joins and Extend through the API alone.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] Each stand-in job exposes its runner inputs through the job list
- [x] An existing Director render in test mode shows its start frame as the video's start image and its final frame as the end image
- [x] Smoke test asserts at least one recorded input and passes

## Comments

Done. Every test-mode stand-in now records `job["runner_inputs"]`, visible in GET /api/jobs: a dict keyed by phase (`image`, `video`, `plan`, `enhance` for single-runner jobs; `start_frame`, `final_frame`, `video` for a Director render), each value `{"prompt", "start_image", "end_image", "refs", ...}`.
Image phases add `mask` and `size`; video phases add `seconds`, `frames`, `fps`, `width`, `height` (`refs` holds the LTX guides). An Extend stand-in should add `extend_source` and `extend_seconds` to its video record. Recording goes through `record_inputs(job, label, inputs)` in server.py; real runners are unchanged.
The smoke test asserts plain video and image inputs, the Director video's start and end images, and that the final frame gets only Element references (16/16 pass).
