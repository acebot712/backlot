# 08: Continue Join

**What to build:** When adding a Shot to a Scene, the Creator can choose Continue instead of Cut. A Continue Shot starts exactly on the previous Shot's final frame, without rendering a new start frame, and Director plans it knowing what happened in the previous Shot (its final frame and motion), so continuity is planned.

**Blocked by:** 07

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [x] Each added Shot offers Continue or Cut
- [x] A Continue Shot's video uses the previous Shot's final frame as its start image and no new start frame is rendered
- [x] The planner brief for a Continue or Cut Shot includes the previous Shot's final frame and motion
- [x] A Continue Shot's Plan describes the existing start frame rather than inventing a new one
- [x] Smoke test asserts the recorded start image for Continue and a fresh start frame for Cut

## Comments

Server and API side done; `static/index.html` was not touched (another session is redesigning the page). "Each added Shot offers Continue or Cut" is met at the API (`JOINS = ("cut", "continue")`) but stays unticked until the page offers the choice. Smoke test: 60/60 pass (5 new checks).

- `POST /api/scenes/{id}/shots` now accepts `join: "continue"` (default is still `"cut"`). The page's Add Shot form should send `{"what", "join": "continue" | "cut", "seconds"?, "camera"?, "seed"?}`. A Continue returns 400 if the previous entry's Shot has no finished final frame.
- Both Joins store `params["previous"] = {"shot", "final_frame", "motion", "final"}` on the plan job (and the director job rendered from it): the previous entry's Plan final frame caption and motion, and its final frame result (`{"kind", "file", "url"}`).
- `director_brief()` adds `PREVIOUS SHOT, LAST FRAME:`, `PREVIOUS SHOT, MOTION:` and a `JOIN: Continue. ...` or `JOIN: Cut. ...` line. `director_system.txt` has a short general section on these lines; the planner's JSON output is unchanged.
- A Continue Plan's `start_frame` is set to the previous Plan's final frame caption (after the planner answers, and again at render time, so an edit on the page cannot change it). The page should show the start frame caption read-only for Continue plans (`params.scene.join == "continue"`), and the start frame image can be shown from `params.previous.final.url`.
- `run_director` for a Continue renders no start frame: the start is the previous Shot's final frame file (result `start` is that same `{"file", "url"}`), the video's start image is that file, and only the final frame and video are rendered. The estimate counts one frame instead of two.
- Cut behaviour is unchanged apart from the extra brief lines. Assembly works with a Continue entry (checked with a three-Shot Scene).
- Note for ticket 09: `previous` is a snapshot taken when the Shot is added; reordering or replacing the Shot before a Continue does not update it.

UI criteria completed by the page work on master (commits b98f4a3 and 2b0e2f4), checked by the UI session against an isolated test-mode copy.
