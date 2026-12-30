"""Tests for the queue (studio/jobs.py): the order waiting Jobs run in, a Job whose Model is missing, and who is told
when a Job ends. Made-up Jobs in this Python, with a state folder of its own: no server, nothing rendered.

The scenarios in this file share one Python process, in the order run() lists them. Each sets every module attribute it
uses before it uses it (a stand-in for the planner, for saving, for the Job store), and must not count on one an earlier
scenario left behind or put back.

Run on its own: uv run python queue_test.py
smoke_test.py also runs these checks.
"""
import json
import os
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported
os.environ.pop("STUDIO_PLANNER_MODEL", None)  # the refusal check needs the planner to count as missing


def _queue_order():
    import json
    from studio import estimates, jobs
    from studio import pipeline  # noqa: F401 (Backlot's own App adds its kinds: a plan and a Director Shot are queued below)
    def order(kinds, loaded):
        jobs.jobs.clear(); jobs.queue.clear(); jobs.last_engine["name"] = loaded
        for i, (t, p) in enumerate(kinds):
            jobs.jobs[str(i)] = {"id": str(i), "type": t, "params": p}; jobs.queue.append(str(i))
        out = []
        while jobs.queue:
            j = jobs.jobs[jobs.next_job()]; jobs.last_engine["name"] = jobs.engine(j); out.append(int(j["id"]))
        return out
    def planned(kinds):
        jobs.jobs.clear(); jobs.queue.clear(); jobs.last_engine["name"] = None
        for i, (t, p) in enumerate(kinds):
            jobs.jobs[str(i)] = {"id": str(i), "type": t, "params": p}; jobs.queue.append(str(i))
        ahead = [int(x) for x in jobs.planned_order()]
        untouched = not any("passed" in j for j in jobs.jobs.values()) and len(jobs.queue) == len(kinds)
        out = []
        while jobs.queue:
            j = jobs.jobs[jobs.next_job()]; jobs.last_engine["name"] = jobs.engine(j); out.append(int(j["id"]))
        return [ahead, out, untouched]
    # the Wan clip is a small one, so it and the LTX-2.5 clip take about as long and only the loaded Model decides between them
    img, vid, wan, plan, shot = ("image", {}), ("video", {}), ("video", {"model": "wan", "res": "320p", "seconds": "2", "fps": 16}), ("plan", {}), ("director", {})
    print("RESULT " + json.dumps({
        "grouped": order([img, vid, img, vid, img], None),
        "loaded_first": order([vid, img, vid], "image:flux:fast"),
        "models_apart": order([vid, wan, vid, wan], "video:wan"),
        "plan_holds": order([vid, plan, img], "image:flux:fast"),
        "shot_waits_its_turn": order([shot, img, shot], "image:flux:fast"),
        "capped": order([vid] + [img] * 9, "image:flux:fast"),
        "shortest": order([("video", {"quality": "final", "res": "1080p", "seconds": "20"}), img, ("video", {"seconds": "2"}), ("image", {"quality": "draft"})], None),
        "planned": planned([("video", {"seconds": "20"}), img, ("video", {"seconds": "2"}), plan, img]),
        "learned": [estimates.expected_seconds({"type": "image", "params": {"model": "noobai"}}, []),
                    estimates.expected_seconds({"type": "image", "params": {"model": "noobai"}},
                                               [{"type": "image", "status": "done", "params": {"model": "noobai"}, "started": 1000, "finished": 1000 + t} for t in (400, 500, 900)])],
    }))


