"""The model file and folder names Backlot uses, kept in one place. Names only: no imports, no side effects.

FILES lists, for FLUX Klein and every optional Model, the files that make it installed (studio/models.py reads it).
FLUX files are the names ComfyUI's loaders take (the file inside its ComfyUI model folder, which setup's manifest
places under diffusion_models/, text_encoders/ and vae/). LTX and the planner are folder names inside model storage.
"""
FLUX_UNET = "flux3-image-klein-bf16.safetensors"            # FLUX 3 Klein, distilled
FLUX_BASE_UNET = "flux3-image-klein-base-bf16.safetensors"  # the base model; setup does not install it
FLUX_TEXT_ENCODER = "qwen3vl_4b_bf16.safetensors"
FLUX_VAE = "flux2-vae.safetensors"
LTX_FOLDER = "ltx-2.5-mlx-q8"
PLANNER_FOLDER = "qwen3.5-9b-mlx-8bit"
# MMAudio (Add sound): a folder inside model storage. Its own three files, by their path inside the folder, and the two
# helper models it reads from a Hugging Face cache kept in the same folder (hf/), by their repository.
MMAUDIO_FOLDER = "mmaudio"
MMAUDIO_FILES = ("weights/mmaudio_large_44k_v2.pth", "ext_weights/v1-44.pth", "ext_weights/synchformer_state_dict.pth")
MMAUDIO_HELPERS = ("apple/DFN5B-CLIP-ViT-H-14-384", "nvidia/bigvgan_v2_44khz_128band_512x")

# The optional image Models. Three are one SDXL checkpoint each.
NOOBAI_FILE = "NoobAI-XL-v1.1.safetensors"
REALVIS_FILE = "RealVisXL_V5.0_fp16.safetensors"
WAI_FILE = "WAI-Nsfw-Illustrious-17.safetensors"
# A Krea 2 model is its own diffusion model on FLUX Klein's text encoder and the Anima family's VAE.
KREA2_TEXT_ENCODER = FLUX_TEXT_ENCODER
QWEN_IMAGE_VAE = "qwen_image_vae.safetensors"
FINEPORN_UNET = "FinePorn_V7_FP8.safetensors"
# An Anima family model is its own diffusion model on Anima's text encoder and VAE.
ANIMA_TEXT_ENCODER = "qwen_3_06b_base.safetensors"
OBSESSION_UNET = "One obsession_anima29B_v2.safetensors"

