"""Tests of a Film with speech (studio/films.py, studio/outline.py): the planner may give a Shot one line, and such a
Shot is filmed by the talking Model from its first frame as a look, with the line and the voice in its words. Test mode
in this Python (a state folder of its own): nothing is planned by a model or drawn.

Run on its own: uv run python speech_test.py
"""
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported
from studio import films, jobs, models, outline  # noqa: E402
from studio import pipeline  # noqa: E402,F401 (Backlot's own kinds, as its server loads them)
from studio.errors import Refused  # noqa: E402

SHOT = {"seconds": 5, "size": "close-up", "camera": "slow push in", "cast": ["Mira"], "start": "Close-up of Mira sitting on the edge of a bed",
        "action": "she smiles and leans toward the camera", "end": "", "sound": "", "says": "I was hoping you would come by tonight", "speaker": "Mira"}
SETTINGS = {"seconds": 20, "size": "9:16", "res": "320p", "fps": 16, "quality": "draft", "video_model": "dasiwa", "image_model": "fineporn",
            "redraw": 0, "auto": True, "sound": True}


def a_film(**settings):
    shots = [dict(SHOT), {k: v for k, v in SHOT.items() if k not in ("says", "speaker")}]
    return {"id": "f1", "name": "t", "prompt": "p", "settings": dict(SETTINGS, **settings), "given": {}, "given_places": {},
            "outline": {"look": "live action.", "cast": [{"name": "Mira", "spec": "an adult woman", "kind": "person"}],
                        "places": [{"name": "Bedroom", "spec": "a bedroom"}], "scenes": [{"place": 0, "light": "warm light", "shots": shots}]},
            "steps": {"start:0.0": {"file": "s00.png"}, "start:0.1": {"file": "s01.png"}}}


def run():
    r = []
    plain, speech = outline.shots_system(True), outline.shots_system(True, True)
    r.append(check("speech: the planner is asked for lines only in a Film with speech, one speaker a shot, framed for a face",
                   '"says"' in speech and '"speaker"' in speech and "one speaker a shot" in speech and '"says"' not in plain))
    kept = outline.clean_shots({"shots": [dict(SHOT, says='"I was hoping" ' + "word " * 40, speaker="mira")]}, 1, 5, ["Mira"])[0]
    r.append(check("speech: a line is kept without quotation marks and cut to what fits a clip, and its speaker is one of the cast",
                   kept["speaker"] == "Mira" and '"' not in kept["says"] and len(kept["says"].split()) == outline.SAYS_MAX, str(kept)))
    none = outline.clean_shots({"shots": [{k: v for k, v in SHOT.items() if k not in ("says", "speaker")}]}, 1, 5, ["Mira"])[0]
    r.append(check("speech: a shot with no line says nothing of one", "says" not in none and "speaker" not in none))
    lone = outline.clean_shots({"shots": [dict(SHOT, cast=[], start="Close-up of the bed", says="Come in", speaker="Mira")]}, 1, 5, ["Mira"])[0]
    r.append(check("speech: whoever says the line is in the shot", lone["cast"][:1] == ["Mira"]))

    film = a_film(speech=True, voice="bright and quick")
    words = films.talk_prompt(film, SHOT)
    r.append(check("speech: the talking Model is told the frame, the movement, who speaks, in what voice, and the words",
                   words.startswith("Close-up of Mira sitting on the edge of a bed. she smiles and leans toward the camera.")
                   and "Mira speaks in a voice that is bright and quick." in words and '"I was hoping you would come by tonight"' in words
                   and "lips move in time with the words" in words and "no music" in words, words))
    r.append(check("speech: a voice that is not described is the usual one", films.TALK_VOICE in films.talk_prompt(a_film(speech=True), SHOT)))
    r.append(check("speech: a line's clip runs as long as the line needs, within what the Model makes",
                   films.talk_seconds(dict(SHOT, seconds=2, says="yes")) == 4 and films.talk_seconds(dict(SHOT, seconds=5, says="word " * 20)) == 10
                   and films.talk_seconds(dict(SHOT, seconds=6, says="come in")) == 6))

    queued = []
    films.enqueue = lambda kind, params, seed, **kw: queued.append((kind, params, kw)) or {"id": "j"}
    films.image_of = lambda film, key: f"/tmp/{film['steps'][key]['file']}"
    films.queue_step(film, {"key": "video:0.0", "kind": "video", "s": 0, "n": 0}, None)
    films.queue_step(film, {"key": "video:0.1", "kind": "video", "s": 0, "n": 1}, None)
    (k1, p1, kw1), (k2, p2, _) = queued
    r.append(check("speech: a shot with a line is filmed by the talking Model, shown its first frame as a look and not as a start",
                   k1 == "video" and p1["model"] == "h3" and p1["look_image"] == "/tmp/s00.png" and p1["image"] is None and p1["seconds"] == "5"
                   and '"I was hoping you would come by tonight"' in p1["prompt"] and kw1["run"]["guides"] == ["/tmp/s00.png"], str(p1)))
    r.append(check("speech: a shot with no line is filmed as before, by the Film's own video Model from its first frame",
                   p2["model"] == "dasiwa" and p2["image"] == "/tmp/s01.png" and p2["look_image"] is None and "speaks" not in p2["prompt"], str(p2)))
    queued.clear()
    films.queue_step(a_film(), {"key": "video:0.0", "kind": "video", "s": 0, "n": 0}, None)
    r.append(check("speech: in a Film that was not asked for with speech, a line the plan holds is not spoken",
                   queued[0][1]["model"] == "dasiwa" and "speaks" not in queued[0][1]["prompt"]))
    r.append(check("speech: such a Film keeps each clip's own sound, so no effects are laid over the words",
                   films.sounds(a_film(speech=True)) is False and films.sounds(a_film()) is True))

    def refusal(do):
        try:
            do()
        except Refused as e:
            return str(e.detail)
        return ""
    r.append(check("speech: the words of a Film with speech are held to the adults-only rule by the talking Model too",
                   "adult characters only" in refusal(lambda: films.check_start("a film about a child who talks", dict(SETTINGS, speech=True)))))
    models.use(models.only("flux", "planner", "dasiwa", "fineporn"))
    said = refusal(lambda: films.check_start("a film where she talks", dict(SETTINGS, speech=True)))
    r.append(check("speech: without the talking Model a Film with speech is refused before anything is planned", "MiniMax H3" in said, said))
    models.use(models.everything)
    return r


if __name__ == "__main__":
    checks.main(run)
