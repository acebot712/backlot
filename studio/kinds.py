"""The kinds of Job the worker runs, and what the queue needs to know of each. The Kernel adds its own five (an image, a
video, an Extend, sound for a video, a join: kernel.py), and code in this process adds more the same way: Backlot's own
App adds a Director Shot and the three the planner writes (pipeline.py). An App outside this process adds none: it
asks for the Kernel's kinds over HTTP. Nothing here knows what any kind is for. Imports nothing, so models.py and
estimates.py can ask it."""

kinds: dict[str, dict] = {}
runners: dict = {}  # kind -> what runs it: the table the worker reads (jobs.worker)


def add(name, run, loads=(), engine=None, seconds=None, learns=False, words="a step", adults_only=None):
    """Say how a kind of Job is run.

    run(job) returns the Job's result, or raises with a sentence the Creator can read.
    loads: the Models it needs on this Mac, as their names in models.py, or a function of the Job's params that gives
      them. A Job whose Model is missing is refused as it is queued.
    engine: the one model it leaves in memory, as a name to compare ("llm" for the planner: nothing overtakes such a
      Job, since someone is waiting on it), or None when it loads several or none. The queue keeps Jobs of one engine
      together.
    seconds: how long one takes before this Mac has finished any, as a number or a function of the Job's params.
    learns: whether that guess is then scaled by how this Mac's finished ones compared with it.
    words: what the Queue calls it to another App, which is told nothing else about it ("a video").
    adults_only: for a kind whose model shows people and is held to the adults-only rule (models.keep_adult):
      {"name": the model's name, "words": the settings that hold words}. Every Job of the kind is then refused, as it
      is queued, when those words name a child."""
    kinds[name] = {"run": run, "loads": loads, "engine": engine, "seconds": seconds, "learns": learns, "words": words,
                   "adults_only": adults_only}
    runners[name] = run


def get(name):
    return kinds.get(name) or {}


def loads(name, params=None):
    need = get(name).get("loads") or ()
    return tuple(need(params or {}) if callable(need) else need)


def seconds(name, params=None):
    """The kind's own starting guess, or None when it gave none (or is not a kind here)."""
    guess = get(name).get("seconds")
    return guess(params or {}) if callable(guess) else guess
