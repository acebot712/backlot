# 07: Extend and retake a Film's Shot

**What to build:** A finished Shot of a Film can be made longer or taken again from the Film view, using the Extend and retry paths that exist. The Film's step points at the new video and the join is made again.

**Blocked by:** 05

**Status:** done

Spec: `.scratch/film-first/spec.md`

- [x] Retake remakes one Shot's video with a new seed and rejoins
- [x] Extend adds seconds to one Shot and rejoins
- [x] Extend is offered only where the Shot's video model can do it
- [x] Smoke test covers both

## Comments

Built 2026-12-23 on stand-ins; not yet used on a real Film.

- Naming: the glossary's Retake means regenerating one stretch of a video and keeping the rest. What this ticket calls a retake is a whole new take of the Shot, so in code and in the API it is "take again": `films.take_again`, `POST /api/films/{id}/take-again`, button "Take again".
- `POST /api/films/{id}/extend` `{"scene", "shot", "seconds", "prompt"?}` (`films.extend_shot`) queues an ordinary Extend of the Shot's video as part of the Film's Workflow. When it finishes, the Shot's, its Scene's and the Film's lengths grow and the Film is joined again.
- While the longer take is made the step keeps the take it had (`was`). If the Extend fails, is cancelled, or the studio restarts under it, the Shot gets that video back (`films.keep_takes`) and the Film says so.
- A Shot can be made longer only where LTX-2.5's distilled extend can render: the Film's video Model is LTX-2.5 and its size is on a 64-pixel grid (720p in 16:9, 9:16 or 1:1, or 1080p in 16:9). The Film view has `can_extend`. A default Film is 480p, where it is false: the "Make longer" button then explains and points to "Change Shot". A Shot never grows past its Model's longest clip.
- A Shot that was made longer may keep its length when its action or camera is changed, even past the 5 s of a story Shot.
- Not done: the page does not ask for what should happen in the added seconds (the API takes `prompt`); the 64-pixel rule is written in both `films.can_extend` and `extend.extend_params`.
