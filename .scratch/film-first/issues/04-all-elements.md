# 04: Saved locations and props join the Film

**What to build:** `@Name` in a Film prompt brings any Element, not only characters. A saved location is used as the place picture for the place the planner puts it in. A saved prop is a reference picture for every Shot that names it.

**Blocked by:** 01

**Status:** done

Spec: `.scratch/film-first/spec.md`

- [x] A location Element replaces the drawn place picture and no place step is queued for it
- [x] A prop Element is among the references of the Shots that name it
- [x] The Film view shows given places and props with their own pictures
- [x] Smoke test covers a Film with a character, a location and a prop Element

## Comments

Built 2026-12-23 on stand-ins and canned planner replies; not yet used on a real Film.

- A saved prop joins the cast with kind "object" (the first real Film showed the planner already treats a lantern that way). A saved location is prefilled as one of the Outline's places. `film["given"]` holds characters and props, `film["given_places"]` the locations.
- The planner is told about both (`GIVEN CAST: Kit, Lamp (an object)`, `GIVEN PLACES: Harbor`). When it ignores a given place, `outline.use_given_places` gives that place the first Scene set somewhere the studio would have drawn; the Scene keeps the summary the planner wrote for it, so its Shots may still describe the old setting. With more given places than such Scenes, the extra ones stay listed on the Film, unused.
- "The Harbor" and "harbor" are one place (`outline.place_key`).
- A Shot names a prop when the planner lists it or its first frame, action or last frame mentions it by name. A Shot's cast is still capped at four.
- In a frame prompt a prop is "the object shown in <ref_image_k>", and a given place is shown by its picture alone: the planner's own words for it are used for planning the Shots, not pasted into the picture.
- `library._in_use` now also counts a picture a Film was made with (`films.holds`), so deleting or changing an Element no longer trashes a file a Film still draws from.
- Not done: nothing tells the Creator when a given place went unused; an Element added or deleted between starting a Film and its Outline can leave the two out of step (the same was already true for characters).
