# Drive Backlot from a script or an agent

Backlot's page talks to a small HTTP API on your own Mac, and anything else can use it too. It has no key and no
account: it listens on `127.0.0.1` only. This API serves the page first, so it can change between versions; check
`/openapi.json` when something stops matching.

- A running Backlot serves this guide at `/api/help`, every route at `/docs`, and the schema at `/openapi.json`.
- Default address: `http://127.0.0.1:8765`. `backlot status` says whether it is running; `backlot` starts it.
- For one image or one video, the command line is shorter than the API: see "The command line" below.

## Which App is asking

Backlot is a Kernel that Apps build on (docs/adr/0005). Send `X-Backlot-App: yourname` with every request (lower-case
letters, digits, `-` and `_`, up to 40) and the Jobs you make are yours: only you list them, read them, change them and
remove them, and they stay out of Backlot's own feed and Library. With no header you are Backlot's own page, and what
you make appears there. Nothing checks the name.

- `GET /api/jobs` lists your own Jobs. `GET /api/queue` shows every App's running and waiting Jobs in the order they
  will run, each as `{"id", "app", "type", "what", "status", "expected", "started", "progress"}`: enough to see what is
  ahead of yours and for how long, and nothing of what was asked for.
- `note` on `POST /api/image` and `POST /api/video` is yours: any JSON object up to 2000 characters, kept on the Job
  and given back with it. Backlot never reads it.
- Likes and Collections are Backlot's own Library: they apply to Backlot's own Jobs, and `collections` on a request
  from another App is ignored.
- A Job made before Jobs said who asked is Backlot's own, and any App can read it by id.

## Asking the Kernel directly

An App (any program that sends `X-Backlot-App`) asks the Kernel: every route it needs is under `/api/kernel/`. The
routes in the rest of this guide are Backlot's own, for its own page and for a script that asks with no App name. They
add the Preset you choose to your words and turn an `@Name` into one of the Creator's Elements. Asked by a named App,
Backlot's own routes answer 403 with a sentence that points here. The Kernel takes an App's own words and pictures
exactly as written:

```bash
curl -s -X POST http://127.0.0.1:8765/api/kernel/image -H 'content-type: application/json' -H 'X-Backlot-App: yourname' \
  -d '{"prompt": "a red door in a white wall", "model": "wai", "size": "3:4", "negative": "people, text"}'
```

| Route | Fields |
|---|---|
| `POST /api/kernel/image` | `prompt`, `model`, `size`, `quality`, `seed`, `refs`, `negative`, `lora`, `lora_strength`, `pose`, `pose_strength`, `count`, `note` |
| `POST /api/kernel/video` | `prompt`, `model`, `size`, `res`, `fps`, `quality`, `seconds`, `seed`, `image`, `end_image`, `look_image`, `sound`, `beats`, `negative`, `count`, `note` |
| `POST /api/kernel/jobs/{id}/extend` | `seconds`, `prompt`, `seed`, `keep_last_frame`, `note`: a finished video made longer |
| `POST /api/kernel/jobs/{id}/sound` | `prompt`, `seed`, `note`: a soundtrack for a finished video |
| `POST /api/kernel/animate` | `prompt`, `motion`, `image`, `video`, `size`, `res`, `seconds`, `start`, `sound`, `strength`, `seed`, `note`: a motion transfer (see below) |
| `POST /api/kernel/music` | `video`, `prompt`, `bpm`, `bar`, `key`, `place`, `seed`, `note`: music for a video (see below) |
| `POST /api/kernel/refine` | `video`, `smooth`, `enlarge`, `parts`, `place`, `seed`, `note`: a video made smoother, larger, or both (see below) |
| `POST /api/kernel/lipsync` | `video`, `sound`, `place`, `seed`, `note`: a lip sync, on the rented machine only (see below) |
| `POST /api/kernel/upload` | a picture, or a video of movement for a motion transfer, as form field `file`; answers `{"id": "upload:...", "kind": "image"}` or `"video"` |
| `GET /api/kernel/jobs` and `/api/kernel/jobs/{id}` | your own Jobs, and one of them: poll it until `status` is `done`, `failed` or `cancelled` |
| `GET /api/kernel/jobs/{id}/file` | what the Job made (`?name=` for another of its files, such as a kept last frame) |
| `POST /api/kernel/jobs/{id}/cancel`, `DELETE /api/kernel/jobs/{id}` | stop one of your Jobs; remove a finished one (`?trash=true` also trashes its files) |
| `GET /api/kernel/queue` | every App's running and waiting Jobs in order: which App, what kind, how long |
| `POST /api/kernel/estimate` | how long settings would take, before asking |
| `GET /api/kernel/options` | the Models on this Mac and what each can do, the sizes, the limits |
| `GET /api/kernel/events` | your Jobs as they change, as Server-Sent Events, so you need not poll: first every Job of yours that is waiting or running, then `ready`, then a `job` event for each change (the whole Job, as the read above shows it). Progress comes at most twice a second per Job; a line starting with `:` every 15 seconds says the Kernel is still there. Nothing is replayed, so read a Job by its id for the truth after a reconnect |
| `GET /api/kernel/health` | who is answering |
| `GET /api/kernel/place` | where ComfyUI work runs (`"mac"` or `"rented"`), whether a rented machine is set up and on, and what it has cost. `more` says how many further machines are on beside the first (`on`, `starting`, of at most `limit`), what they cost so far (`cost`) and what the ones gone again cost (`spent`). Only Backlot's own page changes it, with `POST /api/place` |

