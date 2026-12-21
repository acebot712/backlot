# 07: Scene with Cuts, assembled into one video

**What to build:** The Creator starts a Scene from a Director Shot, writes what happens next, and adds Shots joined by a Cut (new angle, same Elements and look, own start and final frames). Each new Shot goes through Plan review as usual. The Creator assembles the Scene into one video that keeps each Shot's sound; it becomes a Generation and the originals stay. This is the tracer bullet for Scenes, Cuts only.

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] A Scene can be started from any finished Director Shot
- [x] Adding a Shot asks only what happens next; who, where, Elements and Presets carry over
- [x] Each new Shot shows its Plan for approval before rendering
- [x] Assembling produces one video whose length is the sum of its Shots, with sound, as a new Generation
- [x] Original Shots are unchanged after assembling
- [x] A Scene survives restarting Backlot
- [x] Smoke test covers a two-Shot Cut Scene and its assembly

## Comments

Server and API side done; `static/index.html` was not touched (another session is redesigning the page). Every criterion above is met at the HTTP API and checked by `smoke_test.py` (24/24 pass, 8 new checks). The page still needs its entry points: a "Start Scene" action on a finished Director card, an "Add Shot" form (what happens next, Join, optional length and camera), a Scene view with the entries in order and their Joins, an Assemble button, and a card for the new `assemble` job type (a video result; the page today only treats `image`, `video` and `director` as media).

A Scene Shot's Plan needs no new page code: it is an ordinary `plan` job, so the existing plan card shows it, and its Render button already posts `plan_id`, which links the finished Shot into the Scene. For a Scene plan the server takes who, where, Elements, Presets, aspect, resolution, quality and frame rate from the Scene and ignores those fields in the render request (what, length, camera, seed and the edited Plan still come from the request), so the plan card should hide its resolution and quality pickers for Scene plans.

### Endpoints

- `POST /api/scenes` `{from_job, name?}`: start a Scene from a finished director job. 400 if the job is not a finished Director Shot. Name defaults to the Shot's title or prompt. Returns the Scene.
- `GET /api/scenes`: `{"scenes": [Scene, ...]}`, most recently updated first.
- `GET /api/scenes/{id}`: one Scene. 404 if unknown.
- `POST /api/scenes/{id}/shots` `{what, join="cut", seconds?, camera="auto", seed=-1}`: queues a `plan` job (front of the queue, like any plan) whose brief uses the Scene's settings plus this `what`. Returns the plan job. 400 on an empty `what`, a Join outside `JOINS` or bad settings.
- `POST /api/director/render` (existing) with `plan_id` = that plan job: renders the Shot; when the director job finishes it is appended to the Scene's entries with its Join. A failed or cancelled render is not linked.
- `POST /api/scenes/{id}/assemble` (empty JSON body): queues an `assemble` job. 400 unless every entry's Shot is finished and its video exists. The job's result is `{"kind": "video", "file", "url", "scene", "seconds"}`, a new video Generation in the videos folder (`scene_<time>_<id>.mp4`); the Shots' files are not touched. Plain ffmpeg in real and test mode: each Shot is trimmed to its picture length, letterboxed to the Scene's size, resampled to the Scene's frame rate, with its sound padded or trimmed to match (silence for a Shot without sound), then concatenated, H.264 and AAC.

### Scene record (`scenes.json`, next to `jobs.json`; `.test/scenes.json` in test mode)

```
{
  "id": "hex", "name": "Fox story", "created": 1766280000.0, "updated": 1766280300.0,
  "settings": {"who", "where", "elements": ["Foxy"], "style", "genre", "color", "tempo", "language",
               "size", "res", "fps", "quality", "seconds"},
  "entries": [{"shot": "<director job id>", "join": null}, {"shot": "<director job id>", "join": "cut"}],
  "assemblies": ["<assemble job id>", ...]
}
```

- `settings` come from the first Shot's params; `elements` are the names of the Elements that Shot mentioned with @. `seconds` is the default length for new Shots; `camera` is per Shot and not shared.
- `GET` responses add a computed `"pending": [{"job", "type": "plan"|"director", "status", "join"}]`: Shots added but not yet entries (a queued or unrendered plan, or a render in progress). It is not stored.
- A Scene Shot's plan and director jobs carry `params["scene"] = {"id", "join", "after"}`, where `after` is the director job id of the entry that was last when the Shot was added (for ticket 08's previous-Shot brief), and `params["elements"]` = the Scene's Element names. `director_elements()` adds those names to the Shot's references, and `director_brief()` lists any not named again as `ALSO IN THE SCENE:`.
- Joins: `JOINS = ("cut",)` in `server.py`. Ticket 08 adds `"continue"` there and branches in `run_director` on `params["scene"]["join"]`.
- Entries are appended in completion order (jobs run one at a time, so that is queue order). Ticket 09's reorder, remove and replace operate on `entries`; nothing else holds the order.

