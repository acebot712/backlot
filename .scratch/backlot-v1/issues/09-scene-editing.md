# 09: Scene editing and organizing

**What to build:** The Creator manages Scenes: names them, sees Shots in order with their Joins, reorders or removes Shots, replaces a Shot with a new take (warned when that breaks the Continue of the next Shot), extends the last Shot, deletes a Scene with a choice to keep its Shots, and finds Scenes through search, filters and Collections.

**Blocked by:** 08

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] A Scene can be named and shows its Shots in order with their Joins
- [x] Reordering or removing Shots changes the next assembly
- [x] Replacing a Shot before a Continue returns a warning before it happens
- [x] The last Shot can be extended
- [x] Deleting a Scene asks whether its Shots go to the Trash too
- [x] Scenes appear in search, filters and Collections
- [x] Smoke test covers reorder, the replace warning and delete

## Comments

Server and API side done; `static/index.html` was not touched (the page is being redesigned in another session). Two criteria stay unticked until the page uses the API below: "Deleting a Scene asks whether its Shots go to the Trash too" (the API takes the two answers as flags; the asking is the page's), and "Scenes appear in search, filters and Collections" (the Scene list carries everything the page's client-side search and filters need, and the API can filter too, but the page does not show Scenes yet). Smoke test: 108/108 pass (13 new checks).

### Endpoints

- `PATCH /api/scenes/{id}` `{name}`: rename (trimmed, at most 120 characters; 400 if empty). Returns the Scene.
- `GET /api/scenes/{id}` and `GET /api/scenes`: each entry now also carries `type`, `status` (`"missing"` if the job is gone), `title`, `what`, `prompt`, `url` (the video), `final` (final frame url) and `broken`; the Scene carries `collections` (default `[]`). `pending` also lists a Scene Extend in progress as `{"job", "type": "extend", "status", "join": null, "extends": shot id}`.
- `GET /api/scenes?q=words&collection=Name`: optional server-side filters. `q`: every word must appear in the Scene's name or an entry's title, what or prompt (case-insensitive). `collection`: case-insensitive Collection name.
- `POST /api/scenes/{id}/order` `{shots: [shot ids]}`: the new order; 400 unless it lists every current Shot exactly once.
- `DELETE /api/scenes/{id}/shots/{shot}`: take a Shot out of the Scene; the job and its files stay in the Library. 404 if not in the Scene; 400 for the Scene's only Shot (delete the Scene instead).
- `POST /api/scenes/{id}/shots/{shot}/replace` `{take: director job id, confirm: false}`: put a finished Director Shot in that Shot's place with the same Join; the old take stays a Generation. If the next entry is a Continue and `confirm` is not true, nothing changes and the answer is 409 with `detail = {"warning", "continue_shot"}`; the page shows the warning and resends with `confirm: true`. 400 if the take is not a finished director job. A take already in the Scene moves from its own place (a new take rendered from a Scene plan is appended when it finishes, so the usual flow is: re-render the Shot's plan with `/api/director/render`, then replace the old Shot with the new job).
- `POST /api/scenes/{id}/extend` `{seconds, prompt, seed}` (same body and checks as `/api/jobs/{id}/extend`, so 480p and other sizes off the 64 grid are refused): extends the Scene's last Shot. Returns the `extend` job.
- `POST /api/scenes/{id}/collections` `{names}`: same rules as for Generations (trimmed, 40 characters, deduped ignoring case). Returns `{"collections"}`.
- `DELETE /api/scenes/{id}?trash_shots=false&trash_assemblies=false`: deletes the Scene record. Each flag is separate: `trash_shots` deletes its entries' jobs and moves their files to the Trash, `trash_assemblies` the same for its assemble jobs. A Shot another Scene still uses, or a job queued or running, is kept. Returns `{"ok", "trashed": [job ids], "kept": [job ids]}`.

### Decisions

- **Stale Continue: flagged, not refreshed.** A Continue's video already starts on the old previous Shot's final frame, so refreshing its `params["previous"]` snapshot would make the record lie about the video. Instead each entry has a computed `broken`: true for a Continue whose previous entry is no longer the Shot it was planned after (`params["previous"]["shot"]`; an Extend answers for its source). It is computed on every read, so undoing a reorder clears it. The fix is the Creator's: replace the broken Shot with a new take, or change its order back.
- **Joins after an edit:** each Shot keeps its Join; the first entry always has none, and a Shot moved off the front (which had none) becomes a Cut. Remove and reorder never warn; they return the Scene with `broken` set where it applies. Only replace warns first, as the spec asks.
- **Extend of the last Shot replaces it in place** (same position and Join), since the extended video starts with the whole original and keeping both would show it twice. The original stays a Generation. A Scene Extend job carries `params["scene_extend"] = {"scene", "shot", "final_frame", "motion"}` (the source Shot's captions, the motion plus "Then it goes on: <description>") and its result adds `final`, the extended video's last frame saved as a PNG, so a Continue or Cut can follow it. Only the last Shot can be extended through the Scene.
- **Trash in test mode** never uses Finder: `move_to_trash` moves the file to `.test/trash/` and refuses (500) any file outside `.test/`. The delete code moved into `delete_job()`, shared by `DELETE /api/jobs/{id}` and Scene delete; it no longer trashes a Continue Shot's start frame (that file is the previous Shot's final frame) and also trashes a Scene Extend's saved last frame.
- Fixed a test stand-in bug on the way: the fake Extend failed on Director test videos (sample aspect ratio mismatch in the ffmpeg concat); both inputs now get `setsar=1`.

UI criteria completed by the page work on master (commits b98f4a3 and 2b0e2f4), checked by the UI session against an isolated test-mode copy.
