# 03: Any medium: animation, anime or live action, from the prompt

**What to build:** The system prompts stop saying "animated film". The medium and look come from the brief, so anime, a 3D animated feature style, hand-drawn styles and live action or photorealism all work. A studio named for its style becomes a description of that style; its characters and films are never copied.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/film-first/spec.md`

- [x] No system prompt in `outline.py` fixes the medium
- [x] The Film's `look` keeps the Creator's own style words
- [x] A studio style name is rewritten as a style description in the look
- [x] Smoke test: the stand-in's look follows the brief's medium
- [ ] Real check: the same idea as anime, as a 3D animated feature style and as live action gives three clearly different Storyboards

## Comments

Built 2026-12-23 on stand-ins and canned planner replies; the real check is still open.

- `outline.describe_style` turns a studio or film that is named as a style ("like a Pixar film", "Ghibli-style", "in the style of a 1990s Disney movie") into a description of that style, keeping a decade. A name on its own in running text is left alone ("a family visits Disney World", "Laika the space dog"); in the brief's `medium` and `look`, which are already statements of style, the bare name counts. Seven names are known (`STUDIO_STYLES`); any other studio or title passes through as the Creator wrote it.
- It is applied to the idea before the story is written, to the look, and to cast specs, place specs and frame captions, so the name does not reach a picture by another route. The story prompt also tells the planner a studio is a request for style only, never for its characters, titles or places.
- `outline.keep_stated` puts the stated medium and look in front of the planner's look sentence when the planner left them out (spacing, hyphens and case do not count as a difference). If the planner wrote a look that contradicts the stated medium, both end up in the sentence with the Creator's first; it is not re-asked.
- A code review found that `run_outline` overwrote the brief with the story prompt (from ticket 02), which crashed every real Film at this step. Fixed, and `outline_checks` in the smoke test now runs the real `run_outline` with canned planner replies.
