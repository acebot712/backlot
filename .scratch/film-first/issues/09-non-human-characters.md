# 09: A character that is not a person stays what it is

**What to build:** A Film's cast can be animals, creatures, robots or objects. Their reference picture and every frame show them as that kind of thing in its natural pose, not as a person-shaped figure. Seen on the first real run: a fox in the prompt was drawn upright in boots and gloves, because the cast picture asks for "one adult, standing, facing the camera, arms relaxed" and the frame prompts count "people".

**Blocked by:** 01

**Status:** done

Spec: `.scratch/film-first/spec.md`

- [x] The Outline records each character's kind (person, animal, creature, machine, object) and the planner's spec describes it as that
- [x] `cast_prompt` asks for a neutral reference view that suits the kind (an animal on all fours, side-on), and says "adult" only for a person
- [x] `counted` counts characters, not people
- [x] The rule that every person is an adult unless the idea says otherwise stays
- [x] Smoke test: a stand-in Outline with an animal character gives prompts with no "person" or "adult" in them
- [x] Real check: the fox prompt from ticket 01 gives a fox on four legs

## Comments

Built 2026-12-23 on stand-ins; the real fox check is still open.

- Cast entries carry `kind` (`outline.CAST_KINDS`). `outline.cast_kind` maps what the planner wrote: empty is a person, a known word maps across ("robot" is a machine), and any other word ("ghost", "dragon") is a creature, so nothing unknown is posed as an adult person by mistake.
- `films.CAST_POSE` gives each kind its reference pose. A creature or machine shaped like a human is still asked for as an adult.
- The kind is told to the planner's later calls (`cast_lines`) and named in every frame prompt for a character that is not a person (`films.specs`).
- An Element named with `@` that the planner does not list is recorded as a person. That is harmless today (it has its own picture and `counted` does not use the kind) but it is not right for an animal Element.

Real check, 2026-12-23 (the ticket 01 prompt again, 10 s, 480p Preview, LTX-2.5): the planner gave the fox kind "animal" with the spec "Small red fox ... wearing nothing, standing on all fours", its reference picture is a fox on four legs seen side-on, and it stays a fox on four legs in both Shots. The planner also made the lantern a cast member of kind "object", so the lantern got its own reference picture and looks the same in both Shots.
