# Backlot, for coding agents

Backlot is a local image and video studio for one person on their own Apple Silicon Mac: FLUX 3 Klein for images,
LTX-2.5 for video, Films planned from one prompt. Nothing leaves the machine and there is no account or key.

## If you were asked to make something with Backlot

- One image or video: `backlot image "..." --out file.png` or `backlot video "..." --out file.mp4`. Each waits and
  prints the saved path. `backlot help` lists every command.
- Anything more (references, a Film from one prompt with `POST /api/films`, Scenes): the local HTTP API. Read [docs/api.md](docs/api.md), or
  `GET /api/help` on a running Backlot. Every route is at `/docs`, the schema at `/openapi.json`.
- Renders take from about a minute (an image) to twenty or more (a Final video), one at a time. Poll
  `GET /api/jobs/{id}` every 5 to 10 seconds until `status` is `done`, and tell the person how long it will take
  before starting anything long.
- If `backlot` is not on PATH, it is at `bin/backlot` in Backlot's folder (`~/Backlot` by default).
- A refusal is HTTP 400 with one sentence in `detail` that says what to change. "is not installed on this Mac" means
  a model is missing: the sentence includes the setup command.

## If you were asked to install Backlot

```bash
curl -fsSL https://raw.githubusercontent.com/acebot712/backlot/master/install.sh | bash
```

- Add `-s -- --dry-run` first to see the plan (downloads, disk, licenses) without fetching any tool or model.
- The real install downloads about 22 GB (images) or 107 GB (everything) and can run for hours. Say so before you
  start it, and get a yes.
- Two steps need the person, once: signing in to Hugging Face and clicking "Agree and access repository" on each model's
  license page. Without a terminal, setup stops there and lists the pages and the command to carry on. A Read token in
  `HF_TOKEN` stands in for the sign-in; the license clicks have no substitute. Never ask for the token in chat.
- Running the line again is always safe: it carries on and keeps the Library, the models and the settings.

## If you were asked to change Backlot's code

- Read `CLAUDE.md` (the rules), `HANDOFF.md` (the current state and the map of the code), `CONTEXT.md` (the words
  used) and `CONTRIBUTING.md`.
- Test with `uv run python smoke_test.py`: the whole app on instant stand-ins, no models, a minute or two.
- `STUDIO_TEST=1 bin/backlot --port 8799` starts a separate test server with its own empty Library in `.test/`. Use
  it for anything you try by hand; never the person's real server on port 8765, whose queue may be busy.
- No em dashes or en dashes anywhere. Do not download models, delete files or push without asking.
