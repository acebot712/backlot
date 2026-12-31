---
name: direct-film
description: Direct a Film in Backlot that holds together from start to finish (one or two characters, a continuous story, clothes that change, several minutes): write the Outline yourself, with Outfits and Continuing Shots, check the Storyboard, then film. Use when asked for a Film, a short film, a scene or a long video of a character where "good clips joined together" would not do.
---

# Direct a Film

Backlot's own planner writes a Film scene by scene and forgets what came before. A Film that must hold together is directed: you write the whole Outline, Backlot draws and films it. `docs/adr/0008-a-film-that-holds-together-is-directed.md` says why; `docs/api.md` ("A Film from a plan you wrote") has the request.

## Before anything: say how sure you are

Tell the Creator, part by part, what is proven and what is a guess, and what it will cost (below). Test the riskiest thing as a 20 to 30 second Film first. Do not promise perfect.

## Ask only this

- Who (a saved character Element, and its LoRA file if it has one), where, and what happens, in a sentence or two.
- Length. Shape and size are 16:9 at 720p unless told otherwise.
- Anything that must or must not be in it.

Everything else you decide.

## Write the Outline

- **Many Shots with cuts between them, each from its own picture.** This is what holds her face. A Shot that starts after a cut is drawn fresh from her LoRA and framed close, so her likeness resets every few seconds and the cut hides any drift. One long take from a fixed camera is drawn by copying picture after picture, so her face and skin drift with nothing to hide it: the Creator judged a cut Film "actually postable" and a 27 second fixed-camera take, after five storyboards, a downgrade (2026-12-28). For footage that should look like a cam, use a motion transfer (the `motion-transfer` skill), not a Film.
- **One place, a few Setups, the camera still within each.** Describe the place once. Change Setup (angle, distance) at a cut; never write a camera move.
- **Outfits in story order**, each described alone and at rest, **and showing the body the Shots will show.** Every later picture copies her body from the Outfit's own picture. An Outfit drawn covered (a shirt mostly closed) gives the Model nothing of hers to copy when the garment opens, and it invents a heavier, more muscular, darker body the moment skin shows; four rounds of "slender, slim arms" in the words changed nothing, and describing the Outfit as worn wide open with her torso visible fixed it at once. Same wrong result twice means the reference is wrong, not the words. A Shot names the Outfit it shows (`wears`).
- **One action a Shot, five seconds a Shot.** No `then` unless the body is moving through several things in one take.
- **Framing in plain words in every `start`**: "seen from the waist up, in the centre of the frame, her head near the top". Knees up or closer; no wide Shot of a face.
- **A garment comes off in Continuing Shots, two to four of them, in one position**: the first has `start` and `end`, each next one `"continues": true` and its own `end`. Every `end` states the result bluntly ("Her shirt is gone. She is topless in black panties.") and ends "The camera has not moved: the same room, the same light, as bright as before."
- **Nothing to undo first.** A shirt worn open, a strap, a towel held. Not a tied belt, a zip, a clasp behind the back.
- **No change of pose inside a Continuing run.** Kneeling to leaning forward, or to lying down, lost the room every time it was tried, with `"moves": true` as well: the lamp vanished, the window changed sides, her face slipped. Kneeling to lying in one Shot also warped the picture. Put a change of pose at a cut, as a new Shot with its own picture.
- **In a picture where her hands hold a garment, say where both hands are and nothing about her arms' reach.** "Arms spread wide" beside "holding the shirt" drew four hands. Add "She has exactly two arms" to every `end`.
- **In an `end` picture, name what her arms are not doing** ("both arms down, no hand near her head") when the picture before has an arm raised: otherwise three ends in a row copy the same pose and the Shots between them do not move.
- **When nothing is said, say her mouth is closed.** "Laughing" and "open-mouthed smile" in every Shot make her mouth words that are not there, which shows against music. Keep open-mouthed expressions to one or two Shots and write "her lips together, not speaking" in the rest.
- **When she moves away from the camera, move the camera.** On the bed she is small from the foot of the bed: start a new Setup closer in (the phone moved to the nightstand), behind a dissolve.
- **Write the whole body moving, not one gesture.** "Tilts her head and smiles" gives a still figure with a moving head, which reads as slow motion. Give every Shot weight shifting, hands travelling, shoulders and hair moving, a step: "sways her hips, runs both hands up through her hair, and steps toward the camera".
- **Give her face something to do in every Shot, and say it plainly.** A Shot keeps the face its first frame has, and a character's LoRA has one default face. Write an expression that changes within the Shot ("grins, glances down at her hands, then looks up and laughs"), and put expressions in the `start` and `end` pictures too. Mild words: "a small smile" gives a small smile; "runs her tongue along her lip" gave a cartoon.
- **Say her skin is clear; never ask for "skin texture".** Asked for natural skin texture at full size, the picture Model gave her freckles and marks she does not have. Real pores come from the upscaling at the end, not from words.
- **Never write "slowly".** This video Model already moves as if in slow motion. Write brisk actions, with enough in each five seconds to fill it, and set `"speed": 1.25`.
- **Bright even light keeps her face; low golden light loses it.** Asked for "golden evening light", the picture Model gave deep shadow across half her face, a tan and freckles, and a different woman. Ask for bright clean daylight with her whole face evenly lit, and get warmth from a lamp and the room. Do not add "tanned" to a character's description: it brought the freckles with it. Warm the finished Film in the grade if the mood needs it.
- **A close Shot is drawn from her LoRA alone, and that is her truest face.** A Shot of size `close-up` is drawn with no reference picture; any other size is drawn by copying the Outfit's picture, and the copying adds freckles and marks. In an upright 9:16 Film every Shot comes out close whatever the words say, so make them all `close-up` and describe what she wears in each Shot's own `start`. The first intro made this way passed the storyboard in one round after two rounds of copied pictures did not.
- **No props** unless the story needs one, and then it is in the frame from the start.
- **Light**: say it is bright enough to see the face clearly, in the look and in every scene's `light`.
- **No moving water**, smoke on a body, or other fluid physics.

