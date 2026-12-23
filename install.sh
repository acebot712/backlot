#!/bin/bash
# Install Backlot with one command, or update an install:
#
#   curl -fsSL https://raw.githubusercontent.com/acebot712/backlot/master/install.sh | bash
#
# Options go after `bash -s --` when piped (for example `| bash -s -- --profile images`):
#   --dir PATH            Backlot's folder (default ~/Backlot, or BACKLOT_DIR)
#   anything else         passed to setup: --profile images|full, --models-dir PATH, --dry-run, --yes, --skip-image-check
#
# Steps: check for an Apple Silicon Mac; download Backlot's code (the master branch as a tarball, so no git) into the
# folder; fetch the uv release pinned in setup/uv.pin into tools/bin and check its SHA-256; run setup with that uv
# (bin/backlot setup), which installs the rest, gets the models, checks itself and opens Backlot. Nothing here needs
# Homebrew, a system Python or administrator rights.
#
# Running it again (or `backlot update`, which runs this file) updates the code and resumes setup. The Creator's things
# are never touched: library/, models/, tools/ and config.json stay. Only code files are written, and a code file is
# removed only when an earlier install put it there (listed in .backlot-files) and the new code no longer has it.
#
# Platform rules live in setup/machine.py; this early check exists only so an unsupported computer stops before
# anything is downloaded. For tests: BACKLOT_SOURCE_URL replaces the code tarball's address (file:// works) and
# BACKLOT_MACHINE ("Darwin arm64") replaces what uname says.
set -euo pipefail

SOURCE_URL="${BACKLOT_SOURCE_URL:-https://github.com/acebot712/backlot/archive/refs/heads/master.tar.gz}"
KEEP="library models tools config.json .venv .test .git .backlot-files"  # never written or removed by a code update
WORK=""

say() { printf '%s\n' "$*"; }

fail() {  # what went wrong, then what to try
  printf '\nInstall stopped: %s\nWhat to try: %s\n' "$1" "$2" >&2
  exit 1
}

# shellcheck disable=SC2329  # run by the EXIT trap
cleanup() { if [ -n "$WORK" ]; then rm -rf "$WORK"; fi; }

machine() {
  if [ -n "${BACKLOT_MACHINE:-}" ]; then
    printf '%s\n' "$BACKLOT_MACHINE"
    return
  fi
  local system arch
  system=$(uname -s)
  arch=$(uname -m)
  if [ "$system" = Darwin ] && [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ]; then
    arch=arm64  # an Apple Silicon Mac reads x86_64 under Rosetta
  fi
  printf '%s %s\n' "$system" "$arch"
}

sha256_of() {
  if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | cut -d' ' -f1; else sha256sum "$1" | cut -d' ' -f1; fi
}

pin_value() {  # key from a key=value pin file
  sed -n "s/^$2=//p" "$1" | head -n 1
}

download() {  # url dest what
  curl -fsSL --retry 3 -o "$2" "$1" || fail "Could not download $3 from $1." \
    "Check your internet connection and run the same command again; nothing of yours was changed."
}

