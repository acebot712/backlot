# 04: Saved locations and props join the Film

**What to build:** `@Name` in a Film prompt brings any Element, not only characters. A saved location is used as the place picture for the place the planner puts it in. A saved prop is a reference picture for every Shot that names it.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/film-first/spec.md`

- [ ] A location Element replaces the drawn place picture and no place step is queued for it
- [ ] A prop Element is among the references of the Shots that name it
- [ ] The Film view shows given places and props with their own pictures
- [ ] Smoke test covers a Film with a character, a location and a prop Element
