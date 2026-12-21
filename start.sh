#!/bin/bash
# Starts Local Studio if needed and opens it. Safe to run any number of times.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$(dirname "$0")"
if ! curl -s -m 2 http://127.0.0.1:8188/system_stats >/dev/null; then
  open -g -a "Comfy Desktop" && touch .opened-comfy   # stop.sh quits it again only in this case
fi
if ! curl -s -m 2 http://127.0.0.1:8765/api/jobs >/dev/null; then
  nohup uv run python server.py >> studio.log 2>&1 &
  for i in $(seq 1 40); do curl -s -m 1 http://127.0.0.1:8765/api/jobs >/dev/null && break; sleep 0.5; done
fi
open http://127.0.0.1:8765
