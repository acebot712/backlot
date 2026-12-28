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

- **One place, two or three Setups.** A fixed camera (a phone on a dresser), described once in the Film's look and the place. The character comes toward it; it does not move.
- **Outfits in story order**, each described alone and at rest. A Shot names the Outfit it shows (`wears`).
- **One action a Shot, five seconds a Shot.** No `then` unless the body is moving through several things in one take.
- **Framing in plain words in every `start`**: "seen from the waist up, in the centre of the frame, her head near the top". Knees up or closer; no wide Shot of a face.
- **A garment comes off in Continuing Shots**: the first has `start` and `end`, each next one `"continues": true` and its own `end`. Every `end` states the result bluntly ("Her shirt is gone. She is topless in black panties.") and ends "The camera has not moved: the same room, the same light, as bright as before."
- **Nothing to undo first.** A shirt worn open, a strap, a towel held. Not a tied belt, a zip, a clasp behind the back.
- **A change of pose has an `end` too, with `"moves": true`.** Sitting down, lying down, stepping closer: the end picture is then drawn with the room and the camera kept and her position free. Without a picture at the far end the camera wanders and the room changes, however often the words say the camera is fixed. Free movement with no `end` is five seconds at most.
- **When she moves away from the camera, move the camera.** On the bed she is small from the foot of the bed: start a new Setup closer in (the phone moved to the nightstand), behind a dissolve.
- **Write the whole body moving, not one gesture.** "Tilts her head and smiles" gives a still figure with a moving head, which reads as slow motion. Give every Shot weight shifting, hands travelling, shoulders and hair moving, a step: "sways her hips, runs both hands up through her hair, and steps toward the camera".
- **Give her face something to do in every Shot, and say it plainly.** A Shot keeps the face its first frame has, and a character's LoRA has one default face. Write an expression that changes within the Shot ("grins, glances down at her hands, then looks up and laughs"), and put expressions in the `start` and `end` pictures too. Mild words: "a small smile" gives a small smile; "runs her tongue along her lip" gave a cartoon.
- **Say her skin is clear; never ask for "skin texture".** Asked for natural skin texture at full size, the picture Model gave her freckles and marks she does not have. Real pores come from the upscaling at the end, not from words.
- **Never write "slowly".** This video Model already moves as if in slow motion. Write brisk actions, with enough in each five seconds to fill it, and set `"speed": 1.25`.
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

## Not built yet: say so, do not pretend

Sound and speech in such a Film; a face pass for wide Shots; dissolves; where a character is, as a checked thing; one room picture shared by every Outfit.