def queue_order_checks():
    """The worker keeps Jobs for the loaded model together. Runs jobs.next_job on a made-up queue in a test-mode Python
    of its own; nothing is rendered or saved."""
    r = checks.captured(_queue_order)
    line = next((l for l in r.stdout.splitlines() if l.startswith("RESULT ")), "RESULT {}")
    o = json.loads(line[7:])
    return [check("the queue keeps Jobs for the loaded model together, so models are loaded less often",
                  o.get("grouped") == [0, 2, 4, 1, 3] and o.get("loaded_first") == [1, 0, 2] and o.get("models_apart") == [1, 3, 0, 2],
                  json.dumps(o) + r.stderr[-400:]),
            check("nothing overtakes a plan, and a Job overtaken 6 times runs next",
                  o.get("plan_holds") == [0, 1, 2] and o.get("shot_waits_its_turn") == [1, 0, 2]
                  and o.get("capped") == [1, 2, 3, 4, 5, 6, 0, 7, 8, 9], json.dumps(o)),
            check("the shortest waiting Job runs first, and a short Job is not stuck behind a long one",
                  o.get("shortest") == [3, 1, 2, 0], json.dumps(o.get("shortest"))),
            check("the order the page is told is the order the Jobs then run in, and working it out changes nothing",
                  (o.get("planned") or [0, 1, 0])[0] == (o.get("planned") or [0, 1, 0])[1] and o["planned"][2] is True
                  and o["planned"][0][0] == 1, json.dumps(o.get("planned"))),
            check("a Job's expected time is the middle time of finished Jobs like it, or a starting guess",
                  o.get("learned") == [60, 500], json.dumps(o.get("learned")))]


def _installed():
    import json
    from studio import jobs, models, runners
    from studio.errors import Refused
    out = {"test_mode": [models.here(k) for k in ("flux", "flux_base", "ltx", "planner", "noobai", "wan")]}
    models.use(models.only("flux"))          # as on a real server with an images install
    before = len(jobs.jobs)
    try:
        jobs.enqueue("video", {"prompt": "x"}, -1); out["refused"] = None
    except Refused as e:
        out["refused"] = [e.status, e.detail == models.message("ltx"), len(jobs.jobs) - before]
    print("RESULT " + json.dumps(out))


def installed_checks():
    """A Job whose Model is not on this Mac is refused before it is queued, and a server knows what is here from the
    moment its runners are chosen. In a test-mode Python of its own; what counts as installed is checked in models_test.py."""
    r = checks.captured(_installed)
    line = next((x for x in r.stdout.splitlines() if x.startswith("RESULT ")), "RESULT {}")
    o, detail = json.loads(line[7:]), r.stdout[-600:] + r.stderr[-600:]
    return [check("test mode has every Model, so the stand-ins need no files", o.get("test_mode") == [True] * 6, detail),
            check("a Job whose model is missing is refused with HTTP 400 and its sentence, and never queued",
                  o.get("refused") == [400, True, 0], detail)]


