# Spec: Backlot v1 (public launch)

Status: ready-for-agent

Scope and vocabulary come from `CONTEXT.md` and ADRs 0001 (local only, solo Creator, Mac first) and 0002 (feature scope). Terms in **bold** are glossary terms.

## Problem Statement

A Creator who wants to make images and short films with open models on their own Mac has no single, polished place to do it. The cloud studios (Higgsfield, ChatGPT Images) are good, but they cost credits, need an account and send everything to a server. The local tools are node graphs or single-model scripts that make one clip at a time with no story flow, no way to carry a character across shots and no way to fix part of an image.

The current app already makes images, videos and single Director **Shots** locally. It cannot yet tell a short story across several Shots, remove an unwanted object, make a clip longer, or let the Creator keep and reproduce exactly how something was made. It also still carries a working name that collides with an existing project, and it only runs on the machine it was hand-built on: its paths point at one person's folders, it needs a separately installed desktop app with models placed by hand, and about 105 GB of models must be found, licensed and downloaded without guidance. A stranger who finds it on GitHub could not get it running.

## Solution

Backlot v1: the existing studio, renamed and extended with four things a solo Creator reaches for first, plus what a public launch needs.

1. **Scenes**: the Creator builds a short story from several Director Shots. Each new Shot is linked to the previous one by a **Join**: a **Continue** starts exactly on the previous Shot's final frame; a **Cut** changes the angle with the same **Elements** and look but no shared frame. The Scene assembles into one video.
2. **Region edit and Remove**: the Creator paints an area of an image and describes a change, or paints an object and removes it. Each result is a new version of the same **Generation** with undo and redo.
3. **Extend**: the Creator makes an existing video longer from its last moment, keeping what is already there.
4. **Recipes**: the Creator copies how any Generation was made as plain text and pastes it back later to reproduce or remix it.
5. **One-command install**: a new Creator runs one command in Terminal. A setup step checks their Mac, installs everything Backlot needs into its own folder, walks them through the two model licenses, downloads only the models their Mac can use, and finishes by opening Backlot in the browser. After that, `backlot` starts it and `backlot stop` quits it. No separate desktop app, no Homebrew, no hand-placed models.
6. **Launch readiness**: the name Backlot everywhere the Creator sees it, a README with measured hardware tiers, honest limits and a demo, and the smoke test passing.

Everything stays **Local**: no network after models are downloaded, no accounts, no credits.

## User Stories

### Scenes

1. As a Creator, I want to start a Scene from a Director Shot I already like, so that I can grow a single moment into a short story.
2. As a Creator, I want to add a next Shot to a Scene with "Continue", so that the story carries on from exactly where the last Shot ended.
3. As a Creator, I want to add a next Shot with "Cut", so that I can show the same moment from a new angle, like a close-up after a wide shot.
4. As a Creator, I want a Continue Shot's plan to start from the previous Shot's final frame without regenerating it, so that the join is seamless and I do not wait for a frame I already have.
5. As a Creator, I want a Cut Shot to keep the same Elements, style, genre, color and aspect ratio as the Scene, so that it looks like the same film.
6. As a Creator, I want Director to know what happened in the previous Shot when planning the next one, so that the story and continuity hold (who is where, what they hold, the light).
7. As a Creator, I want to write only "what happens next" for a new Shot, with who and where carried over from the Scene, so that I do not retype the setup each time.
8. As a Creator, I want to review and edit the Plan of each new Shot before it renders, as with a single Shot, so that I stay in control of every Shot.
9. As a Creator, I want to see the Shots of a Scene in order with their Joins, so that I understand the structure of my story at a glance.
10. As a Creator, I want to reorder or remove a Shot before assembling, so that I can fix the story without starting over.
11. As a Creator, I want to replace one Shot in a Scene with a new take, so that one weak Shot does not force me to redo the others.
12. As a Creator, I want to be warned when replacing a Shot would break the Continue join of the Shot after it, so that I do not create a visible jump by accident.
13. As a Creator, I want to assemble the Scene into one video with one click, so that I get a single file to watch or share.
14. As a Creator, I want the assembled video to keep each Shot's own sound, so that the dialogue and effects stay in sync.
15. As a Creator, I want the assembled video to be a Generation in my Library like any other, so that I can like it, collect it, download it and find it later.
16. As a Creator, I want assembling to keep every original Shot, so that I can reassemble differently later.
17. As a Creator, I want to see an estimated render time before I approve each Shot, so that I can plan my time on my own machine.
18. As a Creator, I want Scene Shots to queue like any other job and run one at a time, so that my Mac is not overloaded.
19. As a Creator, I want a Scene to survive quitting and reopening the studio, so that I can build a story over several sittings.
20. As a Creator, I want to name a Scene, so that I can find it among my other work.
21. As a Creator, I want to search and filter Scenes alongside my other Generations, so that organizing stays in one place.
22. As a Creator, I want to delete a Scene and choose whether its Shots go to the Trash too, so that I do not lose Shots I want to keep.

