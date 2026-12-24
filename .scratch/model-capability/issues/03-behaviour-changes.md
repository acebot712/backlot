# 03: The behaviour changes, one commit each

**What to build:**

1. Fixed frame rate (spec decision 5). `models_test.py` gains the check that every record agrees with what `admit` accepts.
2. Server-side quality downgrade with `changes` on the Job (decisions 6 and 15); the page's downgrade is deleted.
3. Films checked like `POST /api/video`, no Storyboard last frame for a Model that takes none, and an Outline Job
   checked for the planner (decision 9).
4. The page: default Model from `/api/options`, `MODEL_SUB` built from `can` (decision 11).

**Blocked by:** 02

**Status:** ready-for-agent

Spec: `.scratch/model-capability/spec.md`

- [ ] A Wan 2.2 request at any frame rate is accepted and stored at 16; Extend and Details read the true rate
- [ ] `POST /api/image` at Best detail without the base model runs at Quick and says so
- [ ] A Film on Wan 2.2 5B draws no last frames; a refused step shows its sentence
- [ ] Smoke test passes

## Comments
