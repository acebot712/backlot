"""The Job store: every Job by id, the queue, saving to jobs.json, and the worker loop that runs Jobs one at a time.
The worker keeps Jobs for the model that is already loaded together (next_job), so models are loaded less often."""
import contextlib
import contextvars
import json
import os
import random
import re
import signal
import subprocess
import sys
import threading
import time
import traceback
import uuid

from . import estimates, kinds, models
from .settings import STATE_FILE, TEST_MODE
from .storage import write_json

# An App is a program that asks for Jobs: Backlot's own page and features, or another such as Parlor (CONTEXT.md).
# Every Job says which App asked for it. Nothing checks the name: Backlot has no accounts (ADR 0001), so it only keeps
# each App's Jobs apart. `asking` is the App of the request being answered; work Backlot starts for itself is its own.
OWN = "backlot"
APP_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
NOTE_MAX = 2000  # characters of an App's own note on a Job, as JSON
asking = contextvars.ContextVar("asking", default=OWN)


def app_of(job):
    return job.get("app") or OWN


def mine(job, app=None):
    """Whether this Job is the App's own (the asking App's when none is named)."""
    return app_of(job) == (app or asking.get())


def readable(job, app=None):
    """Whether the App may read this Job by its id: its own, one made before Jobs said who asked ("shared": any App
    may read those, since nothing recorded whose they were, and an App that made them still needs them), or one its
    own App shared with this App by name ("shared_with")."""
    return mine(job, app) or bool(job.get("shared")) or (app or asking.get()) in (job.get("shared_with") or ())


lock = threading.Lock()
jobs: dict[str, dict] = {}
queue: list[str] = []
wake = threading.Event()
current = {"id": None, "proc": None}  # the running Job and its subprocess, if any (Cancel and Quit stop it)


def save_state():
    with lock:
        data = json.dumps(list(jobs.values()), indent=1)
    write_json(STATE_FILE, data)


def load_state():
    if not STATE_FILE.exists():
        return
    for j in json.loads(STATE_FILE.read_text()):
        if j["status"] in ("queued", "running"):
            j["status"] = "failed"
            j["error"] = "Interrupted: the studio was restarted."
        if "app" not in j:  # from before Jobs said who asked: kept as Backlot's own, and readable by any App
            j["app"], j["shared"] = OWN, True
        jobs[j["id"]] = j


def update(job_id, **kw):
    with lock:
        jobs[job_id].update(kw)
    save_state()
    told(changed, jobs[job_id])


def enqueue(kind, params, seed, run=None, front=False, workflow=None, changes=None, note=None):
    """Queue a Job. workflow ({"id", "name", "step", "group", "total", "plan"}) marks it as one step of a workflow (see
    workflows). changes: sentences saying what was changed to make the request runnable. A Job whose Model is not on this Mac is refused here, before it is queued (models.py)."""
    if check_place:
        check_place(kind, params)
    with (placed(kind, params) if placed else contextlib.nullcontext()):  # is its Model where it will run
        models.require(kind, params)
    models.keep_adult(kind, params, run)  # the words as they will reach the Model, whoever asked and by whichever way in
    job_id = uuid.uuid4().hex
    job = {"id": job_id, "app": asking.get(), "type": kind, "params": params, "status": "queued", "created": time.time(),
           "seed": seed if seed >= 0 else random.randint(0, 2**31 - 1), "progress": 0.0, "stage": "Queued"}
    if note is not None:  # the asking App's own data: kept and given back, never read here
        job["note"] = note
    if run:
        job["run"] = run
    if workflow:
        job["workflow"] = workflow
    if changes:  # what was changed to make the request runnable, a sentence each (models.admit)
        job["changes"] = list(changes)
    with lock:
        jobs[job_id] = job
        if front:  # runs next, after the job in progress (never at the same time)
            queue.insert(0, job_id)
        else:
            queue.append(job_id)
        wake.set()
    save_state()
    told(queued, job)
    told(changed, job)
    return job


# ---------------------------------------------------------------- when a Job is queued
# Whatever keeps facts about Jobs (the Library, and which Collections a Generation made from another belongs in) hears
# of each new one, without the queue knowing what those facts are.
queued = []


def on_queued(listener):
    """Register listener(job), called with every Job as it is queued, after it is stored and before the caller has it
    back, on the thread that asked."""
    queued.append(listener)
    return listener


