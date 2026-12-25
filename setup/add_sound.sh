#!/bin/bash
# Adds MMAudio, the model behind "Add sound" (studio/sound.py). Setup does not install it; run this once:
#
#     setup/add_sound.sh
#
# What it does, all inside Backlot's folder:
#   1. gets MMAudio's code (github.com/hkchengrex/MMAudio, MIT) into the config's "sound_runner" (tools/MMAudio) and
#      gives it its own Python environment;
#   2. downloads its files into the config's "sound_model" folder (models/mmaudio), about 10.4 GB in all:
#      the sound model (3.9 GB), its VAE (1.2 GB), the Synchformer that times sound to motion (0.9 GB), and the two
#      helper models it reads from a Hugging Face cache kept in the same folder: Apple's DFN5B CLIP, which reads the
#      picture (3.9 GB), and Nvidia's BigVGAN v2 vocoder (0.5 GB).
# A download that stops carries on where it left off when this is run again. Nothing is deleted.
#
# MMAudio's files are released for non-commercial use (CC BY-NC 4.0); read the model page before using its sound in
# anything sold: https://huggingface.co/hkchengrex/MMAudio
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
if [ -x tools/bin/uv ]; then uv=tools/bin/uv; else uv=uv; fi
read -r runner model < <("$uv" run --quiet python -c 'import config; c = config.load("config.json", write=False); print(c["sound_runner"], c["sound_model"])')

say() { printf '%s\n' "$*"; }

if [ ! -d "$runner/mmaudio" ]; then
  say "Getting MMAudio's code into $runner"
  git clone --depth 1 https://github.com/hkchengrex/MMAudio.git "$runner"
fi
if [ ! -x "$runner/.venv/bin/python" ] || ! "$runner/.venv/bin/python" -c 'import mmaudio, torch' 2>/dev/null; then
  say "Setting up MMAudio's Python environment"
  "$uv" venv --python 3.13 "$runner/.venv"
  override=$(mktemp)
  echo 'numpy>=2.1' > "$override"   # MMAudio asks for numpy below 2.1, which does not exist for Python 3.13
  "$uv" pip install --python "$runner/.venv/bin/python" -e "$runner" --override "$override"
  rm -f "$override"
fi

fetch() {  # url, path inside the model folder, md5
  local url=$1 out="$model/$2" want=$3
  mkdir -p "$(dirname "$out")"
  if [ -f "$out" ] && [ "$(md5 -q "$out")" = "$want" ]; then say "Already here: $2"; return; fi
  say "Downloading $2"
  curl -L --fail --retry 5 -C - -o "$out" "$url"
  if [ "$(md5 -q "$out")" != "$want" ]; then
    say "$2 did not arrive whole (its checksum is wrong). Delete $out and run this again."; exit 1
  fi
}
fetch https://huggingface.co/hkchengrex/MMAudio/resolve/main/weights/mmaudio_large_44k_v2.pth weights/mmaudio_large_44k_v2.pth 01ad4464f049b2d7efdaa4c1a59b8dfe
fetch https://github.com/hkchengrex/MMAudio/releases/download/v0.1/v1-44.pth ext_weights/v1-44.pth fab020275fa44c6589820ce025191600
fetch https://github.com/hkchengrex/MMAudio/releases/download/v0.1/synchformer_state_dict.pth ext_weights/synchformer_state_dict.pth 5b2f5594b0730f70e41e549b7c94390c

say "Downloading the two helper models"
export HF_HOME="$model/hf"
"$runner/.venv/bin/python" - <<'EOF'
from huggingface_hub import hf_hub_download
for repo, files in (("apple/DFN5B-CLIP-ViT-H-14-384", ("open_clip_config.json", "open_clip_pytorch_model.bin")),
                    ("nvidia/bigvgan_v2_44khz_128band_512x", ("config.json", "bigvgan_generator.pt"))):
    for name in files:
        print(" ", repo, name, flush=True)
        hf_hub_download(repo, name)
EOF
say "MMAudio is ready. Restart Backlot when nothing is running, and a finished clip's viewer offers Add sound."