# Wan 2.2, by the part each file plays in its graph: (ComfyUI model folder kind, file name).
WAN_FILES = {
    "high": ("diffusion_models", "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"),
    "low": ("diffusion_models", "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"),
    "high_lora": ("loras", "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"),
    "low_lora": ("loras", "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"),
    "text": ("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
    "vae": ("vae", "wan_2.1_vae.safetensors"),
}
# DaSiWa Lightspeed (Civitai model 1981116, SnatchKiss v11): a fine-tune of the two Wan 2.2 image-to-video experts with
# the 4-step speed-up built in, so it takes no speed LoRAs. It shares Wan 2.2's text encoder and VAE.
DASIWA_FILES = {
    "high": ("diffusion_models", "DaSiWa_Wan22_I2V_14B_SnatchKiss_v11_HIGH_fp8.safetensors"),
    "low": ("diffusion_models", "DaSiWa_Wan22_I2V_14B_SnatchKiss_v11_LOW_fp8.safetensors"),
    "text": WAN_FILES["text"],
    "vae": WAN_FILES["vae"],
}
# MiniMax H3, by the part each file plays in its graph. The diffusion model is DaSiWa's reference-to-video fine-tune
# with the speed-up built in (Civitai model 2877206, GXS3 v6 Turbo); the text encoder and the two VAEs are the base
# model's own (Comfy-Org/MiniMax-H3 on Hugging Face).
H3_FILES = {
    "model": ("diffusion_models", "dasiwa_minimax_h3_ref2va_v6_GXS3_pruned_graviton_ref2v_blend_turbo_int8_convrot.safetensors"),
    "text": ("text_encoders", "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"),
    "vae": ("vae", "minimax_h3_video_vae_int8_convrot.safetensors"),
    "audio_vae": ("vae", "minimax_h3_audio_vae_fp32.safetensors"),
}
# Wan 2.2 Fun Control (Comfy-Org/Wan_2.2_ComfyUI_Repackaged, Apache 2.0): a picture of a character and a video give a
# clip that follows the video frame by frame, by its outlines, with the character drawn in. The two experts are its
# own; the 4-step LoRAs, the text encoder and the VAE are Wan 2.2's. Kept in the bucket only: 29 GB that this Mac has no
# room to run beside anything else.
# A likeness trained for the Wan 2.2 video model is two files in loras, one for each expert: a name plus these endings.
WAN_LORA_ENDS = ("_high_noise.safetensors", "_low_noise.safetensors")
FOLLOW_FILES = {
    "high": ("diffusion_models", "wan2.2_fun_control_high_noise_14B_fp8_scaled.safetensors"),
    "low": ("diffusion_models", "wan2.2_fun_control_low_noise_14B_fp8_scaled.safetensors"),
    "high_lora": WAN_FILES["high_lora"],
    "low_lora": WAN_FILES["low_lora"],
    "text": WAN_FILES["text"],
    "vae": WAN_FILES["vae"],
}
# Wan 2.2 Fun VACE (the same repository and licence): the same work, outlines in and the character drawn, by a model
# made from Wan 2.2's text-to-video model, the one a likeness LoRA is trained on, so such a LoRA is known to fit it.
# Its 4-step LoRAs are the text-to-video ones. Kept in the bucket only: 37 GB.
FOLLOW_VACE_FILES = {
    "high": ("diffusion_models", "wan2.2_fun_vace_high_noise_14B_fp8_scaled.safetensors"),
    "low": ("diffusion_models", "wan2.2_fun_vace_low_noise_14B_fp8_scaled.safetensors"),
    "high_lora": ("loras", "wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors"),
    "low_lora": ("loras", "wan2.2_t2v_lightx2v_4steps_lora_v1.1_low_noise.safetensors"),
    "text": WAN_FILES["text"],
    "vae": WAN_FILES["vae"],
}
# Wan Animate 2 (Comfy-Org/Wan-Animate-2 on Hugging Face, Apache 2.0), the distilled few-step version: a picture of a
# character and a video of movement give a clip of the character making that movement. It shares Wan 2.2's text
# encoder and VAE, and reads both the picture and the video's first frame through a CLIP vision model.
ANIMATE_FILES = {
    "model": ("diffusion_models", "wan_animate_2_distill_int8_convrot.safetensors"),
    "vision": ("clip_vision", "clip_vision_h.safetensors"),
    "text": WAN_FILES["text"],
    "vae": WAN_FILES["vae"],
}
# Lip sync (ByteDance/LatentSync-1.6 on Hugging Face, Apache 2.0): redraws the mouth in a video to match speech. It is
# not a ComfyUI model: a program of its own on the rented machine loads these two files (setup/rented_lipsync.sh), and
# they are kept in the bucket only, never on this Mac, where it has not been run.
LIPSYNC_FILES = {
    "model": ("latentsync", "latentsync_unet.pt"),
    "speech": ("latentsync", "whisper_tiny.pt"),
}
# Music (Comfy-Org/ACE-Step-1.5 on Hugging Face, Apache 2.0): instrumental music from a few words, at a tempo the
# request gives. One file holds the Model, its two text models and its VAE (studio/music.py).
MUSIC_FILES = {"model": ("checkpoints", "ace_step_1.5_turbo_aio.safetensors")}
WAN5B_FILES = {
    "model": ("diffusion_models", "wan2.2_ti2v_5B_fp16.safetensors"),
    "lora": ("loras", "Wan2_2_5B_FastWanFullAttn_lora_rank_128_bf16.safetensors"),
    "text": ("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
    "vae": ("vae", "wan2.2_vae.safetensors"),
}

# The files that make each Model installed, as (ComfyUI model folder kind, file name). Every one must be in model
# storage. "flux_base" is FLUX Klein's Best detail. LTX-2.5 and the planner are whole folders, placed by config.json.
# Refine (studio/refine.py): FILM draws the frames between two frames, Real-ESRGAN doubles a picture's size.
SMOOTH_FILES = {"model": ("frame_interpolation", "film_net_fp16.safetensors")}  # Comfy-Org/frame_interpolation, 69 MB
ENLARGE_FILES = {"model": ("upscale_models", "RealESRGAN_x2plus.pth")}  # xinntao/Real-ESRGAN v0.2.1, BSD 3-Clause, 67 MB

FILES = {
    "flux": [("diffusion_models", FLUX_UNET), ("text_encoders", FLUX_TEXT_ENCODER), ("vae", FLUX_VAE)],
    "flux_base": [("diffusion_models", FLUX_BASE_UNET)],
    "noobai": [("checkpoints", NOOBAI_FILE)],
    "realvis": [("checkpoints", REALVIS_FILE)],
    "wai": [("checkpoints", WAI_FILE)],
    "obsession": [("diffusion_models", OBSESSION_UNET), ("text_encoders", ANIMA_TEXT_ENCODER), ("vae", QWEN_IMAGE_VAE)],
    "fineporn": [("diffusion_models", FINEPORN_UNET), ("text_encoders", KREA2_TEXT_ENCODER), ("vae", QWEN_IMAGE_VAE)],
    "wan": list(WAN_FILES.values()),
    "wan5b": list(WAN5B_FILES.values()),
    "dasiwa": list(DASIWA_FILES.values()),
    "h3": list(H3_FILES.values()),
    "animate": list(ANIMATE_FILES.values()),  # not a Model a request picks: what the animate kind of Job loads (studio/animate.py)
    "follow": list(FOLLOW_FILES.values()),  # the same kind of Job when it follows the video's outlines, not its skeleton
    "follow_vace": list(FOLLOW_VACE_FILES.values()),  # and when the outlines are followed by Wan 2.2 Fun VACE
    "lipsync": list(LIPSYNC_FILES.values()),  # the same for the lipsync kind (studio/lipsync.py)
    "music": list(MUSIC_FILES.values()),  # and for the music kind (studio/music.py)
    "smooth": list(SMOOTH_FILES.values()),  # and the two halves of the refine kind (studio/refine.py)
    "enlarge": list(ENLARGE_FILES.values()),
}
RENTED_ONLY = ("lipsync",)  # kept in the bucket and never on this Mac: setup fetches their files there whatever this Mac has
BUCKET_ALWAYS = (*RENTED_ONLY, "music", "smooth", "enlarge", "follow", "follow_vace", "wan")  # fetched into the bucket from their public source whether or not this Mac has them


# Likeness for the SDXL image models (WAI-illustrious and its family): a ControlNet that holds a picture's outlines and
# an IP-Adapter, with its image encoder, that makes the model follow a reference picture. Optional: setup/add_likeness.sh.
LIKENESS_CONTROLNET = "controlnet-union-sdxl-promax.safetensors"      # xinsir/controlnet-union-sdxl-1.0, Apache 2.0
LIKENESS_ADAPTER = "ip-adapter-plus_sdxl_vit-h.safetensors"           # h94/IP-Adapter, Apache 2.0
LIKENESS_ENCODER = "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"      # h94/IP-Adapter models/image_encoder
LIKENESS_FILES = (("controlnet", LIKENESS_CONTROLNET), ("ipadapter", LIKENESS_ADAPTER), ("clip_vision", LIKENESS_ENCODER))

# Reference reading for the Krea 2 image models (FinePorn): an identity-edit LoRA that makes the model draw a person
# and a place from pictures of them (conradlocke/krea2-identity-edit, version 2, free for personal non-commercial
# use). It needs the add-on comfyui-krea2edit. Optional: setup/add_likeness.sh.
KREA2_EDIT_LORA = "krea2_identity_edit_v2_r128.safetensors"

# A pose for the Krea 2 image models (FinePorn): a LoRA that makes the model draw a person in the pose of a skeleton
# drawing (thedeoxen/Krea-2-pose-controlnet, Apache 2.0), and the model that finds the skeleton in a picture for
# ComfyUI's own SDPose nodes (Comfy-Org/SDPose, MIT). Neither is part of setup: setup/add_pose.sh gets them.
POSE_LORA = "krea2_turbo_openpose_controlnet.safetensors"   # in loras
POSE_READER = "sdpose_wholebody_fp16.safetensors"           # in checkpoints