### Region edit and Remove

23. As a Creator, I want to paint over an area of an image and describe what should change there, so that I can fix one part without touching the rest.
24. As a Creator, I want everything outside my painted area to stay pixel for pixel the same, so that I can trust the edit not to drift.
25. As a Creator, I want to paint over an object and press Remove without writing anything, so that I can erase unwanted things quickly.
26. As a Creator, I want a removed object's area filled with what plausibly belongs behind it, so that the result looks natural.
27. As a Creator, I want each Region edit or Remove to become a new version of the same image with undo and redo, so that I can step back if I do not like it.
28. As a Creator, I want to adjust the brush size and erase parts of my painted area before applying, so that I can mark the area precisely.
29. As a Creator, I want to be told clearly if my painted area could not be used, so that I am not left wondering why nothing happened.
30. As a Creator, I want the masks I paint kept out of my Uploads, so that my Library stays clean.

### Extend

31. As a Creator, I want to extend any finished video by a number of seconds, so that a moment can play out longer.
32. As a Creator, I want to describe what happens in the extra seconds, so that the extension continues the story the way I intend.
33. As a Creator, I want the extended video to start with the original clip unchanged, so that I keep what I liked.
34. As a Creator, I want the extended video to be a new Generation and the original kept, so that I can compare and choose.
35. As a Creator, I want an estimated time for the extension before it runs, so that I know what I am committing my Mac to.
36. As a Creator, I want to extend the last Shot of a Scene, so that my story can end on a longer beat.

### Recipes

37. As a Creator, I want to copy the Recipe of any Generation as plain text, so that I can keep a record of exactly how it was made.
38. As a Creator, I want a Recipe to include the prompt, every setting, the Presets, the seed and the Elements it used by name, so that it fully describes the Generation.
39. As a Creator, I want a Director Shot's Recipe to include its Plan, so that the whole Shot can be recreated, not just the video prompt.
40. As a Creator, I want to paste a Recipe back into the studio and have every field and setting filled in, so that I can reproduce or remix it.
41. As a Creator, I want a pasted Recipe that names an Element I do not have to load anyway and tell me which Element is missing, so that I can add it instead of silently getting a different result.
42. As a Creator, I want a pasted Recipe that is not valid to be rejected with a plain reason, so that I know it was not applied.
43. As a Creator, I want Recipes to be readable by a person, not only by the studio, so that I can share them in a note or a message.
44. As a Creator, I want a Recipe to carry no images and no personal file paths, so that sharing one reveals nothing about my machine.

### Launch readiness

