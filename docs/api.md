# Drive Backlot from a script or an agent

Backlot's page talks to a small HTTP API on your own Mac, and anything else can use it too. It has no key and no
account: it listens on `127.0.0.1` only. This API serves the page first, so it can change between versions; check
`/openapi.json` when something stops matching.

- A running Backlot serves this guide at `/api/help`, every route at `/docs`, and the schema at `/openapi.json`.
- Default address: `http://127.0.0.1:8765`. `backlot status` says whether it is running; `backlot` starts it.
- For one image or one video, the command line is shorter than the API: see "The command line" below.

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

## A Director shot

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
