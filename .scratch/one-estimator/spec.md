# One estimator: the studio works out every time once

From the architecture review of 2026-12-23 (candidate 4), built 2026-12-24.

## Problem

Four places estimated how long a Job takes: `estimates.expected_seconds` (the queue's order), a line-for-line copy of
it in `static/js/jobs.js` (everything the page showed), `director.estimate` (the Plan card) and
`extend.extend_estimate` (the Extend box). The starting guesses named Models by id in two files, so a new Model's
guess was written twice, and the queue and the Plan card gave different figures for the same Director Shot.

## Decisions (settled with the owner)

1. `studio/estimates.py` is the only place a time is worked out. The page reads the answer.
2. A waiting or running Job carries `expected` seconds in `GET /api/jobs`. Settings not queued yet are asked about with
   `POST /api/estimate`, one or several at once. The Plan and Extend estimate routes stay and call the same module.
3. Starting guesses belong to the Model: `takes` on each record in `models.py`. `estimates.py` names no Model.
4. The Plan and Extend formulas are the starting guesses for those kinds, tiling included, under the same "this Mac's
   finished Jobs first" rule as the rest.
5. A whole Film's time is not part of this.
6. `workflowView` stays in the page as layout and reads the server's figures.
7. `estimates_test.py` tests the module in a plain Python; the smoke test runs it too.
