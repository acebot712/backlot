#!/bin/bash
# What a rented machine runs, as root, when it starts (ADR 0006). Backlot hands it over as the machine's startup script
# each time it creates one (studio/places.py); nobody runs it by hand. The machine lives for one use and is then deleted.
#
# It makes the machine a ComfyUI for Backlot and nothing else:
#   1. ComfyUI and Backlot's two add-ons, at the versions this Mac runs, with their Python. Built once, then kept as one
#      file in the Creator's bucket (env/...) and unpacked from there by every later machine, which takes a minute or two;
#   2. ComfyUI listening on the machine's own localhost only. Backlot reaches it through SSH, nothing else is open;
#   3. /opt/backlot/bring, which copies the model files a Job needs from the bucket (Backlot asks for them by name);
#   4. the machine turns itself off when nothing has been connected over SSH, and ComfyUI has had nothing to do, for
#      30 minutes. Backlot deletes a machine it finds turned off.
# No picture and no prompt is written to the bucket: only this file's one archive of code.
# Its log is /var/log/backlot-boot.log on the machine.
set -uo pipefail
exec >> /var/log/backlot-boot.log 2>&1
echo "backlot boot: $(date -u)"

comfy_commit=a75193d3fb7218b5bc53d8be6f2542a6cbcc5def      # ComfyUI v0.49.3, as setup/tools.py
ipadapter_commit=a0f451a5113cf9becb0847b92884cb10cbdec0ef  # as setup/add_likeness.sh
krea_commit=13ef60f20828949becada815d3cbc371eb5ccaab
home=/opt/backlot
meta() { curl -s -f -H 'Metadata-Flavor: Google' "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"; }
bucket=$(meta backlot-bucket)
kept="gs://$bucket/env/comfyui-${comfy_commit:0:12}-${ipadapter_commit:0:8}-${krea_commit:0:8}.tar"

mkdir -p "$home/made"
echo "$bucket" > "$home/bucket"
id comfy >/dev/null 2>&1 || useradd --system --home-dir "$home" --shell /usr/sbin/nologin comfy

# what the image lacks: git, the two libraries OpenCV loads, and a compiler for what builds itself when first used
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git libgl1 libglib2.0-0 build-essential

