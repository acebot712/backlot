---
name: generate-video-artifact
description: Make a composed video (character intro, scene trailer, animated sheet, title sequence, any edit a person would build in After Effects or Premiere) where Backlot generates every picture and clip and Remotion adds the structure: timing, title cards, captions, labels and transitions. Use when asked for a video that mixes generated footage with on-screen text or motion graphics.
---

# Generate video artifact

The video counterpart of `generate-artifact`, with the same two owners:

- **Footage** (keyframes and moving clips): Backlot makes it, FLUX for stills and LTX for clips. Prompts ask for pictures and motion with no lettering.
- **Structure** (the timeline, title cards, captions, labels, lower thirds, transitions): Remotion renders it from one `timeline.json`, so every word is spelled right and every cut lands on the frame it was planned for.

Subjects are original. Give characters, logos and worlds their own names, shapes and colours; when a brief names an existing franchise character, scene or artwork, propose an original with the same energy and build that.

Arguments: the brief, in plain words. The word `review` anywhere in it turns on review mode: stop and show the Creator the result after steps 2, 3, 4 and each layer of step 5, and continue only on their go-ahead. Without it, run all six steps in one go.

## Steps

1. **Brief.** Write the beat list: for each beat a name, a length in seconds, what is seen, what moves, and the on-screen text. Settle the shape (16:9, 9:16 or 1:1) and the total length. Ask the Creator only for a subject the brief leaves open. Done when the beat lengths add up to the total and every beat is either footage or a card made of text alone.

2. **Anchors.** Get one still per recurring character and place: reuse an existing artifact folder or Element image when there is one, otherwise draw them with the helper from `generate-artifact` and Read each. Done when every recurring subject has an anchor that matches the brief.

3. **Keyframes.** For each footage beat, draw its start frame, and a final frame when the beat ends on a specific picture, each with the anchors as references:

   ```bash
   python3 .claude/skills/generate-artifact/backlot_images.py draw jobs.json --out library/artifacts/<slug>
   ```

   The prompt rules of `generate-artifact` step 3 apply. A start frame shows the moment before anything happens. Read every keyframe and redraw the off-model ones. Done when every footage beat has checked keyframes.

4. **Clips.** Add one `"kind": "video"` job per footage beat to the same `jobs.json`, with `image` set to its start frame and `end_image` to its final frame, and run `draw` again in the background (saved jobs are skipped). Rules:
   - Draft first: `"res": "480p"`, `"quality": "draft"`, 5 seconds or less. A draft clip takes several minutes; Backlot runs one job at a time.
   - Write the prompt as motion: one camera move, then timed beats (`0-2s ...`, `2-5s ...`), then the sounds.
   - Ask the Creator before any `final` quality, 720p or higher, or clip longer than 8 seconds.

   Check each clip by pulling three stills and Reading them:

   ```bash
   ffmpeg -v error -i shot1.mp4 -vf "select='eq(n,0)+eq(n,60)+eq(n,115)'" -vsync 0 shot1_check_%d.jpg
   ```

   Done when every clip has been looked at and each weak one is either remade or written down for the report.

5. **Structure, in layers.** Write `library/artifacts/<slug>/timeline.json` (format in [`remotion/README.md`](remotion/README.md)) and render after each layer:
   1. **Cut**: the clips in order, at their real lengths from `manifest.json`.
   2. **Cards and transitions**: title card, end card, fades between scenes.
   3. **Lettering**: captions, labels and lower thirds over the footage.

   Rules for the structure layer:
   - Footage first: a caption is one line, on screen for at least 1.5 seconds.
   - Keep each clip's own sound; lower it only under a card.
   - Take the type and colours from the still artifact of the same subject when one exists, so the sheet and the video match.
   - Follow the repo rule: no em or en dashes in any text.

   Done when the rendered video plays every beat of step 1 in order and its length matches the beat list within half a second.

6. **Deliver.** Give the path of the final MP4 in `library/artifacts/<slug>/`. Report which clips were remade, which are still weak and why, and the time each step took.

## Facts this skill relies on

- Remotion is set up once per machine in `tools/remotion/` (git-ignored); [`remotion/README.md`](remotion/README.md) has the setup, the timeline format and the render command. The first setup downloads Node packages and a headless browser: ask the Creator before running it.
- Remotion is free for individuals and for companies of up to three people; a larger company needs its company licence. Check the terms on remotion.dev before commercial use.
- The Backlot facts in `generate-artifact` apply here too.