- A request for an image, a video or a motion transfer may say where its work runs: `"place": "rented"` for the rented
  machine, `"mac"` for this Mac. Left out, it runs where the switch on Backlot's page says, which is this Mac unless
  changed. Work for the rented machine has its own lane: it runs beside this Mac's Jobs, one at a time there. Only
  what ComfyUI draws can go: LTX-2.5, Extend, sound and planning are refused there with a sentence, as is any request
  while no rented machine is set up. A Job never falls back to this Mac: if the machine is lost, it fails and says so.
  A Film takes the same field for all its pictures and clips (`POST /api/films`).
- No Preset field is read, and an `@Name` is only text.
- A picture is named by what made it, never by a path: `job:<id>` for one a Job of yours made (an image, or the last
  frame of a video that kept it), `upload:<id>` for one you uploaded (`POST /api/upload` answers `{"id": "upload:..."}`).
  `refs`, `image`, `end_image`, `look_image` and a beat's `end_image` all take these. You can name only your own, and
  a Job that Backlot's page shared with you.
- A Job is shown as Kernel facts: what was asked, where it stands, what it made. A finished one says in `can`
  whether it can be made longer or given sound, each with `ok` and, when not, `why`.
- An Edit of a picture is the one thing an App still asks of Backlot's own routes (`POST /api/jobs/{id}/edit`, `undo`,
  `redo`, and `GET /api/jobs/{id}` to follow it): in Backlot an Edit becomes a version of its picture, not a Job.
- `python server.py --kernel` serves the Kernel alone: only these routes, with no page and none of Backlot's own
  features loaded.
- `negative` is added to the Model's own negative prompt and never replaces it. `GET /api/options` lists the Models
  that read one (`reads_negative`); for any other it is left out, and the Job's `changes` says so.
- Everything else is as for any Job: what the Model can take and make, whether it is on this Mac, and the answer, a
  list of Jobs.
- A Model that draws adult characters only is never given words that name a child, by any route, in any part of a
  request. That is checked as every Job is queued and cannot be switched off.

## The shape of every request

1. `POST` what you want. The answer is the Job (or a list of Jobs, one per copy) with an `id`.
2. Read the Job with `GET /api/jobs/{id}` until `status` is `done`.
3. Fetch the file from the Job's `result.url` on the same address.

Job `status` is one of `queued`, `running`, `done`, `failed`, `cancelled`. A failed Job has `error` (text). While it
runs, `stage` says what it is doing and `progress` goes from 0 to 1. Jobs run one at a time, in order, because the
models share the Mac's memory.

Rendering on local models is slow: an image takes about a minute, a short Preview video a few minutes, a
Final video twenty or more. Poll every 5 to 10 seconds and allow a long timeout. `POST /api/jobs/{id}/cancel` stops a
Job.

To know how long something will take before asking for it, `POST /api/estimate` with
`{"requests": [{"kind": "image", "settings": {"model": "flux", "quality": "fast"}}]}` answers `{"seconds": [...]}`, one
figure per request, from what this Mac's finished Jobs like it took. A waiting or running Job carries the same figure
as `expected` in `GET /api/jobs`.

A request Backlot will not run is refused before it is queued, with HTTP 400 and `{"detail": "a sentence that says what
to change"}`. A missing or mistyped field gets HTTP 422 with the field's name. Nothing is queued in either case.