## Settings

```json
{"size": "16:9", "res": "720p", "fps": 16, "quality": "final", "video_model": "dasiwa", "image_model": "fineporn",
 "lora": "<the character's file>", "lora_strength": 0.9, "frames": "fast", "trim": 0.4, "speed": 1.25,
 "auto": false, "sound": false, "place": "rented", "collections": ["testing"]}
```

`auto: false` always: the Film stops at its Storyboard.

## Check the Storyboard, every frame, before filming

Fetch each frame (`start_url`, `end_url`) and look at it. Each must pass all six:

1. The right Outfit.
2. The framing shows the action the Shot is for (a skirt coming off needs hips in frame).
3. The same room as its neighbours.
4. Light that matches its neighbours.
5. The whole face in frame, and one person only.
6. Her face does something in this Shot: the picture's expression is the one the Shot starts or ends on, not the default stare.

Redraw what fails (`POST /api/films/{id}/redraw`, one at a time) with blunter words, at most three tries; then change the Shot. Approve only when all pass.

## Looking like a real phone shot (pictures and clips, tested 2026-12-29)

Tidy, centred pictures give a generated character away. In three scenes drawn both ways, the lopsided one looked more real each time.

- **The place is imperfect, never the character.** Say: off to one side, uneven empty space, things cut off by the edges, nothing lined up. Name something that cuts into the frame, something left as it was, and light from one side. The face stays sharp, bright and in full view, with one short expression.
- **Do not say that a phone is held, or by whom.** It draws a stranger's hand with a phone.
- **Distance.** "Far away", "whole figure" and "small in the frame" do nothing. Name the shoes in the clothes, and say "full-length view, feet on the ground with plenty of empty ground below them and plenty of sky above". A character's LoRA at a lower strength adds almost nothing. Long descriptions of the face bring the camera closer.
- **A small figure in a big place.** Do not draw it small, and do not ask the Model to extend the picture. Draw the character large, draw the place empty in the same light, and join them with `../motion-transfer/scripts/wide.py` (`cutout.swift` compiled beside it as `cutout`). The horizon crosses the figure where it did in the first picture, which is what makes the size look right.
- **The same light, distance and face every time gives a set away, more than any one picture.** Beside 152 photos by ten real women, one character's pictures had soft even light in about 9 of 10 against 4 of 10, a face turned away or hidden almost never against 1 in 4, and were more alike in tone than any one woman's (2026-12-31). Across ten pictures mix hard sun, flash and dim light, whole figures and small ones, turned faces, and one strong colour in about half.
- **Her eyes are on what her hands do.** The Creator found 14 of 18 such pictures natural, against 1 of 6 with her eyes on the camera in the middle of a job (four of those six were one scene, so a hint and not proof).
- **One simple thing, really held or used.** Things that must join or fit went wrong in every version drawn: a pump on a wheel, a broken vase, a rope to a sled. So did heaps of laundry and string instruments. Look at what the hands touch, enlarged.
- **Deep blacks come mostly from the scene.** Asking for faded blacks, or changing colours afterwards, did not make pictures measure like photos.
- **AI reviewers cannot stand in for the Creator's eye.** Two of them, not told which version was which, matched the Creator's yes or no on only 7 to 17 of 26 pictures.
- **A clip looks as real as its opening picture.** Name the same five or six objects in every Shot's picture so it is one room, draw two or three takes of each and choose the set that matches, and let one Shot open in the middle of an action.
- A clip larger than 320p on DaSiWa runs on the rented machine only: `POST /api/kernel/video` with `"place": "rented"`. `POST /api/video` has no `place` and drops it.

