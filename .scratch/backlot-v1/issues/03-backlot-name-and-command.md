# 03: Backlot name and the backlot command

**What to build:** Backlot is called Backlot everywhere the Creator sees it: page, browser tab and header. The Creator starts it with `backlot`, which starts the server (and its model services) and opens the page, or just opens the page when it is already running. `backlot stop` quits it cleanly and frees memory. These replace the old start and stop scripts.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Page title and header read Backlot
- [ ] `backlot` starts Backlot and opens the browser; running it again does not start a second copy
- [ ] `backlot stop` cancels running work, frees model memory and exits; it is safe when nothing is running
- [ ] Existing Generations, Elements, Collections and jobs still appear after the rename
- [ ] Smoke test checks the options or page report the name Backlot
