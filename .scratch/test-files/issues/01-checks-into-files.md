# 01: The code-string checks become test files with their own state

**What to build:** `STUDIO_TEST_DIR`; `checks.own_state`, `checks.captured`, `checks.run_file`; `queue_test.py`,
`films_test.py`, `ltx_test.py`; Elements loaded at startup.

**Blocked by:** None

**Status:** needs-info

Waiting on the Film session and the queue session to confirm their moved checks.

Spec: `.scratch/test-files/spec.md`

- [x] No check in `smoke_test.py` carries Python in a string
- [x] Each new file runs alone: `uv run python queue_test.py`
- [x] The same 26 checks as before, with the same sentences and assertions
- [x] Smoke test passes with the same total
- [ ] The Film session and the queue session have confirmed their checks

## Comments

Built 2026-12-24 on branch `ticket/test-files`.
The move was done by a script. Each code string became a function body, indented and otherwise unchanged, still
printing what it printed; `checks.captured` runs it and hands back its stdout and stderr as `r`, so every line after
the old `subprocess.run` call is the same. `smoke_test.py` went from 2,029 to about 1,600 lines.
One difference in how they run: scenarios in the same file now share one Python process, where each had its own.
`queue_test.py` runs queue order, then the missing-Model refusal, then ended Jobs last, because that one starts a
worker thread. `films_test.py` runs the failed Film, the Outline, then the plan rules; all three assign into module
attributes of `outline`, `films` and `jobs`, and pass in that order.
Each file's state is a temporary folder, so these checks no longer read or write `.test/`.
Counts: `ltx_test.py` 2, `queue_test.py` 11, `films_test.py` 13, which is the 26 the seven functions held. Smoke
test: 366/366 before and after, on port 8781.
Second commit: `elements.load_elements()`. The list object is kept, since `recipes.py` and the routes hold on to it.
