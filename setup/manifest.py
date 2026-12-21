"""What setup can install: every model as a manifest entry, and the install profiles built from them.

Sizes are exact byte counts, taken from a working install, so a file of the right length at its destination
counts as already present. Each entry says where it lives inside model storage:
  dest        a folder inside model storage ("" means the repo's own folders sit at the top, which is the layout
              ComfyUI reads: diffusion_models/, text_encoders/, vae/)
  config_key  when set, the config key that names this model's folder (config.json can move it anywhere)
Models Backlot does not use, the FLUX base model and the prompt upsampler, are deliberately absent.
"""
from dataclasses import dataclass

from model_files import FLUX_TEXT_ENCODER, FLUX_UNET, FLUX_VAE, LTX_FOLDER, PLANNER_FOLDER


@dataclass(frozen=True)
class ModelFile:
    path: str   # path inside the Hugging Face repo, and inside the model's destination folder
    size: int   # bytes


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    repo: str              # Hugging Face repo id
    files: tuple
    dest: str              # folder inside model storage
    gated: bool            # True when Hugging Face asks the Creator to accept a license first
    license_url: str       # the page to visit: for gated models, where the Creator clicks to accept
    config_key: str = ""   # config.json key naming this model's folder, if any

    @property
    def size(self):
        return sum(f.size for f in self.files)


FLUX_REPO = "black-forest-labs/flux-3-image-klein-comfy"
FLUX_LICENSE = f"https://huggingface.co/{FLUX_REPO}"
# The LTX-2.5 int8 MLX pack: repo id from ~/video-gen/ltx-2-mlx (README, LTX-2.5 section). The Hugging Face API reports it
# gated ("auto": access is granted on clicking agree); the pack is under the LTX-2.x Community License.
LTX_REPO = "dgrauet/ltx-2.5-mlx-q8"
LTX_LICENSE = f"https://huggingface.co/{LTX_REPO}"
PLANNER_REPO = "mlx-community/Qwen3.5-9B-8bit"

_MODELS = [
    Model("flux-klein", "FLUX 3 Klein (distilled)", FLUX_REPO,
          (ModelFile(f"diffusion_models/{FLUX_UNET}", 11097404512),), "", True, FLUX_LICENSE),
    Model("flux-text-encoder", "FLUX text encoder (Qwen3-VL 4B)", FLUX_REPO,
          (ModelFile(f"text_encoders/{FLUX_TEXT_ENCODER}", 8875719408),), "", True, FLUX_LICENSE),
    Model("flux-vae", "FLUX VAE", FLUX_REPO,
          (ModelFile(f"vae/{FLUX_VAE}", 336211292),), "", True, FLUX_LICENSE),
    Model("ltx", "LTX-2.5 video (int8 MLX)", LTX_REPO, (
        ModelFile("LICENSE", 34441),
        ModelFile("README.md", 2410),
        ModelFile("audio_vae.safetensors", 106510732),
        ModelFile("chat_template.jinja", 17466),
        ModelFile("connector.safetensors", 4032375032),
        ModelFile("duration_head.safetensors", 3808466),
        ModelFile("embedded_config.json", 2557),
        ModelFile("generation_config.json", 255),
        ModelFile("ltx-2.5-22b-distilled-lora-450-bf16.safetensors", 8899889568),
        ModelFile("processor_config.json", 1382),
        ModelFile("quantize_config.json", 213),
        ModelFile("spatial_upscaler_x2_v1_0.safetensors", 995745336),
        ModelFile("spatial_upscaler_x2_v1_0_config.json", 275),
        ModelFile("split_model.json", 1028),
        ModelFile("temporal_upscaler_x2_v1_0.safetensors", 261945832),
        ModelFile("temporal_upscaler_x2_v1_0_config.json", 273),
        ModelFile("text_encoder.safetensors", 16013053557),
        ModelFile("text_encoder_config.json", 4377),
        ModelFile("tokenizer.json", 32169626),
        ModelFile("tokenizer_config.json", 2749),
        ModelFile("transformer-dev.safetensors", 20595222296),
        ModelFile("transformer-distilled.safetensors", 20595222296),
        ModelFile("vae_decoder_av.safetensors", 834306032),
        ModelFile("vae_decoder_conv.safetensors", 814351176),
        ModelFile("vae_encoder_av.safetensors", 637886994),
        ModelFile("vae_encoder_conv.safetensors", 637887026),
        ModelFile("vocoder.safetensors", 258315824),
    ), LTX_FOLDER, True, LTX_LICENSE, config_key="ltx_model"),
    Model("planner", "Director planner (Qwen 3.5 9B, 8-bit MLX)", PLANNER_REPO, (
        ModelFile("README.md", 666),
        ModelFile("chat_template.jinja", 7756),
        ModelFile("config.json", 3331),
        ModelFile("model-00001-of-00002.safetensors", 5339522525),
        ModelFile("model-00002-of-00002.safetensors", 5087069898),
        ModelFile("model.safetensors.index.json", 123593),
        ModelFile("preprocessor_config.json", 390),
        ModelFile("processor_config.json", 1300),
        ModelFile("tokenizer.json", 19989343),
        ModelFile("tokenizer_config.json", 1139),
        ModelFile("video_preprocessor_config.json", 385),
        ModelFile("vocab.json", 6722759),
    ), PLANNER_FOLDER, False, "https://huggingface.co/Qwen/Qwen3.5-9B/blob/main/LICENSE", config_key="planner_model"),
]
MODELS = {m.id: m for m in _MODELS}

# Install profiles, in install order. "images" runs on 16 GB Macs; "full" adds video and Director (ADR 0002).
PROFILES = {
    "images": ["flux-klein", "flux-text-encoder", "flux-vae"],
    "full": ["flux-klein", "flux-text-encoder", "flux-vae", "ltx", "planner"],
}
PROFILE_SUMMARY = {
    "images": "images and image Edits",
    "full": "images, video and Director",
}
FULL_MIN_MEMORY_GB = 32  # ADR 0002: video and Director need 32 GB and up


def profile_models(name):
    return [MODELS[i] for i in PROFILES[name]]
