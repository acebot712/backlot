#!/bin/bash
# Kept for old habits: starts Backlot if needed and opens it. Same as `backlot`.
exec "$(dirname "$0")/bin/backlot" "$@"
