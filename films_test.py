"""Tests for Films without a server: a Film that fails, the Outline written from canned planner replies, and the rules
a plan is checked by (studio/films.py, studio/outline.py). This Python, with a state folder of its own; nothing rendered.

The scenarios in this file share one Python process, in the order run() lists them. Each sets every module attribute it
uses before it uses it (a stand-in for the planner, for saving, for the Job store), and must not count on one an earlier
scenario left behind or put back.

Run on its own: uv run python films_test.py
smoke_test.py also runs these checks.
"""
import json
import os
import re  # noqa: F401 (the checks moved here use it where they did)
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported


def _film_failure():
    import json
    from studio import films, jobs
    jobs.save_state = films.save_films = lambda: None
    def setup():
        jobs.jobs.clear(); jobs.queue.clear()
        for jid, status in (("wait1", "queued"), ("wait2", "queued"), ("run", "running"), ("other", "queued"), ("old", "done")):
            jobs.jobs[jid] = {"id": jid, "type": "video", "status": status, "params": {}, "stage": ""}
        jobs.queue.extend(["wait1", "other", "wait2"])
        return {"id": "f", "status": "rendering", "error": "", "steps": {
            "video:0.0": {"job": "old", "tries": 2}, "video:0.1": {"job": "wait1", "tries": 1}, "video:0.2": {"job": "run", "tries": 1},
            "video:0.3": {"job": "wait2", "tries": 2}, "video:0.4": {"job": "old", "file": "a.mp4", "tries": 1}}}
    def seen(film):
        return {"queue": list(jobs.queue), "status": {k: j["status"] for k, j in jobs.jobs.items()},
                "tries": {k: st["tries"] for k, st in film["steps"].items()}, "film": film["status"]}
    failed = setup(); films.stop_with(failed, "failed", "Shot 1 video failed 2 times")
    a = seen(failed)
    stopped = setup(); films.stop_with(stopped, "stopped", "Stopped by the Creator.")
    print("RESULT " + json.dumps({"failed": a, "stopped": seen(stopped)}))


def film_failure_checks():
    """A Film that fails gives the queue back: its Jobs still waiting are dropped, one already running is left to finish.
    Runs films.stop_with on a made-up Film and queue in a test-mode Python of its own; nothing is rendered or saved."""
    r = checks.captured(_film_failure)
    line = next((l for l in r.stdout.splitlines() if l.startswith("RESULT ")), "RESULT {}")
    o = json.loads(line[7:])
    f, st = o.get("failed") or {}, o.get("stopped") or {}
    return [check("film: a Film that fails drops its Jobs still waiting, leaves the running one, and touches no one else's",
                  f.get("queue") == ["other"] and f.get("film") == "failed"
                  and f["status"] == {"wait1": "cancelled", "wait2": "cancelled", "run": "running", "other": "queued", "old": "done"}
                  and f["tries"] == {"video:0.0": 2, "video:0.1": 0, "video:0.2": 1, "video:0.3": 1, "video:0.4": 1}
                  and st.get("queue") == ["wait1", "other", "wait2"] and st.get("film") == "stopped",
                  json.dumps(o)[:600] + r.stderr[-500:])]


