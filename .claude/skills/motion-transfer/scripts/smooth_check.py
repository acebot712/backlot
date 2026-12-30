"""The look at a smoothed clip that no measure can do: every new frame on numbered sheets, then the torn ones held.
  tools/ComfyUI/.venv/bin/python .claude/skills/motion-transfer/scripts/smooth_check.py sheets SMOOTH.mp4 FOLDER
  ... smooth_check.py hold SMOOTH.mp4 OUT.mp4 99 101 330     each named frame becomes the good one before it; the sound is kept
  ... smooth_check.py beside OLD.mp4 NEW.mp4 OUT.mp4         both in one video, with the sound of OLD, for the Creator to choose
Backlot's own check caught 49 of 61 on a fast dance (2026-12-30). Set strict enough to catch the rest it would also have
thrown away nearly every good frame, so this look is a step of the work and not an extra."""
import os, subprocess, sys
import cv2, numpy as np

def read(f):
    c = cv2.VideoCapture(f); w, h, fps = int(c.get(3)), int(c.get(4)), c.get(5); c.release()
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", f, "-an", "-sws_flags", "accurate_rnd+full_chroma_int", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    def frames():
        while len(b := p.stdout.read(w * h * 3)) == w * h * 3: yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    return w, h, fps, frames()

what, a = sys.argv[1], sys.argv[2:]
if what == "sheets":
    w, h, fps, fr = read(a[0]); t, last = [], None
    for i, f in enumerate(fr):
        s = cv2.resize(f, (300, round(300 * h / w)), interpolation=cv2.INTER_AREA)
        if i % 2 and np.abs(s.astype(int) - last).mean() > .25:  # an odd frame like the one before it is held already
            s = s.copy(); cv2.putText(s, str(i), (6, 28), 0, .8, (0, 0, 255), 2); t.append(s)
        last = s.astype(int)
    print(len(t), "new frames to look at")
    t += [np.zeros_like(t[0])] * (-len(t) % 8)
    for k in range(0, len(t), 32):
        r = t[k:k + 32]; cv2.imwrite(f"{a[1]}/new-{k // 32:02d}.jpg", np.vstack([np.hstack(r[j:j + 8]) for j in range(0, len(r), 8)]))
elif what == "hold":
    w, h, fps, fr = read(a[0]); bad, last, n = {int(x) for x in a[2:]}, None, 0
    out = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-i", a[0], "-map", "0:v", "-map", "1:a?",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "13", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", a[1]], stdin=subprocess.PIPE)
    for i, f in enumerate(fr):
        if i not in bad or last is None: last = f
        else: n += 1
        out.stdin.write(last.tobytes())
    out.stdin.close(); print(n, "frames held"); sys.exit(out.wait())
elif what == "beside":
    fps = max(cv2.VideoCapture(f).get(5) for f in a[:2]); bar = np.full((80, 1310, 3), 17, np.uint8)
    for x, t in ((20, "OLD"), (690, "NEW")): cv2.putText(bar, t, (x, 54), cv2.FONT_HERSHEY_DUPLEX, 1.3, (255, 255, 255), 2, cv2.LINE_AA)
    png = a[2] + ".png"; cv2.imwrite(png, bar)
    done = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", a[0], "-i", a[1], "-i", png, "-filter_complex",
        f"[0:v]fps={fps},scale=640:-2,pad=670:ih:0:0:0x111111[l];[1:v]fps={fps},scale=640:-2[r];[l][r]hstack,pad=iw:ih+80:0:80[v];[v][2:v]overlay=0:0", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", a[2]]).returncode; os.remove(png); sys.exit(done)
