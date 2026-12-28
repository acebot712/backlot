"""Tests of a Film made from a plan the Creator wrote (studio/outline.py given_plan, studio/films.py): the plan becomes
the Outline with nothing planned, each look a character passes through gets a picture, a Shot's frames are drawn from
the picture of the look it shows, a plan that goes back to an earlier look is refused, and the Film's LoRA is on every
picture its own Model draws. Test mode in this Python (a state folder of its own): nothing is drawn.

Run on its own: uv run python plan_test.py
"""
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported
from studio import films, flux, models, outline  # noqa: E402
from studio import pipeline  # noqa: E402,F401 (Backlot's own kinds, as its server loads them)
from studio.errors import Refused  # noqa: E402

SHOT = {"seconds": 5, "size": "medium", "camera": "static frame", "cast": ["Mira"], "start": "Medium shot of Mira standing by the bed",
        "action": "she turns her head toward the window"}


def a_plan(wears=("dressed", "dressed", "lingerie", "nude"), **more):
    shots = [dict(SHOT, wears=w, start=f"Medium shot of Mira standing by the bed, shot {i}") for i, w in enumerate(wears)]
    return dict({"title": "A night in", "look": "live action, warm lamp light.",
                 "cast": [{"name": "Mira", "kind": "person", "spec": "an adult woman with dark hair"}],
                 "places": [{"name": "Bedroom", "spec": "a small bedroom with a double bed"}],
                 "looks": [{"cast": "Mira", "name": "dressed", "spec": "Mira, an adult woman, in a white blouse and a black skirt"},
                           {"cast": "Mira", "name": "lingerie", "spec": "Mira, an adult woman, in black lace lingerie"},
                           {"cast": "Mira", "name": "nude", "spec": "Mira, an adult woman, nude"}],
                 "scenes": [{"title": "Home", "summary": "She comes in.", "place": "Bedroom", "light": "warm lamp light", "shots": shots[:2]},
                            {"title": "Later", "summary": "She undresses.", "place": "bedroom", "light": "warm lamp light", "shots": shots[2:]}]}, **more)


def refusal(do):
    try:
        do()
    except Refused as e:
        return str(e.detail)
    return ""