def _outline():
    import json
    from studio import outline
    story = {"title": "The Lantern", "logline": "A fox finds a lantern.", "look": "Soft greens and gold, lit from the left, Pixar style.",
             "cast": [{"name": "Rusty", "kind": "animal", "spec": "a small red fox with a Ghibli-style scarf"},
                      {"name": "Bolt", "kind": "robot", "spec": "a short round robot"}, {"name": "Mira", "kind": "", "spec": "a tall woman"},
                      {"name": "Wisp", "kind": "ghost", "spec": "a pale wisp"}],
             "parts": [{"title": "The find", "place_name": "Forest", "place": "a snowy pine forest", "light": "dusk", "summary": "Rusty finds it."}]}
    shots = {"shots": [{"seconds": 4, "size": "wide", "camera": "static frame", "cast": ["Rusty"], "start": "Rusty stands left.", "action": "Rusty walks right.", "end": ""}]}
    sent = []
    def fake(job, req, what):
        sent.append(req)
        reply = ({"medium": "live action", "look": "like a Pixar film", "light": "soft illumination studio lighting"} if "one_moment" in req["system"]
                 else story if '"logline"' in req["system"] else shots)
        return {"raw": json.dumps(reply)}
    outline.ask, outline.update, outline.comfy_free = fake, (lambda *a, **k: None), (lambda: None)
    r = outline.run_outline({"id": "x", "seed": 1, "params": {"prompt": "a 12 second film: a fox finds a lantern, like a Pixar film", "seconds": None, "size": None}})
    # the Creator's own Elements: the planner here ignores the given place and calls the prop a person
    outline.mentioned = lambda prompt: [{"name": "Kit", "kind": "character"}, {"name": "Lamp", "kind": "prop"}, {"name": "Harbor", "kind": "location"}]
    story["cast"] = [{"name": "kit", "kind": "person", "spec": "a tall woman"}, {"name": "Lamp", "kind": "person", "spec": "a lamp"}]
    shots["shots"][0]["cast"] = ["Kit", "Lamp"]
    n_before = len(sent)
    g = outline.run_outline({"id": "y", "seed": 1, "params": {"prompt": "@Kit carries @Lamp across @Harbor", "seconds": 8, "size": None}})["outline"]
    story["parts"][0]["place_name"] = "The harbor"
    shots["shots"][0].update(cast=["Kit"], action="Kit lifts the Lamp.")
    g2 = outline.run_outline({"id": "z", "seed": 1, "params": {"prompt": "@Kit carries @Lamp across @Harbor", "seconds": 8, "size": None}})["outline"]
    story["parts"][0]["place_name"] = "Forest"
    # one moment: one Shot, planned in a single call with no story step
    outline.mentioned = lambda prompt: []
    one = {"title": "The Lift", "logline": "A fox lifts a lantern.", "look": "Soft greens.", "cast": [{"name": "Rusty", "kind": "animal", "spec": "a red fox"}],
           "place_name": "Forest", "place": "a snowy pine forest", "light": "dusk",
           "shot": {"size": "wide", "camera": "slow push in", "cast": ["Rusty"], "start": "Rusty stands by a dark lantern.", "action": "Rusty noses the lantern and it lights.", "end": "The lantern glows."}}
    def fake_one(job, req, what):
        sent.append(req)
        reply = {"one_moment": True} if "one_moment" in req["system"] else one if '"shot"' in req["system"] else story if '"logline"' in req["system"] else shots
        return {"raw": json.dumps(reply)}
    outline.ask = fake_one
    n1 = len(sent)
    m = outline.run_outline({"id": "m", "seed": 1, "params": {"prompt": "a 12 second film in one continuous shot: a fox lifts a lantern", "seconds": None, "size": None, "video_model": "ltx"}})
    one_calls = len(sent) - n1
    def guessed(prompt):  # the planner says one moment; the prompt does not
        n = len(sent)
        r = outline.run_outline({"id": "g", "seed": 1, "params": {"prompt": prompt, "seconds": None, "size": None, "video_model": "ltx"}})
        return [len([x for x in sent[n:] if "YOUR LAST PLAN BROKE" not in x["brief"]]), r["seconds"], any('"logline"' in x["system"] and '"shot"' not in x["system"] for x in sent[n:])]
    guess = [guessed("a 12 second film: a fox lifts a lantern"), guessed("a 5 second film: a fox lifts a lantern"), guessed("a fox lifts a lantern")]
    n2 = len(sent)
    w = outline.run_outline({"id": "w", "seed": 1, "params": {"prompt": "a 12 second film: a fox lifts a lantern", "seconds": None, "size": None, "video_model": "wan"}})
    d = outline.describe_style
    print("RESULT " + json.dumps({"guess": guess, "one": {"calls": one_calls, "seconds": m["seconds"], "scenes": len(m["outline"]["scenes"]),
                                          "shots": m["outline"]["scenes"][0]["shots"], "place": m["outline"]["places"][0]["name"],
                                          "said": [outline.stated(x)["one_moment"] for x in ("one continuous shot of a fox", "a single take, 8 seconds", "filmed in one take", "a fox has one shot at the prize, then fails",
                                                                                          "the hunter fires a single shot", "a single shot of espresso", "a story in three scenes")],
                                          "wan_calls": len([x for x in sent[n2:] if "YOUR LAST PLAN BROKE" not in x["brief"]]), "action_kept": len(outline.clean_one(dict(one, shot=dict(one["shot"], action="beat " * 150)), [], [], 12)["shot"]["action"]),
                                          "empty_cast": bool(outline.clean_one(dict(one, cast=[], shot=dict(one["shot"], cast=[])), [], [], 8)),
                                          "rules": all(x in outline.ONE_SYSTEM for x in ("BEFORE", "The ending first", "end of the camera move", "CHECK BEFORE ANSWERING"))
                                                   and all("alone and at rest" in x for x in (outline.ONE_SYSTEM, outline.STORY_SYSTEM))},
                                  "own": {"cast": g["cast"], "places": g["places"], "scene_place": g["scenes"][0]["place"], "asked": sent[n_before + 1]["brief"],
                                          "named": [[pl["name"] for pl in g2["places"]], g2["places"][0]["spec"], g2["scenes"][0]["shots"][0]["cast"]],
                                          "lines": outline.cast_lines(g["cast"])},
        "brief": r["brief"], "seconds": r["seconds"], "look": r["outline"]["look"], "cast": r["outline"]["cast"],
        "idea": sent[1]["brief"], "shots_brief": sent[2]["brief"],
        "styles": [d("like a 1990s Disney film"), d("a family visits Disney World"), d("the story of Laika the space dog"), d("Ghibliesque"),
                   d("in the style of Hayao Miyazaki"), d("a modern Disney look"), d("Disney", True), d("soft global illumination", True)],
        "kept": [outline.keep_stated("Live-action, shot on 35mm.", {"medium": "live action", "look": "35 mm."}),
                 outline.keep_stated("Soft greens.", {"medium": "anime.", "look": ""})]}))


