# 06: Extend

**What to build:** On a finished video, the Creator chooses how many seconds to add and optionally what happens in them. Backlot shows a time estimate, then makes a new, longer Generation that starts with the original clip unchanged. The original is kept.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] Extend is offered on finished videos with a length and optional description
- [x] An estimate is shown before it runs
- [x] The result is a new Generation longer than the original by the requested length; the original still exists
- [x] It runs through the queue like any other job
- [x] Smoke test asserts the recorded extend source and length and the longer result

## Comments

Server and tests only (the page is being redesigned in another session), so the first two criteria stay open until the page calls the endpoints below: offer Extend on done jobs of type video, director or extend, call the estimate as the Creator picks a length, then queue it. The new Generation is a job of type `extend` with `params.extend_of` pointing at the original.
The test stand-in joins the source with the added seconds of test pattern via ffmpeg and records `runner_inputs.extend`; smoke test 20/20.
LTX distilled extend only accepts sources whose size is a multiple of 64 on both sides, so 480p, 4:3, 3:4 and 1080p 1:1 sources are refused with a 400 up front.

- `POST /api/jobs/{id}/extend/estimate` body `{"seconds": 2, "prompt": ""}` returns `{"frames": 0, "video": s, "total": s}`
- `POST /api/jobs/{id}/extend` body `{"seconds": 1-20, "prompt": "optional description", "seed": -1}` returns the queued job; 400 for an image, an unfinished or unknown job, a missing file or an unsupported size
- Real command (cwd `~/video-gen/ltx-2-mlx`): `uv run ltx-2-mlx extend --model <LTX_MODEL> --distilled -p <description or the source's prompt> --video <source mp4> --extend-frames <round(seconds * fps / 8)> --seed <seed> -o <new mp4>`

UI criteria completed by the page work on master (commits b98f4a3 and 2b0e2f4), checked by the UI session against an isolated test-mode copy.
