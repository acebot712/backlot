"""Tests of more rented machines than one (studio/places.py, studio/jobs.py; ADR 0006): how many the waiting work is
worth, a further machine's own name and port, a worker that takes a Job only once its machine is on, Jobs of the rented
lane made side by side, a machine that cannot be had left alone while the others carry on, and each further machine
turned off two minutes after its last Job. The machines are the stand-in of places_test.py: nothing is rented.

Run on its own: uv run python fleet_test.py
"""
import sys
import tempfile
import threading
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import comfy_test  # noqa: F401 (its Fake ComfyUI; importing it sets this test's own state folder first)
import checks
from checks import check
from comfy_test import Fake
from places_test import Stand

import comfyui
from studio import comfy, jobs, models, places
from studio import kernel  # noqa: F401 (adds the Kernel's kinds and tells the queue which lane a Job is in)

IMAGE = {"prompt": "a red door", "model": "fineporn", "size": "1:1", "quality": "draft", "place": "rented"}


def run():
    r, tmp = [], Path(tempfile.mkdtemp(prefix="backlot-fleet-test-"))
    mac_fake, far_fake = Fake(), Fake()
    comfy.use(comfyui.ComfyUI({"comfyui": tmp / "no", "comfyui_python": tmp / "no", "comfyui_port": 1, "models": tmp,
                               "comfyui_url": mac_fake.start()}, tmp / "state", enabled=True))
    models.use(models.everything)

    # ---- how many
    places.use(None)
    r.append(check("fleet: with no rented machine set up there are none to start", places.limit() == 0 and places.wanted(10 ** 6) == 0))
    stand = Stand(far_fake, far_fake.start(), max_machines=4, local_port=9000)
    places.use(stand)
    m = 60
    r.append(check("fleet: a machine is added only while it shortens the wait by more than the five minutes it takes to start",
                   [places.wanted(s * m) for s in (0, 5, 10, 11, 31, 61)] == [1, 1, 1, 2, 3, 4], str([places.wanted(s * m) for s in (0, 5, 10, 11, 31, 61)])))
    r.append(check("fleet: never more than rented.json allows, and eight when it says nothing",
                   places.wanted(10 ** 6) == 4 and places.limit() == 4 and places.MAX_MACHINES == 8))

    # ---- a further machine is its own machine
    two = stand.another(1)
    r.append(check("fleet: a further machine has its own name, its own local port and its own host key",
                   two.tag == "-2" and two.port == 9001 and stand.port == 9000 and stand.tag == ""
                   and any("known_hosts-2" in w for w in places.Machine.ssh.__get__(type("M", (places.Machine,), {"address": lambda self: "h"})({"seat": 1}).another(1))())))
    cloud = places.GoogleCloud({"project": "p", "zone": "z", "instance": "box"}).another(2)
    said = []
    cloud.tool = lambda *words, **how: said.append(words) or None
    cloud.seen()
    r.append(check("fleet: at Google Cloud a further machine is asked for by its own name", "box-3" in said[0], str(said)))

    key = tmp / "id"
    Path(str(key) + ".pub").write_text("ssh-ed25519 AAAA test")
    cfg = {"project": "p", "zone": "west-b", "zones": ["west-b", "east-a", "south-c"], "instance": "box", "machine_type": "m", "image_family": "f",
           "image_project": "ip", "disk_gb": 10, "bucket": "b", "key": str(key)}
    first, more, asked = places.GoogleCloud(cfg), places.GoogleCloud(cfg).another(1), []

    def tool(*words, **how):
        zone = words[words.index("--zone") + 1]
        asked.append((words[2], zone))
        if words[2] == "create" and zone != "south-c":
            raise RuntimeError("Google Cloud said: sub-state:STOCKOUT, resource type:compute")
        return None
    first.tool = more.tool = tool
    more.turn_on()
    r.append(check("fleet: a further machine a zone will not give is asked for in the next zone the Creator listed, and is then looked for there",
                   [z for v, z in asked if v == "create"] == ["west-b", "east-a", "south-c"] and more.zone == "south-c", str(asked)))
    asked.clear()
    stopped = ""
    try:
        first.turn_on()
    except RuntimeError as e:
        stopped = str(e)
    r.append(check("fleet: the first machine is asked for in the next zones too, its own first",
                   [z for v, z in asked if v == "create"] == ["west-b", "east-a", "south-c"] and stopped == "" and first.zone == "south-c", f"{asked} {stopped}"))
    asked.clear()
    more.clear()
    r.append(check("fleet: a machine left over is removed in whichever zone it was made",
                   [z for v, z in asked if v == "delete"] == ["west-b", "east-a", "south-c"], str(asked)))

    asked.clear()
    listed = "box\twest-b\nbox-3\tsouth-c\nother\twest-b\n"
    first.tool = lambda *words, **how: (asked.append(words[2:6]) or (listed if words[2] == "list" else None))
    first.sweep(keep_first=True)
    r.append(check("fleet: when Backlot starts, its machines left over are removed in one look, wherever they are, and the first is kept if it was restarted with it",
                   [a for a in asked if a[0] == "delete"] == [("delete", "box-3", "--zone", "south-c")], str(asked)))
    places._swept.clear()
    places.waiting = lambda: 61 * m
    held = places.ready(places.RENTED, 1)
    places._swept.set()
    places.waiting = lambda: 0.0
    r.append(check("fleet: no further machine is started until what was left over has been removed", held is False and stand.log == []))

    # ---- which may take a Job
    places.waiting = lambda: 0.0
    r.append(check("fleet: the first machine's worker may always take a Job, and so may this Mac's",
                   places.ready(places.RENTED, 0) is True and places.ready(places.MAC, 3) is True))
    r.append(check("fleet: a further machine is not started while the waiting work is not worth it, nor beyond the most allowed",
                   places.ready(places.RENTED, 1) is False and stand.log == [] and places.ready(places.RENTED, 4) is False))
    places.waiting = lambda: 11 * m
    first = places.ready(places.RENTED, 1)
    s1 = places.seat(1)
    r.append(check("fleet: with enough work waiting it is started, and may take a Job once it answers",
                   first is True and s1.since is not None and s1.machine.state == "on" and stand.state == "off" and places.ready(places.RENTED, 2) is False))

    # ---- one that cannot be had
    places.waiting = lambda: 61 * m
    s2 = places.seat(2)
    stand.log.clear()

    def none_free(*a, **k):  # what Google Cloud answers when it has no such machine free
        stand.log.append("on")
        raise RuntimeError("Google Cloud said: STOCKOUT")
    s2.machine.connect = none_free
    refused = places.ready(places.RENTED, 2)
    again = places.ready(places.RENTED, 2)
    r.append(check("fleet: a machine that cannot be had is left alone for a while, what was made of it is removed, and no Job is lost to it",
                   refused is False and again is False and s2.since is None and s2.error and s2.wait_until > time.time() and stand.log.count("on") == 1
                   and "off" in stand.log, f"{refused} {again} {stand.log} {s2.error}"))
    r.append(check("fleet: the page is told how many are on beside the first, and why one is not",
                   places.status()["more"]["on"] == 1 and places.status()["more"]["limit"] == 4 and places.status()["more"]["errors"] == [s2.error]))

    # ---- Jobs side by side
    seen, gate, lock = {}, threading.Event(), threading.Lock()

    def runner(job):
        with lock:
            seen[job["id"]] = (places.current(), places._seat.get(), threading.current_thread().name)
        gate.wait(timeout=10)
        return {"kind": "text", "text": "ok"}
    places.waiting = lambda: 11 * m  # worth two machines
    for n in (0, 1, 2):
        threading.Thread(target=jobs.worker, args=({"image": runner}, jobs.FAR, n), daemon=True, name=f"seat-{n}").start()
    with jobs.lock:
        for i, jid in enumerate(("a", "b", "c")):
            jobs.jobs[jid] = {"id": jid, "type": "image", "params": dict(IMAGE), "status": "queued", "created": i, "seed": 1, "progress": 0.0, "stage": "Queued"}
            jobs.queue.append(jid)
        jobs.wake.set()
    for _ in range(100):
        if len(seen) == 2:
            break
        time.sleep(0.05)
    time.sleep(0.3)
    r.append(check("fleet: two Jobs of the rented lane run at once, one on each machine that is on, and the third waits",
                   len(seen) == 2 and {v[1] for v in seen.values()} == {0, 1} and all(v[0] == "rented" for v in seen.values())
                   and sum(j["status"] == "queued" for j in jobs.jobs.values()) == 1, str(seen)))
    r.append(check("fleet: the queue knows which machine each running Job is on, to stop the right one",
                   set(jobs.running_far().values()) == set(seen) and set(jobs.running_far()) == {0, 1}, str(jobs.running_far())))
    gate.set()
    for _ in range(100):
        if all(j["status"] == "done" for j in jobs.jobs.values()):
            break
        time.sleep(0.05)
    r.append(check("fleet: every Job is made, none twice", all(j["status"] == "done" for j in jobs.jobs.values()) and len(seen) == 3, str(seen)))

    # ---- which ComfyUI holds what
    with places.at(places.RENTED, 1):
        comfy._go(places.far(1))
        slot_two = comfy._slot()
    comfy._go(places.far())
    r.append(check("fleet: what each machine's ComfyUI has loaded is kept apart", slot_two == "rented:1" and comfy._slot() == "rented"))

    # ---- turned off
    stand.log.clear()
    early = places.tick_seats(now=s1.used + places.LEAVE_SECONDS - 1)
    late = places.tick_seats(now=s1.used + places.LEAVE_SECONDS + 1)
    r.append(check("fleet: a further machine is turned off two minutes after its last Job, and what it cost is kept",
                   early == 0 and late == 1 and s1.since is None and stand.log == ["off"] and places.status()["more"]["on"] == 0
                   and places._spent["hours"] > 0, f"{early} {late} {stand.log}"))
    places.waiting = lambda: 11 * m
    places.ready(places.RENTED, 1)
    stand.log.clear()
    places.leave()
    r.append(check("fleet: when Backlot stops, every machine that is on is turned off", stand.log.count("off") >= 1 and s1.machine.state == "off", str(stand.log)))
    return r


if __name__ == "__main__":
    checks.main(run)
