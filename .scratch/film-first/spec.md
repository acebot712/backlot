# Spec: Film first (one prompt makes the film; Director folds into Film)

Status: ready-for-agent

Scope and vocabulary come from `CONTEXT.md` and ADRs 0001 (local only), 0002 (feature scope) and 0003 (Films from one prompt). Terms in **bold** are glossary terms. Written 2026-12-23 from the owner's ask.

## Problem Statement

Backlot has two ways to make planned video. **Director** makes one **Shot** from three fields (who, where, what) with an editable plan. **Film** makes a whole story from one prompt: an **Outline**, cast and place pictures, a **Storyboard** to approve, a video per Shot and a join. A Creator has to know which one to pick, and neither does everything: Director cannot tell a story, and Film cannot do several things Director can.

The owner's goal, in their words: making films, movies, anime, Disney-style or Pixar-style pieces should be as simple as possible, ideally from a single good prompt. The Creator may state anything in that prompt (duration, lighting, camera angle, style) or be very vague. Working out the rest is Backlot's job.

Today Film falls short of that in these ways (read from `studio/films.py`, `studio/outline.py`, `static/js/films.js` and the composer's Film bar):

- The length, shape, size and video model come from chips, not from the prompt. A prompt that says "a two minute film" is ignored in favour of the 30 s chip.
- The story prompt calls every film "a short animated film", so a live-action or photorealistic idea is pushed towards animation.
- Only character **Elements** named with `@` are used. A saved location or prop is ignored.
- At the Storyboard the Creator can redraw a frame from a new caption, but cannot change a Shot's action, camera move or length. Director's plan lets them edit all of these.
- A Film is at least 4 s and its Shots are 2 to 5 s. The single longer Shot that Director makes (up to 20 s on LTX-2.5) has no Film equivalent.
- A Film's scenes are not **Scene** records, so Extend, Retake and the Scene tools do not work on its Shots.
- Film has never been committed or timed on the real models.

## Solution

Film becomes the one way to make planned video, and Director's tab is removed once Film does everything Director does.

1. **The prompt is read first.** Before the story is written, the planner reads the prompt for anything the Creator stated: length, shape, look or medium, lighting, camera preferences, pacing, and whether it is one moment or a story. What is stated is kept exactly. What is left open is decided by Backlot. The Film bar's chips start at Auto and only override the prompt when the Creator sets one.
2. **Any medium.** The look is taken from the prompt: animation styles, anime, or live action and photorealism. A named studio's style is described as a style (for example "3D animated feature film style, soft global illumination"), never by copying that studio's characters or films (ADR 0003).
3. **All Elements count.** `@Name` brings a saved character, location or prop, with its own picture, into the Film.
4. **The Storyboard is the plan.** For each Shot the Creator can change the first frame, the last frame, the action, the camera move and the length, and only what depends on the change is made again.
5. **One Shot is a Film too.** A prompt that describes a single moment gives a one-Shot Film, as long as its video model allows, planned with the staging rules Director's planner uses today.
6. **A Film's Shots can be extended and retaken** with the tools Scenes already have.
7. **Director's tab goes away** and everything that pointed at it points at Film. Old Director Shots and Scenes in the Library stay and still open.

The pause at the Storyboard stays the default: it is where the Creator sees what a film will cost in time before any video renders.

## User Stories

1. As a Creator, I want to type one prompt and get a film, so that I do not have to fill in fields or pick settings.
2. As a Creator, I want to say "about a minute", "two minutes" or "a 10 second clip" in the prompt, so that the length follows my words.
3. As a Creator, I want to say nothing about length and get something short enough to finish soon, with the expected time shown before video renders.
4. As a Creator, I want to say "anime", "Pixar-style", "like a 1990s Disney film" or "shot on 35 mm, live action" and get that look in every picture.
5. As a Creator, I want lighting, camera or pacing I mention ("golden hour throughout", "slow push-ins", "handheld") to hold across the Film.
6. As a Creator, I want to say "vertical for phones" or "widescreen" and get that shape.
7. As a Creator, I want my saved characters, places and props (`@Name`) used with their own pictures.
8. As a Creator, I want to change what happens in one Shot, its camera move or its length at the Storyboard, and have only that Shot made again.
9. As a Creator, I want a single moment ("a fox lifts a lantern and the forest lights up") to come out as one well-staged Shot, the way Director does it today.
10. As a Creator, I want to make a finished Shot of a Film longer, or take it again, without remaking the Film.
11. As a Creator, I want one place to start planned video, so that I never choose between Director and Film.
12. As a Creator, I want my old Director Shots and Scenes to keep working after Director's tab is gone.
13. As an agent or script, I want `POST /api/films` to accept just a prompt and return what Backlot understood from it.

## Implementation Decisions

- **Brief reading** is one small planner call before the story (`outline.py`), returning a fixed JSON shape: `{"seconds": int or null, "shape": "16:9|9:16|1:1|4:3|3:4|21:9" or null, "medium": text, "look": text, "light": text, "camera": text, "pacing": text, "one_moment": bool}`. Empty or null means the prompt did not say. It is saved on the Film record as `brief` and returned by the API, so the page can show "Backlot read this from your prompt".
- **Precedence:** a chip the Creator set beats the prompt; the prompt beats Backlot's default. The API takes `seconds`, `size` and the rest as optional (null means Auto).
- **Default length** when neither says: 20 s for a story (about five Shots), one Shot for `one_moment`. Chosen because every Shot costs minutes on this Mac. The owner may change the number.
- **The stated look, light, camera and pacing** go into the story prompt as fixed requirements, and the stated look is the Film's `look` sentence unless it is too short to fix a style, in which case the planner extends it and keeps the Creator's words.
- **The word "animated" leaves the system prompts**; the medium comes from the brief. Live action uses the same pipeline with FLUX Klein drawing photorealistic frames.
- **Elements:** `films.create` keeps `given` for every Element kind. Characters work as now. A given location replaces the drawn place picture for the place the planner assigns it to. A given prop is passed as an extra reference to the Shots that name it.
- **Per-Shot edits** extend `films.redraw` (or a sibling `revise`) to accept `action`, `camera` and `seconds`. Changing them clears only that Shot's video and the join; changing a first frame also clears its last frame.
- **One-Shot Films:** `outline.py` lets a `one_moment` Film skip the story step and plan one Shot with the staging rules from `director_system.txt` (ending first, the first frame shows only the "before" state, one action, one camera move). Its length may go up to the video model's `max_seconds` (`VIDEO_CAN`), not the 5 s cap that story Shots have.
- **Extend and Retake** on a Film Shot reuse `studio/extend.py` and the existing retry path; the Film's step for that Shot points at the new video and the join is made again.
- **Removing Director** is the last ticket: the composer loses the tab; `POST /api/director/plan` and `/render` stay as API routes for existing Recipes and scripts and are marked deprecated in the OpenAPI text; ADR 0004 records the change and supersedes the "Director as the flagship" line of ADR 0002.
- Film keeps using FLUX Klein for every frame, because it is the only image model that reads reference pictures.

## Testing Decisions

- Every ticket adds checks to `smoke_test.py` on the test-mode stand-ins, driving the HTTP API (CONTRIBUTING.md). The planner stand-in (`standins.run_outline`) gains a canned brief so brief reading is covered without an LLM.
- Brief reading against the real planner is checked by hand on a fixed list of prompts (stated length, stated style, vague, one moment, vertical) and the results recorded in the ticket.
- One real Film is rendered end to end before the Director tab is removed, and its timings go in `HANDOFF.md`.

## Out of Scope

- Lip-sync, dubbing, consistent voices, generated music (ADR 0002 and 0003).
- Several candidates per Shot with a vision check, multi-view character sheets, colour matching, frame interpolation (listed as not built in ADR 0003).
- Recreating an existing studio's characters or films. Styles only.
- Parallel rendering. Jobs stay one at a time.

## Further Notes

- The Films code this spec builds on was written on 2026-12-23 and is still uncommitted in the working tree. Ticket 01 lands it first.
- Order of value for the owner's goal: tickets 02 and 03 are what make "one good prompt is enough" true. Tickets 04 to 07 are the parity with Director. Ticket 08 is the removal.
