# 14: One-command install, self-check, update and uninstall

**What to build:** A new Creator pastes one command from the README; it fetches Backlot, runs setup end to end, runs a self-check (the smoke test plus a one-image check on the images profile) and opens Backlot in the browser. `backlot update` updates without touching the Library. `backlot uninstall` removes Backlot's tools and asks separately before deleting models and the Library. The Creator can rerun setup later to add the video models.

**Blocked by:** 03, 13

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] One copyable command installs and opens Backlot
- [ ] Setup ends with a passing self-check before opening the page
- [ ] Rerunning setup can switch an images install to full
- [ ] `backlot update` keeps Generations, Elements, Collections and settings
- [ ] `backlot uninstall` asks separately for models and for the Library, and keeps both unless confirmed
