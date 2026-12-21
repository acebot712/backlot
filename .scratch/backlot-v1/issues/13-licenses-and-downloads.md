# 13: Licenses, sign-in and model downloads

**What to build:** Setup gets the models for the chosen profile. For gated models it opens the license page, explains the click and waits; sign-in uses Hugging Face's own login, and the token is never printed, logged or copied. Downloads show progress per model, resume after interruption, reuse models already in the shared cache, and can go to an external drive.

**Blocked by:** 12

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Missing license access opens the right page and setup waits until access works
- [ ] Sign-in uses Hugging Face's own login flow; the token never appears in output or logs
- [ ] Each model shows size, progress and time left
- [ ] Interrupting and rerunning setup resumes partial downloads
- [ ] Models already in the cache are reused, not downloaded again
- [ ] Models Backlot does not use (FLUX base model, prompt upsampler) are never downloaded
- [ ] Model storage on another drive works
