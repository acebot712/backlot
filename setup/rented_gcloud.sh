#!/bin/bash
# Sets up the rented machine (ADR 0006): an extra for when this Mac is too slow or too short of memory. Nothing is left
# running at Google Cloud. A machine is created when you switch to it in Backlot's page and deleted, disk and all, when
# Backlot is done with it. This script creates no machine. Run it yourself, signed in with your own gcloud:
#
#     setup/rented_gcloud.sh <project> <zone> <image-family>
#
# It says what it will do and what that costs, and asks first. What it does:
#   1. makes a storage bucket in your project, closed to the public, and puts into it the model files ComfyUI loads.
#      A file with a public source (setup/sources.py) is fetched inside Google Cloud, at its speed, by a small helper
#      machine with no graphics card, which exists for those minutes and deletes itself; the rest (the fine-tunes from
#      Civitai, FLUX Klein's files, a Character's own LoRAs) are copied from this Mac's model storage. No picture and
#      no prompt ever goes there. The bucket is the one thing that stays at Google Cloud, and the only standing cost.
#      The project's default compute account is given that one bucket, so the machines can read it;
#   2. makes an SSH key for Backlot alone, in the Library (.rented/id_ed25519);
#   3. writes rented.json beside config.json, which says what machine to create when you switch.
# Run it again to carry on after a stop, or after adding a Model: files already in the bucket are skipped.
#
# To be rid of it all, in one command: setup/rented_down.sh <project>
#
# To put in only what some Models need, name them: BACKLOT_ONLY="fineporn dasiwa" setup/rented_gcloud.sh ...
# (their ids as GET /api/kernel/options lists them). Run it again later with more, or with none for everything.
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

# The model files the bucket should hold, each as <folder>/<name> under model storage, for the ones on this Mac:
# those with a public source are fetched inside Google Cloud, the rest are copied from here
list="$keep/files.txt"
fetch="$keep/fetch.tsv"
"$uv" run --quiet python - "$models" "$list" "$fetch" ${BACKLOT_ONLY:-} <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "setup")
import sources
models, mine, theirs, only = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
there, here = sources.split(sources.wanted(models, only))
Path(mine).write_text("".join(r + "\n" for r in here))
Path(theirs).write_text("".join(f"{r}\t{u}\n" for r, u in there))
PY
gb() { (cd "$models" && tr '\n' '\0' | xargs -0 du -ck 2>/dev/null | tail -1 | awk '{printf "%.0f", $1 / 1048576}'); }
size=$(gb < "$list")
fetched=$(cut -f1 "$fetch" | gb)
helper=${BACKLOT_HELPER:-backlot-fill}

say "This sets up the rented machine for Backlot in project $project. It creates no machine and leaves nothing running."
say "  now      a storage bucket, gs://$bucket in $region, closed to the public. No picture and no prompt ever goes there."
say "           $(wc -l < "$fetch" | tr -d ' ') model files, about $fetched GB, are fetched inside Google Cloud from their public sources by a small"
say "           helper machine with no graphics card (a few cents an hour), which deletes itself when it is done."
say "           $(wc -l < "$list" | tr -d ' ') model files, about $size GB, are copied from $models: the long part."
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

# The project's own machines read the model files from this bucket and the helper writes to it: they act as the
# project's default compute account, which is given this one bucket and nothing else. Without it both are refused
# (the first real run, 2026-12-27: the helper fetched nothing until this was added).
number=$(gcloud projects describe "$project" --format='value(projectNumber)')
gcloud storage buckets add-iam-policy-binding "gs://$bucket" --project "$project" \
  --member "serviceAccount:$number-compute@developer.gserviceaccount.com" --role roles/storage.objectAdmin >/dev/null

if [ -s "$fetch" ]; then
  say "Starting the helper machine $helper, which fetches about $fetched GB into the bucket while this Mac copies its part."
  gcloud storage rm "gs://$bucket/setup/fill.done" --project "$project" >/dev/null 2>&1 || true
  gcloud storage cp "$fetch" "gs://$bucket/setup/fetch.tsv" --project "$project"
  gcloud compute instances describe "$helper" --project "$project" --zone "$zone" >/dev/null 2>&1 || \
    gcloud compute instances create "$helper" --project "$project" --zone "$zone" --machine-type e2-standard-2 \
      --image-family debian-12 --image-project debian-cloud --boot-disk-size 20GB --scopes storage-rw \
      --max-run-duration 3h --instance-termination-action DELETE \
      --metadata "backlot-bucket=$bucket" --metadata-from-file startup-script=setup/rented_fill.sh
fi

say "Copying the model files from this Mac (about $size GB). This is the long part; run the script again if it stops."
while IFS= read -r rel; do
  [ -n "$rel" ] || continue
  gcloud storage cp --no-clobber "$models/$rel" "gs://$bucket/models/$rel" --project "$project"
done < "$list"

if [ -s "$fetch" ]; then
  say "Waiting for the helper machine to finish (it is deleted then; Google Cloud deletes it after 3 hours whatever happens)."
  for _ in $(seq 1 180); do
    gcloud storage ls "gs://$bucket/setup/fill.done" --project "$project" >/dev/null 2>&1 && break
    sleep 20
  done
  missed=$(gcloud storage cat "gs://$bucket/setup/fill.done" --project "$project" 2>/dev/null || echo "its report")
  gcloud compute instances delete "$helper" --project "$project" --zone "$zone" --quiet >/dev/null 2>&1 || true
  if [ -n "$(printf '%s' "$missed" | tr -d ' \n')" ]; then
    say "The helper machine could not fetch: $missed"
    say "Copying those from this Mac instead."
    cut -f1 "$fetch" | while IFS= read -r rel; do
      gcloud storage cp --no-clobber "$models/$rel" "gs://$bucket/models/$rel" --project "$project"
    done
  fi
fi

[ -f "$key" ] || ssh-keygen -q -t ed25519 -N "" -C backlot-rented -f "$key"

"$uv" run --quiet python - "$project" "$zone" "$name" "$type" "$family" "$image_project" "$disk" "$bucket" "$hours" "$key" "$rate" <<'PY'
import json, os, sys
from pathlib import Path
project, zone, name, kind, family, image_project, disk, bucket, hours, key, rate = sys.argv[1:]
Path("rented.json").write_text(json.dumps({
    "provider": "gcloud", "project": project, "zone": zone, "instance": name, "machine_type": kind, "image_family": family,
    "image_project": image_project, "disk_gb": int(disk), "bucket": bucket, "max_hours": int(hours), "user": "backlot",
    "key": key, "rate": float(rate), "idle_minutes": 15,
    # where else a machine is asked for when the zone has none free (places.GoogleCloud.zones); BACKLOT_ZONES to change
    "zones": [zone] + [z for z in (os.environ.get("BACKLOT_ZONES") or "us-west4-b us-west3-b us-central1-a us-central1-b us-central1-c us-central1-f us-east1-b").split() if z != zone]},
    indent=1) + "\n")
PY
say "Done. No machine exists. Restart Backlot (backlot restart), then click \"On this Mac\" at the top of the page to"
say "use the rented machine; the first time, it builds ComfyUI there, which takes longer than later starts."
