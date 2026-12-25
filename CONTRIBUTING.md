# Contributing to Backlot

Thanks for helping. Backlot is a local image and video studio for one person on their own Mac: nothing leaves the machine, there are no accounts and no credits. Please read `CONTEXT.md` (the words we use) and `docs/adr/` (decisions already made) before proposing larger changes.

## What fits

Features that help one Creator make or refine images and short films locally. Things that need a server, an account, a cloud model or sharing feeds do not fit (see ADR 0001 and 0002). When in doubt, open an issue first.

## Getting set up

You need an Apple Silicon Mac, [uv](https://docs.astral.sh/uv/) and ffmpeg.

```bash
uv sync
uv run python smoke_test.py
```

The smoke test runs Backlot in test mode: a separate server with its own empty library, where the image, video and planner models are replaced by instant stand-ins. It needs no model downloads and takes a few seconds. Set `STUDIO_TEST_PORT` to run it on another port.

## Making a change

- Add or extend a check in `smoke_test.py` for any behaviour you change, driving the HTTP API like the page does.
- Keep code tests on the test-mode stand-ins. Real-model runs are for checking quality, not for tests.
- Use the glossary's terms in code, issues and UI text.
- No em dashes or en dashes in code, comments, docs, UI copy or commit messages. Use commas, colons, parentheses or plain hyphens.
- One focused change per pull request, with a short description of what the Creator will notice.

## Reporting bugs

Use the bug report template. Include your Mac model and memory, macOS version, what you did, and the relevant lines from the studio log.

A security problem is not a bug report: do not open a public issue for it. [SECURITY.md](SECURITY.md) says how to report one privately.

## How we treat each other

Everyone taking part is expected to follow the [code of conduct](CODE_OF_CONDUCT.md).
