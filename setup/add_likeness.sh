#!/bin/bash
# Adds likeness for the SDXL image models (WAI-illustrious and its family): when a Film's own image Model redraws a
# Shot, it is held to the layout's outlines and to the cast's pictures (studio/flux.py, likeness_graph). Setup does not
# install it; run this once:
#
#     setup/add_likeness.sh
#
# What it does, all inside Backlot's folder:
#   1. gets the IP-Adapter add-on for ComfyUI (github.com/cubiq/ComfyUI_IPAdapter_plus, GPL-3.0) into ComfyUI's
#      custom_nodes folder, at the version Backlot was checked with. It is the one add-on Backlot lets ComfyUI load;
#   2. downloads three files into model storage, about 5.9 GB in all: a ControlNet that holds outlines
#      (xinsir/controlnet-union-sdxl-1.0, 2.5 GB), the IP-Adapter (h94/IP-Adapter, 0.85 GB) and the image encoder it
#      reads pictures with (2.5 GB). All three are Apache 2.0.
#   3. for the Krea 2 image models (FinePorn): gets the Krea 2 edit add-on (github.com/lbouaraba/comfyui-krea2edit,
#      Apache 2.0) and downloads the identity-edit LoRA (conradlocke/krea2-identity-edit, version 2, 0.9 GB, free for
#      personal non-commercial use: read its licence before using its pictures in anything sold). With it the model
#      draws a Film's Shots straight from the place's and the cast's pictures (studio/flux.py, reads_graph).
# A download that stops carries on where it left off when this is run again. Nothing is deleted. Restart Backlot
# afterwards (backlot stop, then backlot): ComfyUI loads the add-on when it starts.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
if [ -x tools/bin/uv ]; then uv=tools/bin/uv; else uv=uv; fi
read -r comfy models < <("$uv" run --quiet python -c 'import config; c = config.load("config.json", write=False); print(c["comfyui"], c["models"])')
addon_commit=a0f451a5113cf9becb0847b92884cb10cbdec0ef

say() { printf '%s\n' "$*"; }

addon="$comfy/custom_nodes/ComfyUI_IPAdapter_plus"
if [ ! -f "$addon/IPAdapterPlus.py" ]; then
  say "Getting the IP-Adapter add-on into $addon"
  git clone https://github.com/cubiq/ComfyUI_IPAdapter_plus.git "$addon"
  git -C "$addon" checkout --quiet "$addon_commit"
fi

krea=$comfy/custom_nodes/comfyui-krea2edit
krea_commit=13ef60f20828949becada815d3cbc371eb5ccaab
if [ ! -f "$krea/__init__.py" ]; then
  say "Getting the Krea 2 edit add-on into $krea"
  git clone https://github.com/lbouaraba/comfyui-krea2edit.git "$krea"
  git -C "$krea" checkout --quiet "$krea_commit"
fi

fetch() {  # fetch <url> <file>
  if [ -s "$2" ]; then say "Already here: $2"; return; fi
  mkdir -p "$(dirname "$2")"
  say "Downloading $(basename "$2")"
  curl -L --fail --retry 5 -C - -o "$2.part" "$1"
  mv "$2.part" "$2"
}

hf=https://huggingface.co
fetch "$hf/xinsir/controlnet-union-sdxl-1.0/resolve/main/diffusion_pytorch_model_promax.safetensors" "$models/controlnet/controlnet-union-sdxl-promax.safetensors"
fetch "$hf/h94/IP-Adapter/resolve/main/sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors" "$models/ipadapter/ip-adapter-plus_sdxl_vit-h.safetensors"
fetch "$hf/h94/IP-Adapter/resolve/main/models/image_encoder/model.safetensors" "$models/clip_vision/CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
fetch "$hf/conradlocke/krea2-identity-edit/resolve/main/krea2_identity_edit_v2_r128.safetensors" "$models/loras/krea2_identity_edit_v2_r128.safetensors"
say "Done. Restart Backlot so ComfyUI loads the add-on."
