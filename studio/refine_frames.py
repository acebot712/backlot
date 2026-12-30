"""The frames of a refine Job (studio/refine.py), looked at and put in order. Run as a program with ComfyUI's own Python,
which has torch and numpy where Backlot's does not; it takes one JSON object on its command line and prints one.

  look    {"video"}: its size, frame rate, number of frames, and which frames are stuck
  cut     {"video", "clips": [{"file", "frames"}]}: each clip holds those frames of the video, nothing lost
  settle  {"video", "clips", "first", "last", "out"}: the smoothed frames in order, the torn ones replaced
  lay     {"files", "order", "out", "fps"}: the frames of the files, end to end, written in this order
"""
import json
import subprocess
import sys

import numpy as np

STUCK = 0.25  # a frame that changes by less than this share of what the frames around it do is stuck
TORN = 24.0  # how badly a new frame may match the real ones beside it (tears) before it is taken for torn
LOSSLESS = ["-c:v", "libx264", "-qp", "0", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
EXACT = ["-sws_flags", "accurate_rnd+full_chroma_int"]  # without it every reading of a video rounds it about 1% darker
FINE = ["-c:v", "libx264", "-crf", "12", "-preset", "fast", "-pix_fmt", "yuv420p"]


def facts(video):
    s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                                   "-of", "json", video], capture_output=True, text=True, check=True).stdout)["streams"][0]
    return s["width"], s["height"], s["r_frame_rate"]


def frames(video):
    """Every frame in turn."""
    w, h, _ = facts(video)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", video, "-an", "-fps_mode", "passthrough", *EXACT, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    while len(raw := p.stdout.read(w * h * 3)) == w * h * 3:
        yield np.frombuffer(raw, np.uint8).reshape(h, w, 3)
    p.wait()


class Clip:
    """A video being written, a frame at a time; its size is the first frame's."""

    def __init__(self, file, fps, how):
        self.file, self.fps, self.how, self.p = file, fps, how, None

    def add(self, frame):
        if self.p is None:
            h, w = frame.shape[:2]
            self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(self.fps),
                                       "-i", "-", "-an", *self.how, self.file], stdin=subprocess.PIPE)
        self.p.stdin.write(frame.tobytes())

    def close(self):
        self.p.stdin.close()
        if self.p.wait():
            raise RuntimeError("ffmpeg could not write the frames")


def look(video):
    w, h, fps = facts(video)
    was, moved = None, []
    for f in frames(video):
        small = f[::4, ::4].astype(np.int16)
        if was is not None:
            moved.append(float(np.abs(small - was).mean()))
        was = small
    n = len(moved) + 1
    stuck = [i + 1 for i in range(n - 2) if moved[i] < STUCK * np.median(moved[max(0, i - 4):i + 5])]
    return {"width": w, "height": h, "fps": fps, "frames": n, "stuck": stuck}


def cut(video, clips):
    fps = facts(video)[2]
    want = {}
    for c in clips:
        for i in c["frames"]:
            want.setdefault(i, []).append(c["file"])
    out = {c["file"]: Clip(c["file"], fps, LOSSLESS) for c in clips}
    for i, f in enumerate(frames(video)):
        for file in want.get(i, ()):
            out[file].add(f)
    for c in out.values():
        c.close()
    return {}


