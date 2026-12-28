#!/bin/bash
# Adds a pose for the Krea 2 image models (FinePorn): a picture request may name a picture of a person in the pose
# wanted, and the Model draws its own person, from the words, in that pose (studio/pose.py, flux.posed_graph). Setup
# does not install it; run this once:
#
#     setup/add_pose.sh
#
# What it does, all inside Backlot's folder:
#   1. gets the Krea 2 Ostris edit nodes for ComfyUI (github.com/ostris/ComfyUI-Krea2-Ostris-Edit, MIT) into ComfyUI's
#      custom_nodes folder, at the version Backlot was checked with: one file of tensor code, with nothing to install;
#   2. downloads two files into model storage, about 2.1 GB in all: the pose LoRA
#      (thedeoxen/Krea-2-pose-controlnet, 0.2 GB, Apache 2.0) and the model ComfyUI's own SDPose nodes find a
#      skeleton with (Comfy-Org/SDPose, 1.9 GB, MIT).
# A download that stops carries on where it left off when this is run again. Nothing is deleted. Restart Backlot
# afterwards (backlot stop, then backlot): ComfyUI loads the add-on when it starts.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
if [ -x tools/bin/uv ]; then uv=tools/bin/uv; else uv=uv; fi
read -r comfy models < <("$uv" run --quiet python -c 'import config; c = config.load("config.json", write=False); print(c["comfyui"], c["models"])')
addon_commit=7756566160c4a1b24bb1bd9f0ff3ced1a83d7547

say() { printf '%s\n' "$*"; }

addon="$comfy/custom_nodes/comfyui-krea2-ostris-edit"
if [ ! -f "$addon/nodes.py" ]; then
  say "Getting the Krea 2 Ostris edit nodes into $addon"
  git clone https://github.com/ostris/ComfyUI-Krea2-Ostris-Edit.git "$addon"
  git -C "$addon" checkout --quiet "$addon_commit"
fi

fetch() {  # fetch <url> <file>
  if [ -s "$2" ]; then say "Already here: $2"; return; fi
  mkdir -p "$(dirname "$2")"
  say "Downloading $(basename "$2")"
  curl -L --fail --retry 5 -C - -o "$2.part" "$1"
  mv "$2.part" "$2"
}

hf=https://huggingface.co
fetch "$hf/thedeoxen/Krea-2-pose-controlnet/resolve/main/krea2_turbo_openpose_controlnet.safetensors" "$models/loras/krea2_turbo_openpose_controlnet.safetensors"
fetch "$hf/Comfy-Org/SDPose/resolve/main/checkpoints/sdpose_wholebody_fp16.safetensors" "$models/checkpoints/sdpose_wholebody_fp16.safetensors"
say "Done. Restart Backlot so ComfyUI loads the add-on."
