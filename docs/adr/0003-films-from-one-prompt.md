# Films from one prompt are the largest story unit

Decided 2026-12-23. This replaces one line of ADR 0002, which kept Scenes as the largest story unit and left episodes out.

The Creator wants to make short films and episodes from a single prompt and accepts that this Mac needs hours or days for them. So the studio gains a Film: an Outline written by the local planner in layers (story, then scenes, then each scene's Shots), cast and place pictures, a Storyboard the Creator approves, then one video per Shot and a join. A Film is driven from its own record, so a failed step, a restart or a redraw carries on from where it stopped.

The rules built in come from the tool makers' own guides and from published pipelines (sources in HANDOFF.md): one action and one camera move per Shot; Shots of 2 to 5 seconds; every first frame drawn from the original cast and place pictures, never from another Shot's last frame; each character's description pasted word for word into every picture; a last frame only where the ending must be exact, drawn from the first frame with one change; video prompts that describe motion and camera only.

## Consequences

Still out, as in ADR 0002: lip-sync, dubbing, consistent voices, generated music, LoRA or likeness training. A Film's picture works; dialogue-driven stories are its weak point.

Not built yet, and the measured gap to the published pipelines: several candidates per Shot chosen by a vision check, multi-view character sheets, colour matching between Shots, and frame-rate interpolation. A Film's scenes are planning units in its Outline; they are not Scene records and cannot be edited with the Scene tools.

A Film is for original stories in a chosen style, not for recreating an existing studio's characters or films.
