# Remotion structure layer

A small Remotion project that turns one `timeline.json` plus the clips beside it into an MP4.

## Setup, once per machine

Ask the Creator first: this downloads Node packages and, on the first render, a headless browser.

```bash
mkdir -p tools/remotion && cp -R .claude/skills/generate-video-artifact/remotion/template/. tools/remotion/ && cd tools/remotion && npm install
```

## Render

Run from `tools/remotion`, pointing at the artifact folder (the clips are read from it as the public folder):

```bash
npx remotion render src/index.ts Timeline ../../library/artifacts/<slug>/<slug>.mp4 --props=../../library/artifacts/<slug>/timeline.json --public-dir=../../library/artifacts/<slug>
```

Preview while editing a timeline: the same flags with `npx remotion studio src/index.ts`.

## timeline.json

```json
{
  "fps": 24, "width": 864, "height": 480,
  "style": {"ink": "#e9eef0", "ground": "#10202a", "accent": "#e0b12a", "display": "Impact, Haettenschweiler, sans-serif", "text": "Helvetica Neue, Arial, sans-serif"},
  "scenes": [
    {"type": "card", "seconds": 2, "title": "SENA KURO", "subtitle": "The Lantern Runner"},
    {"type": "clip", "src": "shot1.mp4", "seconds": 5.04, "fadeIn": 0.3,
     "label": "ABILITY 01", "caption": "Smoke canisters: she fights inside the cloud.",
     "lowerThird": {"name": "Sena Kuro", "role": "Rooftop courier"}}
  ]
}
```

- `fps`, `width`, `height`: match the clips (Backlot 480p 16:9 is 864 by 480 at 24).
- `scenes` play in order. `seconds` of a clip comes from the `seconds` in `manifest.json`.
- A `card` is text on the ground colour. A `clip` plays `src` with its sound; `label`, `caption` and `lowerThird` are optional overlays; `fadeIn` is a fade from the ground colour in seconds.
- `style` is optional; every key has a default. Fonts are system fonts by name.

For an overlay this format lacks, add a component to `src/Timeline.tsx` in `tools/remotion` and a field to the scene; port it back to the template when it is worth keeping.
