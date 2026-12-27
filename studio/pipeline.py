"""Backlot's own App joins the Kernel: the kinds of Job it adds to the Kernel's five, and its features that listen for a
Job that ended (Scenes, Edits and Films each register their own listener as they load). server.py loads this; the
Kernel alone is kernel.py."""
from functools import partial

from . import director, director_time, edits, enhance, films, kernel, kinds, llm, outline, runners, scenes  # noqa: F401 (edits, films and scenes listen for ended Jobs)

# What each of these loads, and that nothing overtakes the three the planner writes, is still said in models.py (LOADS,
# engine), where the owner's own checks read it. Their runners, times and stand-ins are said here.
kinds.add("director", partial(director.run_director, render_image=runners.run_image, render_video=runners.run_video),
          seconds=director_time.guess, learns=True)
kinds.add("plan", director.stand_in_plan if llm.CANNED else director.run_plan, seconds=25)
kinds.add("enhance", enhance.stand_in if llm.CANNED else enhance.run_enhance, seconds=25)
# measured on real Films: an Outline takes 39 to 51 s (two or three planner calls)
kinds.add("outline", outline.stand_in if llm.CANNED else outline.run_outline, seconds=45)

note_frozen = kernel.note_frozen  # the names this module had while it was also the Kernel's start
start_worker, shutdown, cancel = kernel.start_worker, kernel.shutdown, kernel.cancel
