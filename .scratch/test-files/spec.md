# Test files: code out of strings, state out of .test/

From the architecture review of 2026-12-23 (candidate 6, "a studio instance seam for tests"), built 2026-12-24 as a
much smaller change than the review sketched.

## Why smaller

The review wanted config, stores and the runner table passed in, so rules could be tested without HTTP. By the time
this was reached, the other five candidates had done that another way: `models_test.py` and `estimates_test.py` test
their modules in a plain Python, and the request and next-step rules are called directly. Rewriting every module to
remove its globals was no longer worth it.

## What was still awkward, and the decisions (settled with the owner)

1. Seven smoke checks carried their code in a string and started their own Python. They are now three real files,
   `queue_test.py`, `films_test.py` and `ltx_test.py`, each runnable alone; the smoke test runs each as its own
   process and counts its results.
2. A test that loads studio code itself gets its own state: in test mode `STUDIO_TEST_DIR` names the folder to use in
   place of `.test/`, and `checks.own_state()` points it at a temporary one.
3. The assertions moved unchanged, by script. Checks written by other sessions are confirmed by them before merging.
4. `smoke_test.main()` stays one function: later checks reuse what earlier ones made, and every session adds to it.
5. Saved Elements are read at startup (`elements.load_elements()`, called by `server.py`), not on import.
