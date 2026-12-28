#!/bin/bash
# Lip sync on a rented machine: redraw the mouth in a video so it matches a recording of speech.
#
#   rented_lipsync.sh <video> <sound> <out>
#
# video and sound are files Backlot uploaded to the machine's ComfyUI input folder; out is the name the result gets in
# the folder Backlot fetches from. Backlot sends this script over SSH with each Job (studio/lipsync.py) and runs it as
# root, so a machine that started before the script changed still runs the current one.
#
# The model is LatentSync 1.6 (ByteDance, Apache 2.0) at a fixed commit. It needs its own Python and packages, which do
# not agree with ComfyUI's, so it lives beside ComfyUI in /opt/backlot/latentsync. That folder is built once (about five
# minutes) and kept in the bucket as one file; every later machine unpacks it (about half a minute). Its two model
# files are in the bucket with the others (models/latentsync/) and Backlot has them brought before this runs.
#
# The code is changed in one place: a frame in which no face is found stops the whole run as published, and here keeps
# its own picture instead (a head turned away for a moment is common in the clips this is used on).
set -euo pipefail
video=$1 sound=$2 out=$3
case "$video$sound$out" in */*|*..*) echo "not a file name" >&2; exit 2;; esac

home=/opt/backlot
prog=$home/latentsync
commit=a229c3948406bc2cf6eaf4873e662e70c6a04746
bucket=$(cat $home/bucket)
kept="gs://$bucket/env/latentsync-${commit:0:12}-1.tar"
models=$home/ComfyUI/models/latentsync
for f in latentsync_unet.pt whisper_tiny.pt; do
  [ -s "$models/$f" ] || { echo "the lip-sync model is not on the machine: $f" >&2; exit 3; }
done

command -v ffmpeg >/dev/null 2>&1 || {
  echo "STAGE Installing ffmpeg"
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg
}

fresh=""
if [ ! -x "$prog/.venv/bin/python" ]; then
  rm -rf "$prog"
  if gcloud storage ls "$kept" >/dev/null 2>&1; then
    echo "STAGE Unpacking the lip-sync program"
    gcloud storage cat "$kept" | tar -x -C "$home"
  else
    echo "STAGE Building the lip-sync program (once, about five minutes)"
    fresh=yes
    export HOME=/root UV_PYTHON_INSTALL_DIR="$prog/python" UV_CACHE_DIR=/tmp/uv-cache UV_NO_MODIFY_PATH=1
    uv=$home/bin/uv
    git clone -q https://github.com/bytedance/LatentSync.git "$prog"
    cd "$prog"
    git checkout -q "$commit"
    grep -v mediapipe requirements.txt > req_infer.txt   # that version is no longer published, and a run does not use it
    "$uv" venv -q --python 3.10 .venv
    "$uv" pip install -q --python .venv/bin/python --index-strategy unsafe-best-match -r req_infer.txt
    .venv/bin/python - <<'PATCH'
p = "latentsync/pipelines/lipsync_pipeline.py"
s = open(p).read()
old_a = """        for frame in tqdm.tqdm(video_frames):
            face, box, affine_matrix = self.image_processor.affine_transform(frame)
            faces.append(face)
            boxes.append(box)
            affine_matrices.append(affine_matrix)

        faces = torch.stack(faces)
"""
new_a = """        missing = []
        for index, frame in enumerate(tqdm.tqdm(video_frames)):
            try:
                face, box, affine_matrix = self.image_processor.affine_transform(frame)
            except RuntimeError:
                face, box, affine_matrix = None, None, None
                missing.append(index)
            faces.append(face)
            boxes.append(box)
            affine_matrices.append(affine_matrix)

        if len(missing) == len(faces):
            raise RuntimeError("Face not detected in any frame")
        print(f"NO_FACE_FRAMES count={len(missing)} of {len(faces)}", flush=True)
        # a frame with no face borrows the nearest face found so the batches of 16 stay whole; what is drawn for it is
        # thrown away below, where the frame keeps its own picture
        valid = [i for i, f in enumerate(faces) if f is not None]
        for i in missing:
            faces[i] = faces[min(valid, key=lambda v: abs(v - i))]
        faces = torch.stack(faces)
"""
old_b = """        for index, face in enumerate(tqdm.tqdm(faces)):
            x1, y1, x2, y2 = boxes[index]
"""
new_b = """        for index, face in enumerate(tqdm.tqdm(faces)):
            if boxes[index] is None:
                out_frames.append(video_frames[index])
                continue
            x1, y1, x2, y2 = boxes[index]
"""
assert old_a in s and old_b in s, "the lip-sync code is not the version this change was written for"
open(p, "w").write(s.replace(old_a, new_a).replace(old_b, new_b))
PATCH
  fi
fi

mkdir -p "$prog/checkpoints/whisper" "$prog/hf" "$home/made"
ln -sf "$models/latentsync_unet.pt" "$prog/checkpoints/latentsync_unet.pt"
ln -sf "$models/whisper_tiny.pt" "$prog/checkpoints/whisper/tiny.pt"
chown -R comfy: "$prog"

echo "STAGE Loading the lip-sync model"
cd "$prog"
work=$(mktemp -d /tmp/lipsync.XXXXXX)
chown comfy: "$work"
trap 'rm -rf "$work" "$home/ComfyUI/input/$video" "$home/ComfyUI/input/$sound"' EXIT
# as the comfy user, like everything else that runs a model here; the small models it fetches by itself the first time
# (a VAE and a face finder) land inside the folder, so they are kept with it
runuser -u comfy -- env HOME="$prog" HF_HOME="$prog/hf" PYTHONUNBUFFERED=1 .venv/bin/python -m scripts.inference \
  --unet_config_path configs/unet/stage2_512.yaml --inference_ckpt_path checkpoints/latentsync_unet.pt \
  --inference_steps 20 --guidance_scale 1.5 --enable_deepcache \
  --video_path "$home/ComfyUI/input/$video" --audio_path "$home/ComfyUI/input/$sound" --video_out_path "$work/out.mp4" 2>&1
[ -s "$work/out.mp4" ] || { echo "the lip-sync model finished without a video" >&2; exit 4; }
mv "$work/out.mp4" "$home/made/$out"
chown comfy: "$home/made/$out"

if [ -n "$fresh" ]; then   # after a first good run, so what is kept is known to work and holds the fetched helpers
  echo "STAGE Keeping the lip-sync program for the next machine"
  tar -c -C "$home" --exclude 'latentsync/.git' --exclude 'latentsync/temp' latentsync | gcloud storage cp - "$kept" || \
    echo "could not keep it in the bucket; the next machine builds it again" >&2
fi
echo "DONE $out"
