# 09: A character that is not a person stays what it is

**What to build:** A Film's cast can be animals, creatures, robots or objects. Their reference picture and every frame show them as that kind of thing in its natural pose, not as a person-shaped figure. Seen on the first real run: a fox in the prompt was drawn upright in boots and gloves, because the cast picture asks for "one adult, standing, facing the camera, arms relaxed" and the frame prompts count "people".

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/film-first/spec.md`

- [ ] The Outline records each character's kind (person, animal, creature, machine, object) and the planner's spec describes it as that
- [ ] `cast_prompt` asks for a neutral reference view that suits the kind (an animal on all fours, side-on), and says "adult" only for a person
- [ ] `counted` counts characters, not people
- [ ] The rule that every person is an adult unless the idea says otherwise stays
- [ ] Smoke test: a stand-in Outline with an animal character gives prompts with no "person" or "adult" in them
- [ ] Real check: the fox prompt from ticket 01 gives a fox on four legs