## An image

```bash
curl -s -X POST http://127.0.0.1:8765/api/image -H 'content-type: application/json' \
  -d '{"prompt": "a red bicycle leaning against a blue wall", "size": "16:9"}'
```

| Field | Values | Default |
|---|---|---|
| `prompt` | what to draw (required) | |
| `size` | `16:9`, `9:16`, `1:1`, `4:3`, `3:4`, `21:9`, or `ref` to match the first reference image | `1:1` |
| `quality` | `draft` (small and quick), `fast`, `max` (needs the FLUX base model, which setup does not install) | `fast` |
| `count` | 1 to 4 copies | 1 |
| `seed` | a number to repeat a result, or -1 for a new one | -1 |
| `refs` | up to 10 absolute paths of reference images | none |
| `style`, `genre`, `color` | names from `GET /api/options`, or `auto` | `auto` |
| `collections` | names of Collections to put the result in (also on `/api/video` and `/api/director/render`) | none |
| `lora`, `lora_strength` | one LoRA to apply: its file name in model storage's `loras` folder (a name, never a path), and how strongly, above 0 and at most 2. FinePorn only, on a picture made from text: not with `refs` and not on an Edit. Also on `POST /api/kernel/image`; `GET /api/kernel/options` lists the Models that take one in `takes_lora` and the file names that can be asked for in `loras` | none, 1.0 |

The answer is a list of Jobs. To send a picture of your own as a reference, upload it first:
`curl -s -F file=@photo.jpg http://127.0.0.1:8765/api/upload` answers `{"path": "..."}`; put that path in `refs`.

## A video

```bash
curl -s -X POST http://127.0.0.1:8765/api/video -H 'content-type: application/json' \
  -d '{"prompt": "waves rolling onto a beach at sunset, the sound of surf", "seconds": "4"}'
```

| Field | Values | Default |
|---|---|---|
| `prompt` | what happens and what is heard (required) | |
| `seconds` | a string: `"1"` to `"20"`, or `"auto"` | `"4"` |
| `size` | `16:9`, `9:16`, `1:1`, `4:3`, `3:4`, `21:9` | `16:9` |
| `res` | `480p`, `720p`, `1080p` | `720p` |
| `quality` | `draft` (Preview) or `final` (much slower, more photoreal) | `draft` |
| `fps` | 24, 25 or 30 | 24 |
| `image`, `end_image` | absolute path of a start frame, and of a frame to arrive at | none |
| `look_image` | absolute path of a look reference that guides without appearing | none |
| `beats` | more parts after the first, each `{"prompt", "end_image"}`: see below | none |

### A longer clip, part by part

`beats` chains a clip on Wan 2.2 or Wan 2.2 DaSiWa. The request's own `prompt`, `image` and `end_image` are the first
part; each beat is one more part of `seconds` each, which starts on the last frame of the part before, so the joins are
smooth. A beat's `prompt` says what happens in it, and its `end_image` (optional) is a picture it should arrive at: an
anchor that keeps a long clip on its story and stops it drifting. Up to 11 beats.

```bash
curl -s -X POST http://127.0.0.1:8765/api/video -H 'content-type: application/json' \
  -d '{"model": "dasiwa", "res": "320p", "size": "3:4", "seconds": "5", "image": "/path/start.png",
       "prompt": "She smiles and tilts her head.",
       "beats": [{"prompt": "She runs a hand through her hair and looks away."},
                 {"prompt": "She turns back and blows a kiss.", "end_image": "/path/kiss.png"}]}'
```

