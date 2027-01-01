"""Where a model file can be fetched from by a machine with no login: its public address, by its place in model
storage (<folder>/<name>). setup/rented_gcloud.sh reads this so the rented machine's bucket is filled inside Google
Cloud, at its speed, for every file listed here, and from this Mac only for the rest.

Only a file whose size at that address was checked against the copy on this Mac is listed (2026-12-27). What is not
here has no such source: the fine-tunes from Civitai (FinePorn, DaSiWa, MiniMax H3 DaSiWa, One Obsession, WAI), FLUX
Klein's own files, which Hugging Face gives only to a signed-in account that accepted their licence, FinePorn's text
encoder (the public file of the same name differs from the one here by 24 bytes), and a Character's own LoRAs.

Lip sync's two files are the exception to the check: they are never on this Mac (model_files.RENTED_ONLY), so there
is no copy to compare, and they are fetched into the bucket whatever this Mac has.
"""
HF = "https://huggingface.co"

SOURCES = {
    "vae/qwen_image_vae.safetensors": f"{HF}/Comfy-Org/Krea-2/resolve/main/vae/qwen_image_vae.safetensors",
    "text_encoders/qwen_3_06b_base.safetensors": f"{HF}/circlestone-labs/Anima/resolve/main/split_files/text_encoders/qwen_3_06b_base.safetensors",
    "text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors": f"{HF}/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    "vae/wan_2.1_vae.safetensors": f"{HF}/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors",
    "diffusion_models/wan_animate_2_distill_int8_convrot.safetensors": f"{HF}/Comfy-Org/Wan-Animate-2/resolve/main/diffusion_models/wan_animate_2_distill_int8_convrot.safetensors",
    "clip_vision/clip_vision_h.safetensors": f"{HF}/Comfy-Org/Wan-Animate-2/resolve/main/clip_vision/clip_vision_h.safetensors",
    "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors": f"{HF}/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    "vae/minimax_h3_video_vae_int8_convrot.safetensors": f"{HF}/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_int8_convrot.safetensors",
    "vae/minimax_h3_audio_vae_fp32.safetensors": f"{HF}/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors",
    "controlnet/controlnet-union-sdxl-promax.safetensors": f"{HF}/xinsir/controlnet-union-sdxl-1.0/resolve/main/diffusion_pytorch_model_promax.safetensors",
    "ipadapter/ip-adapter-plus_sdxl_vit-h.safetensors": f"{HF}/h94/IP-Adapter/resolve/main/sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors",
    "clip_vision/CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors": f"{HF}/h94/IP-Adapter/resolve/main/models/image_encoder/model.safetensors",
    "loras/krea2_identity_edit_v2_r128.safetensors": f"{HF}/conradlocke/krea2-identity-edit/resolve/main/krea2_identity_edit_v2_r128.safetensors",
    "loras/krea2_turbo_openpose_controlnet.safetensors": f"{HF}/thedeoxen/Krea-2-pose-controlnet/resolve/main/krea2_turbo_openpose_controlnet.safetensors",
    "checkpoints/sdpose_wholebody_fp16.safetensors": f"{HF}/Comfy-Org/SDPose/resolve/main/checkpoints/sdpose_wholebody_fp16.safetensors",
    "latentsync/latentsync_unet.pt": f"{HF}/ByteDance/LatentSync-1.6/resolve/main/latentsync_unet.pt",
    "checkpoints/ace_step_1.5_turbo_aio.safetensors": f"{HF}/Comfy-Org/ACE-Step-1.5/resolve/main/checkpoints/ace_step_1.5_turbo_aio.safetensors",
    "frame_interpolation/film_net_fp16.safetensors": f"{HF}/Comfy-Org/frame_interpolation/resolve/main/frame_interpolation/film_net_fp16.safetensors",
    "upscale_models/RealESRGAN_x2plus.pth": "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth",
    "diffusion_models/wan2.2_fun_control_high_noise_14B_fp8_scaled.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_fun_control_high_noise_14B_fp8_scaled.safetensors",
    "diffusion_models/wan2.2_fun_control_low_noise_14B_fp8_scaled.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_fun_control_low_noise_14B_fp8_scaled.safetensors",
    "diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors",
    "diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",
    "loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors",
    "loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors",
    "diffusion_models/wan2.2_fun_vace_high_noise_14B_fp8_scaled.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_fun_vace_high_noise_14B_fp8_scaled.safetensors",
    "diffusion_models/wan2.2_fun_vace_low_noise_14B_fp8_scaled.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_fun_vace_low_noise_14B_fp8_scaled.safetensors",
    "loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors",
    "loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_low_noise.safetensors": f"{HF}/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_low_noise.safetensors",
    "latentsync/whisper_tiny.pt": f"{HF}/ByteDance/LatentSync-1.6/resolve/main/whisper/tiny.pt",
}


def wanted(models_root, only=()):
    """The model files the bucket should hold, as <folder>/<name>, for those on this Mac: what every Model ComfyUI
    runs loads (only: just these Models, by id), what holds a picture to references or to a pose, and every LoRA in
    the loras folder (a Character's own, which a Job names)."""
    from pathlib import Path

    import comfyui
    from model_files import FILES, KREA2_EDIT_LORA, LIKENESS_FILES, POSE_LORA, POSE_READER, BUCKET_ALWAYS
    root, only = Path(models_root), set(only)
    far = {f"{f}/{name}" for k in BUCKET_ALWAYS for kind, name in FILES[k] for f in comfyui.MODEL_FOLDERS[kind]} & set(SOURCES)
    keys = [k for k in FILES if not only or k in only]
    want = [(f, name) for k in keys for kind, name in FILES[k] for f in comfyui.MODEL_FOLDERS[kind]]
    if not only or only & {"wai", "noobai", "realvis"}:
        want += list(LIKENESS_FILES)
    if not only or "fineporn" in only:
        want += [("loras", KREA2_EDIT_LORA), ("loras", POSE_LORA), ("checkpoints", POSE_READER)]
    want += [("loras", f.name) for f in sorted((root / "loras").glob("*.safetensors"))] if (root / "loras").is_dir() else []
    seen = []
    for folder, name in want:
        rel = f"{folder}/{name}"
        if ((root / rel).is_file() or rel in far) and rel not in seen:
            seen.append(rel)
    return seen


def split(rels):
    """(fetched inside Google Cloud as [(rel, url)], copied from this Mac as [rel])."""
    return [(r, SOURCES[r]) for r in rels if r in SOURCES], [r for r in rels if r not in SOURCES]