def _job_ended():
    import json, threading, time
    from studio import edits, films, jobs, pipeline, scenes
    jobs.save_state = films.save_films = lambda: None
    out = {"listeners": [f.__module__.split(".")[-1] + "." + f.__name__ for f in jobs.ended]}
    owners, heard = list(jobs.ended), []
    def boom(job): raise RuntimeError("an owner at fault")
    jobs.ended[:] = [boom, lambda job: heard.append([job["id"], job["status"]])]

    def put(jid, status="queued", kind="plan", **p):
        jobs.jobs[jid] = {"id": jid, "type": kind, "status": status, "params": p, "stage": ""}
        if status == "queued":
            jobs.queue.append(jid)

    # the worker: one Job that finishes, one that fails, one cancelled while it runs
    def slow(job):
        job["cancel"] = True
        raise RuntimeError("stopped")
    def fail(job): raise RuntimeError("no luck")
    put("a", kind="plan"); put("b", kind="enhance"); put("c", kind="outline")
    threading.Thread(target=jobs.worker, args=({"plan": lambda job: {"text": "ok"}, "enhance": fail, "outline": slow},), daemon=True).start()
    jobs.wake.set()
    for _ in range(100):
        if len(heard) >= 3: break
        time.sleep(0.05)
    out["worker"] = sorted(heard)
    out["kept"] = [jobs.jobs["a"]["status"], jobs.jobs["b"]["error"], jobs.jobs["c"]["status"]]

    # cancel: a waiting Job at once, a running one through its engine
    heard.clear(); stopped = []
    jobs.interrupt_engine = lambda: stopped.append("engine")
    put("w"); put("r", "running", kind="image"); jobs.current["id"] = "r"
    jobs.cancel(jobs.jobs["w"]); jobs.cancel(jobs.jobs["r"]); jobs.current["id"] = None
    out["cancel"] = [list(heard), jobs.jobs["w"]["status"], "w" in jobs.queue, jobs.jobs["r"]["status"], jobs.jobs["r"]["cancel"], stopped]
    heard.clear()
    out["dropped_quietly"] = [jobs.drop_waiting("a"), (put("q"), jobs.drop_waiting("q"))[1], list(heard)]

    # the owners themselves: only a finished Job changes a Scene or a picture; a Film stops its own Jobs
    jobs.ended[:] = owners
    quiet = {"id": "x", "type": "director", "status": "failed", "params": {"scene": {"id": "none", "join": "cut"}, "edit_of": "none"}}
    scenes.job_ended(quiet); edits.job_ended(quiet); pipeline.note_frozen(quiet)
    jobs.jobs.clear(); jobs.queue.clear(); stopped.clear()
    film = {"id": "f", "status": "rendering", "error": "", "updated": 0, "outline": None, "steps": {
        "video:0.0": {"job": "w1", "tries": 1}, "video:0.1": {"job": "w2", "tries": 1}, "video:0.2": {"job": "run", "tries": 1},
        "video:0.3": {"job": "old", "tries": 1, "file": "old.mp4"}}}
    films.films["f"] = film
    for jid, key, status in (("w1", "video:0.0", "queued"), ("w2", "video:0.1", "queued"), ("run", "video:0.2", "running"), ("old", "video:0.3", "done")):
        put(jid, status, kind="video", film={"id": "f", "key": key})
    put("other", kind="video")
    jobs.current["id"] = "run"
    films.stop(film)
    out["film"] = [film["status"], {j: jobs.jobs[j]["status"] for j in ("w1", "w2", "run", "old", "other")}, list(jobs.queue),
                   [film["steps"][k]["tries"] for k in ("video:0.0", "video:0.1", "video:0.2", "video:0.3")], stopped, jobs.jobs["run"].get("cancel")]
    print("RESULT " + json.dumps(out))


def job_ended_checks():
    """Whatever owns a Job hears when it ends, and a Film stops its own Jobs. Runs the queue's worker, cancel and
    films.stop on made-up Jobs in a test-mode Python of its own; nothing is rendered or saved."""
    r = checks.captured(_job_ended)
    line = next((x for x in r.stdout.splitlines() if x.startswith("RESULT ")), "RESULT {}")
    o, detail = json.loads(line[7:]), r.stdout[-500:] + r.stderr[-700:]
    return [check("Scenes, Edits, Films and the still-picture check each listen for a Job that ended",
                  sorted(o.get("listeners", [])) == ["edits.job_ended", "films.job_ended", "kernel.note_frozen", "refine.join_parts", "scenes.job_ended", "sound.clip_ended"], detail),
            check("the worker tells every listener about a Job that finished, failed or was cancelled, and one listener's fault stops nothing",
                  o.get("worker") == [["a", "done"], ["b", "failed"], ["c", "cancelled"]] and o.get("kept") == ["done", "no luck", "cancelled"]
                  and "an owner at fault" in r.stderr, detail),
            check("cancelling a waiting Job ends it at once and says so; a running one is stopped through its engine and announced when it stops",
                  o.get("cancel") == [[["w", "cancelled"]], "cancelled", False, "running", True, ["engine"]]
                  and o.get("dropped_quietly") == [False, True, []], detail),
            check("a Film stops its own Jobs: the waiting ones are cancelled, the running one is told to stop, and no one else's is touched",
                  o.get("film") == ["stopped", {"w1": "cancelled", "w2": "cancelled", "run": "running", "old": "done", "other": "queued"},
                                    ["other"], [0, 0, 1, 1], ["engine"], True], detail)]


def run():
    return queue_order_checks() + installed_checks() + job_ended_checks()


if __name__ == "__main__":
    checks.main(run)
