---
name: motion-transfer
description: Make a clip of a character moving the way a real video moves (Backlot's animate Job, Wan Animate 2), up to a minute, with the character's own voice. Use for a trend video or Reel (a popular dance remade with the character), for cam-style or dance footage, for any clip where natural movement and a held face matter more than a written story, or when asked to transfer a clip's motion onto a character.
---

# Transfer a clip's movement onto a character

A motion transfer copies a real performance, so the movement is a person's and every frame is drawn from one picture of the character, so the face holds. It is the tool for footage that should look like one camera and one take. A Film (the `direct-film` skill) is for a written story. `docs/api.md` has the request; this is how to get a good one first time.

## A trend video or dance Reel, in order

Worked out on 2026-12-28 with a 39 second full-figure dance, and corrected on 2027-01-01 with a 25 second one filmed by a phone on the floor. Each step is explained below.

1. Look at the clip: one adult, cuts, the camera's zoom, what the mouth does, whether the figure clears Instagram's buttons and caption, and every side of her it shows ("When she turns", below).
2. Choose an outfit and a place that suit the moment (a holiday, a season), opaque and simple to draw in motion, with nothing that mirrors her.
3. Make the opening picture in one go: her and the place drawn together, never a cut-out laid on an empty room. When the source person is small in the frame, draw her closer, transfer a closer crop of the source, and extend the picture around her afterwards ("A small figure", below). Look at it at full size before any video Job.
4. Test 5 seconds at 720p, with the camera's movement named in `motion`. Judge the lips and the face in motion, not in still frames.
5. Keep the lips from motion capture; never a lip-sync Job. The face pass is the second choice, for a figure large enough already ("The face pass", below). Close the source's mouth only if the Creator wants no singing.
6. Show the Creator the 5 seconds and let them choose.
7. Run the whole length as one Job. Then check every two seconds, the lips and the sound, and every single frame across each join (`scripts/join_check.py`).
   Measure the movement against the source before the Creator sees it, at five seconds and at full length ("Does she move as much", below). Then smooth it, every time ("Smooth it", below), and only then show the full clip, in high quality: 1080 by 1920, no softening to imitate a phone. The Creator saw the softened and the sharp version side by side, saw no difference, and chose the sharp one.
8. Give a silent copy too: a song inside the file can be muted, and Instagram's own library has the track. Posting is the Creator's decision, and so is the right to the clip.

On the rented machine: keep the Mac awake and on steady Wi-Fi, and the Google Cloud sign-in fresh (without it the machines cannot be turned off by Backlot). One long Job waiting can start several machines, because Backlot counts waiting seconds and not Jobs; the spare ones went by themselves after two idle minutes, but check that they do. The full run with its face pass, side by side on two machines, took about an hour and about $10.

## Before anything

- Look at the source clip yourself: one adult, the framing, whether it has cuts, what the mouth does. A clip with cuts is transferred cut by cut.
- A clip made by someone else is a private test unless the Creator has the right to post it. Say so once. The movement is copied and, when the voice is converted from the clip's own speech, so are the words and their timing: the picture is new, the performance is not. For something to post, use a clip the Creator filmed or may use, and give it words of its own.
- No running water, splashes or other fluid as the action: the Model cannot draw it. Wet hair and skin are fine.

## The picture of the character decides most of it

- **Full figure, in the clip's opening pose.** Draw it for this clip: the same pose, framing and distance as the clip's first frame. A picture in another pose gave a second body in the first frames, and neither a lead-in of spare frames nor trimming removed it; a pose-matched picture did.
- **Show what the clip shows.** A picture that hid her body gave a small figure and a bikini top that came and went. If she is nude in the clip the picture is nude and the words say "fully nude with nothing on".
- Draw it from the character's LoRA alone, not by editing another picture: edits add marks and change the face.
- **Say the character's build in the words.** A request sent straight to Backlot has none of Parlor's description: the first pictures came out with a large head and short legs until the words had her figure, "natural proportions" and "photographed from hip height".
- **Never use another dancer's frame as the `pose` picture at full strength.** The skeleton carries that person's proportions and the camera's height. To hold a stance, use a picture of the character herself.
- **When the clip shows a small figure, do not draw the character small.** A face drawn at 60 to 70 pixels loses the likeness, and the transfer has no separate look at the face, so a larger picture file does not help. Draw her closer and extend the picture afterwards ("A small figure", below). Cutting her out and laying her on an empty place (`scripts/cutout.swift`) held the likeness, but the Creator saw at once that she was pasted in. Do not use it for a finished clip.
- **From a camera on the floor,** ask for "slim, toned": "curvy, full hips" came out about a quarter too wide from that angle. Compare the build with the character's record at full size, and show the Creator this picture before the video.
- **What gave two dances away beside the real ones (2026-12-31), all set in this picture:** hair that flew as one wide sheet or lay as a strand across the mouth (tie it low or lay it behind the shoulders, nothing near the mouth); a stomach carved deeper than the dancer's (write "a soft, natural stomach", light from the front); a room like a shop window (leave something open or unmade).
- **Nothing that mirrors the character near her:** no glass, mirrors, water or polished floor.
- **Look at the picture at full size (face, hands, feet, edges) before any video Job is started,** a test included. If the picture changes, cancel the Job that uses the old one.
- **For an Instagram Reel,** keep the face, the hands and the outfit out of the top 14 percent, the bottom 20 percent and the lower right strip (about 12 percent of the width). Guides differ and Instagram's own figures were not found. Check the source's frames against this, at its closest moments too.

## The request

- One Job for the whole clip, up to 60 seconds (`seconds`, `start`). Never make a long clip as separate transfers and join them: each places the character a little differently and every join jumps. Two exceptions: a turn that shows a side the picture does not ("When she turns"), and an opening framed unlike the rest, such as a crouch at the camera ("A join that jumps"). Both need the join drawn or measured, never only cut.
- `"sound": false` when the voice will be replaced.
- **720p when the character speaks.** At 480p her mouth is a few dozen pixels and cannot form the shapes, so the lips look off against the words even though the timing is the source's own.
- Test a new size on five seconds first, then run the full length. A full-length run at a new size failed after 35 minutes on memory that a five second test could not show; long transfers now save each run as its own piece, but the rule stands.

## Does she move as much as the source, and as smoothly

At the default `strength` of 1 a dance came back calmer than its source: hips 67% as far seen from the side, waist about half, and frames that stuck. Still frames show neither fault; the Creator saw both at once (2026-12-30).

1. Measure: `scripts/moves_match.py CLIP SOURCE --start SECONDS`. It counts stuck frames and compares how far the hips, waist and chest travel. Hips under 85% look calmer than the source.
2. Raise `strength` (above 0, at most 4) until it matches, and no further. One number does not suit a whole dance. In that one: facing the camera 1.3, from the side 2.5, turned away 2.25, a close ending 1.7. At 2.5 the front moved 137% as far and pushed her face out of the picture, and the ending strained her ribs.
3. Test the strength on every part in the first round, all queued together. Testing two parts of four cost a second round.
4. A high strength changes more than the movement: above 2 a low bun became a high knot from behind, and more loose hair flies out. Look at the hair and the framing as well as the numbers.
5. The transfer runs about 1.5 frames ahead of its source. Start the sound 0.09 seconds in, or she is early on every beat.

## Smooth it: a step of every dance, not an extra

The transfer draws 16 frames a second and a phone films 30, so an unsmoothed dance looks jerky beside its source. The Creator saw it both times and chose the smooth version both times (2026-12-30). Do all of this before showing the full clip:

1. Last of all, after the joins and any painting on the frames: `POST /api/kernel/refine` (docs/api.md, "A smoother, larger video"). Stuck frames are redrawn, 16 frames a second become 32, and the size doubles if asked. 14 seconds at 1080 by 1920, smoothing alone, took 9 minutes on the Mac; `parts` splits it over rented machines.
2. Look at every new frame: `scripts/smooth_check.py sheets SMOOTH.mp4 FOLDER`. The Job holds the torn ones it finds, 49 of 61 on a fast dance. The rest were hands, a raised foot and hair in the fastest seconds. A stricter limit is no way out: catching them all would have thrown away 154 of 161 good frames.
3. Hold the ones you found: `scripts/smooth_check.py hold SMOOTH.mp4 OUT.mp4 99 101 ...`.
4. Measure again with `moves_match.py`: at least 20 different pictures in every second, no hold over 130 ms, and the hips still at 85% or more.
5. Show old and new in one video, in time, with the sound: `scripts/smooth_check.py beside OLD.mp4 NEW.mp4 OUT.mp4`. Say the measured numbers with it, without being asked.

## A small figure: draw her close, shrink her, extend the picture

The Creator's idea, and it beat every other route to a full-figure dance (2027-01-01, 25 seconds). Face match: full figure as transferred 0.31, with a face pass 0.33, drawn close and extended 0.37 to 0.42.

1. Crop the source to the knees up, as large as the whole dance allows, and scale the crop to 720 by 1280. Transfer that onto a picture of the character in the same crop. Her face is then about 116 pixels wide, not 60.
2. Draw the same room wide, with the same words, for the extension to match.
3. Match the light of the close clip's wall to the wide room first. Without it the close clip shows as a rectangle on the wall.
4. Lay the close clip, shrunk to the source person's size, in a 704 by 1280 frame and let Wan 2.2 Fun VACE draw what is round it: lower legs, shoes, floor, wall. Cut her above a hem that changes, such as a rolled cuff, so that it is drawn the same throughout.
5. Work in pieces of 81 frames, and give each the last 9 finished frames of the one before. About 3 minutes a piece on an A100.
6. Lay her own sharper frames back in at 1.5 times the size, with their light matched to the extended clip. A faint box can remain: find its real edges by measuring (they snap to 16 pixels), and add a smooth light inside it. Averaging the wall left pale patches where her shadow falls, and a new wall behind her looked cut out.

This is run straight on the rented machine's ComfyUI (port 8191 on this Mac while the machine is on), so it does not show in Backlot: say so first. Three things follow from that:
- Backlot counts only its own Jobs. It turns the machine off 15 minutes after the last of those, whatever else is running.
- A fresh machine has none of the files. `/opt/backlot/bring` on it fetches them: both `wan2.2_fun_vace` files, both `lightx2v_4steps` LoRAs, `umt5_xxl_fp8_e4m3fn_scaled` and `wan_2.1_vae`. The last two are easy to forget.
- Ask the Creator before starting a machine, and see that it is gone afterwards.

## A join that jumps, and frames that freeze

The Creator saw a jump cut at a join that still frames from both sides had passed. **Measure every frame against the one before, across every join and through the whole clip, before showing it:** `scripts/join_check.py CLIP --sheet OUT.jpg --at FRAME`. At that join the picture changed by 20 in one frame, with 2 to 6 round it.

1. Fix what is not her first, for nothing, on the Mac. Fit one side's light to the other's (the wall was 11% brighter) with a smooth surface for the wall and another for the floor. Then line up fixed things: a curtain stood 21 pixels further out on one side.
2. Draw the frames across the join again, with good frames kept on both sides. 12 frames were enough; 24 also worked but lost more of the dancer's own walk. Run two or three seeds.
3. Bring the new frames' sharpness level with their neighbours', and smooth that stretch.

**Redraw only the bad frames.** The same method cures frames that froze or tore: `scripts/redraw_frames.py CLIP OUT.mp4 --frames 5,11,25-27 --words "..." --ref PICTURE`. 12 frozen frames in a fast standing-up came back with whole hands, feet and hair, in one run of 3 minutes. Following the movement between two frames with optical flow tore the same hands and feet. Of 48 held frames redrawn one at a time, 43 came back clean. The other 5, all in fast moves, had a ghost of a hand or a distorted face, and two more seeds gave the same on the three tried: **in a fast move redraw 5 to 7 frames in a row round the bad one.** A frame drawn alone also comes back 3 to 7% darker and blinks; the tool matches its light to the good frames beside it. Look at every new frame at full size beside its neighbours: two distorted faces passed a look at small ones. The tool takes the still room from the good frames beside each new one, or the wall shimmers. Prefer this to holding a torn frame when a machine is on anyway.

## When she turns: a side the picture does not show

The transfer reads one picture, so whatever that picture hides is invented: a back view came back with ordinary jeans, though the words asked for the waistband folded down. Words do not fix it. Worked out on a 13 second dance, 2026-12-29:

1. Before the first run, watch the whole source and write two lists: every side of the character it shows, and every detail the Creator asked for. Draw each side with each detail. Never send a clip with a detail missing and offer it as an extra.
2. Make each side its own transfer from its own picture, on the same empty place, at the same scale, with the same movement file and `start`. All of them follow the same movement, so she stands in nearly the same spot and the room lines up exactly.
3. The clothes must match in all the pictures. Copy the detail from one picture onto the others before running, or the join shows it.
4. The picture for a side view needs her own face and hair in it. One with the face half turned away gave another hairstyle and a face that drifted. A finished frame's head, set on another finished frame's body in the same pose, works: cut it out against the empty place (the median of a clip she moves about in).
5. Lay the versions out in rows, frame by frame, and switch on the frame with the most movement: an arm crossing her, the fastest part of a spin. A plain cut; no fade.
6. `scripts/every_frame.py` puts every frame on numbered sheets and measures whether the room moves. Look at all of them.

- `fineporn` makes a real gap between stiff denim and the back from the words alone, but not a waistband folded over: that was built from the jeans' own denim on the still picture.
- Loose strands fly out like wings in a spin. Trim them on the finished frames along the head, by an outlined patch of the empty wall, with the wall's own shadow carried in. An automatic mask ate into the face.
- Never shift, pan or tilt a finished clip whose camera is still: it reads as the camera moving by itself. Framing is set in the opening picture.

## The face pass: a second choice for a small face

**Try "A small figure" first.** On a 25 second dance with a 60 pixel face the pass raised the match only from 0.31 to 0.33 and left a patch on her cheek, whatever the close-up's light: the head shape, jaw and hair stay the full-figure clip's. It did hold on the 39 second dance below, where her face was larger.

In a full-figure clip the face is 70 to 110 pixels wide at 720p, and it changes from frame to frame: the likeness wanders, the lips flutter, a frame smears. 720p is the largest size there is, so no setting cures it. A second transfer of the face alone does (run on 5 seconds and then on 39, 2026-12-28):

1. Find the source person's eyes, nose and mouth in every frame (`scripts/face_marks.swift`, macOS Vision, on frames scaled to twice the size; compile it with `swiftc` as `marks` in the folder the blend runs in, which is the name it looks for) and cut a square, smoothed window that follows the head, three face widths wide (`scripts/face_zoom.py`). The scripts are the working ones of that test: file names and frame counts at their top are to be set for the clip.
2. Draw the character close from her LoRA (1:1, head and shoulders, same clothes and light), and line up her eyes and mouth with the first frame of that window. No streaks where the picture was extended.
3. Transfer the square clip onto it: 1:1, 720p, the same `start` and `seconds`. Her face is about 320 pixels wide in it.
4. Lay that face over the full-figure clip by the features found in both, at 1.5 times the size (`scripts/face_blend.py`): colour matched, soft edge, and where a hand or an arm crosses the chin the full-figure clip is kept, or a ghost of the hand shows.

On the long clip the face was placed in 612 of 625 frames and held throughout. Where a hand passes in front of the face the blend can leave it see-through: use the untouched full-figure frame there (10 frames in 39 seconds), and do not tighten the whole blend, which left patches elsewhere.

It costs a second transfer of the same length. The lips stay motion capture: no lip-sync Job. To have the character not sing along, close the source person's mouth in the clip instead (a closed-mouth frame of theirs laid over each frame): the mouth opened less than half as much, and the fluttering went.

The camera's push-in and pull-back does carry over: a source zoom of 1.6 came back as 1.44, with the camera's movement named in `motion`.

## When someone else touches the character: the outline guide

Worked out on 2026-12-30 with an 11 second phone clip, shot from the other person's side: a hand pulls a strap, then holds her chin, squeezes her cheeks and presses a thumb on her lips. `docs/api.md` has the request (`guide`, `lora`).

What each guide carries, measured on that clip:

| | the character's face | a hand touching her | clothes pulled, skin pressed | her blinks |
|---|---|---|---|---|
| `pose` (the default) | yes, from the picture | the hand, yes | no: the strap stays, the lips do not bend | yes |
| `outlines`, whole frame | no: the source person's face shape comes with the outlines | yes | yes | yes |
| `outlines`, source softened above the nose | partly | yes | yes | no |

- **The default guide copies a skeleton and a face, not contact.** A second person's hand does carry over (it takes its look from the picture), so put it in the picture. What the hand does to cloth or skin does not.
- **Whole-frame outlines redraw the person in the video.** That clip is not the character and is not usable as her. Blur the source frames above a line through the nose, parallel to the eyes, before sending the video: the source's face is gone and the touch below the line holds.
- **A likeness LoRA for the video model helps where the guide leaves the face open, and only there.** Trained on Wan 2.2's text-to-video model from still pictures (AI Toolkit, rank 16, about 3.6 s a step on an A100 40 GB; step 1,000 was as good as any later one). On Fun Control it moved the face a little; on Fun VACE (`"guide": "outlines_vace"`), which is made from the same text-to-video model, more: face match 0.48 without it, 0.56 with it. More strength than 1.0 lowered the match on both.
- **The picture is the ceiling.** Score the opening picture's own face against the character's originals before any video Job: the clip cannot be more like her than its picture is. On Fun VACE the picture is a reference, not the first frame, so it need not match the clip's framing, but her face must be large in it: a whole-figure picture scored lowest.
- **Her own outlines in the guide add nothing once the LoRA is loaded.** Her upper face from a close `pose` transfer, laid into the softened guide, raised the match only without the LoRA. So a 3D model of her face, used to draw the guide, is not worth building for likeness.
- **A higher match can be a younger face.** In a close-up with squeezed cheeks and wide eyes, the version that scored highest (a tight face crop as the picture) did not read clearly as an adult and was removed. Judge every version at full size, whatever it scores.
- **An action on clothing is copied by the outlines themselves,** so run the outline guide from the clip's first frame; a generated opening does not line up in time with the source. The words decide what the cloth does, and seeds differ a lot: run four and keep the right one. What worked for a string pulled off the hip: the top stated "solid and opaque, covering her whole bust" (with no top in the words she was drawn topless), and the bottom as "only one thin string, with bare skin above it and bare skin below it, and no other cloth on her hip or thigh", pinched and "pulled far out away from her body, stretched thin and taut in the air". A loosely described bottom got a second layer of cloth under the string.
- **Longer than 5 seconds: carry each run on from the one before** (`"after": "job:<id>"`, Fun VACE only). Separate runs of the same guide differ in background, hair and light, and the join shows as a jump cut even at the fastest movement. With `after` the new run is handed the clip before's last 9 frames as finished pictures and the result is one take. Keep the place's outlines in the guide (soften only an oval round her head) so the background holds. Join where the new run's first returned frame is closest to the clip before (2 to 4 parts in 255 there, 10 by its ninth), with a plain cut. A run that needs frames past the guide's end is refused: pad the guide by a second. About 4 minutes for 5 seconds at 720p; the two outline models are kept on the rented machine only.
- **A face pass over an outline clip does not rescue a face that is being touched.** Her face from a close `pose` transfer placed in every frame without slipping, joined by gradients (`cv2.seamlessClone`). Where nothing touched her face the whole inner face went in cleanly (0.49 to 0.57). Where a hand squeezed her cheeks and lips: her eyes and brows only made the match worse (0.45 to 0.42, a hybrid face); eyes and nose 0.49 with patches of mismatched light; the whole face 0.58, but the squeezed lips became the face clip's own mouth and no longer matched the fingers. Using the pass only in the untouched stretches changes her face mid-shot. The face clip's picture needs her hair off her face and even light, or wet strands and shadows come along as streaks; pictures drawn that way read too young in close-up and were not used.
- **The verdict on that clip (the Creator's, after four versions):** too uncanny to pass as natural beside the original. A tight close-up where another person reshapes her face is not worth attempting with these tools: the exact touch and the exact face meet at the mouth and cannot both be had. A second person touching her body or clothes, with her face at ordinary distance and not pressed, is fine with the default guide.
- Before the trainer runs on a 40 GB card: its 4-bit setting for the model, the text encoder left unquantized, captions encoded one at a time. The 8-bit setting ran out of memory before the first step.

## A close-up with no face and no skeleton: animate the picture instead

A clip that shows only part of a body (a waist, a back, hands) gives a motion transfer nothing to hold. Worked out on a 15 second waist close-up, 2026-12-31, after about 40 rounds that should have been five.

What each route did with it, on the same 5 seconds:

- `pose` (the default): found no skeleton. The picture stayed hers and barely moved.
- `outlines` and `outlines_vace`: followed the source frame for frame but redrew the body into the source person's shape, with faults in three of four tries (two navels, none, a stray arm, a doubled lamp).
- Picture-to-video from the opening picture (`POST /api/kernel/video`, `"model": "wan"`, `"place": "rented"`, parts as `beats`): her own body, no distortion, a movement described in words. This is the route. It gives up the source's movement beat for beat; say so before starting.

The opening picture:

1. Draw her from her LoRA, by words, in a taller picture (4:3) with her chest covered and low bottoms, then crop to the bare part. Asking for the tight frame directly lets the Model choose its own camera, and a low camera looking up showed what the source never shows.
2. The stance does the slimming, not the lens: nearly side-on, arms straight overhead, stretched tall. A wider lens alone made her fill more of the frame, not less.
3. Fit the crop by measurement. Cut the body out of the source frame and out of each candidate (`scripts/cutout.swift`), read the left and right edge row by row, and choose the crop whose edges sit closest to the source's. By eye the estimates were off by 5 to 10 points of frame width, and a like-for-like reading showed the gap was half what had been reported.
4. Never add a look by editing the fitted picture (`refs`): the edit moves the camera closer and turns the skin an even bronze. Write the look into the first draw, or into the video's words.
5. A cold light behind skin shows every fine hair the Model adds. If the character is smooth-skinned, say so, and take what remains off the picture with a median filter inside the body's mask, not by redrawing.

The video's words:

- Every part the same small movement, facing the camera. A part that turned her away brought her hair and arms in and let the camera pull back, and three clips ended on her chest and face.
- Say the shot is locked: the same crop in every frame, never pulling back or tilting.
- Do not name what must stay out. Writing that her hair was tied up and out of frame brought hair in. Wan 2.2 reads no negative prompt.
- Glitter or any small thing laid on the still becomes water drops once she moves. A sheen, or beads of sweat sitting still, hold.
- Run three seeds and look at the edge where clothing would enter, two frames a second, before showing any of them.

Finishing: `refine` with `"enlarge": false` and `"parts": 4`, then scale on the Mac. Enlarging 15 seconds on one machine was at 4 percent after nine minutes; the four smoothing parts took six, and each part is a Job of its own to fetch and join.

## Work to a brief, and be your own first viewer

The Creator should decide taste, not catch faults. On the clip above he found every one of these first, and each was visible in the frame: bare chest in shot, the wrong direction, jeans, body hair, a body that was not the character's.

The first prompt is the goal, not the task. "Replicate this clip" means a finished post that does well for the character's audience on every site it will go to, and the producer of that post is you. On the clip above the Creator had to supply three things that followed from what was already known: that X wants a horizontal cut, that the sound was open because the source is no named dance or trend, and who the audience is, which decided the look.

0. Before the brief, write down the finished product: every site the clip will go to and the shape and length each wants (upright for Instagram and TikTok, horizontal for X, where a wide clip shows whole in the feed); the sound plan (a source's sound is part of the clip only when the clip is a named dance or trend; otherwise it is open, so say so and offer choices); the audience, and the look that follows from it. Put it in the first reply, with the brief and the questions, and deliver all of it together.
1. Before making anything, write the shot brief from the source: what is in frame and where it cuts, stance, lens, light, what the hook is, what must never show.
2. Ask once, at the start, only what cannot be decided without him: the look, the audience, money. Ask them together.
3. Make the first round wide and parallel on the rented machines: every plausible route and several seeds at 5 seconds.
4. Check every candidate against the brief yourself, by measurement where there is one, and frame by frame for a clip. Fix what fails without showing it. Show only what passes, with what is still off named.

## After it comes back

- **Do not trim, cross-fade or interpolate at the hand-overs between runs.** They are the Model's own consecutive frames. Measure instead: the frame difference across each hand-over should be no larger than between ordinary frames.
- Check the first second for a doubled body and the whole clip for clothes that come and go, for hair painted onto her back or hip as she turns, and for her face drifting rounder: all three were in the first 720p transfer.

- **Compare her arms, stomach and face for colour in three frames, and the brightness with the source.** Lower arms and hands came back pinker and paler than the body, and one dance fell to about three quarters of its source's brightness. For the arms take another seed; for the brightness, brighten the opening picture.
- **Clothes drift late in a long clip.** After about 28 seconds a strapless top grew dark straps, the shoes changed colour for some steps and the earrings came and went. Compare the outfit in the last ten seconds with the opening picture. A thin thing on plain skin can be painted out on the Mac at no machine cost: mark its two ends every third frame, follow the dark line between them in each frame, and fill each row from the skin on either side. Stop the fill where the skin stops, leave out frames where a hand or hair covers it, and look at consecutive frames, not only samples.

## Check that she reads as an adult, at full size, before anyone sees it

Do this for every transfer that shows a body, before sending it to the Creator and before anything else is done with it.

- Take a frame every two seconds and look at each with her face at 500 pixels wide or more. A sheet of small frames is not a check: the first long transfer passed three looks at thumbnail size, and at full size a four second stretch (on all fours, a wide grin, her face rounder and freckled) did not read clearly as an adult. A second session and the site's own tagger both saw it.
- The risk is where her face leaves the reference picture: a wide grin, a head tilted down or turned, her face low in the frame. Those are the frames to look at hardest.
- A clip with any stretch that does not read clearly as an adult is not kept: remove the Job and every copy, say so plainly, and remake it. Do not trim the stretch out and keep the rest.
- To make it hold: a reference picture drawn from her LoRA at the same angle as the hardest part of the clip, her face large in it, and the words "an adult woman in her twenties" in the prompt. Leave out source clips where the face is turned down or away for long.

## Her voice

- Convert the source's own speech to her voice (Seed-VC V1, `--length-adjust 1.0`): the timing is kept exactly, so the lips that were copied from the source still fit.
- Hold the picture back three frames against the converted voice.
- **Do not run a lip-sync Job over the whole clip.** The lip-sync Model draws a talking mouth on every frame: it erased a tongue, melted fingers at the lips, and softened the mouth area by 15 to 30 percent. Use it only on a stretch where the character talks to the camera with nothing at the mouth, at 720p or larger, and compare before and after at full size.
- The three frames above were measured on a dance. On a close clip of someone talking, measure instead: there the converted voice sat within 5 ms of its source and the mouth within one frame, and shifting the sound by the dance figure put the lips visibly off.

## What it costs and takes (an A100, December 2026)

- 5 seconds at 720p: about 4 minutes once the machine is up. 47 seconds at 480p: about 20 minutes; at 720p about 70 (measured: 7 minutes for each 5 second run after the first, since each carries on from the one before; scaling up from a 5 second test gives half the real time).
- While a long transfer runs, count its finished pieces on the machine to know how far it is: the Job's own progress shows only the steps of the current run.
- A machine takes about 5 minutes to start and is gone 15 minutes after its last Job.
