# 01: One estimator on the server, read by the page

**What to build:** `takes` on every Model record; `estimates.py` with one rule for every kind; `expected` on waiting
and running Jobs; `POST /api/estimate`; the page without an estimator of its own.

**Blocked by:** None

**Status:** ready-for-human

Spec: `.scratch/one-estimator/spec.md`

- [x] No Model id in `estimates.py`; no estimate worked out in the page
- [x] The Plan card, the Extend box, the queue and the Create button draw on the same module
- [x] `estimates_test.py` runs alone with `uv run python estimates_test.py`
- [x] Smoke test passes

## Comments

Built 2026-12-24 on branch `ticket/one-estimator`.
The rule: an image goes by the middle time of finished images of the same Model and quality; a video by what finished
clips of the same Model and quality took for their work; a Director Shot and an Extend by how finished ones compared
with their own starting guess. Until there are finished Jobs like it, the starting guess: the Model's `takes` for an
image or a video, frames plus clip for a Director Shot, the rendered window for an Extend.
Changed on purpose: the queue used to expect 400 s for any Director Shot and 60 s plus 50 s a second for an Extend
until it had history, then the plain middle of all finished ones whatever their size. It now uses the same formula
the Plan card and the Extend box always showed, scaled by history, so a long Shot is expected to take longer than a
short one and the card and the queue agree. The starting guesses for images and videos are the same numbers as
before. Every estimate is at least one second.
`director.is_continue` is `estimates.continues`. `jobs._expected` is `jobs.expected`.
The page: `estimateFor`, `vidWork` and `median` are gone from `jobs.js`; `expectedOf(job)` reads the Job. The composer
asks `POST /api/estimate` for the Create button and the quality and size pickers, in one request per redraw, and keeps
the answers until another Job finishes. Until the first answer the button shows no time instead of a guess.
Checked in a browser on a test-mode server: the Create button, both pickers and a running Job show times; no console
errors. Not run: the real server, where the figures would be real (stand-ins finish at once, so everything read ~1 s).
estimates_test.py: 12/12. models_test.py: 43/43. Smoke test (which includes both): 353/353, on port 8781.

Second commit, 2026-12-24: starting guesses from runs the other sessions measured on the owner's Mac.
Images at Quick, first load included: WAI-illustrious 75 s (was 60), One obsession 235 s and FinePorn 230 s (were 150).
Wan 2.2 and Wan 2.2 DaSiWa have their own figures now (95 s to load, 120 s per 2 s of 576x320 at Preview, double at
Final) in place of LTX-2.5's, which put a 2 s clip at about 45 s where it took 214 to 231 s. An Outline 45 s (was
180), a join 5 s (was 30). Wan 2.2 5B was never timed and keeps LTX-2.5's figures. LTX-2.5's own figures are
unchanged, though real 480p Film Shots ran about half as long again as they predict; history corrects that after the
first few.
One pinned queue ordering moved with this: `queue_order_checks` "models_apart" compared a default LTX-2.5 clip with a
default Wan 2.2 clip, and at 720p the Wan one is now expected to take far longer, so shortest-first runs the LTX-2.5
clips first even with Wan loaded. The check now uses a small Wan clip of about the same length, so it still tests
that the loaded Model decides between equals.
Not changed, and worth the queue's owner looking at: `jobs.SWITCH_SECONDS` is 45, and the measured cost of swapping
one large Model for another on this Mac is about two minutes.
estimates_test.py: 12/12. Smoke test: 353/353, on port 8781.
