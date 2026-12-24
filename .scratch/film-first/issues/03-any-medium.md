# 03: Any medium: animation, anime or live action, from the prompt

**What to build:** The system prompts stop saying "animated film". The medium and look come from the brief, so anime, a 3D animated feature style, hand-drawn styles and live action or photorealism all work. A studio named for its style becomes a description of that style; its characters and films are never copied.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/film-first/spec.md`

- [ ] No system prompt in `outline.py` fixes the medium
- [ ] The Film's `look` keeps the Creator's own style words
- [ ] A studio style name is rewritten as a style description in the look
- [ ] Smoke test: the stand-in's look follows the brief's medium
- [ ] Real check: the same idea as anime, as a 3D animated feature style and as live action gives three clearly different Storyboards
