#!/bin/bash
# Sets up the rented machine (ADR 0006): an extra for when this Mac is too slow or too short of memory. Nothing is left
# running at Google Cloud. A machine is created when you switch to it in Backlot's page and deleted, disk and all, when
# Backlot is done with it. This script creates no machine. Run it yourself, signed in with your own gcloud:
#
#     setup/rented_gcloud.sh <project> <zone> <image-family>
#
# It says what it will do and what that costs, and asks first. What it does:
#   1. makes a storage bucket in your project, closed to the public, and copies into it the model files ComfyUI loads,
#      from this Mac's model storage. No picture and no prompt ever goes there. This is the one thing that stays at
#      Google Cloud, and the only standing cost: storage for those files;
#   2. makes an SSH key for Backlot alone, in the Library (.rented/id_ed25519);
#   3. writes rented.json beside config.json, which says what machine to create when you switch.
# Run it again to carry on after a stop, or after adding a Model: files already in the bucket are skipped.
#
# To be rid of it all: gcloud storage rm -r gs://<the bucket>   and delete rented.json.
#
# Other choices, as environment variables: BACKLOT_BUCKET, BACKLOT_MACHINE (the machine's name), BACKLOT_MACHINE_TYPE,
# BACKLOT_DISK_GB, BACKLOT_MAX_HOURS (Google Cloud deletes a machine after this long whatever happens),
# BACKLOT_IMAGE_PROJECT, BACKLOT_RATE (what an hour costs, for the page).
# Checked on 2026-12-27 with an A100 in us-west1-b: image family common-cu129-ubuntu-2404-nvidia-580. Others are listed by:
#     gcloud compute images list --project deeplearning-platform-release --no-standard-images --format='value(family)' | sort -u
set -euo pipefail

project=${1:?Name the Google Cloud project, the zone and the image family: setup/rented_gcloud.sh <project> <zone> <image-family>}
zone=${2:?Name the zone, such as us-west1-b}
family=${3:?Name the image family (one with NVIDIA drivers; the top of this file says how to list them)}
region=${zone%-*}
bucket=${BACKLOT_BUCKET:-$project-backlot-models}
name=${BACKLOT_MACHINE:-backlot-gpu}
type=${BACKLOT_MACHINE_TYPE:-a2-highgpu-1g}
disk=${BACKLOT_DISK_GB:-250}
hours=${BACKLOT_MAX_HOURS:-8}
image_project=${BACKLOT_IMAGE_PROJECT:-deeplearning-platform-release}
rate=${BACKLOT_RATE:-3.75}

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
if [ -x tools/bin/uv ]; then uv=tools/bin/uv; else uv=uv; fi
say() { printf '%s\n' "$*"; }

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

say "This sets up the rented machine for Backlot in project $project. It creates no machine and leaves nothing running."
say "  now      a storage bucket, gs://$bucket in $region, closed to the public, with $(wc -l < "$list" | tr -d ' ') model"
say "           files from $models, about $size GB. No picture and no prompt ever goes there."
say "  cost     storage for those files, a few dollars a month at Google Cloud's standard rate (check it there)."
say "           That is the only thing you pay for while you are not using the machine."
say "  later    when you switch to it in Backlot's page: one machine ($type, image $family, a $disk GB disk)"
say "           in $zone, about \$$rate an hour, deleted with its disk when Backlot is done. Google Cloud deletes it"
say "           after $hours hours whatever happens."
read -r -p "Go ahead? Type yes: " answer
[ "$answer" = yes ] || { say "Nothing was created."; exit 0; }

if gcloud storage buckets describe "gs://$bucket" --project "$project" >/dev/null 2>&1; then
  say "The bucket gs://$bucket is already there."
else
  say "Making the bucket gs://$bucket"
  gcloud storage buckets create "gs://$bucket" --project "$project" --location "$region" \
    --uniform-bucket-level-access --public-access-prevention
fi

say "Copying the model files (about $size GB). This is the long part; run the script again if it stops."
while IFS= read -r rel; do
  [ -n "$rel" ] || continue
  gcloud storage cp --no-clobber "$models/$rel" "gs://$bucket/models/$rel" --project "$project"
done < "$list"

[ -f "$key" ] || ssh-keygen -q -t ed25519 -N "" -C backlot-rented -f "$key"

"$uv" run --quiet python - "$project" "$zone" "$name" "$type" "$family" "$image_project" "$disk" "$bucket" "$hours" "$key" "$rate" <<'PY'
import json, sys
from pathlib import Path
project, zone, name, kind, family, image_project, disk, bucket, hours, key, rate = sys.argv[1:]
Path("rented.json").write_text(json.dumps({
    "provider": "gcloud", "project": project, "zone": zone, "instance": name, "machine_type": kind, "image_family": family,
    "image_project": image_project, "disk_gb": int(disk), "bucket": bucket, "max_hours": int(hours), "user": "backlot",
    "key": key, "rate": float(rate), "idle_minutes": 15}, indent=1) + "\n")
PY
say "Done. No machine exists. Restart Backlot (backlot restart), then click \"On this Mac\" at the top of the page to"
say "use the rented machine; the first time, it builds ComfyUI there, which takes longer than later starts."
