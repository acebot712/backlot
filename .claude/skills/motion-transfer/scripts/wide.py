"""Puts a character small in a wide place. She is drawn large first, so her face stays hers, then cut out and laid on the
same kind of place drawn empty.

  wide.py FIGURE.png PLACE.png OUT.png --her-horizon 0.31 --place-horizon 0.50 [--height 0.36] [--across 0.6]
          [--shadow left|right|none] [--tilt 2]

--her-horizon / --place-horizon: how far down each picture the horizon is, 0 top to 1 bottom. They set how high she stands,
so her size looks right. --height: her share of the picture. --tilt: degrees the phone was held crooked, up to 4.
Also writes OUT-near.png, a close look to check before use."""
import argparse, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
for n in ("her", "place", "out"): ap.add_argument(n)
ap.add_argument("--her-horizon", type=float, required=True)
ap.add_argument("--place-horizon", type=float, required=True)
ap.add_argument("--height", type=float, default=.36)
ap.add_argument("--across", type=float, default=.62)
ap.add_argument("--shadow", choices=["left", "right", "none"], default="none")
ap.add_argument("--tilt", type=float, default=0)
o = ap.parse_args()
if abs(o.tilt) > 4: sys.exit("--tilt is at most 4 degrees")
if not .2 <= o.height <= .7: sys.exit("--height is 0.2 to 0.7; smaller than that her face is too few pixels")

her, place = Image.open(o.her).convert("RGB"), Image.open(o.place).convert("RGB")
with tempfile.TemporaryDirectory() as d:
    subprocess.run([str(Path(__file__).with_name("cutout")), o.her, d + "/m.png"], check=True, stdout=subprocess.DEVNULL)
    mask = Image.open(d + "/m.png").convert("L").resize(her.size)
ys, xs = np.where(np.asarray(mask) > 128)
if not len(ys): sys.exit("no figure was found in " + o.her)
t, b, l, r = ys.min(), ys.max(), xs.min(), xs.max()
cut = (np.asarray(mask)[-6:] > 128).any(axis=0).sum() / (r - l)  # how much of her touches the bottom edge
if cut > .2: sys.exit("her feet are cut off in " + o.her + ": draw her again with ground below her shoes")
mask = mask.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(.8))
W, H = place.size
s = o.height * H / (b - t)
w, h = round((r - l) * s), round((b - t) * s)
fig, fm = (i.crop((l, t, r, b)).resize((w, h), Image.LANCZOS) for i in (her, mask))
y = round(o.place_horizon * H - (o.her_horizon * her.height - t) / (b - t) * h)
x = round(o.across * W - w / 2)
if y < 0 or y + h > H * .98 or x < 0 or x + w > W: sys.exit("she does not fit there: change --height or --across")

def blur(a, n): return np.asarray(Image.fromarray((a.clip(0, 1) * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(n))) / 255.0

# under the shoes: a tight dark line and a wider soft patch, flattened to the ground
shade = np.zeros((H, W))
foot = np.asarray(fm)[int(h * .93):] / 255.0
flat = np.asarray(Image.fromarray((foot * 255).astype("uint8")).resize((w, max(3, int(h * .025))))) / 255.0
yy = min(H - flat.shape[0], y + h - flat.shape[0] + 2)
shade[yy:yy + flat.shape[0], x:x + w] = flat
S = np.maximum(blur(shade, h * .006) * .85, blur(shade, h * .025) * .9)
if o.shadow != "none":
    q = np.asarray(fm.transpose(Image.FLIP_TOP_BOTTOM).resize((w, int(h * .16)))) / 255.0
    cast = np.zeros((H, W))
    for i in range(q.shape[0]):
        xx = x + int(i * (2.2 if o.shadow == "right" else -2.2)); a, c = max(0, xx), min(W, xx + w)
        if c > a: cast[y + h - 4 - i, a:c] = q[i, a - xx:c - xx]
    S = np.maximum(S, blur(cast, h * .01) * .38)
base = Image.fromarray((np.asarray(place) * (1 - S[..., None])).clip(0, 255).astype("uint8"))
base.paste(fig, (x, y), fm)
grain = np.random.default_rng(1).normal(0, 1.4, (H, W, 1))
out = Image.fromarray((np.asarray(base) + grain).clip(0, 255).astype("uint8"))
if o.tilt:  # turn it and crop back to the same shape with no empty corners
    k = np.radians(abs(o.tilt)); z = np.cos(k) + max(W / H, H / W) * np.sin(k)
    big = out.rotate(o.tilt, Image.BICUBIC).crop((round(W / 2 - W / z / 2), round(H / 2 - H / z / 2), round(W / 2 + W / z / 2), round(H / 2 + H / z / 2)))
    out = big.resize((W, H), Image.LANCZOS)
out.save(o.out)
out.crop((max(0, x - 60), max(0, y - 40), min(W, x + w + 90), min(H, y + h + 50))).resize((round((w + 150) * 1.9), round((h + 90) * 1.9)), Image.LANCZOS).save(str(Path(o.out).with_suffix("")) + "-near.png")
print(o.out)
