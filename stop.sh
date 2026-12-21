#!/bin/bash
# Kept for old habits: stops Backlot cleanly. Same as `backlot stop`.
exec "$(dirname "$0")/bin/backlot" stop "$@"
