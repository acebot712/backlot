"""Tests of a Job that says where it runs, and of the queue's two lanes (studio/places.py, studio/jobs.py, ADR 0006):
what may be asked to run on the rented machine, which lane each Job is in, that the lanes run beside each other and
each one Job at a time, and that the machine is left alone while a Job for it waits. The rented machine is the
stand-in of places_test.py: nothing is rented and no model is loaded.

Test mode in this Python (a state folder of its own); the real ComfyUI is never started or called.

Run on its own: uv run python lanes_test.py
"""
import tempfile
import threading
import time
from pathlib import Path

import comfy_test  # noqa: F401 (its Fake ComfyUI; importing it sets this test's own state folder first)
import checks
from checks import check
from comfy_test import Fake, error_of
from places_test import Stand

import comfyui
from studio import comfy, films, jobs, models, places, submit
from studio import kernel  # noqa: F401 (adds the Kernel's kinds and tells the queue which lane a Job is in)
from studio.errors import Refused

IMAGE = {"prompt": "a red door", "model": "fineporn", "size": "1:1", "quality": "draft"}
CLIP = {"prompt": "she turns", "model": "dasiwa", "size": "9:16", "res": "320p", "fps": 16, "quality": "draft", "seconds": "2", "image": "x"}


def refusal(do):
    try:
        do()
    except Refused as e:
        return str(e.detail)
    return ""


