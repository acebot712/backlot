# 10: Headless ComfyUI inside Backlot

**What to build:** Backlot runs ComfyUI itself, headless, in its own environment and on a local port, starting it when an image is needed and stopping it on quit. The Comfy Desktop app is no longer needed, and models are read from Backlot's model storage.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Image Generations, Edits and Director frames work with Comfy Desktop closed or uninstalled
- [ ] ComfyUI starts automatically when needed and stops with `backlot stop`
- [ ] Models are read from the configured model storage
- [ ] Existing Comfy Desktop installs are not modified
- [ ] Status in the page reflects Backlot's own ComfyUI
