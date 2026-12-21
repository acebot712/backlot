# Local Studio

Local image and video generation for one person on their own Mac: FLUX 3 Klein (ComfyUI) for images, LTX-2.5 (MLX) for video, Director mode for planned shots. Read `HANDOFF.md` for current state and backlog.

## Rules

- No em or en dashes anywhere: code, comments, docs, UI copy, commit messages.
- This is a local git repo with no remote. Never push or add a remote unless asked.
- Restart the server only when the job queue is idle (see `HANDOFF.md`); a restart cancels running jobs.
- Jobs run one at a time on purpose: FLUX, LTX and the planner share 48 GB of unified memory.

## Agent skills

### Issue tracker

Issues and specs are local markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`, recorded as a `Status:` line in each issue file. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root, created lazily by `/domain-modeling`. See `docs/agents/domain.md`.
