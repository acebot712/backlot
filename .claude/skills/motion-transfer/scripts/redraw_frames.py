"""Draws chosen frames of a clip again and keeps every other frame as it is: a join that jumps, or frames that froze or tore.

  redraw_frames.py CLIP OUT.mp4 --frames 47-58,91 --words "..." --ref PICTURE [--url http://127.0.0.1:8191] [--seed 1]

Wan 2.2 Fun VACE, run straight on a ComfyUI that has its files (the rented machine; see "Redraw only the bad frames" in SKILL.md). The frames must fit in
one run of 81 with at least 9 good frames on both sides; the clip's start and end may have fewer. In a fast move give 5 to 7 frames in a row, not one.
OUT has no sound. Needs opencv, numpy and ffmpeg."""
import argparse
import json
import subprocess
import tempfile
import time
import urllib.request as u
import uuid
from pathlib import Path

import cv2
import numpy as np

NO = "blurry, deformed hands, deformed feet, extra legs, extra feet, missing feet, text, watermark, camera movement"


def read(path):
    c, o = cv2.VideoCapture(str(path)), []
    while True:
        ok, f = c.read()
        if not ok:
            return o, c.get(cv2.CAP_PROP_FPS)
        o.append(f)


def write(path, fs, fps, crf, pix="yuv420p"):
    h, w = fs[0].shape[:2]
    e = subprocess.Popen(f"ffmpeg -v error -y -f rawvideo -pix_fmt bgr24 -s {w}x{h} -r {fps} -i - -vf scale=out_color_matrix=bt709:out_range=tv -colorspace bt709 "
                         f"-color_primaries bt709 -color_trc bt709 -c:v libx264 -crf {crf} -pix_fmt {pix}".split() + [str(path)], stdin=subprocess.PIPE)
    for f in fs:
        e.stdin.write(f.tobytes())
    e.stdin.close()
    if e.wait():
        raise SystemExit("ffmpeg failed")


def chosen(text):
    return sorted({i for p in text.split(",") for i in range(int(p.split("-")[0]), int(p.split("-")[-1]) + 1)})


def window(bad, n):
    """First frame and length: 4k+1 frames, 81 at most, as much good picture on both sides as fits."""
    a, b = max(0, bad[0] - 16), min(n, bad[-1] + 17)
    if b - a > 81:
        a, b = max(0, bad[0] - 9), min(n, bad[-1] + 10)
    size = (b - a - 1) // 4 * 4 + 1
    if size > 81 or a + size <= bad[-1] + 1 < n:
        raise SystemExit("these frames do not fit in one run of 81: do them in two goes")
    return a, size


