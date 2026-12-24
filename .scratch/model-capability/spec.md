# Model capability: one owner

From the architecture review of 2026-12-23. Decisions below were settled with the owner (Q1 to Q16).

## Problem

What a Model can take and make, whether it is on this Mac, which Models a Job loads and why a request is refused are
spread over about nine server modules and five page files. The table in `presets.py` has a shallow interface (a dict
lookup); the rules a caller also needs live in the callers. Drift already present:

- Wan 2.2 lists 16 fps, but the API refuses anything except 24, 25 or 30, so Wan Jobs store a frame rate they do not have,
  and Extend sizes from the stored value.
- A Film's video Jobs skip the checks `POST /api/video` applies; on Wan 2.2 5B an end frame is silently dropped.
- Best detail without the FLUX base model is downgraded to Quick by the page and by Edits, but refused by `POST /api/image`.
- An Outline Job is never checked for the planner model.

## Decisions

1. **Owns:** what a Model can do, whether it is here, which Models a Job loads, which Model a Job holds in memory.
   Runner choice stays in `runners.py` but asks the module instead of knowing Model ids.
2. **Home:** `studio/models.py`. `installed.py` is absorbed; `presets.py` keeps sizes, Presets and the prompt that runs.
3. **Interface sits at request level:** hand over a kind and its params, get the params as they will run or a refusal in
   plain words. It covers only rules that depend on the Model. Rules that do not (empty prompt, count, file exists)
   stay with the caller.
4. **Seam:** one "is it here" probe chosen once at startup. Adapters: files on disk, everything present (test mode),
   a named set (tests).
5. **Fixed frame rate:** a Model with one frame rate ignores the requested rate and the Job stores the true one. Jobs
   already stored with the wrong value are read through the module.
6. **Unavailable quality:** the server downgrades to Quick and the Job says so. The page's own downgrade is deleted.
7. **Domain term:** Model, in `CONTEXT.md`.
8. **One record per Model:** name, kind, abilities, the files that make it installed, its guide. `CAN_LEAST` is deleted
   and an unknown id is refused. A stored Job naming a Model that no longer exists is still shown, with no next steps.
9. **Films:** Film creation and every Film video Job go through the same check as `POST /api/video`. The Storyboard
   does not draw last frames for a Model that takes none. A step that would be refused fails with the refusal sentence.
10. **Planner prompts and `presets.resolve`** select by ability (`sound`, `elements`, `tags`), never by Model id.
11. **Page:** delete the quality downgrade, the default ids `'flux'`/`'ltx'` and the retyped `MODEL_SUB` prose
    (`/api/options` names the default Model per kind; the line is built from `can`). The five "which Model made this
    Job" helpers wait for the next-steps work.
12. **Tests:** `models_test.py` at the repo root tests the module in-process through its interface, with no
    environment variable. The smoke test keeps one refusal per route.
13. **Delivery:** three steps, each passing the smoke test (issues 01 to 03).
14. **Interface:**

    ```python
    admit(kind, params) -> (params, changes)   # raises Refused; params as they will run, a sentence per change
    offer() -> {...}                           # for GET /api/options
    loads(kind, params) -> ("flux", "ltx")     # the Models a Job runs, in order; engine() is derived from it
    facts(job) -> {...}                        # what a stored Job really was: its Model, true frame rate
    use(probe)                                 # the seam
    ```
15. **A changed request:** the Job's params hold what runs; the Job carries a `changes` list of sentences.

## Out of scope

Request admission that does not depend on the Model (review candidate 2), server-stated next steps (candidate 3),
time estimates (candidate 4).
