"""Director shot planner: runs a local instruct LLM on the GPU through mlx-lm and prints one JSON plan.

Run inside the ltx-2-mlx environment (it has mlx-lm):
  cd ~/video-gen/ltx-2-mlx && uv run python ~/Projects/local-studio/planner.py < request.json
request.json: {"system": "...", "brief": "...", "seed": 1}
Prints a single line: {"plan": {...} or null, "raw": "...", "seconds": n}
"""
import json
import re
import sys
import time
from pathlib import Path

import os

# STUDIO_PLANNER_MODEL overrides the model, e.g. a tiny one for format tests.
MODEL = Path(os.environ.get("STUDIO_PLANNER_MODEL") or Path.home() / "video-gen" / "models" / "qwen3.5-9b-mlx-8bit")
KEYS = ["title", "camera_move", "start_frame", "final_frame", "motion", "why"]


def parse(text):
    """Lenient JSON parse: strip fences and thinking, take the outermost {...}."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        d = json.loads(text[a:b + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(d, dict) or not all(isinstance(d.get(k), str) and d[k].strip() for k in KEYS[:5]):
        return None
    return {k: str(d.get(k, "")).strip() for k in KEYS}


def main():
    req = json.load(sys.stdin)
    t = time.time()
    import mlx.core as mx
    from mlx_lm import generate, load
    from mlx_lm.sample_utils import make_sampler

    mx.random.seed(int(req.get("seed", 1)))
    model, tok = load(str(MODEL))
    msgs = [{"role": "system", "content": req["system"]}, {"role": "user", "content": req["brief"]}]
    try:
        prompt = tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False, enable_thinking=False)
    except TypeError:
        prompt = tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False)
    sampler = make_sampler(temp=0.7, top_p=0.9)
    plan, raw = None, ""
    for attempt in range(1 if req.get("raw") else 2):  # one retry if the reply is not valid JSON; raw text requests skip it
        raw = generate(model, tok, prompt=prompt, max_tokens=int(req.get("max_tokens", 2000)), sampler=sampler, verbose=False)
        plan = None if req.get("raw") else parse(raw)
        if plan or req.get("raw"):
            break
    print(json.dumps({"plan": plan, "raw": raw, "seconds": round(time.time() - t, 1)}))


if __name__ == "__main__":
    main()
