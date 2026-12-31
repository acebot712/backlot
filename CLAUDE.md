# Backlot

Backlot (formerly Local Studio): local image and video generation for one person on their own Mac: FLUX 3 Klein (ComfyUI) for images, LTX-2.5 (MLX) for video, Film mode for planned video from one prompt (ADR 0004). Read `HANDOFF.md` for current state and backlog.

## Rules

- No em or en dashes anywhere: code, comments, docs, UI copy, commit messages.
- The repo is public on GitHub (`acebot712/backlot`). Push `master` only after merged work passes the smoke test; never force-push.
- Ask before deleting files, downloading models, spending money, or anything else outward-facing.
- Use tiny models or the test-mode stand-ins for code tests; run the full models only for quality checks the owner agrees to.
- The owner's Jobs are private. Never read the real job list or what is running or queued: not `GET /api/jobs`, `backlot jobs`, the Queue or feed in the page, `jobs.json`, `backlot.log`, or the files in `library/`. The two exceptions: a Job you queued yourself at the owner's request, read by its own id (`GET /api/jobs/{id}`), and test mode (`.test/`, port 8766), which holds no real Jobs.
- Restart or stop the server only when the job queue is idle. Ask the owner whether it is, and ask every other session of his that uses Backlot, then wait for each answer: he cannot see what another session queued, and a session cannot see his. Do not check the job list yourself. A restart cancels running jobs, whoever queued them. `backlot restart` and `backlot stop` refuse a program until it says it has asked (`--asked`).
- Jobs run one at a time on purpose: FLUX, LTX and the planner share the Mac's unified memory.

## Agent skills

### Issue tracker

Issues and specs are local markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`, recorded as a `Status:` line in each issue file. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root, created lazily by `/domain-modeling`. See `docs/agents/domain.md`.