if [ ! -x "$home/ComfyUI/.venv/bin/python" ]; then
  if gcloud storage ls "$kept" >/dev/null 2>&1; then
    echo "unpacking ComfyUI from $kept"
    gcloud storage cat "$kept" | tar -x -C "$home"
  else
    echo "building ComfyUI (the first machine does this once)"
    export HOME=/root UV_INSTALL_DIR="$home/bin" UV_PYTHON_INSTALL_DIR="$home/python" UV_CACHE_DIR=/tmp/uv-cache UV_NO_MODIFY_PATH=1
    curl -LsSf https://astral.sh/uv/install.sh | sh
    uv="$home/bin/uv"
    get() {  # get <git url> <commit> <folder>
      git clone --quiet "$1" "$3" && git -C "$3" checkout --quiet "$2"
    }
    get https://github.com/Comfy-Org/ComfyUI.git "$comfy_commit" "$home/ComfyUI" \
      && get https://github.com/cubiq/ComfyUI_IPAdapter_plus.git "$ipadapter_commit" "$home/ComfyUI/custom_nodes/ComfyUI_IPAdapter_plus" \
      && get https://github.com/lbouaraba/comfyui-krea2edit.git "$krea_commit" "$home/ComfyUI/custom_nodes/comfyui-krea2edit" \
      && get https://github.com/ostris/ComfyUI-Krea2-Ostris-Edit.git 7756566160c4a1b24bb1bd9f0ff3ced1a83d7547 "$home/ComfyUI/custom_nodes/comfyui-krea2-ostris-edit" \
      && cd "$home/ComfyUI" \
      && "$uv" venv --quiet --python 3.13 .venv \
      && "$uv" pip install --quiet --python .venv/bin/python torch torchvision torchaudio \
      && "$uv" pip install --quiet --python .venv/bin/python -r requirements.txt \
      && for extra in custom_nodes/*/requirements.txt; do
           [ ! -f "$extra" ] || "$uv" pip install --quiet --python .venv/bin/python -r "$extra" || exit 1
         done \
      && .venv/bin/python -c 'import torch; assert torch.cuda.is_available()' \
      && tar -c -C "$home" ComfyUI python bin | gcloud storage cp - "$kept" \
      && echo "kept as $kept" \
      || echo "BUILD FAILED: ComfyUI will not start"
    cd /
  fi
fi
mkdir -p "$home/ComfyUI/input" "$home/ComfyUI/temp"
chown -R comfy: "$home"

cat > "$home/bring" <<'BRING'
#!/bin/bash
# bring <folder/name>...: copy these model files from the bucket, skipping the ones already here
set -euo pipefail
bucket=$(cat /opt/backlot/bucket)
for rel in "$@"; do
  case "$rel" in *..*|/*) echo "not a model file: $rel" >&2; exit 2;; esac
  dest="/opt/backlot/ComfyUI/models/$rel"
  [ -s "$dest" ] && continue
  mkdir -p "$(dirname "$dest")"
  gcloud storage cp --quiet "gs://$bucket/models/$rel" "$dest.part"
  mv "$dest.part" "$dest"
done
BRING
chmod 755 "$home/bring"

cat > /etc/systemd/system/backlot-comfyui.service <<UNIT
[Unit]
Description=ComfyUI for Backlot
After=network-online.target

[Service]
User=comfy
WorkingDirectory=$home/ComfyUI
ExecStart=$home/ComfyUI/.venv/bin/python main.py --listen 127.0.0.1 --port 8188 --output-directory $home/made --disable-auto-launch --disable-all-custom-nodes --whitelist-custom-nodes ComfyUI_IPAdapter_plus comfyui-krea2edit comfyui-krea2-ostris-edit
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

cat > /usr/local/bin/backlot-idle <<'IDLE'
#!/bin/bash
# Off when nothing has been connected over SSH and ComfyUI has had nothing to do for 30 minutes: the guard for when
# the Mac sleeps or loses its network. Backlot's own is 15 minutes, and it deletes a machine it finds turned off.
stamp=/run/backlot-used
busy=no
ss -Htn state established '( sport = :22 )' | grep -q . && busy=yes
curl -s -m 5 http://127.0.0.1:8188/queue | python3 -c 'import json,sys; q=json.load(sys.stdin); sys.exit(0 if q["queue_running"] or q["queue_pending"] else 1)' 2>/dev/null && busy=yes
if [ "$busy" = yes ] || [ ! -e "$stamp" ]; then touch "$stamp"; exit 0; fi
[ -n "$(find "$stamp" -mmin +30)" ] && shutdown -h now
exit 0
IDLE
chmod 755 /usr/local/bin/backlot-idle
cat > /etc/systemd/system/backlot-idle.service <<'UNIT'
[Unit]
Description=Turn the machine off when Backlot has not used it for 30 minutes

[Service]
Type=oneshot
ExecStart=/usr/local/bin/backlot-idle
UNIT
cat > /etc/systemd/system/backlot-idle.timer <<'UNIT'
[Unit]
Description=Check every 5 minutes whether Backlot still uses the machine

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
UNIT

# Ubuntu installs its security updates soon after a machine starts, then restarts the services that use what changed.
# That stopped ComfyUI in the middle of a Job twice on 2026-12-28. The updates stay; Backlot's services are left alone.
mkdir -p /etc/needrestart/conf.d
echo '$nrconf{override_rc}{qr(^backlot-)} = 0;' > /etc/needrestart/conf.d/backlot.conf

# A connection from a Mac that went to sleep is dropped after three minutes, so it does not count as in use
mkdir -p /etc/ssh/sshd_config.d
printf 'ClientAliveInterval 60\nClientAliveCountMax 3\n' > /etc/ssh/sshd_config.d/backlot.conf
systemctl daemon-reload
systemctl reload ssh 2>/dev/null || systemctl reload sshd 2>/dev/null || true
systemctl enable --quiet backlot-comfyui.service backlot-idle.timer
systemctl start backlot-idle.timer backlot-comfyui.service
echo "backlot boot done: $(date -u)"
