#!/usr/bin/env python3
"""Helper for the generate-artifact skills: make a set of images and video clips with the running Backlot server, and
sample a palette.

    python3 backlot_images.py draw jobs.json --out DIR     # queue the jobs, wait, save DIR/<name>.png or .mp4 and DIR/manifest.json
    python3 backlot_images.py slice IMAGE --rows R --cols C --names a,b,c [--inset 0.02]   # cut a grid image into panels
    python3 backlot_images.py crop IMAGE OUT --box X,Y,W,H  # cut one region; the box is in fractions of the image (0 to 1)
    python3 backlot_images.py palette IMAGE [-n 5]         # the image's main colours as hex, most common first

slice saves the panels beside IMAGE as <name>.png, row by row, left to right; --inset trims that fraction off every
edge of each cell, which removes gutters and neighbours that bleed over a cell boundary. slice, crop and palette use
macOS sips.

jobs.json:
    {"seed": 4242, "quality": "fast", "suffix": " No text, no letters, no watermark.",
     "jobs": [{"name": "design", "size": "3:4", "prompt": "..."},
              {"name": "portrait", "size": "1:1", "prompt": "... (shown in <ref_image_0>) ...", "refs": ["design"]}]}

A ref is the name of another job in the same file (it is drawn first and its image is passed as the reference) or the
path of an image file. Jobs already saved in DIR are skipped, so a failed run can be repeated. Standard library only.

Each run is one workflow in Backlot: the page shows which step it is on, every result as it finishes, how long each
step took and the time left. draw prints the address of that live view. --name sets the name shown there (default:
the DIR folder's name); each step is labelled with its job's name. An optional "group" on a job ("anchor", "views",
"background") nests its step under that heading, with the group's own done count and time.

A video clip is a job with "kind": "video":
    {"name": "shot1", "kind": "video", "size": "16:9", "res": "480p", "seconds": "5", "prompt": "...",
     "image": "start1", "end_image": "final1"}
"image" (first frame), "end_image" (last frame) and "look_image" each take a job name or a file path, like a ref. The
manifest records each clip's length in seconds (from ffprobe), which the video structure layer uses for its timeline.
"""
import argparse
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

DONE = ("done", "failed", "cancelled")
FRAMES = ("image", "end_image", "look_image")  # a video job's image inputs


def ext(j):
    return "mp4" if j.get("kind") == "video" else "png"


def needs(j):
    """Every input of a job that may name another job: its refs and, for a video, its frames."""
    return list(j.get("refs", [])) + [j[k] for k in FRAMES if j.get(k)]


def seconds_of(path):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, check=True).stdout
        return round(float(out), 3)
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None


def base(port):
    return f"http://127.0.0.1:{port}"


def call(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=30))
    except urllib.error.HTTPError as e:
        sys.exit(f"Backlot refused {url}: {e.code} {e.read().decode(errors='replace')}")