def outline_checks():
    """The real Outline code (studio/outline.py run_outline), with the planner's replies canned: what the stand-in
    Outline never runs. In a test-mode Python of its own; no model, nothing saved."""
    r = checks.captured(_outline)
    line = next((l for l in r.stdout.splitlines() if l.startswith("RESULT ")), "RESULT {}")
    o, detail = json.loads(line[7:]), r.stdout[-300:] + r.stderr[-900:]
    cast = {c["name"]: c for c in o.get("cast", [])}
    own, one = o.get("own") or {}, o.get("one") or {}
    st = o.get("styles") or [""] * 8
    low = json.dumps([o.get("look"), o.get("cast"), o.get("idea"), o.get("brief")]).lower()
    return [check("outline: the real Outline code runs, and returns what was read in the prompt with the Film's length",
                  isinstance(o.get("brief"), dict) and o["brief"].get("medium") == "live action" and o.get("seconds") == 12
                  and o["brief"].get("light") == "soft illumination studio lighting", detail),
            check("outline: the look keeps the stated medium and style, and no studio's name reaches the planner's story or a picture",
                  o.get("look", "").lower().startswith("live action") and "3d animated feature" in o.get("look", "").lower()
                  and not re.search(r"pixar|ghibli", low) and "STATED BY THE WRITER" in o.get("shots_brief", ""), json.dumps(o)[:700] + detail),
            check("outline: a studio is read as a style only where it is named as one, and stated words are added once",
                  st[0].startswith("1990s classic hand-drawn") and st[1] == "a family visits Disney World" and st[2] == "the story of Laika the space dog"
                  and "hand-painted anime" in st[3] and "hayao" not in st[4].lower() and "3D animated" in st[5] and "hand-drawn" in st[6]
                  and st[7] == "soft global illumination" and o.get("kept") == ["Live-action, shot on 35mm.", "Anime. Soft greens."],
                  json.dumps([st, o.get("kept")])),
            check("outline: the Creator's own Elements are told to the planner and used even when it ignores them",
                  [(c["name"], c["kind"], c["spec"]) for c in own.get("cast", [])] == [("Kit", "person", ""), ("Lamp", "object", "")]
                  and [pl["name"] for pl in own.get("places", [])] == ["Harbor"] and own.get("scene_place") == 0
                  and own["places"][0]["spec"] == "" and "GIVEN CAST: Kit, Lamp (an object)" in own.get("asked", "")
                  and "GIVEN PLACES: Harbor" in own.get("asked", "")
                  and own.get("named") == [["Harbor"], "a snowy pine forest", ["Kit", "Lamp"]]
                  and "Lamp (object): an existing object with its own reference picture" in own.get("lines", ""), json.dumps(own)[:700]),
            check("outline: a prompt the planner only takes for one moment is one Shot up to 5 seconds, and a story of Shots when longer",
                  o.get("guess") == [[3, 12, True], [2, 5, False], [2, 5, False]], json.dumps(o.get("guess"))),
            check("outline: one moment is planned as one Shot in a single call, as long as the video Model allows",
                  one.get("calls") == 2 and (one.get("seconds"), one.get("scenes"), len(one.get("shots") or [])) == (12, 1, 1)
                  and one["shots"][0]["seconds"] == 12 and one["shots"][0]["end"] == "The lantern glows." and one.get("place") == "Forest"
                  and one.get("said") == [True, True, True, False, False, False, False] and one.get("wan_calls") == 3
                  and one.get("action_kept", 0) > 700 and one.get("empty_cast") is True and one.get("rules") is True, json.dumps(one)[:600]),
            check("outline: each character keeps its kind, and the planner's later calls are told it",
                  [cast.get(n, {}).get("kind") for n in ("Rusty", "Bolt", "Mira", "Wisp")] == ["animal", "machine", "person", "creature"]
                  and "Rusty (animal)" in o.get("shots_brief", ""), json.dumps(o.get("cast")) + o.get("shots_brief", "")[:300])]


