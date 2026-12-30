"""Every frame of a clip on numbered sheets, and how far the room itself moves: for a clip whose camera is meant to be still.

  every_frame.py CLIP.mp4 OUT_FOLDER [--still X0,Y0,X1,Y1 ...]

--still: parts of the picture the character never covers, as fractions of the width and height. Prints the most each one moves, in
pixels, and the frame where it happens. Under half a pixel is a still camera. Needs OpenCV (ComfyUI's Python has it)."""
import argparse
from pathlib import Path

import cv2
import numpy as np

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("clip")
ap.add_argument("out")
ap.add_argument("--still", nargs="*", default=[])
a = ap.parse_args()
cap, frames = cv2.VideoCapture(a.clip), []
while True:
    ok, f = cap.read()
    if not ok:
        break
    frames.append(f)
if not frames:
    raise SystemExit(f"no frames in {a.clip}")
h, w = frames[0].shape[:2]
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
for part in a.still:
    x0, y0, x1, y1 = (float(v) for v in part.split(","))
    box = (slice(int(y0 * h), int(y1 * h)), slice(int(x0 * w), int(x1 * w)))
    grey = [cv2.cvtColor(f[box], cv2.COLOR_BGR2GRAY).astype(np.float32) for f in frames]
    window = cv2.createHanningWindow(grey[0].shape[::-1], cv2.CV_32F)
    first = grey[len(grey) // 2]
    moved = [float(np.hypot(*cv2.phaseCorrelate(first, g, window)[0])) for g in grey]
    print(f"{part}: moves at most {max(moved):.2f} px, at frame {int(np.argmax(moved))}; 95 in 100 frames under {np.percentile(moved, 95):.2f}")
COLS, ROWS, W = 9, 6, 300
H = round(W * h / w)
for s in range(0, len(frames), COLS * ROWS):
    cells = [cv2.putText(cv2.resize(f, (W, H), interpolation=cv2.INTER_AREA), str(s + i), (4, 24), 0, .7, (0, 255, 255), 2)
             for i, f in enumerate(frames[s:s + COLS * ROWS])]
    cells += [np.zeros((H, W, 3), np.uint8)] * (-len(cells) % COLS)
    name = out / f"frames-{s:04d}.png"
    cv2.imwrite(str(name), np.vstack([np.hstack(cells[i:i + COLS]) for i in range(0, len(cells), COLS)]))
    print(name)