def run():
    results, tmp = [], Path(tempfile.mkdtemp(prefix="backlot-lanes-test-"))
    mac_fake, far_fake = Fake(), Fake()
    mac = comfyui.ComfyUI({"comfyui": tmp / "no", "comfyui_python": tmp / "no", "comfyui_port": 1, "models": tmp, "comfyui_url": mac_fake.start()},
                          tmp / "state", enabled=True)
    comfy.use(mac)
    models.use(models.everything)

    # ---- what may be asked
    places.use(None)
    results.append(check("lanes: with no rented machine set up, a Job that asks for one is refused as it is queued, and nothing is queued",
                         refusal(lambda: jobs.enqueue("image", dict(IMAGE, place="rented"), 1)) == places.ASKED_NOT_SET_UP and not jobs.queue))
    stand = Stand(far_fake, far_fake.start())
    places.use(stand)
    results.append(check("lanes: only work ComfyUI does can be asked to run there: LTX-2.5, an Extend, sound and the planner are refused",
                         all(refusal(lambda k=k, p=p: jobs.enqueue(k, dict(p, place="rented"), 1)) == places.MAC_ONLY
                             for k, p in (("video", dict(CLIP, model="ltx")), ("extend", {"prompt": "x"}), ("sound", {"prompt": "x"}), ("plan", {"prompt": "x"})))
                         and not jobs.queue))
    results.append(check("lanes: a place is \"mac\" or \"rented\" and nothing else",
                         refusal(lambda: jobs.enqueue("image", dict(IMAGE, place="cloud"), 1)) == 'A place is "mac" or "rented".'))

    # ---- which lane
    lane = lambda kind, p: places.lane({"type": kind, "params": p})
    results.append(check("lanes: a Job that asks for the rented machine is in its lane though the switch is on this Mac",
                         places.switched() == "mac" and lane("image", dict(IMAGE, place="rented")) == "rented"
                         and lane("video", dict(CLIP, place="rented")) == "rented" and lane("animate", {"place": "rented"}) == "rented"
                         and lane("image", IMAGE) == "mac" and lane("video", CLIP) == "mac"))
    places.switch("rented")
    places.warm().join(timeout=30)
    results.append(check("lanes: with the switch on the rented machine a Job that says nothing goes there, one that says this Mac stays, and LTX-2.5 stays whatever is said",
                         lane("image", IMAGE) == "rented" and lane("image", dict(IMAGE, place="mac")) == "mac"
                         and lane("video", dict(CLIP, model="ltx")) == "mac" and lane("sound", {}) == "mac" and lane("plan", {}) == "mac"))
    places.switch("mac")

    # ---- a request carries it
    queued = submit.submit("image", dict(IMAGE, place="rented"))[0]
    results.append(check("lanes: a picture request keeps the place it asked for, and one that asks for none says nothing of it",
                         queued["params"]["place"] == "rented" and "place" not in submit.submit("image", dict(IMAGE))[0]["params"], str(queued["params"])))
    with jobs.lock:
        jobs.queue.clear()
        jobs.jobs.clear()
    said = error_of(lambda: films.check_start("a short film", {"seconds": 20, "size": "16:9", "res": "480p", "fps": 24, "quality": "draft",
                                                             "video_model": "ltx", "image_model": "flux", "redraw": 0, "place": "rented"}))
    results.append(check("lanes: a Film whose clips LTX-2.5 makes cannot be asked to run on the rented machine", said == places.MAC_ONLY, str(said)))

    stand.stocked = {"diffusion_models": ["FinePorn_V7_FP8.safetensors"], "text_encoders": ["qwen3vl_4b_bf16.safetensors"], "vae": ["qwen_image_vae.safetensors"]}
    kept = dict(places._state)
    places._state["has"] = stand.stocked
    models.use(places.probe(models.everything))
    results.append(check("lanes: the rented machine is known to have a Model whose files it holds and to lack one whose files it does not",
                         places.has("image", {"model": "fineporn"}) is True and places.has("image", {"model": "flux"}) is False
                         and places.current() == "mac"))
    places._state.update(kept)
    models.use(models.everything)

    big = dict(CLIP, res="480p")
    results.append(check("lanes: DaSiWa makes a larger clip only when the Job runs on the rented machine",
                         models.admit("video", dict(big, place="rented"))[0]["res"] == "480p"
                         and refusal(lambda: models.admit("video", dict(big))).endswith("at 320p.")
                         and refusal(lambda: models.admit("video", dict(big, place="mac"))).endswith("at 320p.")))

    # ---- the queue picks by lane
    def put(jid, kind, p, created):
        jobs.jobs[jid] = {"id": jid, "type": kind, "params": p, "status": "queued", "created": created, "seed": 1, "progress": 0.0, "stage": "Queued"}
        jobs.queue.append(jid)
    with jobs.lock:
        put("m1", "image", dict(IMAGE), 1)
        put("r1", "image", dict(IMAGE, place="rented"), 2)
        put("m2", "image", dict(IMAGE), 3)
        put("r2", "video", dict(CLIP, place="rented"), 4)
        far_first, mac_first = jobs.next_job(jobs.FAR), jobs.next_job(jobs.MAIN)
        left = list(jobs.queue)
        jobs.queue.clear()
        jobs.jobs.clear()
    results.append(check("lanes: each lane takes only its own Jobs from the one queue",
                         far_first in ("r1", "r2") and mac_first in ("m1", "m2") and set(left) == {"m1", "m2", "r1", "r2"} - {far_first, mac_first}, f"{far_first} {mac_first} {left}"))
    with jobs.lock:
        put("m1", "image", dict(IMAGE), 1)
        none = jobs.next_job(jobs.FAR)
        jobs.queue.clear()
        jobs.jobs.clear()
    results.append(check("lanes: a lane with nothing waiting takes nothing, whatever waits in the other", none is None))

    # ---- the lanes run beside each other, each one Job at a time
    seen, gate, order = {}, threading.Event(), []

    def runner(job):
        seen[job["id"]] = (places.current(), threading.current_thread().name)
        order.append(("start", job["id"]))
        if job["id"] == "slow":
            gate.wait(timeout=10)
        order.append(("end", job["id"]))
        return {"kind": "text", "text": "ok"}
    runners = {"image": runner}
    for name, which in (("lane-mac", jobs.MAIN), ("lane-far", jobs.FAR)):
        threading.Thread(target=jobs.worker, args=(runners, which), daemon=True, name=name).start()
    with jobs.lock:
        put("slow", "image", dict(IMAGE), 1)
        put("slow2", "image", dict(IMAGE), 2)
        put("far1", "image", dict(IMAGE, place="rented"), 3)
        put("far2", "image", dict(IMAGE, place="rented"), 4)
        jobs.wake.set()
    for _ in range(100):
        if jobs.jobs["far2"]["status"] == "done":
            break
        time.sleep(0.05)
    results.append(check("lanes: the rented machine's Jobs finish while a long Job holds this Mac's lane",
                         jobs.jobs["far1"]["status"] == "done" and jobs.jobs["far2"]["status"] == "done"
                         and jobs.jobs["slow"]["status"] == "running" and jobs.jobs["slow2"]["status"] == "queued", str({k: v["status"] for k, v in jobs.jobs.items()})))
    results.append(check("lanes: each lane runs one Job at a time, in its own thread",
                         order.index(("end", "far1")) < order.index(("start", "far2")) and seen["far1"][1] == seen["far2"][1] == "lane-far" and seen["slow"][1] == "lane-mac", str(order)))
    results.append(check("lanes: a Job runs for its own place whatever the switch says",
                         places.switched() == "mac" and seen["far1"][0] == "rented" and seen["slow"][0] == "mac", str(seen)))
    with jobs.lock:
        both = [x["id"] for x in jobs.line()]
    results.append(check("lanes: the Queue shows what runs in each lane", "slow" in both, str(both)))
    gate.set()
    for _ in range(100):
        if jobs.jobs["slow2"]["status"] == "done":
            break
        time.sleep(0.05)
    results.append(check("lanes: this Mac's lane carries on with its own Jobs", jobs.jobs["slow2"]["status"] == "done"))

    # ---- the machine is left alone while a Job for it waits
    with jobs.lock:
        jobs.queue.clear()
        jobs.jobs.clear()
    places.switch("rented")
    places.warm().join(timeout=30)
    places.switch("mac")
    with jobs.lock:
        put("waiting", "image", dict(IMAGE, place="rented"), 1)
    stand.log.clear()
    early = places.tick(time.time() + 3 * 3600)
    with jobs.lock:
        jobs.queue.clear()
        jobs.jobs.clear()
    late = places.tick(time.time() + 3 * 3600)
    results.append(check("lanes: the machine is not turned off while a Job for it waits, and is once none does",
                         early is False and late is True and stand.log == ["off"], f"{early} {late} {stand.log}"))
    places.switch("rented")
    places.warm().join(timeout=30)
    places.switch("mac")
    stand.state = "off"  # gone without Backlot having turned it off: Backlot was stopped part way through
    was = places.status()["machine"]["on"]
    results.append(check("lanes: a machine that is gone is no longer said to be on, and what it cost is kept",
                         was is True and places.forget_gone() is True and places.status()["machine"]["on"] is False
                         and places.status()["machine"]["last"] is not None and places.forget_gone() is False))
    places.use(stand)
    stand.state, places._state["since"] = "on", time.time()  # a machine that is on
    stand.log.clear()
    places.leave(keep=True)
    kept = (stand.state, list(stand.log), places.status()["machine"]["on"])
    places.leave()  # the same stop, reached a second time as Python exits: still kept
    again = stand.state
    places._kept["on"] = False
    places.leave()
    results.append(check("lanes: a machine that is on is kept through a restart of Backlot, and turned off when Backlot stops for good",
                         kept == ("on", [], True) and again == "on" and stand.state == "off", f"{kept} {again} {stand.state}"))
    places.use(stand)
    models.use(models.everything)
    places._state["has"] = {"diffusion_models": []}  # seen while it had nothing
    places._looked["at"] = 0.0
    stand.stock = lambda: {"diffusion_models": ["FinePorn_V7_FP8.safetensors"], "text_encoders": ["qwen3vl_4b_bf16.safetensors"], "vae": ["qwen_image_vae.safetensors"]}
    models.use(places.probe(lambda key: False))
    before = places.has("image", dict(IMAGE))
    places.check("image", dict(IMAGE, place="rented"))
    results.append(check("lanes: a Model put where the machines get their files while one is on is found when a Job asks for it",
                         before is False and places.has("image", dict(IMAGE)) is True))
    models.use(models.everything)
    return results


if __name__ == "__main__":
    checks.main(run)