def tears(a, new, b, reach=14, block=8):
    """How badly the worst part of a new frame matches the two real frames it lies between, wherever in them that part
    may have come from. A frame drawn well is made of pieces of its neighbours; a torn one has pieces found in neither.
    Measured on one fast dance (2026-12-30): of 231 new frames 73 were marked torn by eye, 49 of them badly. At 24
    this found 46 of the 49 (63 of the 73), and took 19 of the 158 good ones for torn, which costs a frame held for 1/32
    second. One clip is all it was measured on, so the result still names every frame held."""
    import torch
    import torch.nn.functional as F
    dev = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    k = max(1, round(max(new.shape[:2]) / 320))
    h, w = new.shape[0] // k, new.shape[1] // k
    a, new, b = (F.interpolate(torch.from_numpy(x.copy()).to(dev).permute(2, 0, 1)[None].float(), (h, w), mode="area")[0] for x in (a, new, b))
    moving = F.avg_pool2d((a - b).abs().amax(0)[None, None], block, block // 2)[0, 0] > 6
    best = torch.full(moving.shape, 1e9, device=dev)
    shifts = [(y, x) for y in range(-reach, reach + 1) for x in range(-reach, reach + 1)]
    for real in (a, b):
        wide = F.pad(real[None], (reach,) * 4, mode="replicate")[0]
        for i in range(0, len(shifts), 120):
            moved = torch.stack([wide[:, reach + y:reach + y + h, reach + x:reach + x + w] for y, x in shifts[i:i + 120]])
            best = torch.minimum(best, F.avg_pool2d(((moved - new[None]) ** 2).mean(1, keepdim=True), block, block // 2)[:, 0].min(0).values)
    return float((best.sqrt() * moving).flatten().sort(descending=True).values[:60].mean())


def settle(video, clips, first, last, out):
    """The frames of the smooth clip from the video's frame first to its frame last, in slots: slot 2i is frame i and
    the slots between are new. A real frame is the video's own, not the copy that went through the model. A torn new
    frame gives way to the frame before it, and a torn redrawing of a stuck frame to the stuck frame itself. Written
    without the repeats; "order" says which frame of the file each slot shows."""
    real, new = {}, {}
    for i, f in enumerate(frames(video)):
        if first <= i <= last:
            real[i] = f
    whole = {i for c in clips for i in c["frames"]}  # the frames the model was given: a stuck one was not
    for c in clips:
        drawn = []
        for j, f in enumerate(frames(c["made"])):
            slot = c["slot"] + j
            if slot % 2 or slot // 2 not in whole:
                drawn.append(slot)
                new[slot] = f
        # the way through the model leaves its frames a shade darker, and one between two real frames would flicker
        off = [(real[s // 2].mean((0, 1)) + real[s // 2 + 1].mean((0, 1))) / 2 - new[s].mean((0, 1)) for s in drawn if s % 2 and s // 2 in real and s // 2 + 1 in real]
        shift = np.median(off, 0).astype(np.float32) if off else np.zeros(3, np.float32)
        for s in drawn if np.abs(shift).max() > 0.1 else ():
            new[s] = np.clip(new[s] + shift + 0.5, 0, 255).astype(np.uint8)
    writer, order, held, redrawn, n = Clip(out, facts(video)[2], LOSSLESS), [], [], [], 0
    for slot in range(2 * first, 2 * last + 1):
        f = real[slot // 2] if slot % 2 == 0 else None
        if slot in new:
            before = next(i for i in range((slot - 1) // 2, first - 1, -1) if i in whole)
            after = next(i for i in range(slot // 2 + 1, last + 1) if i in whole)
            if tears(real[before], new[slot], real[after]) <= TORN:
                f = new[slot]
                if slot % 2 == 0:
                    redrawn.append(slot)
            else:
                held.append(slot)
        if f is None:
            order.append(order[-1])
        else:
            writer.add(f)
            order.append(n)
            n += 1
    writer.close()
    return {"order": order, "held": held, "redrawn": redrawn, "frames": n}


def lay(files, order, out, fps):
    writer, kept, n, src = Clip(out, fps, FINE), {}, -1, (f for file in files for f in frames(file))
    for want in order:
        while n < want:
            n += 1
            kept = {n: next(src)}
        if want not in kept:
            raise RuntimeError("the frames are out of order")
        writer.add(kept[want])
    writer.close()
    return {}


if __name__ == "__main__":
    print(json.dumps({"look": look, "cut": cut, "settle": settle, "lay": lay}[sys.argv[1]](**json.loads(sys.argv[2]))))
