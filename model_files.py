"""The model file and folder names Backlot uses, kept in one place. Names only: no imports, no side effects.

FLUX files are the names ComfyUI's loaders take (the file inside its ComfyUI model folder, which setup's manifest
places under diffusion_models/, text_encoders/ and vae/). LTX and the planner are folder names inside model storage.
"""
FLUX_UNET = "flux3-image-klein-bf16.safetensors"            # FLUX 3 Klein, distilled
FLUX_BASE_UNET = "flux3-image-klein-base-bf16.safetensors"  # the base model; setup does not install it
FLUX_TEXT_ENCODER = "qwen3vl_4b_bf16.safetensors"
FLUX_VAE = "flux2-vae.safetensors"
LTX_FOLDER = "ltx-2.5-mlx-q8"
PLANNER_FOLDER = "qwen3.5-9b-mlx-8bit"
