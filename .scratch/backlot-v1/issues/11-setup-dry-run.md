# 11: Setup dry run: machine check and install plan

**What to build:** Setup can run in dry-run mode: it checks the Mac (Apple Silicon, memory, free disk, macOS version), recommends the images or full profile, and prints the plan: what will be installed, which models are already present, which licenses are missing, and the total download size and disk space. Nothing is downloaded or changed.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] A non-Apple-Silicon machine gets a clear message that v1 needs Apple Silicon
- [x] 16 GB machines are recommended the images profile; 32 GB and up the full profile
- [x] The plan lists each model with its size and whether it is already present
- [x] Missing gated-model access is listed with the license page to visit
- [x] Dry run changes nothing on disk
- [x] Tests run the dry run against fake machine facts and a fake model folder and assert the plan
- [x] Platform checks live in one place so other platforms can be added later

## Comments

Done on branch ticket/11. New `setup/` package; nothing outside it changes behaviour except `config.load(..., write=False)`, which works out the locations without writing `config.json` (the dry run uses it).

Modules:
- `setup/machine.py`: the one place that asks the OS about hardware. `gather(target)` returns `MachineFacts` (system, arch, apple_silicon, memory_bytes, os_version, free_bytes, disk_path; free disk measured at the nearest existing folder above model storage). `support_problem(facts)` holds the platform rule ("v1 needs an Apple Silicon Mac"); `warnings(facts)` flags macOS older than 14. A Windows or Linux backend adds its rules here.
- `setup/manifest.py`: `MODELS` (id, name, Hugging Face repo, files with exact byte sizes from a working install, dest inside model storage, gated, license_url, optional config_key) and `PROFILES` ("images": flux-klein, flux-text-encoder, flux-vae, 20.3 GB; "full": adds ltx and planner, 105.5 GB). FLUX files keep the repo's folders (diffusion_models/, text_encoders/, vae/) at the top of model storage, the layout ComfyUI reads. LTX goes to `ltx-2.5-mlx-q8/` and the planner to `qwen3.5-9b-mlx-8bit/`, or wherever config.json's ltx_model / planner_model point. No FLUX base model, no prompt upsampler.
- `setup/plan.py`: `build_plan(facts, models_dir, profile=None, hf_cache=None, check_access=None, locations=None) -> Plan`. Reads only.
  - `Plan`: machine, supported, problem, recommended, profile, models_dir, models (`ModelCheck` each: model, dest, files, access, state present/partial/missing, download_bytes), licenses_needed (one per gated repo still lacking access), warnings, steps, extra_bytes (room the tools step can add), and download_bytes, disk_needed_bytes, disk_short, ready, `to_dict()`.
  - `FileCheck.state`: present (right size at dest), in_cache (right size in the Hugging Face cache, main revision first), partial (shorter file at dest, only the rest counts), missing.
  - `steps` is what tickets 12 to 14 execute, in order: `accept_license` (repo, url), `use_cached` (source in the cache, dest), `download` (repo, file, dest, bytes left).
  - License access is asked once per gated repo, only when something from it still needs downloading, through an injectable `check_access(repo)`. The default `HubAccessChecker` calls Hugging Face's `/api/models/<repo>/auth-check` (metadata only) with the token from where Hugging Face's tools keep it; the token is never printed or stored. States: granted, missing, not_signed_in, unknown (offline).
  - Recommendation: unsupported machine gets no profile; under 32 GB gets images; 32 GB and up gets full. Choosing full on a smaller Mac adds a warning.
- LTX repo id: `dgrauet/ltx-2.5-mlx-q8` (ltx-2-mlx README, LTX-2.5 section). Its docs do not say gated, but the Hugging Face API reports `gated: auto` for it (as for the FLUX repo), so it is marked gated with license page https://huggingface.co/dgrauet/ltx-2.5-mlx-q8 (LTX-2.x Community License). The planner is not gated.

CLI:

    uv run python -m setup --dry-run [--profile images|full] [--models-dir PATH] [--json] [--offline]

Model storage comes from config.json (read, never written) unless --models-dir is given. Exit 0 when the install could go ahead, 1 when the machine is unsupported or the disk is short, 2 without --dry-run (the install itself comes in tickets 12 to 14).

Tests: `setup_test.py` (plain Python, 28 checks, `uv run python setup_test.py`), also run by `smoke_test.py` (now 53/53). Fake machine facts, a fake model folder of sparse files, a fake Hugging Face cache and a fake access checker: 16 GB gets images, 32 and 48 GB get full, Intel and Linux get the Apple Silicon message and a non-zero exit, present / in-cache / partial files are detected, totals leave out what is present, missing access lists the license page, open models are never checked, short disk warns, and the CLI leaves a directory snapshot unchanged and writes no config.json.

Sample dry run on the dev Mac, pointed at the existing model folder:

    $ uv run python -m setup --dry-run --offline --models-dir ~/video-gen/models
    Backlot setup. Dry run: nothing is downloaded or changed.

    This Mac
      Chip       Apple Silicon
      Memory     48 GB
      System     macOS 26.7.3
      Free disk  226.2 GB (at /Users/abhijoysarkar/video-gen/models)

    Profile: full (images, video and Director), recommended for 48 GB

    Models (stored in /Users/abhijoysarkar/video-gen/models)
      FLUX 3 Klein (distilled)                     11.1 GB  missing
      FLUX text encoder (Qwen3-VL 4B)               8.9 GB  missing
      FLUX VAE                                     0.34 GB  missing
      LTX-2.5 video (int8 MLX)                     74.7 GB  present
      Director planner (Qwen 3.5 9B, 8-bit MLX)    10.5 GB  present

    Licenses to accept
      Open each page and click "Agree and access repository":
      black-forest-labs/flux-3-image-klein-comfy  https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy  (access not checked: offline or Hugging Face unreachable)

    Download     20.3 GB
    Disk needed  20.3 GB of 226.2 GB free

Without --offline on this Mac both gated repos answered granted, so the license section reads "Licenses: all accepted, or not needed for what is already here".

Open points for later tickets: the LTX pack includes both transformer-dev and transformer-distilled (20.6 GB each); Backlot renders with distilled, so ticket 13 could skip dev (about 20 GB less) if extend and the other modes it uses do not need it. The macOS 14 minimum is a warning, not a stop, and is unmeasured.
