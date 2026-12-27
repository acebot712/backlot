#!/bin/bash
# Sets up the rented machine (ADR 0006): one Google Cloud machine with a GPU that runs the same ComfyUI, add-ons and
# model files as this Mac, for Backlot to send ComfyUI work to when you switch to it. Run it yourself, signed in to
# Google Cloud with your own gcloud:
#
#     setup/rented_gcloud.sh <project> <zone> <image-family>
#
# It says what it will create and what that costs, and asks before it creates anything. What it does:
#   1. makes an SSH key for Backlot alone, in the Library (.rented/id_ed25519);
#   2. creates the machine (default: backlot-gpu, a2-highgpu-1g with one A100, a 200 GB balanced disk);
#   3. installs ComfyUI and Backlot's two add-ons on it, at the versions this Mac runs, listening on the machine's own
#      localhost only. Nothing on it is open to the internet but SSH;
#   4. copies the model files ComfyUI loads from this Mac's model storage, over SSH. No download and no token there;
#   5. makes the machine turn itself off when nothing has been connected to it for 30 minutes;
#   6. writes rented.json beside config.json and turns the machine off. Backlot turns it on when you switch to it.
# Run it again to carry on after a stop: every step skips what is already done. Nothing here is deleted, ever; to stop
# paying for the disk, delete the machine at Google Cloud yourself.
#
# Other choices, as environment variables: BACKLOT_MACHINE (its name), BACKLOT_MACHINE_TYPE, BACKLOT_DISK_GB,
# BACKLOT_IMAGE_PROJECT (default deeplearning-platform-release), BACKLOT_RATE (what an hour costs, for the page).
# Checked on 2026-12-27 with an A100 in us-west1-b: image family common-cu129-ubuntu-2404-nvidia-580. Others are listed by:
#     gcloud compute images list --project deeplearning-platform-release --no-standard-images --format='value(family)' | sort -u
set -euo pipefail

project=${1:?Name the Google Cloud project, the zone and the image family: setup/rented_gcloud.sh <project> <zone> <image-family>}
zone=${2:?Name the zone, such as us-west1-b}
family=${3:?Name the image family (one with NVIDIA drivers; the top of this file says how to list them)}
name=${BACKLOT_MACHINE:-backlot-gpu}
type=${BACKLOT_MACHINE_TYPE:-a2-highgpu-1g}
disk=${BACKLOT_DISK_GB:-200}
image_project=${BACKLOT_IMAGE_PROJECT:-deeplearning-platform-release}
rate=${BACKLOT_RATE:-3.67}
user=backlot
comfy_commit=a75193d3fb7218b5bc53d8be6f2542a6cbcc5def   # ComfyUI v0.49.3, as setup/tools.py
ipadapter_commit=a0f451a5113cf9becb0847b92884cb10cbdec0ef  # as setup/add_likeness.sh
krea_commit=13ef60f20828949becada815d3cbc371eb5ccaab

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
if [ -x tools/bin/uv ]; then uv=tools/bin/uv; else uv=uv; fi
say() { printf '%s\n' "$*"; }
gc() { gcloud compute instances "$@" --project "$project" --zone "$zone"; }

read -r library models < <("$uv" run --quiet python -c 'import config; c = config.load("config.json", write=False); print(c["library"], c["models"])')
keep="$library/.rented"
key="$keep/id_ed25519"
mkdir -p "$keep"

# The model files ComfyUI loads, each as <folder>/<name> under model storage, for the ones that are on this Mac
list="$keep/files.txt"
"$uv" run --quiet python - "$models" > "$list" <<'PY'
import sys
from pathlib import Path
import comfyui
from model_files import FILES, KREA2_EDIT_LORA, LIKENESS_FILES
root, seen = Path(sys.argv[1]), []
want = [(f, name) for files in FILES.values() for kind, name in files for f in comfyui.MODEL_FOLDERS[kind]]
want += list(LIKENESS_FILES) + [("loras", KREA2_EDIT_LORA)]
for folder, name in want:
    rel = f"{folder}/{name}"
    if (root / rel).is_file() and rel not in seen:
        seen.append(rel)
print("\n".join(seen))
PY
size=$(cd "$models" && tr '\n' '\0' < "$list" | xargs -0 du -ck 2>/dev/null | tail -1 | awk '{printf "%.0f", $1 / 1048576}')

