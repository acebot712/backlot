---
name: generate-artifact
description: Make a composed visual artifact (character sheet, storyboard, poster, item sheet, any layout a person would build in Photoshop or Illustrator) where Backlot draws every picture and Claude builds the structure and lettering. Use when asked for a sheet, card, board, poster or infographic that mixes generated images with labels and layout.
---

# Generate artifact

A composed artifact has two kinds of content, and each has one owner:

- **Visuals** (characters, backgrounds, textures, props, action shots): Backlot draws them with FLUX. Every prompt asks for a picture with no lettering.
- **Structure** (grid, frames, names, labels, captions, palettes, numbers): Claude builds it as HTML, CSS and SVG, so every word is spelled right and every value is exact.

Renders are the slow part: Backlot draws one image at a time, about one minute without a reference image and two to three with one. The recipe below spends **few renders**: the structure exists before any picture does, small panels are cut from larger images by code, and only what is shown large gets a render of its own.

Subjects are original. Give characters, logos and worlds their own names, shapes and colours; when a brief names an existing franchise character or artwork, propose an original with the same energy and build that.

Arguments: the brief, in plain words. The word `review` anywhere in it turns on review mode: stop and show the Creator the result after steps 2, 3 and 5, and continue only on their go-ahead. Without it, run all six steps in one go.

## Steps

1. **Brief.** Settle four things: the kind of artifact, the subject, the visuals list, and the page shape (portrait, landscape or square). [`kinds.md`](kinds.md) has a visuals list for each common kind; for any other kind, write the list a designer would need. Give every visual a source, choosing the cheapest that fits:
   - **crop**: a region of the anchor (a portrait, a costume detail). Costs nothing.
   - **grid**: one cell of a shared render (views of one subject on a plain background, side by side). Several panels for one render.
   - **own**: its own render. For the anchor, the page background, and anything shown wider than about 400 pixels.

   Ask the Creator only for a subject the brief leaves open. Done when every visual has a name, a source and one sentence saying what it shows.

2. **Structure first.** Write the text (names, one-line captions, any profile), then build `library/artifacts/<slug>/index.html` in full: page ground, panel frames, name plate, section labels, captions, with each picture panel empty and showing its visual's name. Rules:
   - Picture first: a caption is one line; a panel label is one to three words.
   - Take the styling from the subject's world (its materials, signage, uniforms), and give the page one display face used large and one plain face for captions.
   - Each panel's `<img>` points at the file the visual will have (`<name>.jpg`), so the page fills in as files arrive.
   - Follow the repo rule: no em or en dashes in any text.

   Done when the page reads as the finished artifact with empty panels, at phone width and at desktop width.

3. **Anchor.** Draw the one image that fixes the subject and the look (for a character sheet, the full-body design), with `backlot_images.py draw`, at the size it will be shown or larger. Read it. Redo it with a changed prompt until the subject matches the brief. Done when the anchor matches the brief.

4. **Visuals.** Produce the rest from the cheapest source first.
   - Crops: `backlot_images.py crop <anchor> <out> --box X,Y,W,H` (fractions of the image). Read each crop and adjust the box until the subject is centred.
   - Grids and own renders: write them into one `jobs.json`, each with the anchor as its reference, and draw them in one background run:

     ```bash
     python3 .claude/skills/generate-artifact/backlot_images.py draw jobs.json --out library/artifacts/<slug>
     ```

     Then cut each grid: `backlot_images.py slice <grid.png> --cols 3 --names a,b,c --inset 0.02`.

   Prompt rules (file format and all commands are in the script's docstring):
   - Name the subject the same way in every prompt, followed by `(shown in <ref_image_0>)`, and repeat its three or four identifying features.
   - A grid prompt says how many views, names them left to right, and asks for them evenly spaced in one row on a plain background. Use one row of up to three cells in a 16:9 image.
   - Share one look sentence and one seed across the whole set.
   - Set `suffix` to `" No text, no letters, no watermark."`.
   - The page background is its own render: low contrast, calm where panels will sit.
   - Use `"quality": "fast"` throughout; ask the Creator before a `max` run of the anchor.

   Done when every visual from step 1 exists as a file.

5. **Check and fill.** Read every visual (a contact sheet made with ffmpeg `xstack` shows many at once). Fix the weak ones by the cheapest route: move a crop box, re-slice with a larger inset, or change a prompt, delete that PNG and run `draw` again (saved images are skipped). Stop after two redraws of the same visual and keep the better one. Convert the keepers to JPEG with `sips -s format jpeg` under the names the page expects. Sample the palette swatches from the pixels with `backlot_images.py palette <anchor.png> -n 5` and name each colour. Done when every panel on the page shows its picture and nothing overlaps or is clipped.

6. **Deliver.** When the Artifact tool is available, publish `index.html` with its images as supporting files and give the link; otherwise give the file path. Report how many renders the artifact took and how long, which visuals were redone, and which are still weak and why.

## Facts about Backlot this skill relies on

- The server must be running (`bin/backlot`); the script checks `/api/health` and says so when it is not. `BACKLOT_PORT` or `--port` picks another port.
- A grid is proven for views of one subject on a plain background (a three-view turnaround row slices cleanly). For scene panels, try one grid and fall back to own renders when cells bleed into each other.
- A crop or grid cell is small: a cell of a three-column 16:9 grid is about 430 pixels wide, and Backlot has no upscaler installed. Anything shown larger than its pixels needs its own render.
- `library/` is git-ignored, so artifacts saved under `library/artifacts/` stay out of the public repo.
- To test changes to this skill or its script, use the test-mode server (`STUDIO_TEST=1`, port 8766), where FLUX is an instant stand-in.