def _plan_fault():
    import json
    from studio import outline as o
    cast = [{"name": "Rusty", "kind": "animal", "spec": "a small red fox"}, {"name": "Lantern", "kind": "object", "spec": "a dark iron lantern"}]
    shot = lambda action, start="Rusty stands left of the Lantern.", who=("Rusty", "Lantern"): {"seconds": 4, "size": "wide", "camera": "static frame", "cast": list(who), "start": start, "action": action, "end": ""}
    good = [shot("The fox stops sniffing, turns its head toward the lantern, and gently nudges it with its nose."),
            shot("Rusty takes two steps to the Lantern and lowers its nose to the glass."),
            shot("Rusty trots on, making the snow fly and setting off down the path, while the camera remains still."),
            shot("Rusty looks up as Lantern arrives on a rope, and the lantern sways.", start="Rusty sits alone in the snow.", who=("Rusty",)),
            shot("Rusty will hope to mark the lantern.", start="Rusty sits in the snow.", who=("Rusty",))]
    numbered = o.plan_faults([], [good[1], bad_cause := shot("Rusty noses the Lantern, causing it to light.")], cast)
    bad = {"cause": shot("Rusty lifts the Lantern with its nose, causing the trees behind it to ignite in a soft wave."),
           "still": shot("Rusty holds still and looks at the Lantern."), "frozen": shot("Rusty remains motionless beside the Lantern."),
           "hold": shot("Rusty lifts its head slightly, holding the pose as the camera remains still."),
           "absent": shot("Rusty noses the Lantern.", start="Rusty stands alone in the snow.")}
    specs = {"upright": o.spec_faults({"name": "Fox", "kind": "animal", "spec": "small build, reddish fur, standing on hind legs holding a wooden lantern."}, cast),
             "upright_only": o.spec_faults({"name": "Fox", "kind": "animal", "spec": "a red fox standing on hind legs"}, cast),
             "fine": o.spec_faults({"name": "Fluff", "kind": "animal", "spec": "Small red fox with fluffy white-tipped tail, standing on all fours in deep snow."}, cast),
             "person": o.spec_faults({"name": "Mira", "kind": "person", "spec": "a tall woman in a grey coat, one prop: a brass key on a cord"}, cast),
             "names_other": o.spec_faults({"name": "Rusty", "kind": "animal", "spec": "a red fox beside the Lantern"}, cast)}
    story = {"title": "The Lantern", "logline": "A fox finds a lantern.", "look": "Soft greens and gold.", "cast": cast,
             "parts": [{"title": "The find", "place_name": "Forest", "place": "a snowy pine forest", "light": "dusk", "summary": "Rusty finds it."}]}
    tea = "A woman makes tea in a small kitchen in the morning: she fills the kettle at the sink, pours hot water into a cup, then sits down by the window and drinks. Live action, natural morning light."
    cup = {"name": "Cup", "kind": "object", "spec": "small ceramic cup with a chipped blue rim and a faint, glowing golden swirl pattern inside"}
    swirl = shot("Rusty watches as the swirl expands rapidly, glowing and filling the entire interior with warm light.")
    made_up = {"spec": o.spec_faults(cup, [cup], o.asked_for(tea)), "shot": o.shot_faults(swirl, cast, o.asked_for(tea)),
               "asked": o.shot_faults(swirl, cast, o.asked_for("a fox finds a glowing lantern")) + o.spec_faults(cup, [cup], o.asked_for("a wizard brews tea")),
               "stated": o.shot_faults(swirl, cast, o.asked_for("a fox in snow", {"look": "neon noir"})), "unknown": o.shot_faults(swirl, cast),
               "plain": o.shot_faults(good[1], cast, o.asked_for(tea)) + o.spec_faults(dict(cup, spec="small ceramic cup with a chipped blue rim"), [cup], o.asked_for(tea)),
               "rule": all("Invent no story fact" in x and "lantern" not in x for x in (o.STORY_SYSTEM, o.SHOTS_SYSTEM, o.ONE_SYSTEM))}
    sent = []
    def planner(first, second):
        def fake(job, req, what):
            sent.append(req)
            if "one_moment" in req["system"]:
                reply = {"one_moment": False}
            elif '"logline"' in req["system"]:
                reply = story
            else:
                reply = {"shots": [second if "BROKE" in req["brief"] else first]}
            return {"raw": json.dumps(reply)}
        return fake
    o.update, o.comfy_free, o.mentioned = (lambda *a, **k: None), (lambda: None), (lambda prompt: [])
    def run(first, second):
        sent.clear(); o.ask = planner(first, second)
        r = o.run_outline({"id": "x", "seed": 1, "params": {"prompt": "a fox finds a lantern", "seconds": 4, "size": None}})["outline"]
        sh = r["scenes"][0]["shots"][0]
        return {"action": sh["action"], "faults": o.shot_faults(sh, r["cast"]), "calls": len(sent), "retry": next((x["brief"] for x in sent if "BROKE" in x["brief"]), "")}
    def cancelled():
        def fake(job, req, what):
            if "BROKE" in req["brief"]:
                raise RuntimeError("Cancelled")
            return {"raw": json.dumps({"shots": [bad["cause"]]})}
        o.ask = fake
        try:
            o.kept_rules({"id": "x", "seed": 1}, o.SHOTS_SYSTEM, "x", lambda d: o.clean_shots(d, 1, 4, ["Rusty", "Lantern"]), "Shots", lambda sh: o.plan_faults([], sh, cast))
        except RuntimeError as e:
            return str(e)
    print("RESULT " + json.dumps({
        "good": [o.shot_faults(x, cast) for x in good], "numbered": numbered, "bad": {k: o.shot_faults(v, cast) for k, v in bad.items()}, "specs": specs,
        "fixed": run(bad["cause"], good[1]), "stuck": run(bad["cause"], bad["cause"]), "clean": run(good[1], good[1]), "cancel": cancelled(), "made_up": made_up,
        "rules": {"body": "own body can do" in o.SHOTS_SYSTEM and "own body can do" in o.ONE_SYSTEM,
                  "two_shots": "two shots" in o.SHOTS_SYSTEM.lower() and "ends on the contact" in o.SHOTS_SYSTEM,
                  "reach": "can reach" in o.SHOTS_SYSTEM, "no_hold": "quiet hold" not in o.ONE_SYSTEM and "holds still" in o.SHOTS_SYSTEM}}))


