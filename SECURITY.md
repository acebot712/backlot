# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem. Report it privately:

1. Open the repository's [Security tab](https://github.com/acebot712/backlot/security).
2. Choose **Report a vulnerability** and fill in the form.

If that button is not shown, write to the maintainer at the email address on [their GitHub profile](https://github.com/acebot712) instead.

Include what you found, the steps to see it, the version or commit, and your macOS version. A proof of concept helps but is not required.

## What to expect

Backlot has one maintainer and no paid support, so these are intentions, not guarantees:

- an acknowledgement within a week
- a first assessment within two weeks
- a fix in the next release for anything confirmed, with credit to you in the release notes unless you ask otherwise

There is no bug bounty.

## Supported versions

Only the latest release and the `master` branch get fixes. Run `backlot update` to get them.

## How Backlot is exposed

Knowing this helps you judge what counts as a vulnerability.

- **It listens on your Mac only.** The server binds to `127.0.0.1` and is not reachable from other machines unless you forward the port yourself.
- **It refuses other web pages.** A page open in your browser cannot use your Backlot: every request must name this server as its host and, when a browser sends it, come from Backlot's own page. `BACKLOT_ALLOWED_HOSTS` adds names if you reach Backlot another way on purpose.
- **It has no accounts and no passwords.** Anything that can reach `127.0.0.1:8765` on your Mac can use Backlot fully: make, read and delete your Library. That is by design for a single-person local tool, and it means other programs running under your own user account are trusted.
- **It stays offline while you work.** It goes online only to install, update or download models. It sends no prompts, pictures, analytics or telemetry.
- **It never handles your Hugging Face token.** Sign-in is done by Hugging Face's own tools.
- **It runs code from other projects.** ComfyUI, ltx-2-mlx and the model files are installed into Backlot's folder from their own sources. A flaw in one of those is theirs to fix, but tell us if Backlot installs or uses it unsafely.

## In scope

- A web page you visit in your browser being able to read from or act on your running Backlot.
- Backlot reading, writing or deleting files outside its own folder when it should not.
- The installer or updater fetching or running something it should not, or being tricked into doing so.
- Anything that sends your prompts, pictures or videos off your Mac.
- A crafted file (an image, a Recipe, a saved Element) that makes Backlot run code or damage your Library.

## Out of scope

- Another program or person already running as your user on your Mac using Backlot. See "no accounts" above.
- Problems that need you to forward Backlot's port to a network yourself.
- What the models can be made to draw. Report that to the model's authors.
- Vulnerabilities in ComfyUI, MLX, ffmpeg or a model that do not depend on how Backlot uses them.
