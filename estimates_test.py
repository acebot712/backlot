"""Tests for how long a Job is expected to take (studio/estimates.py): each kind's starting guess, and how this Mac's
finished Jobs change it. Runs in this Python on made-up Jobs: no server, no settings, nothing is rendered.

Run on its own: uv run python estimates_test.py
"""
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402
HAD_SETTINGS = "studio.settings" in sys.modules  # true when the smoke test runs these checks after its own imports
from studio import director_time, estimates, kinds, models  # noqa: E402
PURE = HAD_SETTINGS or "studio.settings" not in sys.modules


def done(kind, took, **params):
    return {"type": kind, "status": "done", "params": params, "started": 1000, "finished": 1000 + took}


def run():
    r = []
    # a Director Shot is a kind Backlot's own App adds (pipeline.py): added here as it is there, with no runner
    kinds.add("director", None, seconds=director_time.guess, learns=True)
    expect = lambda kind, history=(), **p: estimates.expected_seconds({"type": kind, "params": p}, history)
    r.append(check("estimates: the module loads without settings.py", PURE))

    # ---- starting guesses come from each Model's own record
    takes = {k: m["takes"] for k, m in models.MODELS.items()}
    whole = [k for k, m in models.MODELS.items()
             if not (set(m["can"]["qualities"]) <= set(takes[k]) if m["kind"] == "image" else {"load", "draft", "final", "per"} <= set(takes[k]))]
    r.append(check("estimates: every Model says how long it takes: an image Model for each quality it has, a video Model to load and per unit of work",
                   not whole and all(v > 0 for t in takes.values() for v in t.values()), str(whole)))
    r.append(check("estimates: an image's starting guess is its Model's time for the quality, Quick when none is named",
                   [expect("image"), expect("image", quality="draft"), expect("image", quality="max"), expect("image", model="wai"),
                    expect("image", model="obsession", quality="max")] == [90, 40, 600, 75, 235]
                   and expect("image", model="retired") == expect("image")))
    clip = dict(seconds="4", res="720p", fps=24)
    r.append(check("estimates: a video's starting guess is its Model's load time plus its rate for the work, and grows with size and length",
                   round(expect("video", **clip)) == 380 and round(expect("video", quality="final", **clip)) == 1980
                   and [round(expect("video", **dict(clip, res="480p"))), round(expect("video", quality="final", **dict(clip, res="480p")))] == [191, 927]
                   and round(expect("video", model="h3", seconds="5", res="320p")) == 780
                   and round(expect("video", model="h3", quality="final", seconds="5", res="320p")) == 1280
                   and expect("video", seconds="8", res="720p") > expect("video", **clip) > expect("video", seconds="4", res="480p")
                   and expect("video", seconds="auto") == expect("video", seconds="5")
                   and round(expect("video", model="dasiwa", seconds="2", res="320p", fps=16)) == 215
                   and round(expect("video", model="dasiwa", seconds="4", res="320p", fps=16)) == 331
                   and round(expect("video", model="dasiwa", quality="final", seconds="2", res="320p", fps=16)) == 335
                   and expect("video", model="retired", **clip) == expect("video", **clip)))
    shot = director_time.estimate(dict(clip, quality="draft"))
    joined = director_time.estimate(dict(clip, quality="draft", scene={"join": "continue"}))
    r.append(check("estimates: a Director Shot is its frames plus its clip; a Continue draws one frame; a long or 1080p Shot is tiled",
                   shot == {"frames": 150, "video": 380, "total": 530} and joined["frames"] == 75 and joined["video"] == 380
                   and round(expect("director", quality="draft", **clip)) == 530
                   and director_time.estimate(dict(clip, quality="draft", seconds="10"))["video"]
                   == round((30 + 350 * estimates.video_work(dict(clip, seconds="10")) / models.MEDIUM_CLIP) * 1.15)
                   and director_time.estimate(dict(clip, quality="draft", res="1080p"))["video"]
                   == round((30 + 350 * 1920 * 1088 * 97 / models.MEDIUM_CLIP) * 1.15)))
    ext = estimates.extend_estimate({"extend_seconds": 2, "res": "720p", "fps": 24})
    r.append(check("estimates: an Extend costs the window it renders: the carried frames plus the added ones, at Preview",
                   ext == {"frames": 0, "video": 293, "total": 293}
                   and estimates.extend_estimate({"extend_seconds": 4, "res": "720p", "fps": 24})["total"] > ext["total"]
                   and estimates.extend_estimate({"extend_seconds": 2, "res": "1080p", "fps": 24})["total"]
                   == round((30 + 350 * 1920 * 1088 * 73 / models.MEDIUM_CLIP) * 1.15)))
    kinds.add("written", None, seconds=25)
    kinds.add("sized", None, seconds=lambda p: 10 * p.get("pages", 1), learns=True)
    r.append(check("estimates: a join has one figure, a kind an App added gives its own, and a kind nobody added a default",
                   [expect(k) for k in ("assemble", "written", "something-new")] == [5, 25, 60] and expect("sized", pages=3) == 30
                   and expect("sized", [done("sized", 40, pages=2)], pages=3) == 60 and expect("written", [done("written", 99)]) == 25))

    # ---- this Mac's finished Jobs
    images = [done("image", t, model="wai") for t in (400, 500, 900)] + [done("image", 30, model="wai", quality="draft"),
                                                                         done("image", 70), {"type": "image", "status": "failed", "params": {"model": "wai"}}]
    r.append(check("estimates: an image goes by the middle time of finished images of the same Model and quality, and by nothing else",
                   expect("image", images, model="wai") == 500 and expect("image", images, model="wai", quality="draft") == 30
                   and expect("image", images) == 70 and expect("image", images, model="noobai") == 60 and expect("image", [], model="wai") == 75
                   and expect("image", images, quality="max") == 600))
    at = lambda when, took, **p: dict(done("image", took, model="fineporn", quality="draft", **p), started=when, finished=when + took)
    quick, slow = [at(1000 + 60 * i, 10) for i in range(60)], [at(90000 + 60 * i, 40) for i in range(5)]
    r.append(check("estimates: a guess goes by the latest few finished Jobs, in whatever order they are listed, not by the middle of all of them",
                   expect("image", quick, model="fineporn", quality="draft") == 10
                   and expect("image", quick + slow[:2], model="fineporn", quality="draft") == 10  # two slow ones may be chance
                   and expect("image", quick + slow[:3], model="fineporn", quality="draft") == 40
                   and expect("image", slow + quick, model="fineporn", quality="draft") == 40
                   and expect("sized", [dict(done("sized", 10 + i), finished=1010 + i) for i in range(9)] +
                              [dict(done("sized", 40), started=5000 + i, finished=5040 + i) for i in range(3)], pages=1) == 40))
    videos = [done("video", 400, quality="draft", **clip), done("video", 600, quality="draft", **clip), done("video", 800, quality="draft", **clip),
              done("video", 50, quality="draft", model="h3", **clip)]
    r.append(check("estimates: a video goes by what finished clips of the same Model and quality took for their work, scaled to this one",
                   round(expect("video", videos, quality="draft", **clip)) == 600
                   and round(expect("video", videos, quality="draft", **dict(clip, seconds="8"))) == round(600 * 193 / 97)
                   and round(expect("video", videos, quality="final", **clip)) == 1980
                   and round(expect("video", videos, quality="draft", model="h3", **clip)) == 50))
    shots = [done("director", 2 * 530, quality="draft", **clip), done("director", 2 * 530, quality="draft", **clip)]
    twice = director_time.estimate(dict(clip, quality="draft"), shots)
    r.append(check("estimates: a Director Shot and an Extend go by how finished ones compared with their own starting guess",
                   twice == {"frames": 300, "video": 760, "total": 1060}
                   and round(expect("director", shots, quality="draft", **dict(clip, seconds="8")))
                   == round(2 * expect("director", quality="draft", **dict(clip, seconds="8")))
                   and estimates.extend_estimate({"extend_seconds": 2, "res": "720p", "fps": 24},
                                                 [done("extend", 87, extend_seconds=2, res="720p", fps=24)])["total"] == 87
                   and estimates.extend_estimate({"extend_seconds": 2, "res": "720p", "fps": 24}, shots)["total"] == 293))
    instant = [done("director", 0.01, quality="draft", **clip), done("extend", 0.01, extend_seconds=2, res="720p", fps=24)]
    r.append(check("estimates: an estimate is never no time at all, however fast the finished ones were (stand-ins finish at once)",
                   director_time.estimate(dict(clip, quality="draft"), instant)["total"] == 1
                   and estimates.extend_estimate({"extend_seconds": 2, "res": "720p", "fps": 24}, instant)["total"] == 1))
    r.append(check("estimates: a Continue is told from a Scene Shot's own settings",
                   director_time.continues({"scene": {"join": "continue"}}) and not director_time.continues({"scene": {"join": "cut"}})
                   and not director_time.continues({})))
    return r


if __name__ == "__main__":
    checks.main(run)
