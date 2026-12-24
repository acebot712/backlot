# 05: Change a Shot's action, camera and length at the Storyboard

**What to build:** At the Storyboard each Shot shows its action, camera move and length, and the Creator can change them as well as the frame captions. Only what depends on the change is made again: a new action, camera or length remakes that Shot's video and the join; a new first frame also remakes its last frame.

**Blocked by:** 01

**Status:** done

Spec: `.scratch/film-first/spec.md`

- [x] API accepts action, camera (one of the known moves) and seconds for one Shot
- [x] Changing them before approval costs nothing; after rendering it remakes only that Shot's video and the join
- [x] The page offers the fields on each Storyboard Shot
- [x] Smoke test: other Shots' steps keep their files after one Shot is revised

## Comments

Built 2026-12-23. Tried in a browser against a test-mode server (the form opens, saves, and the Shot line updates); not yet used on a real Film.

- `POST /api/films/{id}/shot` `{"scene", "shot", "action"?, "camera"?, "seconds"?}` (`films.revise`). The Film view carries `cameras` (the moves to choose from) and `shot_seconds` (`[shortest, longest]`).
- Length: a Shot of a story is 2 to 5 s; a Film that is one Shot is 4 s to its video Model's longest clip. `settings.seconds` follows the new total.
- A change equal to what the Shot already has does nothing. A change while that Shot's video or the join is being made is refused (409). A stopped or failed Film is set going again, as `redraw` does.
- `films.redraw` with an empty caption for the last frame now takes the last frame away (it used to change the Outline and then refuse). The page has a "No ending" button for it.
- `films.shot_at` and `films.make_again` are shared by `redraw` and `revise`.
- Page (`static/js/films.js`): "Change Shot" opens the form in the Shot's card. What is typed survives the panel's refresh and a failed save.
- Reviews found and this fixed: the length range was 2 to 20 s for every Shot; a failed save lost the typed text; deleting a Film with a form open froze the list; a no-op change re-rendered.
