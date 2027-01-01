"""Tests of where ComfyUI work runs (studio/places.py): this Mac, or a rented machine. The machine here is a stand-in
that is "turned on" by starting comfy_test.py's small ComfyUI and reached at its address with no SSH, so the switch,
what the machine has, the idle stop and the failures are checked with nothing rented and no model loaded.

Test mode in this Python (a state folder of its own); the real ComfyUI is never started or called.

Run on its own: uv run python places_test.py
"""
import tempfile
import time
from pathlib import Path

import comfy_test  # noqa: F401 (its Fake ComfyUI; importing it sets this test's own state folder first)
import checks
from checks import check
from comfy_test import PNG, Fake, a_job, error_of

import comfyui
from studio import comfy, models, places
from studio.errors import Refused


class Stand(places.Machine):
    """A rented machine that is a ComfyUI on this Mac: on while its server answers, no tunnel to open."""

    def __init__(self, fake, url, **cfg):
        super().__init__(dict({"rate": 2.0, "idle_minutes": 15}, **cfg))
        self.fake, self.at, self.state, self.log, self.linked, self.broken = fake, url, "off", [], False, False

    url = property(lambda self: self.at)

    def power(self):
        return self.state

    def turn_on(self):
        self.log.append("on")
        if not self.broken:
            self.state = "on"

    def turn_off(self):
        self.log.append("off")
        self.state, self.linked = "off", False

    def connected(self):
        return self.linked

    def open(self):
        self.linked = self.state == "on"

    def close(self):
        self.linked = False

    def wipe(self):
        self.log.append("wipe")