def draw(args):
    spec = json.loads(Path(args.jobs).read_text())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    b = base(args.port)
    try:
        health = json.load(urllib.request.urlopen(b + "/api/health", timeout=5))
    except OSError:
        sys.exit(f"Backlot is not answering on port {args.port}. Start it with bin/backlot, then run this again.")
    jobs = {j["name"]: j for j in spec["jobs"]}
    if len(jobs) != len(spec["jobs"]):
        sys.exit("Two jobs share a name.")
    manifest_file = out / "manifest.json"
    manifest = json.loads(manifest_file.read_text()) if manifest_file.is_file() else {}
    saved = {n: out / f"{n}.{ext(j)}" for n, j in jobs.items()
             if (out / f"{n}.{ext(j)}").is_file() and manifest.get(n, {}).get("status") == "done"}
    queued, failed = {}, {}
    # this run as one workflow in Backlot: every job still to make is one of its steps, sent as the plan with the first
    title = (args.name or out.resolve().name.replace("-", " ").replace("_", " ")).strip()[:80] or "Artifact"
    workflow = {"id": f"{re.sub(r'[^A-Za-z0-9_.-]+', '-', title)[:40]}-{int(time.time() * 1000):x}", "name": title}
    plan = [{"step": n[:80], "group": str(j.get("group", ""))[:80]} for n, j in jobs.items() if n not in saved][:200]
    if plan:
        print(f"watch {b}/#workflow/{workflow['id']}", flush=True)

    def ready(j):
        return all(r in saved or r not in jobs for r in needs(j))

    def blocked(j):
        return any(r in failed for r in needs(j))

    t0 = time.time()
    while len(saved) + len(failed) < len(jobs):
        for name, j in jobs.items():
            if name in saved or name in failed or name in queued:
                continue
            if blocked(j):
                failed[name] = "a reference job failed"
                manifest[name] = {"status": "failed", "error": failed[name]}
                continue
            if not ready(j):
                continue
            def path(r):
                return str(saved[r].resolve()) if r in jobs else str(Path(r).expanduser().resolve())

            seed = j.get("seed", spec.get("seed", -1))
            step = dict(workflow, step=name[:80], group=str(j.get("group", ""))[:80], total=len(plan))
            if plan and not queued and len(saved) + len(failed) == len(jobs) - len(plan):
                step["plan"] = plan  # once, with the first job queued
            if j.get("kind") == "video":
                body = {"prompt": j["prompt"], "size": j.get("size", "16:9"), "res": j.get("res", "480p"),
                        "fps": j.get("fps", 24), "quality": j.get("quality", "draft"), "seconds": str(j.get("seconds", "5")),
                        "seed": seed, "workflow": step}
                body.update({k: path(j[k]) for k in FRAMES if j.get(k)})
                queued[name] = call(b + "/api/video", body)[0]["id"]
            else:
                body = {"prompt": j["prompt"] + spec.get("suffix", ""), "size": j.get("size", "1:1"),
                        "quality": j.get("quality", spec.get("quality", "fast")), "seed": seed,
                        "refs": [path(r) for r in j.get("refs", [])], "workflow": step}
                queued[name] = call(b + "/api/image", body)[0]["id"]
            print(f"queued {name}", flush=True)
        state = {x["id"]: x for x in call(b + "/api/jobs")["jobs"]}
        for name, jid in list(queued.items()):
            job = state.get(jid)
            if not job or job["status"] not in DONE:
                continue
            del queued[name]
            if job["status"] != "done":
                failed[name] = job.get("error") or job["status"]
                manifest[name] = {"status": job["status"], "error": failed[name], "job": jid}
                print(f"{job['status']} {name}: {failed[name]}", flush=True)
                continue
            data = urllib.request.urlopen(b + job["result"]["url"], timeout=60).read()
            saved[name] = out / f"{name}.{ext(jobs[name])}"
            saved[name].write_bytes(data)
            manifest[name] = {"status": "done", "job": jid, "file": saved[name].name, "prompt": jobs[name]["prompt"],
                              "source": job["result"]["file"]}
            if jobs[name].get("kind") == "video":
                manifest[name]["seconds"] = seconds_of(saved[name])
            print(f"done {name} ({round(time.time() - t0)} s)", flush=True)
        manifest_file.write_text(json.dumps(manifest, indent=1))
        if queued:
            time.sleep(1 if health.get("test") else 5)
    print(f"{len(saved)} saved, {len(failed)} failed, in {out}")
    return 1 if failed else 0


def image_size(path):
    out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)], capture_output=True, text=True, check=True).stdout
    vals = {line.split(":")[0].strip(): int(line.split(":")[1]) for line in out.splitlines() if "pixel" in line}
    return vals["pixelWidth"], vals["pixelHeight"]


def cut(src, dst, x, y, w, h):
    """Save the w by h pixel region at (x, y) of src as dst."""
    subprocess.run(["sips", "-c", str(h), str(w), "--cropOffset", str(y), str(x), str(src), "--out", str(dst)],
                   check=True, capture_output=True)


