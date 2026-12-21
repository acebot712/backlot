"""Manual check that Backlot can run ComfyUI headless. Loads no model weights and queues nothing; run it by hand, not in
the smoke test, because it starts the real ComfyUI (about 20 s).

It starts ComfyUI with the config's ComfyUI and Python on a spare port, with every folder it writes in a temporary folder
and a temporary model storage that holds only a link to a FLUX model, then checks that /system_stats answers and that
ComfyUI's UNETLoader lists the FLUX files, including the one it can only find through Backlot's extra model paths file.
Then it stops ComfyUI.

Run: uv run python comfyui_check.py [config.json] [--port 8190]
Without a config it uses an existing install's locations (config.LEGACY) and writes no config.
"""
import argparse
import json
import socket
import sys
import tempfile
from pathlib import Path

import comfyui
import config

KLEIN = "flux3-image-klein-bf16.safetensors"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", nargs="?")
    ap.add_argument("--port", type=int, default=None)
    args = ap.parse_args()
    if args.config:
        cfg = config.load(args.config)
    else:
        cfg = {k: v if k in config.NUMBERS else Path(v).expanduser() for k, v in config.LEGACY.items()}
        cfg["models"] = Path(cfg["models"])
    port = args.port or cfg["comfyui_port"]
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            sys.exit(f"Port {port} is in use; pick a spare one with --port.")
    klein = next((p for p in [Path(cfg["models"]) / "diffusion_models" / KLEIN, Path(cfg["comfyui"]) / "models" / "diffusion_models" / KLEIN]
                  if p.is_file()), None)
    if not klein:
        sys.exit(f"{KLEIN} is not in model storage or in ComfyUI's models folder.")
    ok = True
    with tempfile.TemporaryDirectory(prefix="backlot-comfyui-check-") as tmp:
        t = Path(tmp)
        models = t / "models"
        (models / "diffusion_models").mkdir(parents=True)
        probe = "backlot-probe-" + KLEIN
        (models / "diffusion_models" / probe).symlink_to(klein)  # a link: nothing is copied or loaded
        c = comfyui.ComfyUI(dict(cfg, comfyui_port=port, images=t / "images", models=models), t / "state")
        print("Starting:", " ".join(c.command()))
        try:
            c.ensure(on_stage=print, timeout=120)
            stats = c.call("/system_stats")
            print("PASS /system_stats answers:", stats.get("system", {}).get("comfyui_version"), stats.get("devices", [{}])[0].get("type"))
            names = c.call("/object_info/UNETLoader")["UNETLoader"]["input"]["required"]["unet_name"]
            names = names[0] if isinstance(names[0], list) else names[1].get("options", [])
            for want, why in ((KLEIN, "FLUX Klein listed"), (probe, "model storage read through the extra model paths file")):
                hit = want in names
                ok &= hit
                print(("PASS " if hit else "FAIL ") + why + f": {want}")
            print("extra model paths file:\n" + c.paths_file.read_text())
        finally:
            c.stop()
            print("Stopped; ComfyUI still answering:", c.up())
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
