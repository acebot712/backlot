# 05: Recipes: copy and paste back

**What to build:** The Creator copies the Recipe of any Generation (image, video, Director Shot including its Plan) as human-readable text, and pastes a Recipe back into Backlot to refill every field and setting. Elements are named, never embedded; images the Creator supplied appear as placeholders; no file paths appear. Missing Elements load with a warning; invalid text is rejected with a reason.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] Copy Recipe is available on every finished Generation
- [x] A copied Recipe pasted back yields the same request (prompt, settings, Presets, seed, Elements, Plan)
- [x] A Recipe naming an Element the Creator does not have loads and lists the missing Element
- [x] Malformed or unknown-version text is rejected with a plain reason and changes nothing
- [x] A Recipe contains no file paths
- [x] Smoke test covers round trip, missing Element and rejection

## Comments

Server side done (scope changed: API and tests only, `static/index.html` untouched). The "Copy Recipe on every finished Generation" criterion stays open until the page offers it: a Copy Recipe button on each finished image, video and Director Shot calls the GET below and copies `recipe`; a Paste Recipe box POSTs the text to parse, shows `warnings`, asks the Creator to re-attach each `reattach` slot, then fills the form from `request` (Director: fills Who/Where/What and opens the Plan for review). Nothing is queued until the Creator presses Generate, which POSTs `request` to `endpoint`.
Format: header `Backlot Recipe v1`, then `Field: value` lines; multi-line values continue on lines indented two spaces. Creator images are `(your image)`; Elements are `@name` only. Omitted settings take their defaults; unknown Preset values load as auto with a warning. An image's Recipe describes its original request, not later Edit versions.

- `GET /api/jobs/{id}/recipe` -> `{"recipe": "<text>", "kind": "image|video|director"}`; 404 unknown id, 400 if not a finished image, video or Director Shot.
- `POST /api/recipe/parse` `{"text": "<pasted>"}` -> `{"version": 1, "kind", "endpoint": "/api/image|/api/video|/api/director/render", "request": {...}, "elements": [names], "missing_elements": [names], "reattach": [{"field", "label", "count"}], "warnings": [text]}`; or 400 `{"detail": "Not loaded: <plain reason>"}`.

```
Backlot Recipe v1
Kind: video
Prompt: a test clip of @Foxy
Aspect ratio: 9:16
Resolution: 480p
Frame rate: 25
Seconds: 3
Quality: draft
Seed: 77
Style: cinematic
Genre: drama
Color: warm
Tempo: slowmo
Camera: orbit
Language: Japanese
Start image: (your image)
End image: none
Look image: none
Elements: @Foxy
```

UI criteria completed by the page work on master (commits b98f4a3 and 2b0e2f4), checked by the UI session against an isolated test-mode copy.
