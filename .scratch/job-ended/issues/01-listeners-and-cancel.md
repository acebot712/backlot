# 01: Listeners for an ended Job, and cancel in the queue

**What to build:** `jobs.on_ended`, `jobs.announce`, `jobs.cancel`; `job_ended` listeners in `scenes.py`, `edits.py`,
`films.py` and `pipeline.py`; `films.stop` and `films.delete` cancelling their own Jobs; `presets.pictured`.

**Blocked by:** None

**Status:** needs-info

Waiting on the Film session's review of the `films.py` part before merging.

Spec: `.scratch/job-ended/spec.md`

- [x] `pipeline.py` tests no owner's marker
- [x] The Film routes in `api.py` no longer loop over Job ids
- [x] `job_ended_checks` in the smoke test: the worker, cancel, and a Film stopping its own Jobs
- [x] Smoke test passes
- [ ] The Film session has reviewed the `films.py` diff

## Comments

Built 2026-12-24 on branch `ticket/job-ended`.
`jobs.worker(runners)` takes no callbacks: it announces each Job after its status is stored and the keep-awake
process is released. `jobs.drop_waiting` stays silent, so `films.stop_with` works as it did; `jobs.cancel` is what
announces a dropped Job.
Changed on purpose: a listener that raises is logged to the server's log and does not change the Job or stop the
others. Before, a fault in `after_done` turned a finished Job into a failed one, and a fault in `after_stop` ended the
worker thread.
Changed, and for the Film session to confirm: listeners run in the order their modules are imported, which is
Films, Edits, Scenes, then the still-picture check. Before, a finished Job reached Scenes, then Edits, then the
check, then Films. The owners are independent of each other as far as I can see.
`films.py`: `@on_ended` on `job_ended`; a new `cancel_jobs(ids)`; `stop` and `delete` call it after releasing `flock`
and return nothing; `point_at` uses `presets.pictured`. Nothing else in it changed.
Not run: the real server. Cancelling a Job that is in ComfyUI goes through the hook and has only been tested with a
stand-in for it.
Smoke test: 365/365, on port 8781.
