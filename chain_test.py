"""Tests for a chained clip (beats on a video request): what is refused, the graph ComfyUI is given, the progress it
reports, the estimate, and the stand-in's clip. Test mode with its own state: no server, nothing is rendered by a Model.

Run on its own: uv run python chain_test.py
"""
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()
from studio import estimates, generations, models, runners, standins, wan  # noqa: E402,F401 (runners says which Models are here)
from studio.errors import Refused  # noqa: E402
from studio.settings import UPLOAD_DIR, VIDEO_DIR  # noqa: E402

CLIP = {"size": "3:4", "res": "320p", "quality": "draft", "seconds": "5", "model": "dasiwa", "fps": 16}


def refusal(params):
    try:
        generations.check_beats(params)
    except Refused as e:
        return e.detail
    return ""


def run():
    r = []
    picture = UPLOAD_DIR / "anchor.png"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=96x128", "-frames:v", "1", str(picture)], check=True)

    # ---- what is asked for
    r.append(check("chain: no beats is an ordinary clip", generations.check_beats(dict(CLIP)) == []))
    beats = generations.check_beats(dict(CLIP, beats=[{"prompt": " she turns to the window "}, {"prompt": "she waves", "end_image": str(picture)}]))
    r.append(check("chain: beats are kept in order, trimmed, each with its end frame or none",
                   beats == [{"prompt": "she turns to the window", "end_image": None}, {"prompt": "she waves", "end_image": str(picture)}], str(beats)))
    r.append(check("chain: a Model that does not chain is refused with what to do",
                   "Wan 2.2" in refusal(dict(CLIP, model="ltx", res="720p", beats=[{"prompt": "x"}]))
                   and "Wan 2.2" in refusal(dict(CLIP, model="h3", res="480p", beats=[{"prompt": "x"}]))))
    r.append(check("chain: a part with no words, a missing end frame and too many parts are each refused by name",
                   "Part 2 has no prompt" in refusal(dict(CLIP, beats=[{"prompt": "  "}]))
                   and "Part 3's end frame" in refusal(dict(CLIP, beats=[{"prompt": "a"}, {"prompt": "b", "end_image": "/nowhere.png"}]))
                   and "up to 11" in refusal(dict(CLIP, beats=[{"prompt": "a"}] * 12))))

    # ---- the graph
    g = wan.wan_chain_graph(CLIP, 7, ["one", "two", "three"], "start.png", [None, "end.png", None])
    length = g["i2v"]["inputs"]["length"]
    r.append(check("chain: one part is the ordinary graph", "i2v1" not in wan.wan_chain_graph(CLIP, 7, ["one"], "start.png", [None])
                   and wan.wan_chain_graph(CLIP, 7, ["one"], "start.png", [None])["vid"]["inputs"]["images"] == ["dec", 0]))
    r.append(check("chain: each further part starts on the last frame of the part before",
                   g["tail1"]["inputs"] == {"image": ["dec", 0], "batch_index": length - 1, "length": 1}
                   and g["tail2"]["inputs"] == {"image": ["dec1", 0], "batch_index": length - 1, "length": 1}
                   and g["i2v1"]["inputs"]["start_image"] == ["tail1", 0] and g["i2v2"]["inputs"]["start_image"] == ["tail2", 0]))
    r.append(check("chain: a part with an end frame arrives at it, one without does not",
                   g["i2v1"]["class_type"] == "WanFirstLastFrameToVideo" and g["i2v1"]["inputs"]["end_image"] == ["end1", 0]
                   and g["end1"]["inputs"]["image"] == "end.png"
                   and g["i2v2"]["class_type"] == "WanImageToVideo" and "end_image" not in g["i2v2"]["inputs"]))
    r.append(check("chain: each part has its own words and its own seed, and the same steps as the first",
                   [g[k]["inputs"]["text"] for k in ("pos", "pos1", "pos2")] == ["one", "two", "three"]
                   and [g[k]["inputs"]["noise_seed"] for k in ("h", "h1", "h2")] == [7, 8, 9]
                   and g["l2"]["inputs"]["latent_image"] == ["h2", 0] and g["h2"]["inputs"]["steps"] == g["h"]["inputs"]["steps"]))
    r.append(check("chain: the parts are joined with the shared frame shown once",
                   g["new1"]["inputs"] == {"image": ["dec1", 0], "batch_index": 1, "length": length - 1}
                   and g["join1"]["inputs"] == {"image1": ["dec", 0], "image2": ["new1", 0]}
                   and g["join2"]["inputs"] == {"image1": ["join1", 0], "image2": ["new2", 0]} and g["vid"]["inputs"]["images"] == ["join2", 0]))
    known = {"ImageFromBatch", "ImageBatch", "CLIPTextEncode", "WanImageToVideo", "WanFirstLastFrameToVideo", "KSamplerAdvanced", "VAEDecode",
             "LoadImage", "UNETLoader", "ModelSamplingSD3", "CLIPLoader", "VAELoader", "CreateVideo", "SaveVideo", "LoraLoaderModelOnly"}
    r.append(check("chain: only nodes that ship with ComfyUI are used (no add-on)", {n["class_type"] for n in g.values()} <= known))

    # ---- progress
    at = [wan.chain_progress(n, 1, 2, 3) for n in ("h", "l", "h1", "l1", "h2", "l2")]
    r.append(check("chain: progress rises through the parts and names the part",
                   [a[0] for a in at] == sorted(a[0] for a in at) and at[0][1:] == (1, "Motion") and at[5][1:] == (3, "Detail") and 0 < at[0][0] < at[5][0] < 1))
    r.append(check("chain: a node that is not a sampler reports nothing", wan.chain_progress("dec1", 1, 2, 3) is None and wan.chain_progress("high", 1, 2, 3) is None))

    # ---- the estimate
    one = estimates.guess("video", dict(CLIP))
    three = estimates.guess("video", dict(CLIP, beats=[{"prompt": "a"}, {"prompt": "b"}]))
    load = models.MODELS["dasiwa"]["takes"]["load"]
    r.append(check("chain: three parts are expected to take three clips' work and one load", abs((three - load) - 3 * (one - load)) < 1e-6, f"{one} {three}"))
    done = {"type": "video", "status": "done", "started": 1000, "finished": 1000 + 2 * one, "params": dict(CLIP)}
    r.append(check("chain: what finished clips took scales a chained one the same way",
                   abs(estimates.expected_seconds({"type": "video", "params": dict(CLIP, beats=[{"prompt": "a"}])}, [done]) - 2 * one * 2) < 1e-6))

    # ---- the stand-in makes a clip as long as every part
    job = {"id": "chaintest", "type": "video", "params": dict(CLIP, prompt="one", image=str(picture), beats=beats)}
    from studio import jobs as J
    J.jobs[job["id"]] = job
    made = standins.run_video(job)
    secs = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(VIDEO_DIR / made["file"])],
                                capture_output=True, text=True).stdout or 0)
    r.append(check("chain: in test mode the clip runs for every part, and the beats are recorded", 14 <= secs <= 16
                   and J.jobs[job["id"]]["runner_inputs"]["video"]["beats"] == beats, str(secs)))
    return r


if __name__ == "__main__":
    checks.main(run)