say "This sets up a rented machine for Backlot in project $project, zone $zone:"
say "  machine   $name, $type, image family $family"
say "  disk      $disk GB balanced: about \$$((disk / 10)) a month, whether the machine is on or off"
say "  running   about \$$rate an hour while it is on. This script leaves it on for as long as the copy takes,"
say "            then turns it off"
say "  copied    $(wc -l < "$list" | tr -d ' ') model files, about $size GB, from $models over SSH"
say "Prices are the ones noted on 2026-12-27; check them at Google Cloud. Nothing is created until you say yes."
read -r -p "Create it? Type yes: " answer
[ "$answer" = yes ] || { say "Nothing was created."; exit 0; }

[ -f "$key" ] || ssh-keygen -q -t ed25519 -N "" -C backlot-rented -f "$key"

if gc describe "$name" --format='value(status)' >/dev/null 2>&1; then
  say "The machine $name is already there."
  [ "$(gc describe "$name" --format='value(status)')" = RUNNING ] || gc start "$name" --quiet
else
  say "Creating $name"
  gc create "$name" --machine-type "$type" --image-family "$family" --image-project "$image_project" \
    --boot-disk-size "${disk}GB" --boot-disk-type pd-balanced --maintenance-policy TERMINATE \
    --metadata "install-nvidia-driver=True,ssh-keys=$user:$(cat "$key.pub")" --labels purpose=backlot-comfyui --quiet
fi

ip=$(gc describe "$name" --format='value(networkInterfaces[0].accessConfigs[0].natIP)')
# How this script reaches it, written down once so ssh and rsync use the same (Backlot keeps its own, in places.py)
printf 'Host backlot-rented\n  HostName %s\n  User %s\n  IdentityFile "%s"\n  IdentitiesOnly yes\n  BatchMode yes\n  ConnectTimeout 10\n  ServerAliveInterval 15\n  StrictHostKeyChecking accept-new\n  UserKnownHostsFile "%s"\n  HostKeyAlias backlot-rented\n' \
  "$ip" "$user" "$key" "$keep/known_hosts" > "$keep/ssh_config"
far() { ssh -F "$keep/ssh_config" backlot-rented "$@"; }
say "Waiting for the machine to take SSH at $ip"
for _ in $(seq 1 60); do far true 2>/dev/null && break; sleep 5; done
far true

