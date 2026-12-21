# Product

<!-- impeccable:product-schema 1 -->

Sources: the Creator's own brief (2026-12-21: "simple and intuitive enough for a non-technical person, yet feature rich and not boring; the UI should motivate creativity"), `CONTEXT.md`, `.scratch/backlot-v1/spec.md` and `docs/adr/`. Lines marked (inferred) were not confirmed in an interview; the Creator asked the agent to decide.

## Platform

web

## Users

One **Creator** on their own Apple Silicon Mac: a solo person making images, edits and short films with open models. After the public launch that includes people who are not technical: they found Backlot on GitHub, ran one install command, and now meet the page in their browser. They are not prompt engineers and do not know what a seed, a distilled model or a frame rate is (inferred from the brief). They come with an idea, a character they love or a photo, and want to see something beautiful quickly, then make it better.

## Product Purpose

Backlot (formerly Local Studio) is a personal image and video studio that runs entirely on the Creator's Mac: no account, no credits, nothing leaves the machine. It makes images (FLUX 3 Klein), edits them, makes video with sound (LTX-2.5), and plans whole shots with Director (a local Qwen planner). Success: a non-technical Creator makes something they are proud of in their first session, and keeps coming back because the studio keeps suggesting what to try next.

## Positioning

The only studio with Higgsfield-style creative tools (Director shots, Elements, camera moves, region edits) that runs fully local. Its cost is time on the Creator's own machine, not money, so the interface speaks in minutes, not credits.

## Operating Context

- Used in a browser tab at `http://127.0.0.1:8765`, started with the `backlot` command (spec).
- Jobs run one at a time on the GPU; an image takes about 1 to 2 minutes, a draft video several minutes, a Director shot 5 to 10 minutes. Waiting is part of the experience and must feel productive, not dead (inferred).
- Long sessions looking at images and video; color judgment matters.

## Capabilities and Constraints

- Image: prompt, references (`<ref_image_N>`), aspect, standard or base model, count, seed, style/genre/color Presets, Templates, Enhance prompt.
- Edit: instruction Edit and Region edit (painted mask), versions with undo and redo, Variation, Animate (image to video start frame).
- Video: start, end and look frames, length, resolution, draft or final, camera move, pacing and speed effects, spoken language.
- Director: who, where, what; editable Plan; renders start frame, final frame and video.
- Library: Generations, Uploads, Elements (@Name), Liked, Collections, search, sort.
- Coming in v1 (spec): Scenes with Continue and Cut Joins, Remove, Extend, Recipes, the `backlot` command. The design must leave room for them.
- Terms: use the glossary in `CONTEXT.md` (Generation, Element, Region edit, Library, Collection, Recipe, Shot, Scene). Avoid credits, assets, workspace.

## Brand Commitments

- Name: Backlot. The existing app icon (graphite tile, cream frame, amber sun, mountains and play button) is the only brand asset.
- No em or en dashes in any copy (Creator rule).

## Evidence on Hand

- Real Generations on this machine (foxes in a lantern forest, a brass lamp, a library) can illustrate the UI during development; none are licensed for marketing use (inferred).
- No testimonials, user counts or benchmarks exist. Render times are measured on one 48 GB M5 Pro; do not state others as fact.

## Product Principles

1. Start from an idea, not a form: the first thing a Creator sees invites them to make something, with real starting points.
2. Plain words first, power on demand: every advanced control has a friendly default and lives one step away, never in the way.
3. Show, don't describe: choices that are visual (style, camera move, aspect, color) are shown visually.
4. Every result is a doorway: each Generation offers the next creative step (animate it, edit part of it, make it a character, try a variation).
5. Honest about time: the machine is the cost, so always say how long, and make the wait useful.

## Accessibility & Inclusion

Keyboard reachable controls, visible focus, WCAG AA contrast for text, reduced motion respected. Non-technical language throughout (inferred from the brief).
