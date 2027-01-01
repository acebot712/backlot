"""Finds jumps and frozen frames by measuring every frame against the one before. Single pictures hide both.

  join_check.py CLIP [--sheet OUT.jpg --at FRAME]      the sheet shows the 24 frames round FRAME

A jump is a frame that changes far more than the ones round it. A freeze is a frame that is the same as the one before while she moves on both sides.
Exit 1 when either is found. Needs opencv and numpy (ComfyUI's Python has both)."""
import argparse
import sys

import cv2
import numpy as np


def frames(path):
    c = cv2.VideoCapture(path)
    while True:
        ok, f = c.read()
        if not ok:
            return
        yield f


def main():
    a = argparse.ArgumentParser()
    a.add_argument("clip"); a.add_argument("--sheet"); a.add_argument("--at", type=int, default=0)
    a = a.parse_args()
    last, d, wall, show = None, [], [], []
    for n, f in enumerate(frames(a.clip)):
        h, w = f.shape[:2]
        g = cv2.cvtColor(cv2.resize(f, (270, round(270 * h / w)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
        if last is not None:
            x = np.abs(g - last); d.append(float(x.mean())); wall.append(float(np.median(x)))
        last = g
        if a.sheet and a.at - 12 <= n < a.at + 12:
            show.append(cv2.putText(cv2.resize(f, (240, round(240 * h / w))), str(n), (6, 28), 0, .9, (0, 0, 255), 2))
    d, wall, bad = np.array(d), np.array(wall), 0
    for i, v in enumerate(d):
        near = np.r_[d[max(0, i - 6):i], d[i + 1:i + 7]]
        if len(near) and v > 2.5 * max(np.median(near), 1) and v > 6:
            bad += 1; print(f"jump into frame {i + 1}: {v:.1f}, round it {np.median(near):.1f}" + (", the room changes too" if wall[i] > 2 else ""))
        if 0 < i < len(d) - 1 and v < .4 and min(max(d[max(0, i - 2):i]), max(d[i + 1:i + 3])) > 2:
            bad += 1; print(f"frozen at frame {i + 1}")
    if show:
        show += [np.zeros_like(show[0])] * (24 - len(show)); cv2.imwrite(a.sheet, np.vstack([np.hstack(show[k:k + 8]) for k in (0, 8, 16)]))
    print(f"{len(d) + 1} frames, {bad} to look at"); return bad > 0


if __name__ == "__main__":
    sys.exit(main())
