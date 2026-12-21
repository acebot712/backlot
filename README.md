# Backlot

**A private image and video studio that runs entirely on your Mac.** Make images, edit them, and direct short films with open models. No account, no credits, no cloud: nothing you make leaves your machine.

<!-- DEMO -->

```bash
curl -fsSL https://raw.githubusercontent.com/acebot712/backlot/master/install.sh | bash
```

One command (add `-s -- --profile images` after `bash` for the images-only install, or `--dir PATH` to choose the folder). It checks your Mac, installs everything Backlot needs into its own folder, walks you through the two model licenses, downloads the models your Mac can run, and opens Backlot in your browser. No Homebrew, no Python setup, no admin password.

## What you can make

- **Images** with FLUX 3 Klein. Pick a style, genre and color, add up to ten reference images, or start from a Template.
- **Edits** that keep the rest of the image: describe a change, paint an area to change only that part, or paint something and press Remove. Every edit is a new version with undo.
- **Videos with sound** with LTX-2.5: dialogue, effects and ambience generated with the picture. Start or end on an image you choose, and make any clip longer afterwards.
- **Director**: say who is in the scene, where, and what happens. A local model plans one shot (the camera move, the first frame, the payoff frame and the motion), you edit and approve the plan, and Backlot renders both frames and the video between them.
- **Scenes**: grow a shot into a short story. Each next shot either **continues** from exactly where the last one ended or **cuts** to a new angle with the same characters, and the whole scene assembles into one video.
- **Elements**: save a character, location or prop once and use it in any prompt as `@Name`, so it looks the same everywhere.
- **Recipes**: copy exactly how anything was made as plain text, keep it, share it, and paste it back to make it again.
- **A Library** with search, likes and Collections.

## What your Mac needs

Backlot v1 runs on **Apple Silicon Macs** (M1 or later).

| Your Mac | What you get | Download | Status |
|---|---|---|---|
| 16 GB memory | Images and edits | about 20 GB | expected, not yet measured |
| 32 GB memory | Everything: images, video, Director, Scenes | about 105 GB | expected, not yet measured |
| 48 GB or more | Everything, recommended | about 105 GB | measured (see below) |

The installer recommends a profile from your memory and shows the download size and free disk before anything downloads. You can keep the models on an external drive.

### Measured on a 48 GB M5 Pro

<!-- MEASUREMENTS -->

| What | Time |
|---|---|
| Director plan (Qwen 3.5 9B) | 19 to 35 s |
| Image, 1 megapixel, Standard | about 40 s warm, 90 s including model load |
| Video, 720p, 4 s, Draft | about 3 min 10 s |
| Video, 720p, 4 s, Final | about 21 min |
| Director shot, 480p, 5 s, Draft (two frames and the video) | about 6 min |

Render times grow with resolution and length. Final quality is much slower than Draft and clearly more photoreal.

## Using it

```bash
backlot            # start Backlot and open it in your browser
backlot stop       # quit and free the memory
backlot status     # is it running?
backlot setup      # run setup again, e.g. --profile full to add video to an images install
backlot update     # get the latest version; your Library and models stay
backlot uninstall  # remove Backlot's tools; asks separately about your models and your Library
```

Everything lives in one folder (`~/Backlot` by default): your Library (`library/`), the models (`models/`) and the tools (`tools/`). Back up `library/` to keep your work.

## Models and licenses

Backlot's own code is MIT licensed. The models are separate works under their own licenses, which you accept on Hugging Face during setup. Read each license before using the results commercially.

| Model | Used for | Size | License |
|---|---|---|---|
| [FLUX 3 Klein](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy) (Black Forest Labs) | images, edits, Director frames | 20.3 GB with its text encoder and VAE | see the model page (gated) |
| [LTX-2.5, int8 MLX](https://huggingface.co/dgrauet/ltx-2.5-mlx-q8) (Lightricks, packed for MLX) | video with sound, Extend | 74.7 GB | LTX-2.x Community License (gated) |
| [Qwen 3.5 9B, 8-bit MLX](https://huggingface.co/mlx-community/Qwen3.5-9B-8bit) | the Director's shot planner | 10.5 GB | see the model page |

Backlot runs FLUX through [ComfyUI](https://github.com/Comfy-Org/ComfyUI), headless, and LTX through [ltx-2-mlx](https://github.com/dgrauet/ltx-2-mlx). Setup installs both inside Backlot's folder.

## Honest limits

- **Apple Silicon only** in v1. The video model and the planner run on Apple's MLX. Windows and Linux are not supported yet.
- **It is slow compared with cloud studios.** A short Draft video takes minutes, a Final one can take twenty. Jobs run one at a time because the models share your Mac's memory.
- **Big downloads.** About 105 GB for everything. Two of the models need a free Hugging Face account and a license click.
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
