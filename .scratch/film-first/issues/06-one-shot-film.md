# 06: One moment makes a one-Shot Film

**What to build:** When the brief says the prompt is one moment, the Film is a single Shot planned with Director's staging rules (ending first, the first frame shows the state before the action, one action, one camera move), as long as the video model allows. This is what Director does today, reached from the Film prompt.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/film-first/spec.md`

- [ ] A one-moment prompt gives one Shot, with a last frame when the ending must be exact
- [ ] Its length may reach the video model's longest clip
- [ ] The staging rules from `director_system.txt` are in the one-Shot prompt
- [ ] Smoke test: one-moment brief gives a Film with one Shot and no story step
- [ ] Real check against a Director Shot of the same idea, both kept for the owner to compare
