"""Tests of the Kernel's stream of Job changes (GET /api/kernel/events, studio/kernel_api.py): what an App hears, how
often, and what it never hears. Test mode in this Python (a state folder of its own); no worker runs, so each change
is made by the test.

Run on its own: uv run python events_test.py
"""
import json
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported
from studio import jobs, kernel_api  # noqa: E402
from studio import runners  # noqa: E402,F401 (says which Models are here: in test mode, all of them)
from studio.jobs import asking, enqueue, update  # noqa: E402

ASK = {"prompt": "a red bicycle", "model": "flux", "size": "1:1", "quality": "draft"}


def queue_as(app_name):
    mark = asking.set(app_name)
    try:
        return enqueue("image", dict(ASK), 1)
    finally:
        asking.reset(mark)


def heard(stream, until=None, limit=40):
    """Read events until one for a Job with this status (or "ready"); returns the Jobs heard, and the last line read."""
    out, line = [], ""
    for _ in range(limit):
        line = next(stream)
        if line.startswith("event: ready"):
            if until == "ready":
                break
            continue
        if line.startswith("event: job"):
            out.append(json.loads(line.split("data: ", 1)[1]))
            if until and out[-1]["status"] == until:
                break
        elif until is None:
            break
    return out, line


def open_stream(app_name, keep=0.3):
    one = kernel_api.Listener(app_name)
    kernel_api.listening.append(one)
    return one, kernel_api.events_of(one, beat=0.05, keep=keep)


def run():
    results = []
    theirs, own = queue_as("parlor"), queue_as(jobs.OWN)

    one, stream = open_stream("parlor")
    first, last = heard(stream, until="ready")
    results.append(check("events: a stream opens with the App's Jobs that are waiting or running, then says it is ready",
                         [j["id"] for j in first] == [theirs["id"]] and last.startswith("event: ready"), str([j["id"] for j in first])))

    update(theirs["id"], status="running", stage="Starting", progress=0.0)
    update(own["id"], status="running", stage="Starting")
    got, _ = heard(stream, until="running")
    results.append(check("events: a Job starting is heard at once, as the Kernel shows it, and another App's Job is never heard",
                         [j["id"] for j in got] == [theirs["id"]] and got[-1]["stage"] == "Starting" and got[-1]["params"]["prompt"] == "a red bicycle"
                         and one.line.empty(), str(got)))

    start = time.time()
    for step in range(1, 41):
        update(theirs["id"], progress=step / 40, stage=f"step {step}/40")
    got, _ = heard(stream, until=None, limit=3)
    more, _ = heard(stream, until=None, limit=30)
    seen = got + more
    results.append(check("events: forty steps of progress in a moment are sent as one or two, and the last one sent is where the Job stands",
                         1 <= len(seen) <= 3 and seen[-1]["progress"] == 1.0 and seen[-1]["stage"] == "step 40/40" and time.time() - start < 5,
                         f"{len(seen)} events, last {seen[-1]['progress'] if seen else None}"))

    update(theirs["id"], status="done", finished=time.time(), result={"kind": "image", "file": "x.png"}, progress=1.0, stage="Done")
    got, _ = heard(stream, until="done")
    results.append(check("events: a Job ending is heard at once, with what it made and what can still be done with it",
                         got[-1]["status"] == "done" and got[-1]["result"]["file"] == "x.png" and set(got[-1]["can"]) == {"extend", "sound"}, str(got[-1])[:200]))

    quiet = next(stream)
    results.append(check("events: with nothing to say the stream sends a line that is not an event, so a listener knows the Kernel is there",
                         quiet.startswith(":") and quiet.endswith("\n\n"), repr(quiet)))

    waiting = queue_as("parlor")
    heard(stream, until="queued")
    jobs.cancel(waiting)
    got, _ = heard(stream, until="cancelled")
    results.append(check("events: a waiting Job that is cancelled is heard as cancelled", got[-1]["id"] == waiting["id"] and got[-1]["status"] == "cancelled"))

    shared = queue_as(jobs.OWN)
    update(shared["id"], shared_with=["parlor"])
    got, _ = heard(stream, until="queued")
    results.append(check("events: a Job of Backlot's own is heard by an App only once it is shared with that App by name", got[-1]["id"] == shared["id"]))

    other, late = open_stream("another")
    first, _ = heard(late, until="ready")
    results.append(check("events: another App's stream opens with none of these Jobs", first == [], str(first)))
    stream.close()
    late.close()
    results.append(check("events: a stream that is closed is no longer told anything", one not in kernel_api.listening and other not in kernel_api.listening))
    return results


if __name__ == "__main__":
    checks.main(run)
