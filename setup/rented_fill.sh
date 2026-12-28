#!/bin/bash
# What the small helper machine runs (setup/rented_gcloud.sh creates it and deletes it): it fetches each model file
# that has a public source straight into the bucket, inside Google Cloud, so those files never go up from the Mac.
# It has no graphics card and holds nothing: each file is streamed from its source into the bucket. When it is done
# it writes which files failed, if any, and the script that made it deletes it. Google Cloud deletes it after 3 hours
# whatever happens.
set -u
meta() { curl -s -H 'Metadata-Flavor: Google' "http://metadata.google.internal/computeMetadata/v1/instance/$1"; }
bucket=$(meta attributes/backlot-bucket)
failed=""
gcloud storage cat "gs://$bucket/setup/fetch.tsv" > /tmp/fetch.tsv || failed="the list of files"
while IFS=$'\t' read -r rel url; do
  [ -n "$rel" ] || continue
  if gcloud storage ls "gs://$bucket/models/$rel" >/dev/null 2>&1; then continue; fi
  ok=""
  for try in 1 2 3; do
    if curl -sS -L --fail --retry 5 "$url" | gcloud storage cp - "gs://$bucket/models/$rel"; then ok=yes; break; fi
    gcloud storage rm "gs://$bucket/models/$rel" >/dev/null 2>&1   # a part of a file is worse than none
    sleep 10
  done
  [ -n "$ok" ] || failed="$failed $rel"
done < /tmp/fetch.tsv
printf '%s\n' "$failed" | gcloud storage cp - "gs://$bucket/setup/fill.done"
# the script that made this machine deletes it on reading that; it cannot delete itself (it is given the bucket only)