45. As a Creator, I want Backlot to be called Backlot in the terminal command, the browser tab and the page, so that the name is consistent.
46. As a Creator, I want my existing Generations, Elements, Collections and jobs to keep working after the rename, so that I lose nothing.
47. As a visitor on GitHub, I want a README that says in one line what Backlot is and that nothing leaves my Mac, so that I know at once whether it is for me.
48. As a visitor, I want the README to state which Macs are supported for images and for video, with numbers that were actually measured, so that I do not install something that will not run.
49. As a visitor, I want a short demo video of a Director Scene in the README, so that I can see the quality before installing.
50. As a visitor, I want honest limits listed (render times, model sizes, what is not supported), so that my expectations are right.
51. As a visitor, I want the README to show the install as one command I can copy, so that getting started is obvious.
52. As a contributor, I want a fast smoke test that needs no models, so that I can check my change in seconds.

### One-command install

53. As a new Creator, I want to install Backlot by pasting one command into Terminal, so that I do not have to follow a long list of steps.
54. As a new Creator, I want the installer to check my Mac first (Apple Silicon, memory, free disk, macOS version) and tell me plainly what I can run, so that I do not download 100 GB for something my Mac cannot use.
55. As a new Creator on a 16 GB Mac, I want an "images only" install that skips the video and planner models, so that I can still use Backlot.
56. As a new Creator, I want to see the total download size and disk space needed before anything downloads, so that I can decide whether to go ahead.
57. As a new Creator, I want the installer to set up every tool Backlot needs inside Backlot's own folder, without asking me to install Homebrew, Python or a separate desktop app, so that nothing else on my Mac changes.
58. As a new Creator, I want the installer to open the license pages for the gated models and tell me exactly what to click, so that I can accept them without hunting.
59. As a new Creator, I want to sign in to Hugging Face once during setup, with the installer explaining why, so that the gated models can download.
60. As a new Creator, I want my Hugging Face token stored only where Hugging Face's own tools keep it and never printed or sent anywhere else, so that my account stays safe.
61. As a new Creator, I want to see download progress per model with sizes and time left, so that I know the installer has not stalled.
62. As a new Creator, I want an interrupted download to resume where it stopped when I run the installer again, so that a dropped connection does not cost me hours.
63. As a new Creator, I want the installer to reuse models I already have (for example from Hugging Face's cache), so that I do not download them twice.
64. As a new Creator, I want the installer to finish by running a quick self-check and opening Backlot in my browser, so that I know it works.
65. As a new Creator, I want a clear message and a suggested fix when any install step fails, so that I can recover without reading code.
66. As a Creator, I want to start Backlot with one command, `backlot`, which opens the page in my browser, so that daily use is quick.
67. As a Creator, I want `backlot stop` to quit Backlot and free its memory, so that my Mac is mine again.
68. As a Creator, I want `backlot` to tell me when it is already running and just open the page, so that I never start two copies.
69. As a Creator, I want to run the installer again later to add the video models after starting with images only, so that I can grow into the full setup.
70. As a Creator, I want to update Backlot with one command, keeping my Library, Elements and settings, so that updates are safe.
71. As a Creator, I want to uninstall Backlot with one command that removes its tools and, only if I confirm, its downloaded models and my Library, so that I can clean up fully or keep my work.
72. As a Creator, I want to choose where the large models are stored (for example an external drive), so that I can install on a Mac with a small internal disk.

## Implementation Decisions

- **Scene** is a new persistent record alongside jobs, holding its name, settings shared by all its Shots (Elements, Presets, aspect ratio, resolution, quality, frame rate, spoken language) and an ordered list of entries, each a Director Shot plus the Join that links it to the previous entry. The first entry has no Join.
- A **Continue** Shot reuses the previous Shot's final frame file as its start frame: the Director pipeline skips rendering a start frame when one is supplied. Its Plan's start frame caption is replaced by a description of that existing frame, so the planner reasons from what is actually there.
- A **Cut** Shot renders its own start frame and final frame as today, with the Scene's Elements as references.
- The planner receives a short summary of the previous Shot (its Plan's final frame and motion) and the Join type as extra brief context, so continuity is planned, not hoped for. The planner's output format does not change.
- Director's final frame takes identity only from the Elements, never the start frame as a reference. A real render showed that FLUX Klein copies a referenced start frame's pose and composition. This fix is handed to the UI overhaul work and must be in place before Scenes are built on it.
- **Assembly** concatenates the Shots' videos in order with their sound into one video, re-encoded to a common size and frame rate taken from the Scene. It is a queued job like any other and produces a new Generation; originals are untouched. Assembly is plain ffmpeg, so it is fast and needs no model.
- **Region edit** is the masked edit on the existing edit endpoint (painted PNG mask, white means change), which is landing with the UI overhaul work. **Remove** is a Region edit with an empty description and a fixed removal instruction ("remove what is in the area and fill it with what belongs behind it, matching the surroundings"). No new endpoint.
- **Extend** is a new video operation on a finished video Generation: length to add in seconds and an optional description. It runs LTX's extend command in distilled mode, which computes only the new window, so cost follows the added seconds. It produces a new Generation; the original is kept. Its estimate follows the same measured-time model as Director.
- **Recipe** is a versioned, human-readable text block (a short header line naming Backlot and the Recipe version, then the fields) generated from a Generation's stored params. Elements appear by name only; uploaded and generated images appear as "(your image)" placeholders, never paths. Pasting goes through one parse endpoint that returns either the filled request plus a list of warnings (missing Elements, ignored placeholders) or a plain rejection reason.
- **Rename**: the visible name becomes Backlot (page title, header, terminal command, README, glossary already done). Runtime data stays where it is and keeps working; the repo folder rename and the old-path symlink are done once, when no other session is editing the checkout.
- **Command line first, no app bundle**: Backlot is started and stopped with a `backlot` command that opens the browser page; the page is the whole interface. The hand-built Dock app is retired. A signed and notarized Mac app is deferred until after launch, because unsigned apps trigger Gatekeeper warnings and signing needs a paid developer account and notarization on every release.
- **One install command**: the README shows a single copyable command that fetches Backlot and runs its setup. Setup is idempotent: running it again resumes downloads, adds missing pieces and never duplicates or deletes the Creator's work.
- **Self-contained tools**: setup installs its own copy of uv and ffmpeg (static builds) and creates Backlot's Python environments inside Backlot's own folder. It does not require Homebrew, a system Python or administrator rights.
- **No separate desktop app**: ComfyUI runs headless inside Backlot's own environment, started and stopped by Backlot on a local port, instead of depending on the Comfy Desktop app. Models go straight into the folders it reads, with no manual placement.
- **One config, no hard-coded home paths**: every location (the Library, outputs, model storage, the LTX runner) comes from one config file written by setup, with defaults under Backlot's folder. Model storage can point anywhere, including an external drive. Existing installs keep working through a migration that writes today's locations into that config.
- **Install profiles**: "images" (FLUX Klein distilled, its text encoder and VAE, about 20 GB, works on 16 GB Macs) and "full" (adds LTX-2.5 int8 and the Qwen planner, about 105 GB total). Models Backlot does not use (the FLUX base model and the prompt upsampler) are not downloaded. Setup recommends a profile from the memory it detects and states sizes before downloading.
- **Gated models**: setup checks access to each gated Hugging Face repository; if access is missing it opens the license page, explains the click, and waits. Sign-in uses Hugging Face's own login flow, so the token is stored where Hugging Face's tools keep it; setup never prints, logs or copies the token.
- **Downloads**: through Hugging Face's own downloader, which resumes partial files and reuses the shared cache, so existing downloads are found rather than repeated.
- **Self-check**: setup ends by running the smoke test (no models) and a one-image check if the images profile is present, then starts Backlot and opens the page.
- **Built to carry over**: v1 installs and runs on Apple Silicon Macs only (ADR 0001; the video model and the planner run on MLX, which exists only there). The install command, the `backlot` command and the config are still written so that a later Windows or Linux backend needs new model runners and install profiles, not a new installer or launcher: platform checks happen in one place, and nothing assumes macOS-only tools outside the Mac-specific steps.
- **Update and uninstall**: `backlot update` fetches the new version and reruns setup without touching the Library. `backlot uninstall` removes Backlot's tools and environments, and asks separately before deleting models and the Library.
- **Runners stay behind a seam** (ADR 0001): the image, video, extend, plan and assembly runners each take a job and return a result, so test mode and a future NVIDIA backend can swap them.
- **Hardware tiers** (ADR 0002): 16 GB images only, 32 GB and up for video and Director, 48 GB recommended. The README states only measured numbers; anything unmeasured is labelled as expected.

## Testing Decisions

- One seam: the HTTP API with test mode on, driven by the smoke test. Test mode runs a separate server on its own port with its own job list and a copy of the Elements, and replaces FLUX, LTX, extend and the planner with instant ffmpeg stand-ins and a canned Plan.
- Each stand-in records on the job what the real runner would have received (start image, end image, extend source and length, prompt), so tests assert behaviour through the API rather than inspecting internals. The smoke test already reads the job's prompt this way.
- A good test drives the API like the Creator's page would and checks what comes back: job status, the Generation and its files, versions, warnings. It never reaches into module internals or the real models.
- Planned checks: a Continue Shot's video uses the previous Shot's final frame as its start image and renders no new start frame; a Cut Shot renders its own; an assembled Scene is one video whose length is the sum of its Shots and whose originals still exist; reordering and removing Shots changes the assembly; replacing a Shot before a Continue returns a warning; Remove with no description becomes a new version and undo returns the previous one; a JPEG or unreadable mask is rejected; Extend produces a longer new Generation and keeps the original; a copied Recipe pasted back yields the same request; a Recipe naming a missing Element loads with a warning; a malformed Recipe is rejected; a Recipe contains no file paths; the page and options answer as Backlot.
- Prior art: the smoke test, which already covers images, video, plans, Director renders, Collections, estimates, camera and speed Presets, prompt enhance and masked edits.
- The installer is tested through its own seam: setup runs with a dry-run option that performs every check and decision (hardware detection, profile choice, sizes, which models are present, which licenses are missing) and prints the plan without downloading. Tests run it against fake machine facts and a fake model folder and assert the plan. A full install is checked by hand on a clean macOS user account before launch, once per profile.
- Real-model checks are not part of the suite. They are run by hand, with the Creator's agreement, only for quality questions such as join smoothness, removal quality and memory per hardware tier.

## Out of Scope

Per ADRs 0001 and 0002: accounts, credits, cloud models, sharing feeds and publishing, episodes, series and script import, lip-sync, dubbing, video upscale, generated music and sound effects, likeness or LoRA training, transparent backgrounds, and NVIDIA support.

Also out for v1: a signed and notarized Mac app, a Homebrew formula, and installers for Windows or Linux.

Deferred to after launch (in scope for the product, not for v1): Retake, outpaint and resize, image upscale, sketch to image, looping GIF export, Character sheets, trim, music import when assembling a Scene, click-to-select regions, and template preview thumbnails.

## Further Notes

- The UI overhaul work currently owns the page and server files and is landing camera Presets, prompt enhance and the masked edit. Scenes, Remove, Extend and Recipes build on top of that branch once it is merged, not alongside it.
- Measured so far, all on a 48 GB M5 Pro: a Director plan takes 19 to 25 s; a 480p 16:9 5 s draft Shot takes about 6 min end to end, with each reference frame taking about 2 min, longer than the current estimate assumes. The estimate needs recalibrating as part of this work.
- Name: Backlot was checked against GitHub only, not trademarks. A trademark check belongs before the public launch.