say "Installing ComfyUI on the machine"
far bash -s -- "$comfy_commit" "$ipadapter_commit" "$krea_commit" <<'FAR'
set -euo pipefail
comfy_commit=$1 ipadapter_commit=$2 krea_commit=$3
home=$HOME
get() {  # get <git url> <commit> <folder>
  [ -d "$3/.git" ] || git clone --quiet "$1" "$3"
  git -C "$3" fetch --quiet origin "$2" 2>/dev/null || true
  git -C "$3" checkout --quiet "$2"
}
# what the image lacks: git, the two libraries OpenCV loads, and a compiler for what builds itself when first used
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git libgl1 libglib2.0-0 build-essential
command -v uv >/dev/null || [ -x "$home/.local/bin/uv" ] || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$home/.local/bin:$PATH"
get https://github.com/Comfy-Org/ComfyUI.git "$comfy_commit" "$home/ComfyUI"
get https://github.com/cubiq/ComfyUI_IPAdapter_plus.git "$ipadapter_commit" "$home/ComfyUI/custom_nodes/ComfyUI_IPAdapter_plus"
get https://github.com/lbouaraba/comfyui-krea2edit.git "$krea_commit" "$home/ComfyUI/custom_nodes/comfyui-krea2edit"
cd "$home/ComfyUI"
[ -x .venv/bin/python ] || uv venv --quiet --python 3.13 .venv
uv pip install --quiet --python .venv/bin/python torch torchvision torchaudio
uv pip install --quiet --python .venv/bin/python -r requirements.txt
for extra in custom_nodes/*/requirements.txt; do
  [ -f "$extra" ] && uv pip install --quiet --python .venv/bin/python -r "$extra"
done
mkdir -p "$home/made"

# ComfyUI: on the machine's own localhost only, with only Backlot's add-ons, and nothing kept from the last time it ran
sudo tee /etc/systemd/system/backlot-comfyui.service >/dev/null <<UNIT
[Unit]
Description=ComfyUI for Backlot
After=network-online.target

[Service]
User=$USER
WorkingDirectory=$home/ComfyUI
ExecStartPre=/bin/sh -c 'mkdir -p $home/made $home/ComfyUI/input $home/ComfyUI/temp && find $home/made $home/ComfyUI/input $home/ComfyUI/temp -mindepth 1 -delete'
ExecStart=$home/ComfyUI/.venv/bin/python main.py --listen 127.0.0.1 --port 8188 --output-directory $home/made --disable-auto-launch --disable-all-custom-nodes --whitelist-custom-nodes ComfyUI_IPAdapter_plus comfyui-krea2edit
Restart=on-failure

[Install]
WantedBy=multi-user.target
UNIT

# The machine turns itself off when nothing has been connected over SSH, and ComfyUI has had nothing to do, for 30
# minutes. This is the guard for when this Mac sleeps or loses its network; Backlot's own is 15 minutes.
sudo tee /usr/local/bin/backlot-idle >/dev/null <<'IDLE'
#!/bin/bash
stamp=/run/backlot-used
busy=no
ss -Htn state established '( sport = :22 )' | grep -q . && busy=yes
curl -s -m 5 http://127.0.0.1:8188/queue | python3 -c 'import json,sys; q=json.load(sys.stdin); sys.exit(0 if q["queue_running"] or q["queue_pending"] else 1)' 2>/dev/null && busy=yes
if [ "$busy" = yes ] || [ ! -e "$stamp" ]; then touch "$stamp"; exit 0; fi
[ -n "$(find "$stamp" -mmin +30)" ] && shutdown -h now
exit 0
IDLE
sudo chmod +x /usr/local/bin/backlot-idle
sudo tee /etc/systemd/system/backlot-idle.service >/dev/null <<'UNIT'
[Unit]
Description=Turn the machine off when Backlot has not used it for 30 minutes

[Service]
Type=oneshot
ExecStart=/usr/local/bin/backlot-idle
UNIT
sudo tee /etc/systemd/system/backlot-idle.timer >/dev/null <<'UNIT'
[Unit]
Description=Check every 5 minutes whether Backlot still uses the machine

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
UNIT
# A connection from a Mac that went to sleep is dropped after three minutes, so it does not count as in use
sudo mkdir -p /etc/ssh/sshd_config.d
printf 'ClientAliveInterval 60\nClientAliveCountMax 3\n' | sudo tee /etc/ssh/sshd_config.d/backlot.conf >/dev/null
sudo systemctl daemon-reload
sudo systemctl reload ssh 2>/dev/null || sudo systemctl reload sshd
sudo systemctl enable --quiet backlot-comfyui.service backlot-idle.timer
sudo systemctl start backlot-idle.timer
FAR

say "Copying the model files (about $size GB). This is the long part; run the script again if it stops."
rsync -a --partial --progress --files-from="$list" -e "ssh -F '$keep/ssh_config'" "$models/" "backlot-rented:ComfyUI/models/"

say "Starting ComfyUI on the machine and asking it what it has"
far sudo systemctl restart backlot-comfyui.service
for _ in $(seq 1 60); do far curl -s -m 5 -o /dev/null http://127.0.0.1:8188/system_stats && break; sleep 5; done
far curl -s -m 5 http://127.0.0.1:8188/system_stats | "$uv" run --quiet python -c 'import json,sys; d=json.load(sys.stdin)["devices"][0]; print("  it answers, on", d["name"], "with", round(d["vram_total"] / 2**30), "GB")'

"$uv" run --quiet python - "$project" "$zone" "$name" "$user" "$key" "$rate" <<'PY'
import json, sys
from pathlib import Path
project, zone, name, user, key, rate = sys.argv[1:]
Path("rented.json").write_text(json.dumps({"provider": "gcloud", "project": project, "zone": zone, "instance": name, "user": user,
                                           "key": key, "rate": float(rate), "idle_minutes": 15, "output": f"/home/{user}/made"}, indent=1) + "\n")
PY
say "Turning the machine off. It costs only its disk until you switch to it."
gc stop "$name" --quiet
say "Done. Restart Backlot (backlot restart), then click \"On this Mac\" at the top of the page to use the rented machine."
