# 13: Licenses, sign-in and model downloads

**What to build:** Setup gets the models for the chosen profile. For gated models it opens the license page, explains the click and waits; sign-in uses Hugging Face's own login, and the token is never printed, logged or copied. Downloads show progress per model, resume after interruption, reuse models already in the shared cache, and can go to an external drive.

**Blocked by:** 12

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] Missing license access opens the right page and setup waits until access works
- [x] Sign-in uses Hugging Face's own login flow; the token never appears in output or logs
- [x] Each model shows size, progress and time left
- [x] Interrupting and rerunning setup resumes partial downloads
- [x] Models already in the cache are reused, not downloaded again
- [x] Models Backlot does not use (FLUX base model, prompt upsampler) are never downloaded
- [x] Model storage on another drive works

## Comments

Done on branch ticket/13.

Flow: `uv run python -m setup` (no `--dry-run`) now installs the tools (ticket 12) and then executes the plan's model steps through the new `setup/models.py` (`install_models(plan, ...)`):
1. Licenses, before any download, so the Creator can walk away afterwards. For each gated repo still lacking access (`accept_license` steps) setup asks Hugging Face again (`HubAccessChecker`, metadata only). Not signed in: it explains why an account is needed and runs Hugging Face's own `hf auth login` from Backlot's `.venv` (browser or pasted token, talking straight to the terminal; once per run, a second "not signed in" stops with a fix instead of looping; outside a terminal it stops and prints the `hf auth login` command). License missing: it prints the page, opens it in the browser, says in plain words to sign in if asked and click "Agree and access repository", and polls every 5 seconds until access is granted, with a "still waiting" reminder about once a minute. Ctrl+C cancels; Hugging Face unreachable for three tries stops with a fix.
2. Files, model by model: `use_cached` hard-links the file from the Hugging Face cache into model storage (same drive, no extra space) or copies it with progress (another drive); `download` calls `hf_hub_download(repo, file, local_dir=<model folder>)`, Hugging Face's own downloader, which keeps a partial file under `<model folder>/.cache/huggingface/download/` and resumes from it next run. Files already at their destination are never touched. Each file's size is checked against the manifest afterwards.
3. Each model prints its name, size and what will happen (to download, resuming after N GB, from the cache), then a progress line: done of total, percent, MB/s and time left (speed counts only bytes fetched this run). In a terminal the line rewrites itself; otherwise, and in the log, it is written every 10%.

Token: Backlot never handles it. Sign-in is Hugging Face's own command, downloads read the token from Hugging Face's own file, and Backlot passes none. Every line setup writes about models (stdout, stderr and `tools/logs/models.log`) goes through `redact()`, which removes the known token (read in memory only for this) and anything shaped like `hf_...`. The log is only written when there is model work or a model failure, so a second run with nothing to do changes nothing on disk.

Other changes: `huggingface-hub>=2.8.0` is now a Backlot dependency (pyproject.toml, uv.lock). `plan.check_file` also sees Hugging Face's partial file (`hub_partial()` mirrors huggingface_hub's local-dir layout; the test fake computes the path with huggingface_hub's own helper, so a layout change would fail the test), so the dry run shows "partial, N GB left" for an interrupted download. `--models-dir` on a real install is saved as `models` in config.json, so the server finds the models there; LTX and the planner follow it unless config.json gives them full paths. `--offline` is now dry-run only. The "models are not downloaded yet" message is gone.

Commands:

    uv run python -m setup                          # tools, then licenses and models for the recommended profile
    uv run python -m setup --profile images         # images only (FLUX Klein, text encoder, VAE)
    uv run python -m setup --models-dir "/Volumes/T7/Backlot models"   # models on another drive, saved in config.json
    uv run python -m setup --dry-run [--json] [--offline]              # the plan, unchanged from ticket 11/12

Dev transformer finding (read only, ~/video-gen/ltx-2-mlx at the pinned commit): keep it. `generate --two-stage`, which Backlot runs for Final quality (server.py `run_video`, quality "final"), is `TI2VidTwoStagesPipeline`: it loads `transformer-dev.safetensors` for stage 1 (`_load_dev_transformer`, ti2vid_two_stages.py) and fuses `ltx-2.5-22b-distilled-lora-450-bf16.safetensors` into it for stage 2; the CLI help says it "needs a pack with the dev transformer and the distilled LoRA". `generate --distilled` (Draft) and `extend --distilled` (`ExtendDistilledPipeline`, a `DistilledPipeline`) load `transformer-distilled.safetensors` only. So every LTX file stays in the manifest and the profile sizes are unchanged: images 20.3 GB, full 105.5 GB. Dropping dev (and the distilled LoRA) would save about 29.5 GB only if Final quality moved to `--distilled`, which is a product decision.

Ran for real: one tiny non-gated file through the real downloader path, `HubDownloader()("mlx-community/Qwen3.5-9B-8bit", "config.json", ...)` into /private/tmp/backlot-t13-real (3331 bytes, 0.4 s; the progress bridge received huggingface_hub's own bar updates [0, 3331]; the plan then reported the file present), then deleted the folder. `HubAccessChecker` answered granted for both gated repos (metadata only). `hf auth login --help` runs from the venv. No model weights were downloaded, no real sign-in was run, the token was not touched, nothing rendered.

Tests: setup_test.py 69 checks (21 new), with a fake downloader (sparse files in Hugging Face's partial-file layout), access checker, browser opener, sign-in, clock and sleep; a guard makes any test that reaches the real downloader, login or browser fail. New checks: missing access opens the license page, explains the click and waits until access flips, downloading only after; Ctrl+C while waiting cancels without downloading (and through the CLI prints the cancel message); not signed in runs the sign-in once, explained, and a sign-in that does not take stops with a fix; present files are not downloaded or touched; a cached file is hard-linked, or copied when the link fails across drives; a second run downloads nothing; a dropped download stops with a fix, keeps the partial, the plan sees it, and the rerun resumes from it; the token (one that does not look like `hf_...`, so only exact redaction catches it) never appears in stdout, stderr or logs although the downloader's error and the sign-in both hand it back; model storage on an external folder works directly and through `--models-dir`, saved in config.json and read back by a dry run; the images profile fetches exactly the three FLUX files; each model shows size, progress and time left; the progress bridge works with huggingface_hub's real `_create_progress_bar`. Smoke test 149/149 (`STUDIO_TEST_PORT=8813`).

Open points: the gated license wait and the real sign-in were only exercised with fakes (both gated repos are already granted on the dev Mac); ticket 16's clean account is the real test. Downloads use the repo's main revision, so if a model's maker updates a file, its size no longer matches the manifest and setup stops with "report it" (pinning revisions is a possible follow-up). Xet-backed downloads may keep a chunk cache under ~/.cache/huggingface, which was not measured. `hf_hub_download` in local-dir mode leaves a small `.cache/huggingface` folder inside each model folder (metadata for resume and later checks).