def slice_grid(args):
    names = [n.strip() for n in args.names.split(",")]
    if len(names) != args.rows * args.cols:
        sys.exit(f"{args.rows} by {args.cols} needs {args.rows * args.cols} names, got {len(names)}.")
    W, H = image_size(args.image)
    cw, ch = W / args.cols, H / args.rows
    for i, name in enumerate(names):
        if name in ("", "-"):  # a cell to skip
            continue
        r, c = divmod(i, args.cols)
        x, y = c * cw + cw * args.inset, r * ch + ch * args.inset
        dst = Path(args.image).with_name(f"{name}.png")
        cut(args.image, dst, round(x), round(y), round(cw * (1 - 2 * args.inset)), round(ch * (1 - 2 * args.inset)))
        print(dst)
    return 0


def crop(args):
    try:
        x, y, w, h = (float(v) for v in args.box.split(","))
    except ValueError:
        sys.exit("--box takes four numbers: X,Y,W,H, each a fraction of the image.")
    if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 - x + 1e-9 and 0 < h <= 1 - y + 1e-9):
        sys.exit("The box must lie inside the image: fractions from 0 to 1.")
    W, H = image_size(args.image)
    cut(args.image, args.out, round(x * W), round(y * H), round(w * W), round(h * H))
    print(args.out)
    return 0


def bmp_pixels(path):
    """(r, g, b) pixels of an uncompressed 24 or 32 bit BMP."""
    d = Path(path).read_bytes()
    off, = struct.unpack_from("<I", d, 10)
    w, h = struct.unpack_from("<ii", d, 18)
    bpp, = struct.unpack_from("<H", d, 28)
    step = bpp // 8
    row = (w * step + 3) // 4 * 4
    for y in range(abs(h)):
        for x in range(w):
            i = off + y * row + x * step
            yield d[i + 2], d[i + 1], d[i]


def palette(args):
    with tempfile.TemporaryDirectory() as tmp:
        small = os.path.join(tmp, "small.bmp")
        subprocess.run(["sips", "-Z", "64", "-s", "format", "bmp", args.image, "--out", small], check=True, capture_output=True)
        buckets = {}
        for r, g, b in bmp_pixels(small):
            k = (r >> 4, g >> 4, b >> 4)
            n, sr, sg, sb = buckets.get(k, (0, 0, 0, 0))
            buckets[k] = (n + 1, sr + r, sg + g, sb + b)
    picked = []
    for n, sr, sg, sb in sorted(buckets.values(), reverse=True):
        c = (sr // n, sg // n, sb // n)
        if all(sum((a - b) ** 2 for a, b in zip(c, p)) > args.distance ** 2 for p in picked):
            picked.append(c)
        if len(picked) == args.n:
            break
    for c in picked:
        print("#%02x%02x%02x" % c)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draw")
    d.add_argument("jobs")
    d.add_argument("--out", required=True)
    d.add_argument("--name", help="what to call this run in Backlot (default: the --out folder's name)")
    d.add_argument("--port", type=int, default=int(os.environ.get("BACKLOT_PORT", "8765")))
    p = sub.add_parser("palette")
    p.add_argument("image")
    p.add_argument("-n", type=int, default=5)
    p.add_argument("--distance", type=int, default=60, help="how different two picked colours must be (0 to 441)")
    g = sub.add_parser("slice")
    g.add_argument("image")
    g.add_argument("--rows", type=int, default=1)
    g.add_argument("--cols", type=int, required=True)
    g.add_argument("--names", required=True, help="comma-separated, row by row; - skips a cell")
    g.add_argument("--inset", type=float, default=0.0)
    c = sub.add_parser("crop")
    c.add_argument("image")
    c.add_argument("out")
    c.add_argument("--box", required=True)
    args = ap.parse_args()
    sys.exit({"draw": draw, "palette": palette, "slice": slice_grid, "crop": crop}[args.cmd](args))


if __name__ == "__main__":
    main()