A Film whose video Model is one of these two plans with this: a Shot can carry up to three actions in one camera
setup (`action`, then the strings in the Shot's `then`), each made as one part of 2 to 5 seconds, and the planner cuts
only for a new camera setup. The Shot's exact ending, when it has one, is where its last part arrives. While a Film
waits at its script, `POST /api/films/{id}/script` takes `then` for a Shot (`{"scene", "shot", "then": ["...", "..."]}`;
an empty list makes it one action again), and the Shot's length follows.

It is one Job and one video. Its `stage` names the part being made ("Part 2 of 3: Motion, step 1/2"), its `progress`
runs across all the parts, and its expected time counts every part. Another Model answers 400 with the sentence that
says which Models chain. A part is made without seeing the parts before it, beyond the frame it starts on, so say in
each beat what the clip should hold on to (who, where, the light) if it matters.

## Sound for a finished clip

`POST /api/jobs/{id}/sound` `{"prompt"}` queues Add sound for a finished video of up to 30 seconds (a clip, or a Film's joined video): MMAudio makes a soundtrack from the picture, and the answer is a Job of type `sound`. Its result is a new video with the same picture, frame for frame, and the new sound as its only track; the source is not changed. `prompt` is optional and says what should be heard ("rain on a tin roof, distant thunder"). It makes effects and ambience, not speech that can be understood.

It is for clips from a Model that makes no sound (Wan 2.2 and its fine-tunes). `GET /api/jobs/{id}` lists it among a clip's `next` steps as `sound`, with `ok` false and the reason when it cannot be done. MMAudio is not part of setup: `setup/add_sound.sh` adds it (about 10.4 GB).

## A picture in a pose

A picture request may carry `pose`: a picture of a person standing, sitting or moving the way the new picture's person should. Only the pose is taken. ComfyUI finds the skeleton in that picture (body, hands and face) and the Model draws its own person, from your words, onto it; nothing of who is in the pose picture reaches the new one. It is for the opening picture of a motion transfer, which should stand as the person in the video stands, and for any picture where words alone do not hold a pose.

```bash
curl -s -X POST http://127.0.0.1:8765/api/kernel/image -H 'content-type: application/json' -H 'X-Backlot-App: yourname' \
  -d '{"prompt": "a woman in a grey tracksuit in a bright dance studio, full body", "model": "fineporn", "size": "9:16",
       "pose": "upload:1a2b3c4d5e.png", "lora": "my_lora.safetensors"}'
```

- `pose` is named like any picture (`job:<id>`, `upload:<id>`); on Backlot's own route a path is taken too. `pose_strength` says how firmly it is held, above 0 and at most 2, 1.0 when left out. In real drafts 0.8 and 1.0 held the pose and 0.6 let it go.
- FinePorn takes it, on a picture made from text, with or without a `lora`. It is not used together with reference images yet. `GET /api/kernel/options` lists the Models that take one now under `takes_pose`.
- Use a pose picture of the same shape as the picture you ask for: it is filled to that shape and cut at the centre, so an upright pose in a square picture loses its arms or legs.
- A posed draft takes about three times as long as a plain one (about four minutes against 80 seconds on this Mac, 2026-12-27).
- It is not part of setup: `setup/add_pose.sh` gets the two files it needs (about 2.1 GB) and the ComfyUI add-on. Without them the request is refused with a sentence that names them.

## A motion transfer

`POST /api/kernel/animate` makes a clip of the character in a picture moving the way a video moves (Wan Animate 2). It is asked of the Kernel, by an App or by a script with no App name, and the answer is one Job of type `animate`.

```bash
curl -s -F file=@dance.mp4 http://127.0.0.1:8765/api/kernel/upload   # {"id": "upload:1a2b3c4d5e.mp4", "kind": "video"}
curl -s -X POST http://127.0.0.1:8765/api/kernel/animate -H 'content-type: application/json' \
  -d '{"prompt": "a woman with long dark hair in a grey tracksuit, in a bright dance studio with a mirror wall",
       "motion": "a person dancing", "image": "job:<id>", "video": "upload:1a2b3c4d5e.mp4"}'
```

| Field | Meaning |
|---|---|
| `prompt` | what the character looks like and where they are. The place and the light come from these words, not from the picture or the video. Leave the movement out of it |
| `motion` | the movement in a few words, optional |
| `image` | the picture of the character: `job:<id>` or `upload:<id>` |
| `video` | the video of the movement: `upload:<id>` for one you uploaded (MP4, MOV, M4V or WebM, up to 200 MB and 120 seconds), or `job:<id>` for the video a Job made |
| `size`, `res` | the clip's shape and size: `9:16` at `480p` unless told; `320p`, `480p` or `720p` |
| `seconds` | 1 to 60; `auto`, the default, is as much of the video as there is, up to 60. A clip over 5 seconds is made five seconds at a time in one Job, each part carrying on from the last frame of the one before, so it is one clip with no joins |
| `start` | seconds into the video where the movement to follow begins |
| `sound` | `true`, the default, keeps the sound of the part of the video the clip followed, so a dance stays on its beat; `false` leaves the clip silent |
| `strength` | how firmly the movement is followed, above 0 and at most 4; 1 when left out. At 1 a fast dance comes out calmer than its video: on one dance the hips travelled 67 to 84 percent as far as the dancer's, and 101 to 105 percent at 2, with fewer frames that stand still (2026-12-30, two six second parts) |
| `guide` | what is taken from the video. `pose`, when left out: the movement of one person, their skeleton and face (Wan Animate 2). `outlines`: every frame's outlines, so what touches the character is followed too, such as a strap pulled off the skin or a finger pressing a lip (Wan 2.2 Fun Control). Outlines carry the video's hair, clothes' cut and place with them, the clip is at most 5 seconds, and its model is kept on the rented machine only (29 GB). `outlines_vace`: the same outlines followed by Wan 2.2 Fun VACE (37 GB, rented machine only), which is made from the text-to-video model a likeness LoRA is trained on, so a `lora` acts on it fully |
| `lora` | with `"guide": "outlines"` or `"outlines_vace"`: a likeness trained for the Wan 2.2 video model, two files in model storage's `loras` folder named `<lora>_high_noise.safetensors` and `<lora>_low_noise.safetensors`. Give what comes before those endings. With it the model knows the character, so their face no longer comes from the video's outlines | none |
| `lora_strength` | how strongly it is applied, above 0 and at most 2 | 1.0 |
| `after` | with `"guide": "outlines_vace"`: the clip this one carries on from, `job:<id>` or `upload:<id>`. Its last 9 frames open the new clip as they are, and the new frames follow the video from `start`, so two runs play as one shot: the same place, light, hair and clothes. `seconds` counts the whole new clip, those 9 frames included; drop them when joining | none |

- Only the movement is taken from the video. Who is in the clip comes from the picture. There is no way to ask for the character's face on the video's own footage.
- The picture and the video are each filled to the clip's shape and cut at the centre, and the video is read at 16 frames a second, so frame the character in the picture as the person is framed in the video (full body to full body).
- One Job makes at most 5 seconds. Following a longer video part by part is not built yet.
- The words are held to the adults-only rule like any Job's. Words cannot say who is in a video: that the person in it is an adult, and that you may use it, is yours to know before you upload it.
- Wan Animate 2 is not part of setup. It needs `wan_animate_2_distill_int8_convrot.safetensors` in model storage's `diffusion_models` folder and `clip_vision_h.safetensors` in `clip_vision` (both from Comfy-Org/Wan-Animate-2 on Hugging Face), beside Wan 2.2's text encoder and VAE. `GET /api/kernel/options` says under `animate` whether it is installed, its sizes and its limits.
- It needs this Mac's memory to itself. Two real runs of the same 2 second clip at `320p` (2026-12-27): 26 minutes with another App's chat model and a virtual machine loaded beside it, and under 16 minutes with the chat model unloaded, of which the ten steps took 4. Expect a 5 second clip at `480p` to take about half an hour when nothing else large is loaded, and several times that when something is. Ask `POST /api/kernel/estimate` with kind `animate` before queuing one.


## Music for a video

`POST /api/kernel/music` gives a video a track of instrumental music made for it (ACE-Step 1.5). The answer is one Job of type `music`, and its result is a new clip with the same picture: the video is not changed, and any sound it had is not kept.

```bash
curl -s -X POST http://127.0.0.1:8765/api/kernel/music -H 'content-type: application/json' \
  -d '{"video": "job:<id>", "prompt": "slow, sultry, deep bass, soft electric piano", "bpm": 70}'
```

| Field | Meaning |
|---|---|
| `video` | the video, 3 to 240 seconds: `job:<id>` or `upload:<id>`. The track is exactly as long |
| `prompt` | what the music is like, in a few words. It is always instrumental: nothing is sung |
| `bpm` | beats a minute, 40 to 200; 90 unless told |
| `bar` | beats to a bar: `2`, `3`, `4` or `6`; `4` unless told |
| `key` | a note and `major` or `minor`, such as `E minor` (the default) or `Bb major` |

- The music does not follow the picture by itself. To cut a video to it, choose `bpm` so that a Shot lasts a whole number of bars: with four beats to a bar, a Shot of 3.43 seconds is one bar at 70 beats a minute (`bpm = 240 / seconds of a bar`).
- It needs one file, `ace_step_1.5_turbo_aio.safetensors` (Comfy-Org/ACE-Step-1.5 on Hugging Face, Apache 2.0, 9.3 GB), in `checkpoints/` of model storage. Setup does not install it. `GET /api/kernel/options` says under `music` whether it is installed.
- It runs on this Mac or on the rented machine (`place`), like any work ComfyUI does.

## A smoother, larger video

`POST /api/kernel/refine` finishes a clip: it redraws stuck frames and doubles the frames a second (FILM), doubles the width and the height (Real-ESRGAN x2), or both. The answer is a list of Jobs of type `refine`: one, or one for each part. The video is not changed, and the new clip keeps its sound.

```bash
curl -s -X POST http://127.0.0.1:8765/api/kernel/refine -H 'content-type: application/json' \
  -d '{"video": "job:<id>", "parts": 4, "place": "rented"}'
```

| Field | Meaning |
|---|---|
| `video` | the video, half a second to 60 seconds: `job:<id>` or `upload:<id>` |
| `smooth` | `true` unless told. A video with more than 30 frames a second is refused |
| `enlarge` | `true` unless told. A video of more than 1440 on its longer side is refused |
| `parts` | 1 to 8 Jobs to cut the work into; 1 unless told, and each part is at least a second |
| `place` | `mac` or `rented`; left out, where Backlot's switch says |

- Smoothing tears what moves fastest. Every new frame is compared with the two real ones beside it, and a torn one gives way to the frame before it. The result says which: `held`, counted in frames of the new clip, and `redrawn` for the stuck ones. The check missed 3 of 49 badly torn frames in the one dance it was measured on, so look at the fast moments before posting.
- With parts, each is a silent clip of its own, and different rented machines can make them at once. When the last is done one more Job joins them: it has the same `group` in its settings, and `join` names the parts. If a part fails, nothing is joined. A machine that is not on yet takes about five minutes to start, so parts help a long video, or right after other work there.
- On a 48 GB M5 Pro, 14.5 seconds at 704x1280 took 3 minutes to smooth and 15 to enlarge (2026-12-30). It has not been timed on a rented machine.
- It needs `film_net_fp16.safetensors` in model storage's `frame_interpolation` folder (Comfy-Org/frame_interpolation on Hugging Face, 69 MB) and `RealESRGAN_x2plus.pth` in `upscale_models` (Real-ESRGAN's release v0.2.1 on GitHub, 67 MB). Setup does not install them. `GET /api/kernel/options` says under `refine` which are installed.

## A lip sync

`POST /api/kernel/lipsync` draws the mouth in a video again so it matches speech (LatentSync 1.6). It is for a clip whose picture and sound were made apart, such as a motion transfer given another voice. The answer is one Job of type `lipsync`, and its result is a new clip: the video it was made from is not changed.

```bash
curl -s -X POST http://127.0.0.1:8765/api/kernel/lipsync -H 'content-type: application/json' \
  -d '{"video": "job:<id>"}'
```

| Field | Meaning |
|---|---|
| `video` | the video, 1 to 120 seconds: `job:<id>` for the video a Job made, or `upload:<id>` for one you uploaded. Its own sound is the speech unless `sound` says otherwise |
| `sound` | another video whose sound is the speech, named the same way. Needed when `video` is silent |
| `place` | `rented` or left out. It runs on the rented machine only (see below), whatever the switch says |

- Only the mouth area is drawn again. The head, the body and the rest of the picture are the video's own, and the clip keeps the video's size and frame rate.
- It runs on the rented machine only: the model needs a card this Mac does not have. With no rented machine set up the request is refused. `GET /api/kernel/options` says under `lipsync` whether it can be asked for (`available`) and, when not, why (`why_not`).
- A frame in which no face is found keeps its own mouth: a head turned away or out of the picture. When there were any, the Job's result says how many: `"no_face": {"frames": 95, "of": 1181}`, counted at the 25 frames a second the model works at.
- The model's two files are kept in the rented machine's bucket and never on this Mac; `setup/rented_gcloud.sh` fetches them there. Its program is built on the first machine that runs one (about five minutes, once) and kept in the bucket for the others.

## An edit of a finished image

```bash
curl -s -X POST http://127.0.0.1:8765/api/jobs/$id/edit -H 'content-type: application/json' \
  -d '{"instruction": "make the bicycle green"}'
```

`$id` is the `id` of a finished image. The rest of the picture is kept. The answer is a Job: wait for it as for any
other, and its `result.url` is the edited picture. When it is done its `edit_of` names the image it changed, because an
edit does not become a new image in the Library: it becomes the next version of that one, whose own Job then shows it
as `result` and lists every version in `versions`. `POST /api/jobs/$id/undo` and `/redo` step back and forward.

| Field | Values | Default |
|---|---|---|
| `instruction` | the change, as a sentence (required unless `mask` is sent) | |
| `quality` | as for an image | `fast` |
| `mask` | a PNG as a `data:image/png;base64,...` URL at the image's own size: white is changed, black is kept. With no `instruction`, what is under the white is removed | none |

One image takes one edit at a time: a second is refused with HTTP 400 until the first has ended.

## Waiting and fetching

```bash
id=...   # the "id" from the answer above
while :; do
  s=$(curl -s http://127.0.0.1:8765/api/jobs/$id | python3 -c 'import sys,json; j=json.load(sys.stdin); print(j["status"], (j.get("result") or {}).get("url", ""), j.get("error", ""))')
  case "$s" in done*) break ;; failed*|cancelled*) echo "$s"; exit 1 ;; esac
  sleep 5
done
curl -s -o result.png "http://127.0.0.1:8765$(echo "$s" | cut -d' ' -f2)"
```

`result.file` is the file's name (so its extension), `result.url` where to fetch it, and `result.kind` is `image` or
`video`. `GET /api/jobs` lists every Job, newest first.

## A Film: one prompt, a whole film

`POST /api/films` with `{"prompt": "..."}` is enough. Say as much or as little in the prompt as you like: the story, the
look, how long, the shape, the light, the camera. Backlot reads what you stated and decides the rest. `@Name` uses a
saved character, location or prop. A prompt that is one moment becomes a Film of one Shot.

Optional fields override the prompt: `seconds` (4 to 10800), `size` (an aspect such as `"9:16"`), `res` (default
`"480p"`), `quality`, `video_model`, `image_model` (draws the cast and place pictures, default `"flux"`; each Shot's frames are always FLUX Klein's, drawn from those), and `auto` (`true` renders straight through; by default the Film stops for review
once its Storyboard is drawn).

1. Start: the answer is the Film. Poll `GET /api/films/{id}` until `status` is `review` (or `done` with `auto`), or
   `failed` (the reason is in `error`). `brief` is what was read from the prompt; `scenes[].shots[]` are the Shots, each
   with its captions, action, camera, seconds and the URLs of what is made so far.
2. Change what you want before any video renders: `POST /api/films/{id}/redraw` `{"scene", "shot", "which": "start" or
   "end", "caption"}` draws a frame again (an empty caption for `"end"` takes the last frame away), and
   `POST /api/films/{id}/shot` `{"scene", "shot", "action"?, "camera"?, "seconds"?}` changes a Shot (`cameras` and
   `shot_seconds` on the Film say what is allowed).
3. Approve: `POST /api/films/{id}/approve`. Each Shot renders, then the Film is joined; `video` is its URL.

Afterwards `POST /api/films/{id}/take-again` `{"scene", "shot"}` renders one Shot again, and
`POST /api/films/{id}/extend` `{"scene", "shot", "seconds"}` makes one longer; each Shot's `extend` (`{"ok", "why"}`) says whether it can be, and why not. Each Shot also carries `faults`: sentences naming the planning rules its action breaks as it reads now (a cause joined to its effect, a request for stillness, a character or prop the first frame does not show). Empty when it breaks none; a hint, never a block, and `POST /api/films/{id}/shot` with a new `action` clears it. A Shot whose finished video mostly stands still is taken again once by itself; if the second take does too, the Film goes on and the Shot's `check` (`{"flag", "retaken"}`) carries the reason in `flag` (empty when nothing was found).
Only what depends on a change is made again. `POST /api/films/{id}/stop` and `/resume` stop and carry on;
`DELETE /api/films/{id}` removes the Film and keeps what it made.

### A Film from a plan you wrote

`POST /api/films` with `"plan"` makes the Film from your own plan, and nothing is planned by a model. The planner writes a Film scene by scene and does not remember from one scene to the next what a character is wearing; a plan written whole does.

```json
{"prompt": "@Mira at home", "video_model": "dasiwa", "image_model": "fineporn", "lora": "mira.safetensors",
 "plan": {"title": "A night in", "look": "live action, warm lamp light.",
          "places": [{"name": "Bedroom", "spec": "a small bedroom with a double bed"}],
          "looks": [{"cast": "Mira", "name": "dressed", "spec": "an adult woman in a white blouse and a black skirt"},
                    {"cast": "Mira", "name": "nightdress", "spec": "an adult woman in a long white nightdress"}],
          "scenes": [{"title": "Home", "place": "Bedroom", "light": "warm lamp light", "summary": "She comes in.",
                      "shots": [{"seconds": 5, "size": "wide", "camera": "static frame", "cast": ["Mira"], "wears": "dressed",
                                 "start": "Wide shot of Mira in the doorway, one hand on the frame", "action": "she steps in and looks around"}]}]}}
```

- A Shot is written as the planner writes one: `seconds`, `size`, `camera`, `cast`, `start` (the first frame as a still picture), `action`, and optionally `then` and `end`. The planner's own rules are applied, and a plan that breaks one is refused with the reason.
- `looks` are the states a character passes through, in story order. A picture is drawn of each, and a Shot with `wears` has its frames drawn from that look's picture, so a cut does not reset what a character is wearing.
- A plan in which a character goes back to an earlier look is refused, and says where. `"wardrobe": "free"` in the plan allows it.
- `lora` and `lora_strength` put one LoRA on every picture the Film's own image Model draws (who a character is), with or without a plan.

### A Film with speech

`POST /api/films` with `"speech": true` lets the planner give a Shot one line for one character to say. Such a Shot is filmed by the talking Model (MiniMax H3), which makes the voice and moves the lips with it; the rest of the Film is filmed by the Film's own video Model as before. `"voice"` says in a few words how the voices sound ("warm, low and soft"), since the Model makes the voice anew for each clip and is told the same words every time.

- A speaking Shot is not started on its Storyboard frame: the talking Model is shown that frame as the look of who and what is in the clip. It will be the same person, place and clothes, not the same picture.
- A line is at most 24 words and its clip at most 10 seconds.
- Such a Film keeps each clip's own sound: the talking Shots are heard and the others are silent. No effects or ambience are mixed in, since they would be laid over the words.
- Not yet run on a real model as part of a Film (2026-12-27): whether the voice stays the same from Shot to Shot is not known.

## A Director shot

This is the older way to plan one Shot. It still works and is marked deprecated: a Film does the same from one prompt.


The Director plans a shot from who, where and what happens, then renders a start frame, a final frame and the video
between them.

1. Plan: `POST /api/director/plan` with `{"who": "...", "where": "...", "what": "..."}` (plus `res`, `seconds`,
   `quality`, `size` as for a video; `seconds` defaults to `"5"`). Wait until the Job is `done`. The plan is in
   `result.plan`.
2. Render: `POST /api/director/render` with the plan Job's own `params`, plus `"plan"` (the `result.plan` object, edited
   if you like) and `"plan_id"` (the plan Job's `id`). The answer is the render Job; wait for it and fetch `result.url`.

`POST /api/director/estimate` with the same fields as a plan answers the expected render time in seconds, before you
commit.

## A Scene: several shots, one film

A Scene is built from Director shots, so it uses the older planning routes above.

1. Start it from a finished Director shot: `POST /api/scenes` with `{"from_job": "<render Job id>", "name": "..."}`.
   The answer has the Scene's `id`.
2. Add a shot: `POST /api/scenes/{id}/shots` with `{"what": "what happens next", "join": "continue"}`. `join` is
   `continue` (starts on the last shot's final frame) or `cut` (a new angle, same characters and look). The answer is
   a plan Job. Wait for it, then render it exactly as in step 2 of a Director shot; its `plan_id` ties the finished
   shot to the Scene.
3. Assemble: `POST /api/scenes/{id}/assemble` with no body. The answer is a Job; its `result.url` is the film.

`GET /api/scenes/{id}` shows the Scene with its shots in order.

## The command line

```bash
backlot image "a red bicycle leaning against a blue wall" --out bicycle.png
backlot video "waves rolling onto a beach at sunset" --seconds 4 --out waves.mp4
```

Each starts Backlot if needed, queues the Job, waits, saves the file and prints its path. `--size`, `--quality`,
`--res`, `--seed` take the values in the tables above; `--ref`, `--start` and `--end` take image files;
`--json` prints the finished Job instead. `backlot jobs` lists recent Jobs. `backlot help` lists every command.

## For Claude Code

Backlot's folder holds two skills in `.claude/skills`: `generate-artifact` (a sheet, poster or board where Backlot
draws every picture) and `generate-video-artifact` (a composed video with titles and captions). They load when Claude
Code is started in Backlot's folder.

## Testing without the models

`STUDIO_TEST=1 backlot` starts a separate test server on port 8766 (or `STUDIO_TEST_PORT`) with its own empty Library,
where every model is an instant stand-in. Use it to check a script end to end in seconds.