def run():
    results, tmp = [], Path(tempfile.mkdtemp(prefix="backlot-places-test-"))
    mac_fake, far_fake = Fake(), Fake()
    mac = comfyui.ComfyUI({"comfyui": tmp / "no", "comfyui_python": tmp / "no", "comfyui_port": 1, "models": tmp, "comfyui_url": mac_fake.start()},
                          tmp / "state", enabled=True)
    comfy.use(mac)
    models.use(models.everything)
    graph = {"9": {"class_type": "SaveImage", "inputs": {}}}

    # ---- no machine set up
    places.use(None)
    results.append(check("places: work runs on this Mac until told otherwise, and the switch is refused while no machine is set up",
                         places.current() == "mac" and places.status()["set_up"] is False and places.status()["machine"] is None
                         and error_of(lambda: places.switch("rented")) == places.NOT_SET_UP and places.current() == "mac"))
    try:
        places.switch("moon")
        said = ""
    except Refused as e:
        said = e.detail
    results.append(check("places: a place is this Mac or the rented machine, nothing else", "mac" in said and "rented" in said, said))

    # ---- the switch
    far_url = far_fake.start()
    stand = Stand(far_fake, far_url)
    places.use(stand)
    job = a_job("p-mac")
    job["type"] = "image"
    comfy.ensure(job)
    comfy.save(comfy.run(job, graph, lambda *a: None), tmp / "mac.png")
    results.append(check("places: with the switch on this Mac a Job goes to this Mac's ComfyUI and the machine is never turned on",
                         any(a[0] == "prompt" for a in mac_fake.asked) and not far_fake.asked and stand.log == [] and job.get("ran_on") == "mac",
                         f"{stand.log} {job.get('ran_on')}"))
    mac_fake.set()
    places.switch("rented")
    places.warm().join(timeout=30)
    st = places.status()
    results.append(check("places: turning the switch starts the machine at once and says it is on",
                         stand.log == ["on"] and st["place"] == "rented" and st["machine"]["on"] and st["machine"]["rate"] == 2.0
                         and st["machine"]["error"] is None and "LTX-2.5" in st["stays_here"], str(st)))
    job, stages = a_job("p-far"), []
    job["type"] = "image"
    comfy.ensure(job)
    h = comfy.run(job, graph, lambda *a: None)
    made = comfy.save(h, tmp / "far.png")
    results.append(check("places: with the switch on the rented machine a Job goes there, this Mac's ComfyUI is told to unload and draws nothing",
                         any(a[0] == "prompt" for a in far_fake.asked) and not any(a[0] == "prompt" for a in mac_fake.asked)
                         and ("free", None) in mac_fake.asked and job.get("ran_on") == "rented", f"{mac_fake.asked} {job.get('ran_on')}"))
    results.append(check("places: what the machine made is brought home and its copy there is wiped",
                         made.read_bytes() == PNG and "wipe" in stand.log, str(stand.log)))
    mac_fake.set()
    comfy.free_mac()
    comfy.make_room("a")
    comfy.make_room("b")
    results.append(check("places: making room unloads on the machine in use, and the memory LTX-2.5 asks for is always this Mac's",
                         ("free", None) in far_fake.asked and mac_fake.asked == [("free", None)], f"{mac_fake.asked}"))

    # ---- what the machine has
    key = next(k for k, m in models.MODELS.items() if m["kind"] == "image" and models.FILES.get(k))
    files = models.FILES[key]
    here = places.probe(lambda k: k == "ltx")
    results.append(check("places: a Model ComfyUI loads is here when the machine has its files; what runs on Apple's MLX is asked of this Mac",
                         here(key) is False and here("ltx") is True and here("planner") is False, f"{key} {files}"))
    far_fake.models = {comfyui.MODEL_FOLDERS[kind][0]: [name] for kind, name in files}
    places._state.update(places.look(places._made["engine"]))
    results.append(check("places: once its files are on the machine the Model is here, though this Mac has none of them", here(key) is True))
    models.use(places.probe(lambda k: False))
    far_fake.models = {}
    places._state.update(places.look(places._made["engine"]))
    job = a_job("p-missing")
    job.update(type="image", params={"model": key})
    said = error_of(lambda: comfy.ensure(job))
    results.append(check("places: a Job for a Model the machine does not have fails by name before anything is sent",
                         models.MODELS[key]["name"] in said and "rented machine does not have" in said, said))
    models.use(models.everything)

    # ---- the idle stop
    far_fake.set()
    places.touch()
    now = time.time()
    results.append(check("places: a machine that was just used stays on", places.tick(now + 60) is False and stand.state == "on"))
    results.append(check("places: after its idle minutes with no call it is turned off, and what it cost is kept",
                         places.tick(now + 15 * 60 + 1) is True and stand.state == "off" and stand.log[-1] == "off"
                         and places.status()["machine"]["on"] is False and places.status()["machine"]["last"] is not None
                         and places.current() == "rented", str(places.status())))
    # ---- a turn-off the provider refuses
    job = a_job("p-refused")
    job["type"] = "image"
    comfy.ensure(job)
    places.touch()
    real_off, told, real_tell = stand.turn_off, [], places.tell
    def refused():
        raise RuntimeError("Google Cloud said: no account")
    stand.turn_off, places.tell = refused, told.append
    try:
        now = time.time()
        first = places.tick(now + 15 * 60 + 1)
        again = places.tick(now + 15 * 60 + 21)
        seen = places.status()["machine"]
        stand.turn_off = real_off
        # the sign-in works again ten hours after the first try, on a machine that had been on two hours by then
        places._state["since"], places._state["tried_off"] = time.time() - 12 * 3600, time.time() - 10 * 3600
        later = places.tick(now + 10 * 3600)
        after = places.status()["machine"]
    finally:
        stand.turn_off, places.tell = real_off, real_tell
    most = (places._state["last"] or {}).get("hours")
    results.append(check("places: a turn-off the provider refuses is said once at once, tried again at every look, and when it goes through the run is booked to when the machine turned itself off (2 h 35, not 12 hours), and the notice goes",
                         first is False and again is False and len(told) == 1 and "could not be turned off" in told[0] and str(seen["error"]).startswith(places.NOT_OFF) and seen["on"] is True
                         and later is True and after["on"] is False and after["error"] is None and places._state["tried_off"] is None
                         and most is not None and abs(most - (2 + places.SELF_OFF_SECONDS / 3600)) < 0.02,
                         f"{first} {again} {told} {seen} {after} {most}"))
    job = a_job("p-again")
    job["type"] = "image"
    comfy.ensure(job)
    results.append(check("places: the switch stays where it was, and the next Job turns the machine on again",
                         stand.state == "on" and stand.log[-1] == "on" and job.get("stage") in ("Connecting to the rented machine", "Starting the rented machine"),
                         f"{stand.log} {job.get('stage')}"))
    places.switch("mac")
    now = time.time()
    results.append(check("places: back on this Mac the machine is turned off two minutes later, not at once",
                         places.tick(now + 60) is False and stand.state == "on" and places.tick(now + 121) is True and stand.state == "off"))
    job = a_job("p-back")
    job["type"] = "image"
    comfy.ensure(job)
    results.append(check("places: and the next Job runs on this Mac again", job.get("ran_on") == "mac" and comfy.COMFYUI is mac))

    # ---- when the machine does not answer
    places.switch("rented")
    places.warm().join(timeout=30)
    far_fake.dead = True
    stand.linked = False
    places._state["since"] = None
    orig = places.Machine.connect
    places.Machine.connect = lambda self, engine, on_stage=None: orig(self, engine, on_stage, wait_on=1, wait_up=1, pause=0.2)
    job = a_job("p-dead")
    job["type"] = "image"
    mac_fake.set()
    said = error_of(lambda: comfy.ensure(job))
    results.append(check("places: when the machine does not answer the Job fails saying so, and nothing runs on this Mac instead",
                         said.startswith(places.UNREACHED) and not any(a[0] == "prompt" for a in mac_fake.asked) and job.get("ran_on") != "mac", said))
    far_fake.dead = False
    stand.state, stand.broken, stand.linked = "off", True, False
    said = error_of(lambda: comfy.ensure(job))
    results.append(check("places: a machine that will not turn on fails the Job the same way", said.startswith(places.UNREACHED) and "not on after" in said, said))
    stand.broken = False
    places.Machine.connect = orig
    stand.state = "on"
    for mode, name in (("blink", "p-blink"), ("forgot", "p-forgot")):
        far_fake.set(mode=mode)
        job = a_job(name)
        job["type"] = "image"
        comfy.ensure(job)
        if mode == "blink":
            made = comfy.run(job, graph, lambda *a: None)
            asked = [a for a in far_fake.asked if a[0] == "prompt"]
            results.append(check("places: when only the connection drops, the Job joins its machine again and waits for the same work",
                                 bool(made["outputs"]) and len(asked) == 1, f"{made} {len(asked)}"))
        else:
            said = error_of(lambda: comfy.run(job, graph, lambda *a: None))
            results.append(check("places: a machine that no longer knows the work fails the Job in the same words", said == places.GONE, said))
    places.REJOIN_SECONDS = 1
    far_fake.set(mode="drop")
    job = a_job("p-drop")
    job["type"] = "image"
    comfy.ensure(job)
    said = error_of(lambda: comfy.run(job, graph, lambda *a: None))
    results.append(check("places: a machine that goes away in the middle of a Job is named, not this Mac's memory", said == places.GONE, said))

    # ---- a look is not a use
    far_fake.set()
    stand.state, stand.linked = "on", True
    places._used["at"] = 5.0
    answered = places._made["engine"].up()
    results.append(check("places: asking whether the machine answers does not count as using it, so the page never keeps it on",
                         answered is True and places._used["at"] == 5.0 and comfy.up() is mac.up()))
    places._made["engine"].call("/system_stats")
    results.append(check("places: a real call to it does count", places._used["at"] > 5.0))

    # ---- a machine that is handed its model files Job by Job
    files = models.FILES[key]
    stand.kept = {comfyui.MODEL_FOLDERS[kind][0]: [name] for kind, name in files}
    stand.stock = lambda: stand.kept
    stand.bring = lambda names: stand.log.append(("bring", tuple(names)))
    places._state.update(places.look(places._made["engine"]))
    models.use(places.probe(lambda k: False))
    job = a_job("p-bring")
    job.update(type="image", params={"model": key})
    comfy.ensure(job)
    asked = next((x[1] for x in stand.log if isinstance(x, tuple)), ())
    results.append(check("places: where the model files are kept apart from the machine, a Job's own are put on it before it runs, by folder and name",
                         sorted(asked) == sorted(f"{comfyui.MODEL_FOLDERS[kind][0]}/{name}" for kind, name in files)
                         and job.get("stage") == "Getting the Model onto the rented machine", f"{asked} {job.get('stage')}"))
    stand.bring = lambda names: (_ for _ in ()).throw(RuntimeError("the rented machine said: no such object"))
    said = error_of(lambda: comfy.ensure(job))
    results.append(check("places: when they cannot be put there the Job fails saying the machine did not answer, with what it said",
                         said.startswith(places.UNREACHED) and "no such object" in said and places.tick(time.time() + 1) is False, said))
    del stand.stock, stand.bring
    models.use(models.everything)

    # ---- Google Cloud's machine, with a gcloud of the test's own: made new for each use, deleted afterwards
    tool, said_file, box = tmp / "gcloud", tmp / "gcloud.said", tmp / "describe.json"
    tool.write_text(f"""#!/bin/bash
echo "$@" >> "{said_file}"
if [ "$1" = storage ]; then
  [ -e "{tmp}/empty" ] && {{ echo "ERROR: One or more URLs matched no objects." >&2; exit 1; }}
  printf 'gs://bk/models/loras/a.safetensors\ngs://bk/models/vae/b.safetensors\ngs://bk/models/vae/c.safetensors\n'; exit 0
fi
case "$3" in
  describe) [ -e "{box}" ] || {{ echo "ERROR: The resource 'box' was not found" >&2; exit 1; }}; cat "{box}";;
  create) [ -e "{tmp}/refuse" ] && {{ echo "ERROR: ZONE_RESOURCE_POOL_EXHAUSTED" >&2; exit 1; }}
          echo '{{"status": "RUNNING", "networkInterfaces": [{{"accessConfigs": [{{"natIP": "203.0.113.7"}}]}}]}}' > "{box}";;
  delete) [ -e "{box}" ] || {{ echo "ERROR: The resource 'box' was not found" >&2; exit 1; }}; rm "{box}";;
esac
""")
    tool.chmod(0o755)
    (tmp / "k.pub").write_text("ssh-ed25519 AAAA backlot-rented\n")
    g = places.GoogleCloud({"provider": "gcloud", "gcloud": str(tool), "project": "p1", "zone": "z1", "instance": "box", "key": str(tmp / "k"),
                            "rate": 3.75, "machine_type": "a2-highgpu-1g", "image_family": "fam", "image_project": "imgs", "disk_gb": 250,
                            "bucket": "bk", "max_hours": 8})
    was = g.power()
    g.turn_on()
    made, words = said_file.read_text(), g.ssh("-N")
    results.append(check("places: Google Cloud's machine does not exist until it is wanted, and is then created in its project and zone",
                         was == "off" and g.power() == "on" and "instances create box --zone z1" in made and "--project p1" in made
                         and g.address() == "203.0.113.7" and words[-1] == "backlot@203.0.113.7" and "BatchMode=yes" in words, made))
    results.append(check("places: it is created to delete itself after its hours, with Backlot's key, its boot script and the bucket's name, and nothing else of the Creator's",
                         "--max-run-duration 8h --instance-termination-action DELETE" in made and "backlot-bucket=bk" in made
                         and f"startup-script={places.BOOT_SCRIPT}" in made and "--scopes storage-rw" in made and places.BOOT_SCRIPT.is_file()
                         and (places.KEEP_DIR / "ssh-keys.txt").read_text() == "backlot:ssh-ed25519 AAAA backlot-rented\n", made))
    g.turn_off()
    results.append(check("places: turning it off deletes it with its disk, and deleting one that is already gone is no fault",
                         g.power() == "off" and "instances delete box --zone z1 --delete-disks all" in said_file.read_text()
                         and error_of(g.turn_off) == "" and "no public address" in error_of(g.address)))
    box.write_text('{"status": "TERMINATED"}')
    spent = g.power()
    g.turn_on()
    results.append(check("places: a machine that turned itself off is deleted and a new one made, never started again",
                         spent == "spent" and g.power() == "on" and said_file.read_text().count("instances delete") == 3
                         and said_file.read_text().count("instances create") == 2))
    g.clear()
    (tmp / "refuse").write_text("")
    said = error_of(g.turn_on)
    (tmp / "refuse").unlink()
    results.append(check("places: what Google Cloud refuses, such as no A100 free in the zone, is said in its words", said == "Google Cloud said: ERROR: ZONE_RESOURCE_POOL_EXHAUSTED", said))
    stock = g.stock()
    (tmp / "empty").write_text("")
    results.append(check("places: what a machine can have is what is in the bucket, by model folder; an empty bucket is nothing, not a fault",
                         stock == {"loras": ["a.safetensors"], "vae": ["b.safetensors", "c.safetensors"]} and g.stock() == {}, str(stock)))
    held, asked, looked = places._state["has"], [], places._looked["at"]
    stand.stock = lambda: asked.append(1) or {"loras": ["old.safetensors", "new.safetensors"]}
    places._state["has"], places._looked["at"], lora = {"loras": ["old.safetensors"]}, 0.0, lambda n: {"model": "fineporn", "lora": n}
    real, models.missing = models.missing, lambda kind, params: None  # every Model is there: only the LoRA can be new
    try:
        places.restock("image", lora("old.safetensors"))
        places.restock("image", {"model": "fineporn"})
        before = len(asked)
        places.restock("image", lora("new.safetensors"))
        after = places._state["has"]["loras"]
        places.restock("image", lora("nowhere.safetensors"))
    finally:
        models.missing = real
    results.append(check("places: a LoRA put in the bucket while a machine is on is found by the first Job that names it, asked at most once a minute",
                         before == 0 and "new.safetensors" in after and len(asked) == 1, str((before, after, asked))))
    probe, elsewhere, files = models._probe, models._elsewhere, {}
    for kind, name in models.FILES["wan"]:
        for folder in comfyui.MODEL_FOLDERS[kind]:
            files.setdefault(folder, []).append(name)
    stand.stock = lambda: asked.append(1) or files
    models.use(places.probe(lambda key: False))  # nothing is on this Mac
    models.kept_elsewhere(places.placed, places.look_again)
    places._state["has"], places._looked["at"], before = {"loras": ["old.safetensors"]}, 0.0, len(asked)
    try:
        found = error_of(lambda: models.require("video", {"model": "wan", "place": "rented"}))
        places._looked["at"] = 0.0
        absent = error_of(lambda: models.require("video", {"model": "wan5b", "place": "rented"}))
        here_only = error_of(lambda: models.require("video", {"model": "wan", "place": "mac"}))
    finally:
        models.use(probe)
        models._elsewhere = elsewhere
    results.append(check("places: a Model put in the bucket while a machine is on is found by the first image or video request for it, and one that is in neither place is still refused",
                         found == "" and len(asked) == before + 2 and "not installed" in absent and "not installed" in here_only, str((found, absent, here_only, len(asked) - before))))
    places._state["has"], places._looked["at"] = held, looked
    del stand.stock
    results.append(check("places: a provider this Backlot does not know is no machine", places.ADAPTERS.get("gcloud") is places.GoogleCloud and places.ADAPTERS.get("other") is None))

    # ---- stopping Backlot
    far_fake.set()
    places._state["since"] = time.time()
    stand.state, n = "on", stand.log.count("off")
    places.leave()
    results.append(check("places: when Backlot stops, a machine that is on is turned off", stand.state == "off" and stand.log.count("off") == n + 1))
    places.switch("mac")
    comfy.use(mac)
    for f in (mac_fake, far_fake):
        f.server.should_exit = True
    return results


if __name__ == "__main__":
    checks.main(run)