def upload(url, path):
    b, p = uuid.uuid4().hex, Path(path)
    body = (f'--{b}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n--{b}\r\nContent-Disposition: form-data; name="image"; '
            f'filename="redraw_{uuid.uuid4().hex[:8]}{p.suffix}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode() + p.read_bytes() + f"\r\n--{b}--\r\n".encode()
    return json.load(u.urlopen(u.Request(url + "/upload/image", body, {"content-type": "multipart/form-data; boundary=" + b}), timeout=120))["name"]


def graph(ref, ctl, mask, words, seed, w, h, n):
    def N(c, **i):
        return {"class_type": c, "inputs": i}
    g = {}
    for k, e in (("h", "high"), ("l", "low")):
        g["u" + k] = N("UNETLoader", unet_name=f"wan2.2_fun_vace_{e}_noise_14B_fp8_scaled.safetensors", weight_dtype="default")
        g["a" + k] = N("LoraLoaderModelOnly", model=["u" + k, 0], lora_name=f"wan2.2_t2v_lightx2v_4steps_lora_v1.1_{e}_noise.safetensors", strength_model=1.0)
        g["s" + k] = N("ModelSamplingSD3", model=["a" + k, 0], shift=5.0)
    same = dict(positive=["c2v", 0], negative=["c2v", 1], noise_seed=seed, steps=4, cfg=1.0, sampler_name="euler", scheduler="simple")
    g.update({
        "clip": N("CLIPLoader", clip_name="umt5_xxl_fp8_e4m3fn_scaled.safetensors", type="wan", device="default"), "vae": N("VAELoader", vae_name="wan_2.1_vae.safetensors"),
        "pos": N("CLIPTextEncode", clip=["clip", 0], text=words), "neg": N("CLIPTextEncode", clip=["clip", 0], text=NO),
        "ref0": N("LoadImage", image=ref), "ref": N("ImageScale", image=["ref0", 0], upscale_method="lanczos", width=w, height=h, crop="center"),
        "cv": N("LoadVideo", file=ctl), "c": N("GetVideoComponents", video=["cv", 0]), "mv": N("LoadVideo", file=mask), "m": N("GetVideoComponents", video=["mv", 0]),
        "mm": N("ImageToMask", image=["m", 0], channel="red"),
        "c2v": N("WanVaceToVideo", positive=["pos", 0], negative=["neg", 0], vae=["vae", 0], width=w, height=h, length=n, batch_size=1, strength=1.0,
                 control_video=["c", 0], control_masks=["mm", 0], reference_image=["ref", 0]),
        "h": N("KSamplerAdvanced", model=["sh", 0], latent_image=["c2v", 2], add_noise="enable", start_at_step=0, end_at_step=2, return_with_leftover_noise="enable", **same),
        "l": N("KSamplerAdvanced", model=["sl", 0], latent_image=["h", 0], add_noise="disable", start_at_step=2, end_at_step=10000, return_with_leftover_noise="disable", **same),
        "trim": N("TrimVideoLatent", samples=["l", 0], trim_amount=["c2v", 3]), "dec": N("VAEDecode", samples=["trim", 0], vae=["vae", 0]),
        "vid": N("CreateVideo", images=["dec", 0], fps=16.0),
        "save": {"class_type": "SaveVideo", "inputs": {"video": ["vid", 0], "filename_prefix": "redraw/clip", "format": "mp4", "format.codec": "h264"}}})
    return g


def run(url, g, out):
    i = json.load(u.urlopen(u.Request(url + "/prompt", json.dumps({"prompt": g}).encode(), {"content-type": "application/json"}), timeout=60))["prompt_id"]
    for _ in range(600):
        h = json.load(u.urlopen(f"{url}/history/{i}", timeout=30)).get(i)
        if h:
            f = next((f for k in h["outputs"].get("save", {}).values() if isinstance(k, list) for f in k if isinstance(f, dict) and "filename" in f), None)
            if not f:
                raise SystemExit(f"nothing came back: {str(h.get('status'))[:600]}")
            out.write_bytes(u.urlopen(f"{url}/view?filename={f['filename']}&subfolder={f.get('subfolder', '')}&type={f.get('type', 'output')}", timeout=120).read())
            return
        time.sleep(3)
    raise SystemExit("no answer in 30 minutes")


def light(a, new, b, t):
    """The new frame with the light of its good neighbours: a frame drawn alone comes back 3 to 7% darker. Measured where nothing moves, carried smoothly over her."""
    h, w = new.shape[:2]; k = lambda x: cv2.resize(x, (w // 4, h // 4), interpolation=cv2.INTER_AREA).astype(np.float32)
    A, B, F = k(a), k(b), k(new); S = A * (1 - t) + B * t
    bare = lambda x: x - np.median(x, (0, 1))
    still = ((np.abs(A - B).max(2) < 4) & (np.abs(bare(F - S)).max(2) < 9)).astype(np.float32); still = cv2.erode(still, np.ones((5, 5)))[..., None]
    if still.mean() < .1:
        return new
    wide = lambda x: cv2.GaussianBlur(x, (0, 0), 40) + 1e-3 * x.mean((0, 1))
    g = np.clip(wide(S * still) / np.maximum(wide(F * still), 1e-3), .8, 1.25)
    return np.uint8(np.clip(new * cv2.resize(g, (w, h)) + .5, 0, 255))


def settle(a, new, b, t):
    """A redrawn frame made to sit between its good neighbours: what stands still is theirs, so the room does not shimmer, and she is as sharp as they are."""
    f = light(a, new, b, t).astype(np.float32); soft = cv2.GaussianBlur(f, (0, 0), 1.2)
    still = cv2.addWeighted(a, 1 - t, b, t, 0).astype(np.float32)
    gap = np.maximum(cv2.GaussianBlur(np.abs(a.astype(np.float32) - b).max(2), (0, 0), 4), cv2.GaussianBlur(np.abs(f - still).max(2), (0, 0), 4))
    m = cv2.GaussianBlur(cv2.dilate((gap > 6).astype(np.float32), np.ones((25, 25))), (0, 0), 8)[..., None]
    where = m[..., 0] > .9
    if where.sum() > 1000:
        fine = lambda x: float((x - cv2.GaussianBlur(x, (0, 0), 1.2))[where].std())
        want = (fine(a.astype(np.float32)) * (1 - t) + fine(b.astype(np.float32)) * t) / max(fine(f), 1e-3); f = soft + (f - soft) * float(np.clip(want, .6, 1.5))
    return np.uint8(np.clip(f * m + still * (1 - m) + .5, 0, 255))


def fit(X, R, bad, first):
    """The redrawn frames at the clip's size, with the light of the good frames either side."""
    h, w = X[0].shape[:2]
    low = lambda d: cv2.GaussianBlur(cv2.resize(d, (w // 4, h // 4), interpolation=cv2.INTER_AREA), (0, 0), 12)
    up = lambda i: cv2.resize(R[i - first], (w, h), interpolation=cv2.INTER_LANCZOS4)
    good = [i for i in range(first, first + len(R)) if i not in bad]
    off = lambda i: low(X[i].astype(np.float32) - up(i))
    for i in bad:
        a, b = max((j for j in good if j < i), default=None), min((j for j in good if j > i), default=None)
        d = off(b) if a is None else off(a) if b is None else off(a) * ((b - i) / (b - a)) + off(b) * ((i - a) / (b - a))
        y = np.uint8(np.clip(up(i) + cv2.resize(d, (w, h)) + .5, 0, 255))
        yield i, y if a is None or b is None else settle(X[a], y, X[b], (i - a) / (b - a))


def main():
    a = argparse.ArgumentParser()
    a.add_argument("clip"); a.add_argument("out"); a.add_argument("--frames", required=True); a.add_argument("--words", required=True); a.add_argument("--ref", required=True)
    a.add_argument("--url", default="http://127.0.0.1:8191"); a.add_argument("--seed", type=int, default=1)
    a = a.parse_args()
    X, fps = read(a.clip); bad = chosen(a.frames); first, n = window(bad, len(X)); h, w = X[0].shape[:2]
    k = 1280 / max(h, w); W, H = (round(v * k / 16 - 1e-6) * 16 for v in (w, h)); W, H = (704, 1280) if (W, H) == (720, 1280) else (W, H)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t); S = [cv2.resize(f, (W, H), interpolation=cv2.INTER_AREA) for f in X[first:first + n]]; held = [first + i in bad for i in range(n)]
        write(t / "ctl.mp4", [np.full((H, W, 3), 127, np.uint8) if o else s for s, o in zip(S, held)], 16, 4, "yuv444p")
        write(t / "mask.mp4", [np.full((H, W, 3), 255 if o else 0, np.uint8) for o in held], 16, 4, "yuv444p")
        run(a.url, graph(upload(a.url, a.ref), upload(a.url, t / "ctl.mp4"), upload(a.url, t / "mask.mp4"), a.words, a.seed, W, H, n), t / "new.mp4")
        R, _ = read(t / "new.mp4")
    if len(R) != n:
        raise SystemExit(f"asked for {n} frames, got {len(R)}")
    for i, f in list(fit(X, R, bad, first)):
        X[i] = f
    write(a.out, X, round(fps, 3), 10); print(f"{len(bad)} frames drawn again, {len(X) - len(bad)} kept; now run join_check.py on it")


if __name__ == "__main__":
    main()