def plan_fault_checks():
    """The plan is checked by rule before anything is drawn (studio/outline.py shot_faults, spec_faults): a Shot or a
    cast spec that breaks a rule goes back to the planner once with the reason, and what is still wrong is kept on the
    plan for the Storyboard to show. Real outline code with canned planner replies, in a test-mode Python of its own."""
    r = checks.captured(_plan_fault)
    line = next((l for l in r.stdout.splitlines() if l.startswith("RESULT ")), "RESULT {}")
    o, detail = json.loads(line[7:]), r.stderr[-700:]
    bad, specs = o.get("bad") or {}, o.get("specs") or {}
    fixed, stuck, clean, mu = o.get("fixed") or {}, o.get("stuck") or {}, o.get("clean") or {}, o.get("made_up") or {}
    return [check("plan: a Shot that joins a cause to its effect, asks for stillness, or acts on something its first frame does not show is caught; a sound one is not",
                  o.get("good") == [[], [], [], [], []] and (o.get("numbered") or [""])[0].startswith("Shot 2: ") and all(len(bad.get(k) or []) == 1 for k in ("cause", "still", "frozen", "hold", "absent"))
                  and "its effect" in bad["cause"][0] and "still" in bad["still"][0] and "Lantern" in bad["absent"][0],
                  json.dumps([o.get("good"), bad]) + detail),
            check("plan: a cast spec with a pose or a story object in it is caught; a character at rest, or a person with a prop, is not",
                  len(specs.get("upright") or []) == 2 and len(specs.get("upright_only") or []) == 1 and specs.get("fine") == [] and specs.get("person") == []
                  and len(specs.get("names_other") or []) == 1, json.dumps(specs)),
            check("plan: a Shot that breaks a rule goes back to the planner once with the reason, and what is still wrong stays on the plan",
                  fixed.get("faults") == [] and fixed.get("calls") == 4 and "its effect" in fixed.get("retry", "")
                  and fixed.get("action", "").startswith("Rusty takes two steps")
                  and len(stuck.get("faults") or []) == 1 and stuck.get("calls") == 4
                  and clean.get("faults") == [] and clean.get("calls") == 3 and o.get("cancel") == "Cancelled", json.dumps([fixed, stuck, clean])[:700]),
            check("plan: an effect the idea never asked for (a glowing cup in a kitchen) is caught in a cast description and in a Shot, and not when the idea or its look calls for it",
                  len(mu.get("spec") or []) == 1 and '"glowing"' in mu["spec"][0] and len(mu.get("shot") or []) == 1
                  and mu.get("asked") == [] and mu.get("stated") == [] and mu.get("unknown") == [] and mu.get("plain") == [] and mu.get("rule") is True,
                  json.dumps(mu)),
            check("plan: the planner is told what a body can do, that a contact and its result are two Shots, to stay in reach, and never to ask for stillness",
                  o.get("rules") == {"body": True, "two_shots": True, "reach": True, "no_hold": True}, json.dumps(o.get("rules")))]


def run():
    return film_failure_checks() + outline_checks() + plan_fault_checks()


if __name__ == "__main__":
    checks.main(run)
