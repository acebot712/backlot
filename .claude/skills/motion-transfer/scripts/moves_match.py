"""Does a dance clip move as much, and as smoothly, as the video it follows? Run on every motion transfer before it is shown.
  tools/ComfyUI/.venv/bin/python .claude/skills/motion-transfer/scripts/moves_match.py CLIP [SOURCE] [--start SECONDS]
CLIP alone: stuck frames only (a frame that hardly differs from the one before); in a smoothed clip, different pictures a second
(the two dances the Creator approved show 27 and 28, never under 21). With SOURCE: also how far her hips,
waist and chest travel in a quarter second, as a share of the source dancer's, over the clip and in each 3 seconds.
Measured from body outlines, so approximate; hips under 85% look calmer than the source (the Creator's eye, 2026-12-30)."""
import argparse, os, subprocess, tempfile
import cv2, numpy as np
a = argparse.ArgumentParser(); a.add_argument("clip"); a.add_argument("source", nargs="?"); a.add_argument("--start", type=float, default=0); a = a.parse_args()
c, p, d = cv2.VideoCapture(a.clip), None, []
fps = c.get(cv2.CAP_PROP_FPS)
while True:
    ok, i = c.read()
    if not ok: break
    g = cv2.cvtColor(cv2.resize(i, (176, 320), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
    if p is not None: d.append(np.abs(g - p).mean())
    p = g
d = np.array(d)
if fps > 24:  # a smoothed clip holds its torn frames on purpose: what counts is how many different pictures each second shows
    near = np.array([np.median(d[max(0, i - 6):i + 7]) for i in range(len(d))]); same = d < .12 * np.maximum(near, np.median(d) / 2)
    each = [int((~same[i:i + round(fps)]).sum()) for i in range(0, max(1, len(d) - round(fps)), round(fps))]; run = longest = 0
    for x in same: run = run + 1 if x else 0; longest = max(longest, run)
    print("FAIL" if min(each) < 20 or (longest + 1) / fps > .13 else "ok  ", f"{(~same).sum() / len(d) * fps:.0f} different pictures a second, each second {each}, longest hold {(longest + 1) / fps * 1000:.0f} ms")
else:
    stuck = [i + 1 for i in range(len(d) - 1) if d[i] < .25 * np.median(d[max(0, i - 4):i + 5])]
    print(("FAIL" if len(stuck) > len(d) * .015 else "ok  "), f"{len(stuck)} stuck frames of {len(d) + 1} at {fps:g} a second", [round(s / fps, 1) for s in stuck])
if a.source:
    n = int(len(d) / fps * 16)
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["swiftc", "-O", os.path.splitext(os.path.abspath(__file__))[0] + ".swift", "-o", t + "/seg"], check=True, stderr=subprocess.DEVNULL)
        ps = []
        for k, f, s in ((0, a.source, a.start), (1, a.clip, 0)):
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(s), "-i", f, "-an", "-vf", "fps=16,scale=704:1280:force_original_aspect_ratio=increase,crop=704:1280,tpad=stop_mode=clone:stop_duration=1", "-c:v", "libx264", "-crf", "14", f"{t}/{k}.mp4"], check=True)
            ps.append(subprocess.Popen([t + "/seg", f"{t}/{k}.mp4", f"{t}/{k}.raw", str(n)], stdout=subprocess.PIPE, text=True))
        M = []
        for k, q in enumerate(ps):
            w, h = map(int, q.communicate()[0].split()); M.append(np.fromfile(f"{t}/{k}.raw", np.uint8).reshape(n, h, w) > 127)
    def mid(m, y0, y1):
        out = []
        for x in m:
            r = []
            for y in range(int(y0 * x.shape[0]), int(y1 * x.shape[0]), 3):
                e = np.flatnonzero(np.diff(np.r_[0, x[y].astype(np.int8), 0]))
                if len(e) > 1 and (e[1::2] - e[::2]).max() > x.shape[1] * .1: k = (e[1::2] - e[::2]).argmax(); r.append((e[2 * k] + e[2 * k + 1]) / 2 / x.shape[1])
            out.append(np.median(r) if len(r) > 4 else np.nan)
        return np.array(out)
    tr = lambda v, s, e: np.nanmean(np.abs(v[s:e][4:] - v[s:e][:-4]))
    for name, b in (("hips", (.82, .95)), ("waist", (.62, .70)), ("chest", (.42, .52))):
        S, C = (mid(m, *b) for m in M); all_ = 100 * tr(C, 0, n) / tr(S, 0, n)
        print("FAIL" if name == "hips" and all_ < 85 else "ok  ", f"{name}: {all_:.0f}% of the source's travel |", "each 3 s:", *(f"{100 * tr(C, s, s + 48) / tr(S, s, s + 48):.0f}%" for s in range(0, n - 16, 48)))
