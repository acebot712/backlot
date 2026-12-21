#!/bin/bash
# backlot uninstall (bin/backlot runs this as: setup/uninstall.sh <Backlot's folder>).
#
# Removed without asking: Backlot's tools and environments (tools/: uv, ffmpeg, ComfyUI, the LTX runner, their Python
# environments and caches; .venv), its runtime files (pid files, backlot.log, .test/) and the backlot link in
# ~/.local/bin when it points here. A ComfyUI or LTX runner that config.json points at outside Backlot's folder is
# left alone. Then two questions, each answered No unless the Creator types yes: delete the downloaded models, and
# delete the Library. Nothing is deleted until both are answered. Kept: whatever was not confirmed, config.json and
# the code; the summary says what and where. Answers are read from stdin.
set -euo pipefail

say() { printf '%s\n' "$*"; }

size_of() { du -sh "$1" 2>/dev/null | cut -f1 | tr -d ' '; }

ask() {  # question; true only for an explicit yes
  local answer=""
  printf '%s [y/N] ' "$1"
  read -r answer || true
  case "$answer" in y | Y | yes | Yes | YES) return 0 ;; *) return 1 ;; esac
}

remove_dir() {  # delete a folder (a linked one at its real place), never Backlot's folder, one holding it, home or /
  local p=$1 root=$2 real
  real=$(cd -P "$p" 2>/dev/null && pwd) || return 1
  case "$real" in / | "$HOME" | "$root") return 1 ;; esac
  case "$root/" in "$real"/*) return 1 ;; esac
  rm -rf "$real"
  if [ -L "$p" ]; then rm -f "$p"; fi
}

locations() {  # models, library, images and videos, one per line, as Backlot's own config.py reads config.json
  local py="$1/.venv/bin/python"
  if [ -x "$py" ] && (cd "$1" && "$py" -c 'import sys, config
c = config.load(sys.argv[1], write=False)
print("\n".join(str(c[k]) for k in ("models", "library", "images", "videos")))' "$1/config.json") 2>/dev/null; then
    return
  fi
  printf '%s\n' "$1/models" "$1/library" "$1/library/images" "$1/library/videos"  # the defaults
}

running_pid() {
  local f pid
  for f in "$1"/backlot-*.pid; do
    [ -f "$f" ] || continue
    pid=$(tr -dc '0-9' <"$f")
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      printf '%s\n' "$pid"
      return
    fi
  done
}

main() {
  local root models library images videos link kept=() removed=() del_models=0 del_library=0 p
  root=$(cd -P "${1:?usage: uninstall.sh <Backlot folder>}" && pwd)
  { read -r models; read -r library; read -r images; read -r videos; } < <(locations "$root")

  if [ -n "$(running_pid "$root")" ]; then
    say "Quitting Backlot first."
    "$root/bin/backlot" stop || true
  fi

  say "Uninstalling Backlot from $root"
  say "This removes Backlot's tools and environments (tools/ and .venv)."
  say
  if [ -e "$models" ]; then
    if ask "Delete the downloaded models in $models ($(size_of "$models"))? Getting them again takes hours."; then del_models=1; fi
  fi
  if [ -e "$library" ]; then
    if ask "Delete your Library in $library ($(size_of "$library")): every Generation, Element, Collection and upload? This cannot be undone."; then
      del_library=1
    fi
  fi
  say

  for p in "$root/tools" "$root/.venv" "$root/.test" "$root/backlot.log"; do
    if [ -e "$p" ]; then rm -rf "$p" && removed+=("$p"); fi
  done
  rm -f "$root"/backlot-*.pid
  link="$HOME/.local/bin/backlot"
  if [ -L "$link" ] && [ "$(readlink "$link")" = "$root/bin/backlot" ]; then rm -f "$link" && removed+=("$link"); fi

  if [ -e "$models" ]; then
    if [ "$del_models" = 1 ] && remove_dir "$models" "$root"; then
      removed+=("$models (models)")
    else
      kept+=("$models (models)")
    fi
  fi
  if [ "$del_library" = 1 ]; then
    for p in "$images" "$videos" "$library"; do  # images and videos can live outside the Library on older installs
      if [ -e "$p" ] && remove_dir "$p" "$root"; then removed+=("$p"); fi
    done
    if [ -e "$library" ]; then kept+=("$library (the Library is Backlot's folder itself here, so its files were left)"); fi
  elif [ -e "$library" ]; then
    kept+=("$library (your Library)")
  fi
  [ -e "$root/config.json" ] && kept+=("$root/config.json (settings)")
  kept+=("$root (Backlot's code; delete the folder when you no longer need it)")

  say "Removed:"
  for p in ${removed[@]+"${removed[@]}"}; do say "  $p"; done
  say "Kept:"
  for p in "${kept[@]}"; do say "  $p"; done
  for p in "$HOME/.zshrc" "$HOME/.bash_profile" "$HOME/.bashrc"; do
    if [ -f "$p" ] && grep -qF "$root/bin" "$p"; then say "Your $p still adds $root/bin to PATH; remove that line if you like."; fi
  done
}

main "$@"; exit $?
