#!/bin/bash
# Takes down everything Backlot has at Google Cloud, in one command: every machine of Backlot's that is still there, the
# helper machine if one is left, and the storage bucket with the model files. Nothing else in the project is touched:
# only machines labelled as Backlot's or named after it, and the one bucket. It also removes rented.json and the SSH
# key Backlot made, so Backlot goes back to this Mac alone. Run it yourself, signed in with your own gcloud:
#
#     setup/rented_down.sh <project>
#
# It lists what it found and what that will mean, and asks first. Setting up again is setup/rented_gcloud.sh: the
# model files are then put in the bucket again, which is the long part (the ones from this Mac are an upload).
set -euo pipefail

project=${1:?Name the Google Cloud project: setup/rented_down.sh <project>}
bucket=${BACKLOT_BUCKET:-$project-backlot-models}
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
say() { printf '%s\n' "$*"; }

machines=$(gcloud compute instances list --project "$project" \
  --filter 'labels.purpose=backlot-comfyui OR name~^backlot-' --format 'value(name,zone.basename())')
size=""
if gcloud storage buckets describe "gs://$bucket" --project "$project" >/dev/null 2>&1; then
  size=$(gcloud storage du -s "gs://$bucket" --project "$project" 2>/dev/null | awk '{printf "%.0f GB", $1 / 1073741824}')
fi

say "This removes what Backlot has in project $project. Nothing else there is touched."
if [ -n "$machines" ]; then
  say "  machines, deleted with their disks:"
  printf '%s\n' "$machines" | while read -r name zone; do say "    $name in $zone"; done
else
  say "  machines: none found."
fi
if [ -n "$size" ]; then
  say "  the bucket gs://$bucket and every model file in it ($size). This cannot be undone: setting up again puts them back."
else
  say "  the bucket gs://$bucket: not found."
fi
say "  on this Mac: rented.json and the SSH key Backlot made. The model files on this Mac are not touched."
read -r -p "Go ahead? Type yes: " answer
[ "$answer" = yes ] || { say "Nothing was removed."; exit 0; }

printf '%s\n' "$machines" | while read -r name zone; do
  [ -n "$name" ] || continue
  say "Deleting the machine $name in $zone"
  gcloud compute instances delete "$name" --project "$project" --zone "$zone" --delete-disks all --quiet
done
if [ -n "$size" ]; then
  say "Deleting the bucket gs://$bucket"
  gcloud storage rm -r "gs://$bucket" --project "$project" --quiet
fi
read -r library < <(if [ -x tools/bin/uv ]; then tools/bin/uv run --quiet python -c 'import config; print(config.load("config.json", write=False)["library"])'; else uv run --quiet python -c 'import config; print(config.load("config.json", write=False)["library"])'; fi)
rm -f rented.json "$library/.rented/id_ed25519" "$library/.rented/id_ed25519.pub"
say "Done. Backlot works on this Mac alone again. Restart it (backlot restart) so it stops offering the rented machine."
left=$(gcloud compute instances list --project "$project" --filter 'labels.purpose=backlot-comfyui OR name~^backlot-' --format 'value(name)')
[ -z "$left" ] && say "Checked: no machine of Backlot's is left in the project." || say "Still there, look at these: $left"
