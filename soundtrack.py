"""Sound for a silent video, made from its picture by MMAudio (hkchengrex/MMAudio). Run by MMAudio's own Python, not
Backlot's: studio/sound.py starts it as a separate process, the way studio/ltx.py starts the LTX command.

    python soundtrack.py --video clip.mp4 --out sound.wav --weights models/mmaudio [--prompt "rain on a tin roof"]

It writes one WAV as long as the video (stereo is not made: MMAudio's sound is mono, 44.1 kHz). The lines it prints
that start with "[" are read by Backlot as stages; "step a/b" lines are its progress.

--weights is the folder that holds weights/mmaudio_large_44k_v2.pth, ext_weights/v1-44.pth and
ext_weights/synchformer_state_dict.pth. The two helper models MMAudio fetches from Hugging Face (its CLIP picture
reader and its vocoder) are read from the Hugging Face cache the caller names with HF_HOME, and nothing is downloaded
here: HF_HUB_OFFLINE is set before anything loads.
"""
import argparse
import os
import sys
import wave
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")  # the few operations Metal lacks run on the CPU

MAX_SECONDS = 30  # MMAudio was trained on 8 s clips; far past that its sound drifts


def say(stage):
    print(f"[{stage}] ...", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--weights", required=True)
    ap.add_argument("--prompt", default="")
    ap.add_argument("--negative", default="music, speech, voice")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--steps", type=int, default=25)
    ap.add_argument("--strength", type=float, default=4.5)
    ap.add_argument("--device", default="")
    a = ap.parse_args()
    weights = Path(a.weights)

    say("Loading the sound model")
    import torch
    from mmaudio.eval_utils import ModelConfig, generate, load_video
    from mmaudio.model.flow_matching import FlowMatching
    from mmaudio.model.networks import get_my_mmaudio
    from mmaudio.model.utils.features_utils import FeaturesUtils

    cfg = ModelConfig(model_name="large_44k_v2", model_path=weights / "weights" / "mmaudio_large_44k_v2.pth",
                      vae_path=weights / "ext_weights" / "v1-44.pth", bigvgan_16k_path=None, mode="44k",
                      synchformer_ckpt=weights / "ext_weights" / "synchformer_state_dict.pth")
    for f in (cfg.model_path, cfg.vae_path, cfg.synchformer_ckpt):
        if not f.is_file():
            sys.exit(f"MMAudio's file {f} is missing.")
    device = a.device or ("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu")
    dtype = torch.float32  # half precision is not dependable on Metal, and the model is small

    with torch.inference_mode():
        net = get_my_mmaudio(cfg.model_name).to(device, dtype).eval()
        net.load_weights(torch.load(cfg.model_path, map_location=device, weights_only=True))
        features = FeaturesUtils(tod_vae_ckpt=cfg.vae_path, synchformer_ckpt=cfg.synchformer_ckpt, enable_conditions=True,
                                 mode=cfg.mode, bigvgan_vocoder_ckpt=None, need_vae_encoder=False).to(device, dtype).eval()

        say("Watching the video")
        info = load_video(Path(a.video), MAX_SECONDS, load_all_frames=False)
        seq = cfg.seq_cfg
        seq.duration = info.duration_sec
        net.update_seq_lengths(seq.latent_seq_len, seq.clip_seq_len, seq.sync_seq_len)

        say("Making the sound")
        rng = torch.Generator(device=device)
        rng.manual_seed(a.seed)
        fm = FlowMatching(min_sigma=0, inference_mode="euler", num_steps=a.steps)
        wrapped = net.ode_wrapper
        count = [0]

        def counted(*args, **kw):  # one call per step: the only place the sampler can be watched from outside
            count[0] += 1
            print(f"step {min(count[0], a.steps)}/{a.steps}", flush=True)
            return wrapped(*args, **kw)
        net.ode_wrapper = counted
        audio = generate(info.clip_frames.unsqueeze(0), info.sync_frames.unsqueeze(0), [a.prompt],
                         negative_text=[a.negative], feature_utils=features, net=net, fm=fm, rng=rng,
                         cfg_strength=a.strength)
        samples = audio.float().cpu()[0].squeeze().clamp(-1, 1)

    say("Saving the sound")
    pcm = (samples * 32767).to(torch.int16).numpy().tobytes()
    with wave.open(a.out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(seq.sampling_rate)
        w.writeframes(pcm)
    print(f"Saved to: {a.out} ({info.duration_sec:.2f} s on {device})", flush=True)


if __name__ == "__main__":
    main()
