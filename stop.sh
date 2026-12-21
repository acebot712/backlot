#!/bin/bash
# Stops Local Studio cleanly: cancels jobs and stops the headless ComfyUI the studio started (never Comfy Desktop).
# Safe to run when nothing is running.
cd "$(dirname "$0")"
if curl -s -m 2 -X POST http://127.0.0.1:8765/api/quit >/dev/null; then
  for i in $(seq 1 20); do curl -s -m 1 http://127.0.0.1:8765/api/jobs >/dev/null || break; sleep 0.5; done
fi
pkill -f "$PWD/.venv/bin/python server.py" 2>/dev/null   # fallback if the server was unresponsive
echo "Local Studio stopped."