def told(listeners, job):
    """Call each listener with the Job. One that raises is logged and does not stop the rest, or change the Job."""
    for listener in list(listeners):
        try:
            listener(job)
        except Exception:  # noqa: BLE001 - a listener's fault must not hide the Job's own outcome
            print(f"A listener failed for {job.get('type')} Job {job.get('id')}:\n{traceback.format_exc()}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- when a Job changes
# Whatever shows Jobs as they go (the Kernel's stream of events to Apps) hears of every change: queued, started, each
# step of progress, a new stage, ended. It is told often, on the thread that made the change, so a listener must be
# quick and must not change the Job. What must happen exactly once, when a Job is queued or ends, is the other two.
changed = []


def on_changed(listener):
    """Register listener(job), called after every change to a Job is stored. The Job is the live record: read it,
    never write to it."""
    changed.append(listener)
    return listener


# ---------------------------------------------------------------- when a Job ends
# Whatever owns a Job (its Scene, the picture it is an Edit of, its Film) hears when it ends, without the queue knowing
# who owns what: each owner registers one listener and decides for itself whether a Job is its own.
ended = []


def on_ended(listener):
    """Register listener(job), called with every Job that ended: done (its "result" is set), failed (its "error") or
    cancelled, after that status is stored. Listeners are called in the order they registered, on the thread that ended
    the Job: the worker's, or the thread that cancelled a waiting one."""
    ended.append(listener)
    return listener


def announce(job):
    """Tell every listener that this Job ended. One that raises is logged and does not stop the rest, or change the Job."""
    mark = asking.set(app_of(job))  # a Job queued because this one ended (its sound, a Film's next step) is the same App's
    try:
        told(ended, job)
    finally:
        asking.reset(mark)


interrupt_engine = None  # stops what the image engine is making; pipeline.py sets it (the queue does not know ComfyUI)
interrupt_far = None  # the same for the Job in the other lane
# The queue has lanes: Jobs of one lane run one at a time, and the lanes run beside each other. Everything is in the
# lane "mac" unless the Kernel says otherwise (lane_of): it gives work for a rented machine a lane of its own, since
# that work takes none of this Mac's memory. The queue knows nothing of what a lane is.
MAIN, FAR = "mac", "rented"
lane_of = lambda job: MAIN  # the lane a Job runs in
in_lane = None  # a context a Job of a lane is run in: in_lane(lane)
check_place = None  # refuses a Job that asks to run where it cannot: check_place(kind, params)
placed = None  # a context a Job is queued in, for the place it will run at: placed(kind, params)
current_far = {"id": None}  # the Job running in the other lane
last_far = {"name": None}  # the model the last Job of the other lane left in memory there
# The other lane may have more workers than one (seats: one for each rented machine, places.py). Each takes that lane's
# Jobs one at a time; the first is the one above, and the further ones are kept here by their number.
seat_ready = None  # whether a seat's worker may take a Job now: seat_ready(lane, seat); it may take minutes to answer
far_seats = {}  # seat -> ({"id"}, {"name"}): the Job running there and the model it left loaded


def running_far():
    """seat -> the id of the Job running there, for every seat of the other lane that runs one."""
    seats = {0: current_far["id"], **{n: run["id"] for n, (run, _) in far_seats.items()}}
    return {n: jid for n, jid in seats.items() if jid}


def cancel(job):
    """Cancel a waiting Job, or stop the running one (its subprocess, else what the image engine is making). A waiting
    Job is cancelled at once and announced; a running one is announced by the worker when it stops."""
    job["cancel"] = True
    if drop_waiting(job["id"]):
        announce(job)
    elif job["status"] == "running" and current["id"] == job["id"]:
        if current["proc"]:
            os.killpg(current["proc"].pid, signal.SIGTERM)
        elif interrupt_engine:
            interrupt_engine()
    elif job["status"] == "running" and job["id"] in running_far().values() and interrupt_far:
        n = next(n for n, jid in running_far().items() if jid == job["id"])
        interrupt_far(n) if n else interrupt_far()


def drop_waiting(job_id):
    """Take a Job that is still waiting out of the queue and mark it cancelled; True when it was. A Job that is running,
    finished or unknown is left alone. Nothing is announced: that is cancel()'s part, so an owner dropping its own Jobs
    is not told about them."""
    with lock:
        job = jobs.get(job_id)
        if not job or job["status"] != "queued":
            return False
        if job_id in queue:
            queue.remove(job_id)
        job.update(cancel=True, status="cancelled", stage="Cancelled")
    save_state()
    told(changed, job)
    return True


def workflows():
    """Workflows: Jobs queued as one piece of work (the same workflow id), newest first. Each is {"id", "name", "total",
    "done", "running", "queued", "failed", "cancelled", "remaining", "jobs", "steps", "groups"}. jobs are its Job ids in
    the order they were queued; total is the number of steps it said it will have (never fewer than the steps known so
    far); remaining counts the steps that have not ended yet, whether running, queued or still to be queued. steps are
    its steps in order, each {"step", "group", "job"}: the order of its plan when a Job carried one (job is None until
    that step is queued), else the order queued. groups, when any step names one, are {"name", "total", "done",
    "running", "queued", "failed", "cancelled"} in the order they first appear."""
    statuses = ("done", "running", "queued", "failed", "cancelled")
    with lock:
        marked = sorted((j for j in jobs.values() if j.get("workflow") and mine(j)), key=lambda j: j["created"])  # the asking App's own
        found = {}
        for j in marked:
            w = j["workflow"]
            g = found.setdefault(w["id"], {"id": w["id"], "name": "", "total": 0, **dict.fromkeys(statuses, 0),
                                           "jobs": [], "created": j["created"], "plan": [], "rows": []})
            g["name"] = w.get("name") or g["name"]
            g["total"] = max(g["total"], w.get("total") or 0)
            g["plan"] = w.get("plan") or g["plan"]
            g[j["status"]] += 1
            g["jobs"].append(j["id"])
            g["rows"].append({"step": w.get("step") or "", "group": w.get("group") or "", "job": j["id"], "status": j["status"]})
    for g in found.values():
        rows, steps = g.pop("rows"), []
        for p in g.pop("plan"):  # planned steps in their order, each with its Job once that is queued
            want = {"step": p["step"], "group": p.get("group") or ""}
            hit = next((r for r in rows if (r["step"], r["group"]) == (want["step"], want["group"])), None)
            if hit:
                rows.remove(hit)
            steps.append(hit or dict(want, job=None, status=None))
        steps += rows  # Jobs no plan named
        names = list(dict.fromkeys(s["group"] for s in steps))
        g["groups"] = [] if names in ([], [""]) else [
            {"name": n, "total": sum(s["group"] == n for s in steps),
             **{k: sum(s["group"] == n and s["status"] == k for s in steps) for k in statuses}} for n in names]
        g["steps"] = [{"step": s["step"], "group": s["group"], "job": s["job"]} for s in steps]
        g["total"] = max(g["total"], len(steps))
        g["remaining"] = g["total"] - g["done"] - g["failed"] - g["cancelled"]
    return sorted(found.values(), key=lambda g: g["created"], reverse=True)


def record_inputs(job, label, inputs):
    """Test mode: keep on the job what the real runner would have received, one entry per phase.

    job["runner_inputs"] = {phase: {"prompt", "start_image", "end_image", "refs", ...}}, where phase is the stage label
    in snake case ("start_frame", "final_frame", "video") or the job type for a single-runner job ("image", "video",
    "plan", "enhance", "assemble"). An assemble record adds files, width, height and fps. Video phases add seconds, frames, fps, width and height; an Extend adds extend_source and
    extend_seconds to the same record."""
    phase = label.strip().rstrip(":").strip().lower().replace(" ", "_") or job["type"]
    with lock:
        job.setdefault("runner_inputs", {})[phase] = inputs
    save_state()


def check_cancel(job):
    if job.get("cancel"):
        raise RuntimeError("Cancelled")


def communicate(proc, input=None):
    """Wait for a runner's subprocess as the Job's current process (so Cancel and Quit can stop it); its output."""
    current["proc"] = proc
    out = proc.communicate(input)
    current["proc"] = None
    return out


def keep_awake():
    """Stop the Mac from idle-sleeping while a Job runs: a sleeping Mac stalls a render without an error. Returns the
    caffeinate process to terminate when the Job ends (None in test mode). It also exits on its own if the server dies.
    The display may still sleep, and closing the lid still sleeps the Mac."""
    if TEST_MODE:
        return None
    try:
        return subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return None


MAX_PASSED = 6  # how many times a waiting Job may be overtaken before it runs next whatever is loaded
last_engine = {"name": None}  # the model the last Job left in memory


engine = models.engine  # the model a Job needs in memory, as a name to compare


SWITCH_SECONDS = 120  # what swapping one large model for another costs, as measured on a 48 GB Mac; a Job that needs it counts as that much longer


def _pick(ids, loaded, passed, seconds):
    """Which of the waiting Jobs (ids, in the order they were asked for) runs next, as an index: the shortest, where a
    Job that needs another model than the one loaded counts as SWITCH_SECONDS longer. Only the Jobs in front of the
    first held one can be chosen (seconds: each waiting Job's expected time): nothing overtakes a plan, Enhance or outline (the Creator is waiting on it), and a Job
    overtaken MAX_PASSED times runs next whatever is behind it. Ties go to the Job asked for first."""
    held = lambda jid: engine(jobs[jid]) == "llm" or passed.get(jid, 0) >= MAX_PASSED
    if held(ids[0]):
        return 0
    stop = next((i for i, jid in enumerate(ids) if held(jid)), len(ids))

    def cost(jid):
        e = engine(jobs[jid])
        return seconds[jid] + (SWITCH_SECONDS if loaded and e != loaded else 0)
    return min(range(stop), key=lambda i: (cost(ids[i]), i))


def expected(ids):
    """Seconds each of these Jobs is expected to take, by id: what the queue orders by and the page shows."""
    history = [j for j in jobs.values() if j.get("status") == "done"]
    return {jid: estimates.expected_seconds(jobs[jid], history) for jid in ids}


def next_job(lane=MAIN, loaded=None):
    """Take the next Job of this lane off the queue (call with the lock held), or None when it has none waiting: the
    shortest waiting one (see _pick). The Jobs it overtakes are counted, so a long Job is never passed more than
    MAX_PASSED times."""
    ids = [jid for jid in queue if lane_of(jobs[jid]) == lane]
    if not ids:
        return None
    passed = {jid: jobs[jid].get("passed", 0) for jid in ids}
    pick = _pick(ids, (loaded or (last_engine if lane == MAIN else last_far))["name"], passed, expected(ids))
    for jid in ids[:pick]:
        jobs[jid]["passed"] = jobs[jid].get("passed", 0) + 1
    queue.remove(ids[pick])
    return ids[pick]


def line():
    """Everything running or waiting, from every App, in the order it will run (call with the lock held): what the
    Queue shows. Each is {"id", "app", "type", "what", "status", "expected", "started", "progress"} and nothing of what
    was asked for: an App sees that another App's Job is ahead of its own, and how long it will take, not what it is."""
    ids = [jid for jid in (current.get("id"), *running_far().values()) if jid and jobs.get(jid, {}).get("status") == "running"] + planned_order()
    seconds = expected(ids)
    return [{"id": jid, "app": app_of(jobs[jid]), "type": jobs[jid]["type"], "what": kinds.get(jobs[jid]["type"]).get("words", "a step"),
             "status": jobs[jid]["status"], "expected": max(1, round(seconds[jid])), "started": jobs[jid].get("started"),
             "progress": jobs[jid].get("progress") or 0.0} for jid in ids]


def planned_order():
    """The waiting Jobs' ids in the order they are expected to run, if nothing else is asked for: next_job played
    forward without changing anything (call with the lock held). The page shows places and waits from it."""
    ids, loaded, order = list(queue), last_engine["name"], []
    passed = {jid: jobs[jid].get("passed", 0) for jid in ids}
    seconds = expected(ids)
    running = jobs.get(current.get("id") or "")
    if running and running.get("status") == "running":
        loaded = engine(running)
    while ids:
        i = _pick(ids, loaded, passed, seconds)
        for jid in ids[:i]:
            passed[jid] = passed.get(jid, 0) + 1
        jid = ids.pop(i)
        loaded = engine(jobs[jid])
        order.append(jid)
    return order


def worker(runners, lane=MAIN, seat=0):
    """Run this lane's queued Jobs one at a time, forever: runners maps a Job type to its runner, read afresh for each
    Job (the kinds this process has added: kinds.runners). Every failure is stored on the Job for the Creator to see,
    and every Job that ends is announced to whatever owns it (on_ended). One worker runs for each lane, and the other
    lane may have further ones (seat 1, 2, ...), each taking a Job only when it may (seat_ready)."""
    running, loaded = (current, last_engine) if lane == MAIN else (current_far, last_far)
    if seat:
        running, loaded = far_seats.setdefault(seat, ({"id": None}, {"name": None}))
    while True:
        wake.wait()
        if seat and not (seat_ready and seat_ready(lane, seat)):
            time.sleep(2)
            continue
        with lock:
            job_id = next_job(lane, loaded) if queue else None
            if not queue:
                wake.clear()
        if not job_id:
            if queue:  # only the other lane's Jobs are waiting
                time.sleep(0.3)
            continue
        job = jobs[job_id]
        if job.get("cancel"):
            continue
        running["id"] = job_id
        loaded["name"] = engine(job)
        update(job_id, status="running", started=time.time(), stage="Starting", progress=0.0)
        awake = keep_awake()
        mark = asking.set(app_of(job))  # anything this Job queues while it runs is the same App's
        try:
            if job["type"] not in runners:
                raise RuntimeError(f"Nothing here runs a Job of the kind \"{job['type']}\".")
            with ((in_lane(lane, seat) if seat else in_lane(lane)) if in_lane else contextlib.nullcontext()):
                result = runners[job["type"]](job)
            update(job_id, status="done", finished=time.time(), result=result, progress=1.0, stage="Done")
        except Exception as e:  # noqa: BLE001 - every failure is shown to the user
            update(job_id, status="cancelled" if job.get("cancel") else "failed",
                   finished=time.time(), error=str(e)[:2000])
        finally:
            asking.reset(mark)
            running["id"] = None
            if awake:
                awake.terminate()
                awake.wait()
        announce(job)  # done, failed or cancelled: whatever owns it moves on