def run():
    r = []
    o = outline.given_plan(a_plan())
    shots = [s for sc in o["scenes"] for s in sc["shots"]]
    r.append(check("plan: a written plan becomes the Outline as it was written: its scenes, its Shots and their lengths",
                   [len(sc["shots"]) for sc in o["scenes"]] == [2, 2] and all(s["seconds"] == 5 for s in shots)
                   and [sc["place"] for sc in o["scenes"]] == [0, 0] and o["scenes"][0]["seconds"] == 10 and o["title"] == "A night in"))
    r.append(check("plan: each Shot keeps the look it shows, and the looks keep their story order",
                   [s["wears"] for s in shots] == [{"Mira": w} for w in ("dressed", "dressed", "lingerie", "nude")]
                   and [lk["name"] for lk in o["looks"]] == ["dressed", "lingerie", "nude"]))
    back = refusal(lambda: outline.given_plan(a_plan(("dressed", "nude", "dressed", "nude"))))
    r.append(check("plan: a plan in which she is dressed again after being nude is refused, and says where",
                   "Scene 2, Shot 1: Mira is dressed again after being nude" in back, back))
    r.append(check("plan: unless the plan says the wardrobe is free",
                   outline.given_plan(a_plan(("dressed", "nude", "dressed", "nude"), wardrobe="free")) is not None))
    r.append(check("plan: a scene set in a place the plan does not have, and a Shot with no first frame, are refused",
                   "a place the plan does not have" in refusal(lambda: outline.given_plan(dict(a_plan(), places=[{"name": "Kitchen", "spec": "x"}])))
                   and "needs a first frame" in refusal(lambda: outline.given_plan(dict(a_plan(), scenes=[{"place": "Bedroom", "shots": [{"action": "x"}]}])))))
    r.append(check("plan: the planner's own rules hold for a written plan: a Shot that asks for stillness is refused",
                   refusal(lambda: outline.given_plan(dict(a_plan(), scenes=[{"place": "Bedroom", "shots": [dict(SHOT, action="she holds still")]}]))) != ""))

    queued = []
    films.enqueue = lambda kind, params, seed, **kw: queued.append((kind, params, kw)) or {"id": f"j{len(queued)}"}
    settings = {"seconds": 20, "size": "9:16", "res": "320p", "fps": 16, "quality": "draft", "video_model": "dasiwa", "image_model": "fineporn",
                "redraw": 0, "auto": False, "sound": False, "script": False, "lora": "mira.safetensors", "lora_strength": 0.9}
    admitted = models.admit
    models.admit = lambda kind, params: (params, [])  # the LoRA file is not on this Mac: what is asked for is what is checked here
    film = films.create("A night in", dict(settings), plan=a_plan())
    kinds_asked = [k for k, _, _ in queued]
    steps = {s["key"]: s for s in films.step_list(film)}
    r.append(check("plan: nothing is planned: the Film goes straight to drawing, with the plan as its Outline",
                   "outline" not in kinds_asked and film["status"] == "drawing" and film["outline"]["title"] == "A night in"
                   and film["settings"]["seconds"] == 20, f"{kinds_asked} {film['status']}"))
    r.append(check("plan: a picture is drawn of each look, by the Film's own Model",
                   [k for k in steps if k.startswith("look:")] == ["look:0", "look:1", "look:2"]
                   and sum("in black lace lingerie" in p["prompt"] and p["model"] == "fineporn" for _, p, _ in queued) == 1))
    r.append(check("plan: the Film's LoRA is on every picture its own Model draws",
                   all(p.get("lora") == "mira.safetensors" and p.get("lora_strength") == 0.9 for k, p, _ in queued if k == "image" and p["model"] != "flux")
                   and any(k == "image" for k, _, _ in queued)))
    r.append(check("plan: a Shot's first frame waits for the picture of the look it shows, not for the character's own picture",
                   "look:0" in steps["start:0.0"]["deps"] and "look:1" in steps["start:1.0"]["deps"] and "look:2" in steps["start:1.1"]["deps"]
                   and not any(d.startswith("cast:") for d in steps["start:1.0"]["deps"]), str(steps["start:1.1"]["deps"])))
    sc = film["outline"]["scenes"]
    r.append(check("plan: a later Shot is drawn from an earlier frame of its scene only when she is in the same look in both",
                   films.anchor(sc[0], 1) == 0 and films.anchor(sc[1], 1) is None))
    films.image_of = lambda film, key: f"/tmp/{key}.png"
    r.append(check("plan: the frame is drawn from that look's picture",
                   films.cast_images(film, ["Mira"], sc[1]["shots"][1]) == ["/tmp/look:2.png"]
                   and films.cast_images(film, ["Mira"], sc[0]["shots"][0]) == ["/tmp/look:0.png"]))
    r.append(check("plan: a Film's frames are drawn at draft size unless it asks for the full size",
                   films.frame_quality(film) == "draft" and films.frame_quality(dict(film, settings=dict(film["settings"], frames="fast"))) == "fast"))
    two = a_plan(("dressed", "dressed"))
    two["scenes"] = [dict(two["scenes"][0], shots=[dict(two["scenes"][0]["shots"][0], end="her blouse hangs open"),
                                                  dict(two["scenes"][0]["shots"][1], continues=True, end="her blouse is off")])]
    queued.clear()
    run_on = films.create("A night in", dict(settings), plan=two)
    on = {x["key"]: x for x in films.step_list(run_on)}
    r.append(check("plan: a Shot that continues starts on the picture the Shot before ends on, and nothing is drawn for it",
                   on["start:0.1"]["kind"] == "same" and on["start:0.1"]["deps"] == ["end:0.0"] and "end:0.1" in on
                   and "start:0.1" in on["video:0.1"]["deps"] and films.continues(run_on["outline"]["scenes"][0], 1)
                   and not films.continues(run_on["outline"]["scenes"][0], 0), str(on["start:0.1"])))
    run_on["status"] = "stopped"
    moved = a_plan(("dressed", "dressed"))
    moved["scenes"] = [dict(moved["scenes"][0], shots=[dict(moved["scenes"][0]["shots"][0], end="she sits on the edge of the bed", moves=True),
                                                      dict(moved["scenes"][0]["shots"][1], end="her blouse hangs open")])]
    mo = outline.given_plan(moved)["scenes"][0]["shots"]
    mf = dict(film, outline=dict(film["outline"], scenes=[dict(sc[0], shots=mo)]))
    far_end, _, how_far = films.reads_step(mf, mf["outline"]["scenes"][0], mo[0], "end", "0.0")
    near_end, _, how_near = films.reads_step(mf, mf["outline"]["scenes"][0], mo[1], "end", "0.1")
    r.append(check("plan: a Shot that ends with her somewhere else in the frame has its end picture drawn with the room and the camera kept and her position free",
                   mo[0].get("moves") is True and "moves" not in mo[1] and "exactly the same fixed camera" in far_end and "new position" in far_end
                   and how_far == "person" and how_near == "same" and "The same picture a few seconds later" in near_end, far_end))
    run = {"shots": [{"end": "a"}, {"continues": True, "end": "b", "moves": True}, {"continues": True, "end": "c", "moves": True},
                     {"continues": True, "end": "d"}, {"continues": True, "end": "e", "moves": True}]}
    r.append(check("plan: the end pictures of a run of moving Shots are all drawn from the picture she began to move from, not each from the one before",
                   [films.settled(film, run, f"0.{n}") for n in (1, 2, 4)] == ["start:0.1", "start:0.1", "start:0.4"]))
    close = dict(sc[1]["shots"][1], size="close-up", start="Close-up of Mira, her face in the centre of the frame")
    words = films.close_words(film, sc[1], close)
    r.append(check("plan: a close-up of one character is drawn from the Film's LoRA and words alone: the look, and the room out of focus behind",
                   words.startswith("Close-up photograph. Close-up of Mira, her face in the centre of the frame. Mira, an adult woman, nude.")
                   and "Behind, out of focus: a small bedroom with a double bed." in words and films.close_words(film, sc[1], sc[1]["shots"][1]) == ""
                   and films.close_words(dict(film, settings=dict(film["settings"], lora="")), sc[1], close) == "", words))
    film["settings"]["place"] = "rented"
    films.done = lambda film, key: key.startswith(("look:", "place:", "cast"))
    films.live = lambda film, key: False
    board = films.far_work_coming()
    film["approved"] = True
    r.append(check("plan: the rented machines are counted by a Film's work to come, its clips included once it may film them",
                   board == 4 * films.FAR_PICTURE and films.far_work_coming() == 4 * films.FAR_PICTURE + 20 * films.FAR_CLIP["320p"], f"{board} {films.far_work_coming()}"))
    film["status"] = "stopped"
    models.admit = admitted

    g = flux.reads_graph({"prompt": "x", "size": "9:16", "quality": "draft", "model": "fineporn", "read_as": "person", "lora": "mira.safetensors",
                          "lora_strength": 0.9}, 1, "x", ["a.png", "b.png"]) if hasattr(flux, "reads_graph") else None
    if g is not None:
        r.append(check("plan: a picture drawn from other pictures has the LoRA under the one that reads them",
                       g["lora"]["inputs"]["lora_name"] == "mira.safetensors" and g["lora"]["inputs"]["model"] == ["l", 0]
                       and g["p"]["inputs"]["model"] == ["lora", 0]))
    return r


if __name__ == "__main__":
    checks.main(run)
