# Film is the one way to plan video; Director folds into it

Decided 2026-12-23. This replaces the line of ADR 0002 that made Director the flagship, and builds on ADR 0003.

The Creator wants making a film to take one good prompt and nothing else: state anything in it (length, look, light, camera) or stay vague, and the studio works out the rest. Two ways to plan video, Director for one Shot and Film for a story, made the Creator choose before starting, and neither did everything.

So Film does what Director did, and Director's tab is gone from the composer:

- The planner first reads the prompt for what the Creator stated and keeps it; a setting the Creator makes still wins.
- A prompt that is one moment becomes a Film of one Shot, planned with Director's staging rules and as long as the video Model allows. Narrowed on 2026-12-24: that holds at any length only when the prompt says so outright ("one continuous shot"). When the planner only reads the prompt as one moment, it is one Shot up to 5 seconds and a story of Shots when longer. Two real Films showed why: a 12 second Shot with five timed beats (a woman makes tea) and an 8 second one (a fox and a lantern) did not carry out their beats, where Shots of one action each did.
- Saved characters, locations and props all join a Film with their own pictures.
- At the Storyboard the Creator can change a Shot's frames, action, camera move and length, take a Shot again, or make it longer.
- A Film can be in any medium. A studio named for its style is read as a style only.

## Consequences

Director Shots and Scenes already in the Library still open, play and can be edited, and a Director Shot can still be planned again: the paths that reuse an existing one ("Plan a new take", editing a plan's brief, a Director Recipe, a new take inside a Scene) open the old three-field form. Nothing leads to that form for new work.

A new Scene still starts from a Director Shot, so with the tab gone a new Scene can only grow from an existing Director Shot or a new take of one. Building a film by hand, Shot after Shot with Continue and Cut joins, is what Scenes do and a Film does not: a Film's Shots are cuts planned up front. If that way of working is wanted for new work, a Film's Shot needs a way to start a Scene.

The Director routes (`POST /api/director/plan`, `/estimate`, `/render`) stay and are marked deprecated in the OpenAPI schema, for existing Recipes, scripts and the Scene tools.

A Film's video prompt is motion and camera only, so a one-Shot Film has no planned sound or dialogue, which a Director Shot's plan had.
