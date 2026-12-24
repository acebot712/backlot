"""Tests for the Models (studio/models.py): what each can do, what is on this Mac, what a Job loads and which requests
are refused. Runs in this Python with a made-up answer to "what is installed": no server, no model files, no settings.

Run on its own: uv run python models_test.py
"""
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402
HAD_SETTINGS = "studio.settings" in sys.modules  # true when the smoke test runs these checks after its own imports
from studio import models  # noqa: E402
PURE = HAD_SETTINGS or "studio.settings" not in sys.modules
import model_files  # noqa: E402
from studio.errors import Refused  # noqa: E402
from studio.looks import STYLES  # noqa: E402
from studio.presets import VIDEO_SIZES  # noqa: E402

IMAGE = {"prompt": "a fox", "size": "1:1", "quality": "fast"}
VIDEO = {"prompt": "a fox runs", "size": "16:9", "res": "720p", "quality": "draft", "fps": 24, "seconds": 4}


def refusal(kind, params):
    """The sentence a request is refused with, or None when it may run."""
    try:
        models.admit(kind, params)
    except Refused as e:
        return e.detail if e.status == 400 else f"status {e.status}"
    return None


def run():
    r = []
    r.append(check("models: the module loads without settings.py, so no config is read and no folder is made",
                   PURE))

    models.use(None)
    try:
        models.here("flux")
        asked = False
    except RuntimeError:
        asked = True
    r.append(check("models: asking what is installed before anything says so is an error, not a guess", asked))

    # ---- every record is whole and agrees with the tables it names
    image_keys = {"refs", "elements", "looks", "qualities"}
    video_keys = {"start", "end", "look", "sound", "sizes", "max_seconds", "fps"}
    whole = {k: m for k, m in models.MODELS.items()
             if not ({"name", "kind", "about", "can", "guide"} <= set(m) and m["about"] and m["kind"] in ("image", "video")
                     and (image_keys if m["kind"] == "image" else video_keys) <= set(m["can"])
                     and m["guide"]["how"] and m["guide"]["examples"])}
    r.append(check("models: every Model has a name, a kind, a line about it, everything it can do and a guide", not whole, str(list(whole))))
    looks = [l for m in models.MODELS.values() if m["kind"] == "image" for l in (m["can"]["looks"] or []) if l not in STYLES]
    sizes = [s for m in models.MODELS.values() if m["kind"] == "video" for s in m["can"]["sizes"] if s not in VIDEO_SIZES]
    r.append(check("models: every Look and size a Model lists is one the studio has", not looks and not sizes, str(looks + sizes)))
    r.append(check("models: the default of each kind is a Model of that kind",
                   all(models.MODELS[models.DEFAULT[k]]["kind"] == k for k in ("image", "video"))))

    asked = []
    for kind, model in (("image", "ltx"), ("video", "dalle")):
        try:
            models.can(kind, model)
            asked.append(None)
        except Refused as e:
            asked.append(e.detail)
    r.append(check("models: asking by kind gives that kind's Models, the default when none is named, and refuses any other id",
                   list(models.names("image")) == ["flux", "noobai", "realvis", "wai", "obsession", "fineporn"] and list(models.names("video")) == ["ltx", "wan", "wan5b", "dasiwa", "h3"]
                   and models.can("image") is models.MODELS["flux"]["can"] and models.can("video", "wan")["fps"] == [16]
                   and models.known("video", "wan") and not models.known("image", "wan") and not models.known("image", None)
                   and asked == ["Unknown image model.", "Unknown video model."], str(asked)))
    r.append(check("models: every video Model names the runner that makes its clips",
                   {m["runner"] for m in models.MODELS.values() if m["kind"] == "video"} == {"ltx", "wan", "h3"}))

    # ---- what a Job loads, and what it holds in memory
    r.append(check("models: each kind of Job loads its Models in order (assembling loads none)",
                   [models.loads(k) for k in ("image", "video", "extend", "director", "plan", "enhance", "outline", "assemble")]
                   == [("flux",), ("ltx",), ("ltx",), ("flux", "ltx"), ("planner",), ("planner",), ("planner",), ()]))
    r.append(check("models: Best detail also loads FLUX Klein's base model, and another Model loads only itself",
                   models.loads("image", {"quality": "max"}) == ("flux", "flux_base")
                   and models.loads("image", {"model": "noobai", "quality": "max"}) == ("noobai",)
                   and models.loads("video", {"model": "wan"}) == ("wan",) and models.loads("video", {"model": None}) == ("ltx",)))
    job = lambda kind, **p: {"type": kind, "params": p}
    r.append(check("models: the queue's name for what a Job holds in memory",
                   [models.engine(j) for j in (job("image"), job("image", quality="max"), job("image", model="noobai"), job("video"),
                                               job("video", model="wan"), job("extend"), job("plan"), job("outline"), job("director"),
                                               job("assemble"))]
                   == ["image:flux:fast", "image:flux:max", "image:noobai:fast", "video:ltx", "video:wan", "video:ltx", "llm", "llm",
                       None, None]))

    # ---- what is here
    models.use(models.only())
    r.append(check("models: with nothing installed, each kind of Job names the first Model it lacks",
                   [models.missing(k) for k in ("image", "video", "extend", "director", "plan", "assemble")]
                   == ["flux", "ltx", "ltx", "flux", "planner", None]))
    st = models.status()
    r.append(check("models: with nothing installed, the page is told no mode can run, each with its sentence",
                   (st["image"], st["video"], st["director"], st["best_detail"]) == (False, False, False, False)
                   and st["messages"]["image"] == models.message("flux") and st["messages"]["director"] == models.message("flux")))
    msgs = {k: models.message(k) for k in ("flux", "flux_base", "ltx", "planner", "noobai", "wan")}
    r.append(check("models: the missing sentence is plain and gives the setup command for what setup installs",
                   all("is not installed on this Mac" in m for m in msgs.values()) and msgs["flux"].endswith("bin/backlot setup")
                   and msgs["ltx"].endswith("setup --profile full") and "Choose Quick or Draft" in msgs["flux_base"]
                   and msgs["noobai"] == "NoobAI-XL is not installed on this Mac.", str(msgs)))

    models.use(models.only("flux"))
    st = models.status()
    offer = models.offer()
    by_id = {m["id"]: m for m in offer["image_models"] + offer["video_models"]}
    r.append(check("models: an images install can make images; video and Director say what they lack",
                   st["image"] is True and st["video"] is False and st["director"] is False
                   and st["messages"]["image"] is None and st["messages"]["director"] == models.message("ltx")))
    r.append(check("models: the offer lists every Model with whether it is here, and the default of each kind",
                   [m["id"] for m in offer["image_models"]] == ["flux", "noobai", "realvis", "wai", "obsession", "fineporn"]
                   and [m["id"] for m in offer["video_models"]] == ["ltx", "wan", "wan5b", "dasiwa", "h3"]
                   and [k for k, m in by_id.items() if m["installed"]] == ["flux"] and offer["default"] == {"image": "flux", "video": "ltx"}))
    r.append(check("models: FLUX Klein offers Best detail only while its base model is here; the record is not changed",
                   by_id["flux"]["can"]["qualities"] == ["draft", "fast"] and models.MODELS["flux"]["can"]["qualities"] == ["draft", "fast", "max"]
                   and by_id["noobai"]["can"]["qualities"] == ["draft", "fast", "max"]))
    r.append(check("models: a Best detail picture is made at Quick where the base model is not here; other qualities and Models keep theirs",
                   [models.offered_quality("flux", q) for q in ("max", "fast", "draft")] == ["fast", "fast", "draft"]
                   and models.offered_quality("noobai", "max") == "max"))
    models.use(models.only("flux", "flux_base"))
    r.append(check("models: with the base model here, a Best detail picture stays Best detail",
                   models.offered_quality("flux", "max") == "max"))
    r.append(check("models: with the base model here, FLUX Klein offers Best detail",
                   models.can_here("flux")["qualities"] == ["draft", "fast", "max"]))

    # ---- the files on disk
    with tempfile.TemporaryDirectory() as tmp:
        store, ltx, planner = Path(tmp) / "models", Path(tmp) / "ltx", Path(tmp) / "planner"
        models.use(models.on_disk(store, ltx, planner))
        keys = list(models.MODELS) + ["flux_base", "planner"]
        here = lambda: [k for k in keys if models.here(k)]
        put = lambda kind, name, folder=None: ((store / (folder or kind)).mkdir(parents=True, exist_ok=True),
                                                (store / (folder or kind) / name).write_bytes(b"x"))
        empty = here()
        for kind, name in model_files.FILES["flux"]:
            put(kind, name)
        images_only, status = here(), models.status()
        (ltx).mkdir(), (ltx / "model.safetensors").write_bytes(b"x"), (planner).mkdir(), (planner / "config.json").write_bytes(b"{}")
        full = here()
        r.append(check("models: the model folders say what is installed: nothing, an images install, a full install (never the base model)",
                       empty == [] and images_only == ["flux"] and full == ["flux", "ltx", "planner"]
                       and status["image"] is True and status["video"] is False, f"{empty} {images_only} {full}"))
        put("diffusion_models", model_files.FINEPORN_UNET)
        shares_encoder = models.here("fineporn")  # FLUX Klein's text encoder is here, the shared VAE is not
        put("vae", model_files.QWEN_IMAGE_VAE)
        r.append(check("models: a Model that shares files with another is here only when every one of its own files is",
                       shares_encoder is False and models.here("fineporn") is True and models.here("obsession") is False))
        for kind, name in model_files.FILES["wan"][:-1]:
            put(kind, name)
        most = models.here("wan")
        put(*model_files.FILES["wan"][-1])
        put("diffusion_models", model_files.FLUX_BASE_UNET, folder="unet")  # ComfyUI's older folder name for the same kind
        r.append(check("models: every file of a Model must be there, in any of ComfyUI's folders for its kind",
                       most is False and models.here("wan") is True and models.here("flux_base") is True))
        (ltx / "model.safetensors").unlink()
        r.append(check("models: an empty folder is not LTX-2.5, an id the studio does not have is not here, and a planner pointed elsewhere is",
                       models.here("ltx") is False and models.here("anima") is False
                       and models.on_disk(store, ltx, Path(tmp) / "none", planner_elsewhere=True)("planner") is True
                       and models.on_disk(store, ltx, Path(tmp) / "none")("planner") is False))
    listed = {k: m["files"] for k, m in models.MODELS.items()}
    r.append(check("models: every Model but LTX-2.5 (a folder) names the files that make it installed",
                   [k for k, f in listed.items() if not f] == ["ltx"] and listed["wan"] == model_files.FILES["wan"]))

    # ---- which requests may run
    models.use(models.everything)
    p, changes = models.admit("image", IMAGE)
    r.append(check("models: a request that can run comes back as it will run, with nothing changed, as a copy",
                   p == IMAGE and p is not IMAGE and changes == [] and refusal("video", VIDEO) is None))
    r.append(check("models: a Model the studio does not have, or one of the other kind, is refused",
                   refusal("image", dict(IMAGE, model="dalle")) == "Unknown image model."
                   and refusal("image", dict(IMAGE, model="ltx")) == "Unknown image model."
                   and refusal("video", dict(VIDEO, model="flux")) == "Unknown video model."))
    text_only = [refusal("image", dict(IMAGE, model="noobai", **extra)) for extra in ({"refs": ["a.png"]}, {"size": "ref"}, {"edit_of": "x"})]
    r.append(check("models: a text-only Model refuses reference images, matching a reference's size, and Edits",
                   all(t and "makes images from text only" in t for t in text_only) and refusal("image", dict(IMAGE, model="noobai")) is None,
                   str(text_only)))
    r.append(check("models: a Model refuses a Look it cannot draw and names the ones it can; Auto and unknown names ask for nothing",
                   "draws anime only" in (refusal("image", dict(IMAGE, model="noobai", style="watercolor")) or "")
                   and "photo, cinematic" in (refusal("image", dict(IMAGE, model="realvis", style="shoujo")) or "")
                   and refusal("image", dict(IMAGE, model="noobai", style="shoujo")) is None
                   and refusal("image", dict(IMAGE, model="noobai", style="auto")) is None
                   and refusal("image", dict(IMAGE, model="noobai", style="not-a-look")) is None
                   and refusal("image", dict(IMAGE, style="watercolor")) is None))
    word = lambda prompt: models.refused_word(prompt)
    adults = [k for k, m in models.MODELS.items() if m.get("adults_only")]
    # a request for an adults-only Model of either kind, with the start frame a video Model of that kind needs
    ask = lambda k, prompt: (models.MODELS[k]["kind"], dict(IMAGE, model=k, prompt=prompt) if models.MODELS[k]["kind"] == "image"
                             else dict(VIDEO, model=k, prompt=prompt, seconds="2", res=models.MODELS[k]["can"]["sizes"][0],  # a size it makes
                                       **({"image": "start.png"} if models.MODELS[k]["can"]["start"] else {})))
    r.append(check("models: an adults-only Model is never given a prompt that names a child, and says which word; other Models are not asked",
                   adults == ["obsession", "fineporn", "dasiwa", "h3"]
                   and all("adult characters only" in (refusal(*ask(k, "1girl, child, park")) or "")
                           and '"child"' in refusal(*ask(k, "1girl, child, park")) for k in adults)
                   and all(refusal(*ask(k, "1woman, park")) is None for k in adults)
                   and refusal("image", dict(IMAGE, model="noobai", prompt="1girl, child, park")) is None
                   and refusal("video", dict(VIDEO, model="wan", prompt="a child waves", image="start.png", seconds="2", res="480p")) is None
                   and word("1woman, childhood friend, baby blue dress") is None and word("Little Girl, park") == "little girl"
                   and word("a KID.") == "kid" and word("") is None))
    shot = dict(VIDEO, model="dasiwa", image="start.png", end_image="end.png", seconds="4", res="320p")
    r.append(check("models: a Film's Shot on an adults-only video Model gets the word rule, its frames and its own frame rate like any clip",
                   "adult characters only" in (refusal("video", dict(shot, prompt="the child waves")) or "")
                   and refusal("video", dict(shot, prompt="she waves")) is None
                   and models.admit("video", dict(shot, prompt="she waves", fps=24))[0]["fps"] == 16
                   and "does not take a start frame" in (refusal("video", dict(shot, model="h3", prompt="she waves", end_image=None)) or "")))
    r.append(check("models: a Model is offered only the sizes it can finish: Wan 2.2 DaSiWa makes the Draft size and refuses the rest",
                   models.MODELS["dasiwa"]["can"]["sizes"] == ["320p"]
                   and refusal("video", dict(shot, prompt="she waves", res="480p")) == "Wan 2.2 DaSiWa makes clips of up to 5 seconds, at 320p."
                   and refusal("video", dict(shot, prompt="she waves", res="720p")) == "Wan 2.2 DaSiWa makes clips of up to 5 seconds, at 320p."))
    r.append(check("models: FLUX Klein takes 10 reference images and no more",
                   refusal("image", dict(IMAGE, refs=["r.png"] * 10)) is None
                   and refusal("image", dict(IMAGE, refs=["r.png"] * 11)) == "Use at most 10 reference images."))
    frames = {"start required": refusal("video", dict(VIDEO, model="wan")),
              "end not taken": refusal("video", dict(VIDEO, model="wan5b", end_image="e.png")),
              "look not taken": refusal("video", dict(VIDEO, model="wan", image="s.png", look_image="l.png"))}
    r.append(check("models: a video Model refuses a missing start frame it needs, and an end frame or look reference it does not take",
                   "add a start frame" in (frames["start required"] or "") and "does not take an end frame" in (frames["end not taken"] or "")
                   and "does not take a look reference" in (frames["look not taken"] or "")
                   and refusal("video", dict(VIDEO, model="wan", image="s.png", end_image="e.png")) is None
                   and refusal("video", dict(VIDEO, model="wan5b")) is None
                   and refusal("video", dict(VIDEO, image="s.png", end_image="e.png", look_image="l.png")) is None, str(frames)))
    limit = "Wan 2.2 makes clips of up to 5 seconds, at 320p or 480p or 720p."
    r.append(check("models: a video Model refuses a size it does not make and a clip longer than its longest",
                   refusal("video", dict(VIDEO, model="wan", image="s.png", seconds=6)) == limit
                   and refusal("video", dict(VIDEO, model="wan", image="s.png", res="1080p")) == limit
                   and refusal("video", dict(VIDEO, model="wan", image="s.png", seconds=5, res="320p")) is None
                   and refusal("video", dict(VIDEO, res="320p")) == "LTX-2.5 makes clips of up to 20 seconds, at 480p or 720p or 1080p."
                   and refusal("video", dict(VIDEO, seconds="auto", res="1080p")) is None))
    models.use(models.everything)
    wan_p, wan_said = models.admit("video", dict(VIDEO, model="wan", image="s.png", fps=24))
    r.append(check("models: a Model with one frame rate stores that rate whatever is asked, and says nothing: the Creator never chose it",
                   wan_p["fps"] == 16 and wan_said == [] and models.admit("video", dict(VIDEO, model="wan5b", fps=30))[0]["fps"] == 24
                   and models.admit("video", dict(VIDEO, model="wan", image="s.png", fps=16))[0]["fps"] == 16))
    r.append(check("models: a Model with several frame rates keeps the one asked and refuses any other",
                   models.admit("video", dict(VIDEO, fps=30))[0]["fps"] == 30
                   and refusal("video", dict(VIDEO, fps=16)) == "Frame rate must be 24, 25 or 30."
                   and models.rates_said([16]) == "16" and models.rates_said([24, 30]) == "24 or 30"))
    # every Model accepts what its own record says it makes
    own = {}
    for k, m in models.MODELS.items():
        if m["kind"] == "video":
            base = dict(VIDEO, model=k, image="s.png" if m["can"]["start"] else None)
            own[k] = [refusal("video", dict(base, res=s, seconds=m["can"]["max_seconds"], fps=f)) for s in m["can"]["sizes"] for f in m["can"]["fps"]]
        else:
            own[k] = [refusal("image", dict(IMAGE, model=k, quality=q, style=l)) for q in m["can"]["qualities"] for l in (m["can"]["looks"] or STYLES)]
    r.append(check("models: every Model accepts every size, length, frame rate, quality and Look its own record lists",
                   all(x is None for v in own.values() for x in v), str({k: [x for x in v if x] for k, v in own.items() if any(v)})))

    models.use(models.only("flux", "ltx"))
    r.append(check("models: a request for a Model that is not here is refused with that Model's sentence",
                   refusal("image", dict(IMAGE, model="noobai")) == "NoobAI-XL is not installed on this Mac."
                   and refusal("video", dict(VIDEO, model="wan", image="s.png")) == "Wan 2.2 is not installed on this Mac."
                   and refusal("plan", {}) == models.message("planner") and refusal("outline", {}) == models.message("planner")
                   and refusal("image", IMAGE) is None and refusal("director", {}) is None and refusal("assemble", {}) is None))
    made, said = models.admit("image", dict(IMAGE, quality="max"))
    kept, quiet = models.admit("image", dict(IMAGE, quality="draft"))
    r.append(check("models: Best detail without the base model is made at Quick and says so, instead of being refused",
                   made["quality"] == "fast" and said == ["FLUX Klein cannot make Best detail on this Mac, so this one is made at Quick."]
                   and kept["quality"] == "draft" and quiet == [] and models.loads("image", made) == ("flux",)))
    start = lambda: refusal("video", dict(VIDEO, model="dasiwa"))
    models.use(models.only("flux", "ltx", "dasiwa", "h3"))
    some = [start(), refusal("video", dict(VIDEO, model="h3", end_image="e.png")), refusal("image", dict(IMAGE, model="wai", refs=["a.png"]))]
    models.use(models.only("dasiwa"))
    none = [start(), refusal("video", dict(VIDEO, model="wan5b", end_image="e.png"))]
    models.use(models.only("flux", "ltx"))
    r.append(check("models: a refusal suggests only other Models that are on this Mac and can do what was asked, and none when there is none",
                   some == ["Wan 2.2 DaSiWa animates a picture: add a start frame, or use LTX-2.5 or MiniMax H3 DaSiWa.",
                            "MiniMax H3 DaSiWa does not take an end frame. Remove it, or use LTX-2.5 or Wan 2.2 DaSiWa.",
                            "WAI-illustrious makes images from text only. Remove the reference images, or use FLUX Klein."]
                   and none == ["Wan 2.2 DaSiWa animates a picture: add a start frame.", "Wan 2.2 5B does not take an end frame. Remove it, or use Wan 2.2 DaSiWa."],
                   f"{some} {none}"))
    r.append(check("models: what a Model cannot do is said before whether it is installed",
                   "add a start frame" in (refusal("video", dict(VIDEO, model="wan")) or "")))

    # ---- what a stored Job was
    r.append(check("models: a stored Job says which Model made it; a Director Shot and an Extend are LTX-2.5's",
                   [models.facts(j)["model"] for j in (job("image"), job("image", model="realvis"), job("video", model="wan"),
                                                       job("director"), job("extend"), job("plan"), job("assemble"))]
                   == ["flux", "realvis", "wan", "ltx", "ltx", None, None] and models.facts(job("image"))["name"] == "FLUX Klein"))
    r.append(check("models: a clip from a Model with one frame rate was made at that rate, whatever the Job stored",
                   models.facts(job("video", model="wan", fps=24))["fps"] == 16 and models.facts(job("video", fps=30))["fps"] == 30
                   and models.facts(job("video"))["fps"] == 24 and models.facts(job("image"))["fps"] is None))
    gone = models.facts(job("video", model="retired", fps=25))
    r.append(check("models: a Job naming a Model the studio no longer has is still described, without a name",
                   gone == {"model": "retired", "name": None, "fps": 25}, str(gone)))
    return r


if __name__ == "__main__":
    checks.main(run)
