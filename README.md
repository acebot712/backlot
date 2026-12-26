# Backlot

[![Smoke test](https://github.com/acebot712/backlot/actions/workflows/smoke-test.yml/badge.svg?branch=master)](https://github.com/acebot712/backlot/actions/workflows/smoke-test.yml)
[![Release](https://img.shields.io/github/v/release/acebot712/backlot)](https://github.com/acebot712/backlot/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE.md)

**A private image and video studio that runs entirely on your Mac.** Make images, edit them, and direct short films with open models. No Backlot account, no credits, no cloud: nothing you make leaves your machine.

<!-- DEMO -->
![Backlot making an image of a fox, opening it, then making a short video of waves](docs/demo.gif)

*Everything shown was made by Backlot on a Mac. The waiting is cut short: an image takes about 40 seconds and a short draft video about three minutes.*

## Install

**Before you start:** the two main models ask everyone who downloads them to accept a license, so you need a free [Hugging Face account](https://huggingface.co/join). Make one first; it takes two minutes. Backlot itself has no account.

1. Open **Terminal**: press Cmd+Space, type `Terminal`, press Return.
2. Paste this line and press Return:

```bash
curl -fsSL https://raw.githubusercontent.com/acebot712/backlot/master/install.sh | bash
```

3. Setup checks your Mac, then shows what it is about to download and how much disk it needs, and asks before it starts. Answer the two things it asks along the way: the Hugging Face sign-in, and a click on each license page it opens.
4. When the downloads finish, Backlot opens in your browser.

No Homebrew, no Python setup, no admin password. If anything stops (a closed lid, a lost connection), run the same line again: it carries on from where it stopped and never touches your Library.

To see the full plan without downloading any tool or model, add `-s -- --dry-run` after `bash`. Other options go in the same place: `--profile images` for the images-only install, `--dir PATH` to choose the folder, `--models-dir PATH` to keep the models on another drive, `--yes` to skip the question.

## What you can make

- **Images** with FLUX 3 Klein. Pick a style, genre and color, add up to ten reference images, or start from a Template.
- **Edits** that keep the rest of the image: describe a change, paint an area to change only that part, or paint something and press Remove. Every edit is a new version with undo.
- **Videos with sound** with LTX-2.5: dialogue, effects and ambience generated with the picture. Start or end on an image you choose, and make any clip longer afterwards.
- **Film**: describe a film in one prompt, saying as much or as little as you like about its length, look, light and camera. A local model reads what you asked for, writes the story, and plans every shot; Backlot draws the cast, the places and a storyboard, you change what you want and approve it, and it renders each shot and joins them. A prompt that describes a single moment becomes a film of one shot.
- **Scenes**: build a sequence by hand from a planned shot. Each next shot either **continues** from exactly where the last one ended or **cuts** to a new angle with the same characters, and the whole scene assembles into one video.
- **Elements**: save a character, location or prop once and use it in any prompt as `@Name`, so it looks the same everywhere.
- **Recipes**: copy exactly how anything was made as plain text, keep it, share it, and paste it back to make it again.
- **A Library** with search, likes and Collections.

## What your Mac needs

Backlot v1 runs on **Apple Silicon Macs** (M1 or later).

| Your Mac | What you get | Download | Status |
|---|---|---|---|
| 16 GB memory | Images and edits | about 22 GB (25 GB of disk) | expected, not yet measured |
| 32 GB memory | Everything: images, video, Films, Scenes | about 107 GB (110 GB of disk) | expected, not yet measured |
| 48 GB or more | Everything, recommended | about 107 GB (110 GB of disk) | measured (see below) |

The installer recommends a profile from your memory, shows the download size and free disk, and asks before it starts. You can keep the models on an external drive. The tools take a few minutes; the models take as long as your connection needs for the download (at 100 Mbit/s, about half an hour for images and two and a half hours for everything).

### Measured on a 48 GB M5 Pro

<!-- MEASUREMENTS -->

| What | Time |
|---|---|
| A Film of 10 s (two shots), 480p, Draft, from one prompt | 13 to 20 min (two runs) |
| Director plan (Qwen 3.5 9B), the older way to plan one shot | 19 to 35 s |
| Image, 1 megapixel, Standard | about 40 s warm, 90 s including model load |
| Video, 720p, 4 s, Draft | about 3 min 10 s |
| Video, 720p, 4 s, Final | about 21 min |
| Director shot, 480p, 5 s, Draft (two frames and the video) | about 6 min |

Render times grow with resolution and length. Final quality is much slower than Draft and clearly more photoreal.

## Using it

```bash
backlot            # start Backlot and open it in your browser
backlot stop       # quit and free the memory
backlot restart    # stop and start again, to load changed code (cancels anything rendering)
backlot status     # is it running?
backlot image "a red fox asleep on a stack of old books" --out fox.png   # make one image without the browser
backlot video "waves rolling onto a beach at sunset" --out waves.mp4      # the same for a video
backlot jobs       # the latest things made, with their status
backlot setup      # run setup again, e.g. --profile full to add video to an images install
backlot update     # get the latest version; your Library and models stay
backlot uninstall  # remove Backlot's tools; asks separately about your models and your Library
backlot help       # every command in one screen
```

Everything lives in one folder (`~/Backlot` by default): your Library (`library/`), the models (`models/`) and the tools (`tools/`). Back up `library/` to keep your work.

## Scripts, agents and Claude Code

Everything the page does goes through a small local API, and you can use it too.

- **From a script or an AI agent:** [docs/api.md](docs/api.md) shows the whole loop in a few lines of `curl`: ask for an image or a video, wait for the Job, fetch the file, then a Film from one prompt, and Scenes. A running Backlot serves the same guide at `/api/help` and every route at `/docs`.
- **Asking an agent to install Backlot:** it can run the install line and do everything except two things only you can do: sign in to Hugging Face and click "Agree" on the license pages. Do those first (or when setup stops and lists them), then let the agent run the line again. [AGENTS.md](AGENTS.md) has the details.
- **From Claude Code:** Backlot's folder carries two skills. Start Claude Code in that folder (`~/Backlot` by default) and ask for a character sheet, a poster or a storyboard (`generate-artifact`), or a short composed video with titles and captions (`generate-video-artifact`). Backlot draws every picture; Claude builds the layout and the lettering.

## Models and licenses

Backlot's own code is MIT licensed. The models are separate works under their own licenses, which you accept on Hugging Face during setup. Read each license before using the results commercially.

| Model | Used for | Size | License |
|---|---|---|---|
| [FLUX 3 Klein](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy) (Black Forest Labs) | images, edits, the frames of a Film | 20.3 GB with its text encoder and VAE | see the model page (gated) |
| [LTX-2.5, int8 MLX](https://huggingface.co/dgrauet/ltx-2.5-mlx-q8) (Lightricks, packed for MLX) | video with sound, Extend | 74.7 GB | LTX-2.x Community License (gated) |
| [MMAudio](https://huggingface.co/hkchengrex/MMAudio) (optional, added with `setup/add_sound.sh`) | Add sound: effects and ambience for a clip whose model makes none | 10.4 GB with its helper models | CC BY-NC 4.0 (non-commercial) |
| [Qwen 3.5 9B, 8-bit MLX](https://huggingface.co/mlx-community/Qwen3.5-9B-8bit) | the planner that reads the prompt and plans a Film | 10.5 GB | see the model page |

Backlot runs FLUX through [ComfyUI](https://github.com/Comfy-Org/ComfyUI), headless, and LTX through [ltx-2-mlx](https://github.com/dgrauet/ltx-2-mlx). Setup installs both inside Backlot's folder.

## Honest limits

- **Apple Silicon only** in v1. The video model and the planner run on Apple's MLX. Windows and Linux are not supported yet.
- **It is slow compared with cloud studios.** A short Draft video takes minutes, a Final one can take twenty. Jobs run one at a time because the models share your Mac's memory.
- **Big downloads.** About 107 GB for everything. Two of the models need a free Hugging Face account and a license click.
- **Not included in v1:** lip sync, dubbing, generated music, likeness training, transparent backgrounds, episodes and series. Clips are up to 20 seconds; Scenes join shots into longer stories.

## Privacy

Everything runs on your Mac. Backlot never sends your prompts, images or videos anywhere, and it has no account, analytics or telemetry. It only goes online when you install, update or download models. Your Hugging Face sign-in is handled by Hugging Face's own tools and Backlot never reads, prints or stores your token.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The words Backlot uses are defined in [CONTEXT.md](CONTEXT.md), and the decisions behind its scope are in [docs/adr](docs/adr). A smoke test runs the whole app in seconds with stand-ins instead of models:

```bash
uv run python smoke_test.py
```

## License

[MIT](LICENSE.md) for Backlot's code. Each model keeps its own license.