running_pid() {  # the pid of a Backlot server started from this folder, if one is alive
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

check_folder() {
  local dir=$1 pid
  if [ -e "$dir/.git" ]; then
    fail "$dir is a git checkout of Backlot, so this command will not overwrite it." \
      "Update it with git pull, then run bin/backlot setup there. Or install elsewhere with --dir."
  fi
  if [ -d "$dir" ] && [ -n "$(ls -A "$dir")" ] && [ ! -f "$dir/backlot.py" ] && [ ! -f "$dir/.backlot-files" ]; then
    fail "$dir already exists and is not a Backlot folder." "Choose another folder with --dir PATH."
  fi
  pid=$(running_pid "$dir")
  if [ -n "$pid" ]; then
    fail "Backlot is running from $dir (process $pid), and its code is about to change." \
      "Quit it first with: backlot stop (that cancels running jobs, so let the queue finish). Then run this again."
  fi
}

get_code() {  # download and unpack the code into $WORK/source
  say "Downloading Backlot's code"
  download "$SOURCE_URL" "$WORK/source.tar.gz" "Backlot's code"
  mkdir "$WORK/source"
  tar -xzf "$WORK/source.tar.gz" -C "$WORK/source" --strip-components 1 ||
    fail "Could not unpack Backlot's code." "Run the same command again."
  if [ ! -f "$WORK/source/backlot.py" ] || [ ! -f "$WORK/source/setup/uv.pin" ]; then
    fail "The download from $SOURCE_URL is not Backlot's code." "Run the same command again; if it fails again, report it."
  fi
  local name
  for name in $KEEP; do rm -rf "${WORK:?}/source/$name"; done
}

put_code() {  # copy the unpacked code into dir, removing only code files an earlier install put there
  local dir=$1 f
  (cd "$WORK/source" && find . \( -type f -o -type l \) | sed 's|^\./||' | LC_ALL=C sort) >"$WORK/files"
  if [ -f "$dir/.backlot-files" ]; then
    LC_ALL=C sort -u "$dir/.backlot-files" | LC_ALL=C comm -23 - "$WORK/files" | while IFS= read -r f; do
      case "$f" in
        "" | /* | *..* | library/* | models/* | tools/* | config.json | .venv/* | .test/* | .git/*) continue ;;
      esac
      if [ -f "$dir/$f" ] || [ -L "$dir/$f" ]; then rm -f "${dir:?}/$f"; fi
    done
  fi
  mkdir -p "$dir"
  (cd "$WORK/source" && tar -cf - .) | (cd "$dir" && tar -xf -)
  cp "$WORK/files" "$dir/.backlot-files"
}

get_uv() {  # the uv pinned in setup/uv.pin, into tools/bin, checked against its SHA-256
  local dir=$1 pin="$1/setup/uv.pin" version url sha got name found
  if [ -x "$dir/tools/bin/uv" ]; then
    say "uv: already installed"
    return
  fi
  version=$(pin_value "$pin" version)
  url=$(pin_value "$pin" url)
  sha=$(pin_value "$pin" sha256)
  say "Downloading uv $version"
  download "$url" "$WORK/uv.tar.gz" "uv $version"
  got=$(sha256_of "$WORK/uv.tar.gz")
  if [ "$got" != "$sha" ]; then
    fail "The uv download did not match its checksum (expected ${sha:0:12}..., got ${got:0:12}...), so it was not used." \
      "Run the same command again. If it happens again, report it at https://github.com/acebot712/backlot/issues."
  fi
  mkdir -p "$WORK/uv" "$dir/tools/bin"
  tar -xzf "$WORK/uv.tar.gz" -C "$WORK/uv" || fail "Could not unpack uv." "Run the same command again."
  for name in uvx uv; do  # uv last: its presence means this step is done
    found=$(find "$WORK/uv" -type f -name "$name" | head -n 1)
    [ -n "$found" ] || fail "The uv download has no $name in it." "Report it; the install cannot continue."
    cp "$found" "$dir/tools/bin/$name.new"
    chmod 755 "$dir/tools/bin/$name.new"
    mv "$dir/tools/bin/$name.new" "$dir/tools/bin/$name"
  done
}

main() {
  local dir="${BACKLOT_DIR:-$HOME/Backlot}" args=() m
  while [ $# -gt 0 ]; do
    case "$1" in
      --dir) [ $# -ge 2 ] || fail "--dir needs a folder." "Write it as --dir PATH."; dir=$2; shift 2 ;;
      --dir=*) dir=${1#--dir=}; shift ;;
      -h | --help)
        say "Usage: install.sh [--dir PATH] [--profile images|full] [--models-dir PATH] [--dry-run] [--yes] [--skip-image-check]"
        say "  --dry-run   get Backlot's code and show the full install plan; no tools or models are downloaded"
        say "  --yes       do not ask before starting the downloads"
        return 0 ;;
      *) args+=("$1"); shift ;;
    esac
  done
  case "$dir" in /*) ;; \~*) dir="$HOME${dir#\~}" ;; *) dir="$PWD/$dir" ;; esac

  m=$(machine)
  if [ "$m" != "Darwin arm64" ]; then
    fail "Backlot v1 needs an Apple Silicon Mac (M1 or newer); this computer is $m. The video model and the planner run on MLX, which exists only there." \
      "Windows and Linux are planned for a later version. Nothing was downloaded or changed."
  fi
  check_folder "$dir"
  WORK=$(mktemp -d "${TMPDIR:-/tmp}/backlot-install.XXXXXX")
  trap cleanup EXIT

  if [ -f "$dir/.backlot-files" ] || [ -f "$dir/backlot.py" ]; then
    say "Updating Backlot in $dir (your Library, models, tools and settings stay)"
  else
    say "Installing Backlot into $dir"
  fi
  get_code
  put_code "$dir"
  get_uv "$dir"
  say "Running setup"
  if (: </dev/tty) 2>/dev/null; then  # piped from curl, stdin is this script: setup asks its questions on the terminal
    "$dir/bin/backlot" setup ${args[@]+"${args[@]}"} </dev/tty
  else
    "$dir/bin/backlot" setup ${args[@]+"${args[@]}"}
  fi
}

main "$@"; exit $?