## Film, then check every clip

Lay six frames of each clip in a row and look: does the action happen, does anything appear or vanish, is it still the same person. Retake a clip that fails (`take-again`) and keep the old one if the retake is no better. Show the Creator the Film with a plain list of what is still wrong.

### Measure the movement, do not judge it by eye

A clip of a real person changes about 5 to 6 grey levels from frame to frame at 160 pixels wide (a motion transfer measured 5.6 to 6.0); the first directed Films measured 0.6 to 1.1, and looked like slow motion. Measure each clip and retake, with a livelier action, any under 3:

```bash
ffmpeg -hide_banner -i clip.mp4 -vf "scale=160:-2,format=gray,tblend=all_mode=difference,signalstats,metadata=print:key=lavfi.signalstats.YAVG" -f null - 2>&1 | grep -o "YAVG=[0-9.]*" | cut -d= -f2 | awk '{s+=$1;n++} END{printf "%.2f\n", s/n}'
```

A higher frame rate makes movement smoother, not livelier: it does not fix this. Where pace matters most and nothing is taken off, a motion transfer from a real clip moves like a person because it copies one.

## What it costs and takes (an A100, December 2026)

- A Storyboard frame: about 30 seconds at draft size, 50 at full size.
- A 5 second clip: about 1 minute at 480p, 5 minutes at 720p, about $0.30 at 720p.
- A machine: about 4 minutes to start, $3.75 an hour, gone 15 minutes after its last Job. Backlot starts more of them when the work is worth it, in other zones when one has none free.
- Follow it at `/static/watch.html?film=<id>`.

## A short intro or teaser (15 to 30 seconds)

What worked first time once the light was right (2026-12-28): upright 9:16 at 720p, six Shots of five seconds each cut to about 3.4, every one `close-up` from her LoRA, in one bright place, looking into the camera, her lips together in every `start` and `action`, two Outfits (three Shots each), no `end` pictures and no Continuing Shots. The clips measured 1.7 to 4.6 for movement against 1.4 to 2.4 for a long fixed take. Then music at `bpm = 240 / 3.43 = 70`, one bar a Shot. For a page anyone can see, clothed throughout.

## Music

A Film cut to music is timed after it is made; the video Model cannot hear. Backlot makes the track itself (`POST /api/kernel/music`, `docs/api.md`): instrumental, at the beats a minute you give, as long as the video, and the Creator's to post.

- For a track made here, choose the tempo from the Shots: with four beats to a bar, `bpm = 240 / seconds a Shot lasts`, so a Shot is one bar. Ask for three with different seeds and measure each (`librosa.beat.beat_track`): one in three ran at another tempo. The first beat is not at the start of the track; move the track so a beat lands on the first cut.

- Measure the track's pulse and which pulses are strong (`librosa.beat.beat_track`, then the mean onset strength of every second or third beat). Do not assume four beats to a bar: the first track used swings in threes, a strong beat every 1.5 seconds.
- Set the Film's pace so a Shot lasts a whole number of strong beats. Shots of 4.6875 seconds played 4 percent faster are 4.5 seconds, three strong beats; check afterwards that every cut lands on the grid (`select='gt(scene,0.25)'`).
- Start the track on a strong beat where it swells, fade in under half a second, fade out over two.
- A commercial recording makes a private version only: sites match audio against rights holders. Say so once and offer a track the Creator may use at the same tempo.

## Not built yet: say so, do not pretend

Speech in such a Film; a face pass for wide Shots; dissolves; where a character is, as a checked thing; one room picture shared by every Outfit; every later picture of a Continuing run drawn from one master picture instead of from the one before (the cause of skin darkening over a run).
