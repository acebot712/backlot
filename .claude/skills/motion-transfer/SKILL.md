---
name: motion-transfer
description: Make a clip of a character moving the way a real video moves (Backlot's animate Job, Wan Animate 2), up to a minute, with the character's own voice. Use for cam-style or dance footage, for any clip where natural movement and a held face matter more than a written story, or when asked to transfer a clip's motion onto a character.
---

# Transfer a clip's movement onto a character

A motion transfer copies a real performance, so the movement is a person's and every frame is drawn from one picture of the character, so the face holds. It is the tool for footage that should look like one camera and one take. A Film (the `direct-film` skill) is for a written story. `docs/api.md` has the request; this is how to get a good one first time.

## Before anything

- Look at the source clip yourself: one adult, the framing, whether it has cuts, what the mouth does. A clip with cuts is transferred cut by cut.
- A clip made by someone else is a private test unless the Creator has the right to post it. Say so once. The movement is copied and, when the voice is converted from the clip's own speech, so are the words and their timing: the picture is new, the performance is not. For something to post, use a clip the Creator filmed or may use, and give it words of its own.
- No running water, splashes or other fluid as the action: the Model cannot draw it. Wet hair and skin are fine.

## The picture of the character decides most of it

- **Full figure, in the clip's opening pose.** Draw it for this clip: the same pose, framing and distance as the clip's first frame. A picture in another pose gave a second body in the first frames, and neither a lead-in of spare frames nor trimming removed it; a pose-matched picture did.
- **Show what the clip shows.** A picture that hid her body gave a small figure and a bikini top that came and went. If she is nude in the clip the picture is nude and the words say "fully nude with nothing on".
- Draw it from the character's LoRA alone, not by editing another picture: edits add marks and change the face.

## The request

- One Job for the whole clip, up to 60 seconds (`seconds`, `start`). Never make a long clip as separate transfers and join them: each places the character a little differently and every join jumps.
- `"sound": false` when the voice will be replaced.
- **720p when the character speaks.** At 480p her mouth is a few dozen pixels and cannot form the shapes, so the lips look off against the words even though the timing is the source's own.
- Test a new size on five seconds first, then run the full length. A full-length run at a new size failed after 35 minutes on memory that a five second test could not show; long transfers now save each run as its own piece, but the rule stands.

## After it comes back

- **Do not trim, cross-fade or interpolate at the hand-overs between runs.** They are the Model's own consecutive frames. Measure instead: the frame difference across each hand-over should be no larger than between ordinary frames.
- Check the first second for a doubled body and the whole clip for clothes that come and go, for hair painted onto her back or hip as she turns, and for her face drifting rounder: all three were in the first 720p transfer.

## Her voice

- Convert the source's own speech to her voice (Seed-VC V1, `--length-adjust 1.0`): the timing is kept exactly, so the lips that were copied from the source still fit.
- Hold the picture back three frames against the converted voice.
- **Do not run a lip-sync Job over the whole clip.** The lip-sync Model draws a talking mouth on every frame: it erased a tongue, melted fingers at the lips, and softened the mouth area by 15 to 30 percent. Use it only on a stretch where the character talks to the camera with nothing at the mouth, at 720p or larger, and compare before and after at full size.

## What it costs and takes (an A100, December 2026)

- 5 seconds at 720p: about 4 minutes once the machine is up. 47 seconds at 480p: about 20 minutes; at 720p about 70 (measured: 7 minutes for each 5 second run after the first, since each carries on from the one before; scaling up from a 5 second test gives half the real time).
- While a long transfer runs, count its finished pieces on the machine to know how far it is: the Job's own progress shows only the steps of the current run.
- A machine takes about 5 minutes to start and is gone 15 minutes after its last Job.
