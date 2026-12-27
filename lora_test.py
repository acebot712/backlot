"""Tests of the one LoRA a picture request may name (studio/lora.py): what is taken and what is refused, on both ways
in, and where it sits in FinePorn's graph. Test mode in this Python (a state folder of its own): nothing is drawn.

Run on its own: uv run python lora_test.py
"""
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import checks  # noqa: E402
from checks import check  # noqa: E402

checks.own_state()  # before anything from studio is imported
from studio import flux, generations, lora, models, submit  # noqa: E402
from studio import runners  # noqa: E402,F401 (says which Models are here: in test mode, all of them)
from studio.errors import Refused  # noqa: E402
from studio.settings import CFG  # noqa: E402

ASK = {"prompt": "mira, a woman in a red coat on a pier", "model": "fineporn", "size": "1:1", "quality": "draft"}


def refusal(do):
    try:
        do()
    except Refused as e:
        return str(e.detail)
    return ""


def run():
    results = []
    folder = Path(CFG["models"]) / "loras"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "mira.safetensors").write_bytes(b"a lora")

    plain = submit.submit("image", dict(ASK, lora="", lora_strength=None))[0]
    results.append(check("lora: a request that names none runs as it always did, and its Job says nothing of one",
                         "lora" not in plain["params"] and "lora_strength" not in plain["params"]
                         and "lora" not in flux.image_graph(plain["params"], 1), str(plain["params"])))

    job = submit.submit("image", dict(ASK, lora="mira.safetensors"))[0]
    g = flux.image_graph(job["params"], 1)
    results.append(check("lora: FinePorn takes one by its file name on a picture from text, at full strength unless told",
                         job["params"]["lora"] == "mira.safetensors" and job["params"]["lora_strength"] == 1.0
                         and g["lora"] == {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["101", 0], "lora_name": "mira.safetensors", "strength_model": 1.0}}
                         and g["107"]["inputs"]["model"] == ["lora", 0], str(g.get("lora"))))
    own = generations.make("image", dict(ASK, lora="mira.safetensors", lora_strength=0.6, refs=[], edit_of=None))[0]
    results.append(check("lora: Backlot's own way in takes it too, with the strength asked for",
                         own["params"]["lora"] == "mira.safetensors" and own["params"]["lora_strength"] == 0.6
                         and flux.image_graph(own["params"], 1)["lora"]["inputs"]["strength_model"] == 0.6, str(own["params"])))
    results.append(check("lora: the words are still held to the adults-only rule, whatever is loaded",
                         "adult characters only" in refusal(lambda: submit.submit("image", dict(ASK, prompt="mira as a child", lora="mira.safetensors")))))

    results.append(check("lora: it is named by a file name, never a path",
                         all(refusal(lambda n=n: submit.submit("image", dict(ASK, lora=n))) == lora.HOW
                             for n in ("../mira.safetensors", "/tmp/mira.safetensors", "sub/mira.safetensors", ".mira.safetensors", "mira.ckpt"))))
    said = refusal(lambda: submit.submit("image", dict(ASK, lora="nobody.safetensors")))
    results.append(check("lora: a name that is not in the loras folder is refused by name", said == "There is no LoRA named nobody.safetensors in model storage's loras folder.", said))
    results.append(check("lora: strength is above 0 and at most 2",
                         all("strength is above 0 and at most 2" in refusal(lambda s=s: submit.submit("image", dict(ASK, lora="mira.safetensors", lora_strength=s))) for s in (0, -1, 2.5))
                         and submit.submit("image", dict(ASK, lora="mira.safetensors", lora_strength=2))[0]["params"]["lora_strength"] == 2.0))
    other = next(k for k, m in models.MODELS.items() if m["kind"] == "image" and k not in lora.takers())
    said = refusal(lambda: submit.submit("image", dict(ASK, model=other, lora="mira.safetensors")))
    results.append(check("lora: a Model that is not given one says so, and which is", "is not given a LoRA yet" in said and "FinePorn" in said, said))
    said = refusal(lambda: generations.make("image", dict(ASK, lora="mira.safetensors", over="x.png")))
    results.append(check("lora: for now it is for a picture made from text only", "made from text only" in said or "Remove the reference" in said, said))
    results.append(check("lora: the Models that take one are FinePorn alone", lora.takers() == ["fineporn"], str(lora.takers())))
    (folder / models.KREA2_EDIT_LORA).write_bytes(b"backlot's own")
    (folder / "notes.txt").write_text("not a lora")
    results.append(check("lora: the ones that can be named are listed by file name, without the one Backlot loads for itself",
                         lora.names() == ["mira.safetensors"], str(lora.names())))
    return results


if __name__ == "__main__":
    checks.main(run)
