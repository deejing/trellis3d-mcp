#!/bin/bash
# Installs trellis3d on macOS (Apple Silicon, M1 or newer, 24 GB of memory or more).
#
# Backend: trellis-silicon (https://github.com/sanchez-kim/trellis-silicon), a community port of TRELLIS.2 to Metal.
#
# Usage:   bash install.command [--no-mcp] [--yes]
# Safe to run again: finished steps are skipped.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend/trellis-silicon"
VENV="$BACKEND/.venv"
MCP_NAME=trellis3d
DINOV3_URL=https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m
# trellis-silicon at a fixed commit: the installer runs its setup.sh, so it should not follow new pushes blindly.
# Override with TRELLIS_SILICON_REF=<commit or branch> to try a newer version.
TRELLIS_SILICON_REF="${TRELLIS_SILICON_REF:-eaae74ab54e355653c4ab8cc10c27e7461857564}"

MIN_MEMORY_GB=16
RECOMMENDED_MEMORY_GB=24
MIN_FREE_GB=30

REGISTER_MCP=1
ASSUME_YES=0
PYTHON=""
ACCESS_STATE=0

# ---------------------------------------------------------------- output

step()    { printf '\n\033[36m==> %s\033[0m\n' "$1"; }
info()    { printf '    %s\n' "$1"; }
caution() { printf '    \033[33m! %s\033[0m\n' "$1"; }
die()     { printf '\n\033[31mERROR: %s\033[0m\n' "$1"; exit 1; }

confirm() {
  [ "$ASSUME_YES" = 1 ] && return 0
  local answer
  read -r -p "    $1 [Y/n] " answer
  [[ -z "$answer" || "$answer" =~ ^[yY] ]]
}

# ---------------------------------------------------------------- steps

parse_args() {
  for arg in "$@"; do
    case "$arg" in
      --no-mcp) REGISTER_MCP=0 ;;
      --yes)    ASSUME_YES=1 ;;
      *)        die "Unknown option: $arg" ;;
    esac
  done
}

find_python() {
  local candidate
  for candidate in python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null &&
       "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      PYTHON="$(command -v "$candidate")"
      return
    fi
  done
  die 'Python 3.11 or newer is missing. With Homebrew, for example: brew install python@3.12'
}

check_requirements() {
  step '1/6 Checking the system'
  [[ "$ROOT" != *" "* ]] || die "The folder path must not contain spaces. Move it, e.g. to ~/trellis3d."
  [ "$(uname -s)" = Darwin ] || die 'This script is for macOS. On Windows use install.bat.'
  [ "$(uname -m)" = arm64 ] || die 'Apple Silicon (M1 or newer) is required; Intel Macs are not supported.'

  local memory_gb free_gb
  memory_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
  info "macOS $(sw_vers -productVersion), $(sysctl -n machdep.cpu.brand_string), ${memory_gb} GB memory"
  [ "$memory_gb" -ge "$MIN_MEMORY_GB" ] || die "At least $MIN_MEMORY_GB GB of memory are required ($RECOMMENDED_MEMORY_GB GB recommended)."
  [ "$memory_gb" -ge "$RECOMMENDED_MEMORY_GB" ] || caution "Less than $RECOMMENDED_MEMORY_GB GB: only resolution 512, and even that may be tight."

  if ! xcode-select -p >/dev/null 2>&1; then
    xcode-select --install || true
    die 'Please install the Xcode command line tools (a window has opened), then start again.'
  fi
  command -v git >/dev/null || die 'git is missing (it comes with the Xcode command line tools).'

  find_python
  info "Python: $PYTHON ($("$PYTHON" --version))"

  free_gb=$(df -g "$ROOT" | awk 'NR == 2 { print $4 }')
  info "Free space: ${free_gb} GB"
  [ -d "$VENV" ] || [ "$free_gb" -ge "$MIN_FREE_GB" ] || die "At least $MIN_FREE_GB GB of free space are required."
}

install_backend() {
  step '2/6 Installing trellis-silicon (a few minutes)'
  mkdir -p "$ROOT/backend"
  [ -d "$BACKEND/.git" ] || git clone https://github.com/sanchez-kim/trellis-silicon.git "$BACKEND"
  git -C "$BACKEND" fetch -q origin
  git -C "$BACKEND" checkout -q "$TRELLIS_SILICON_REF"
  info "Version: $(git -C "$BACKEND" log -1 --format='%h %cd' --date=short)"

  # "xcrun -f metal" is not enough: since Xcode 26 it finds a stub even when the Metal Toolchain
  # (a separate download) is missing, and the build then fails in mtlbvh. Run the compiler instead.
  metal_ok() { xcrun -sdk macosx metal --version >/dev/null 2>&1; }
  if ! metal_ok; then
    info 'Metal Toolchain missing: downloading it (about 700 MB, needs full Xcode)'
    xcodebuild -downloadComponent MetalToolchain || true
  fi
  if metal_ok; then
    info 'Metal Toolchain available'
  else
    caution 'Metal Toolchain not available: using the slower fallback (SKIP_METAL=1).'
    caution 'For the fast path: install Xcode, run "xcodebuild -downloadComponent MetalToolchain", then start again.'
    export SKIP_METAL=1
  fi

  # trellis-silicon's setup.sh creates .venv with "python3": put the Python found above first on PATH.
  local shim
  shim="$(mktemp -d)"
  ln -s "$PYTHON" "$shim/python3"
  ln -s "$PYTHON" "$shim/python"
  ( cd "$BACKEND" && PATH="$shim:$PATH" bash setup.sh ) || die 'Setting up trellis-silicon failed (see above).'
  rm -rf "$shim"

  [ -x "$VENV/bin/python" ] || die "No Python environment found in $VENV."
  [ -x "$VENV/bin/trellis-silicon" ] || die 'The trellis-silicon command is missing from the environment.'
  "$VENV/bin/python" -m pip install -q "mcp==1.30.0" "trimesh==5.2.5" "scipy==1.15.3" pillow numpy huggingface_hub
}

check_access() {
  ( cd "$ROOT" && "$VENV/bin/python" -m trellis3d.check_access mps )
}

connect_hugging_face() {
  step '3/6 Hugging Face (free account; DINOv3 needs approval)'
  set +e; check_access; ACCESS_STATE=$?; set -e
  [ "$ACCESS_STATE" = 0 ] && return

  info 'In your browser (create an account or log in):'
  info "  $DINOV3_URL  -> request access"
  if confirm 'Open the page now?'; then
    open "$DINOV3_URL"
  fi

  if [ "$ACCESS_STATE" = 1 ]; then
    info 'Now log in: choose "Log in with your browser" (or paste a read token).'
    "$VENV/bin/hf" auth login
  else
    read -r -p '    Access requested? Press Enter to check again '
  fi

  set +e; check_access; ACCESS_STATE=$?; set -e
  [ "$ACCESS_STATE" != 1 ] || die 'Not logged in to Hugging Face. Start the installer again.'
  if [ "$ACCESS_STATE" = 2 ]; then
    caution 'DINOv3 access is still pending (Meta approves by hand). Start the installer again once granted.'
  fi
}

download_models() {
  step '4/6 Downloading the models (about 17 GB)'
  local repo
  for repo in microsoft/TRELLIS.2-4B ZhengPeng7/BiRefNet; do
    "$VENV/bin/hf" download "$repo" >/dev/null && info "OK  $repo"
  done
  if [ "$ACCESS_STATE" = 0 ]; then
    "$VENV/bin/hf" download facebook/dinov3-vitl16-pretrain-lvd1689m >/dev/null && info 'OK  facebook/dinov3-vitl16-pretrain-lvd1689m'
  fi
  info 'trellis-silicon downloads a few small parts on its first run.'
}

write_config() {
  step '5/6 Settings'
  mkdir -p "$ROOT/input" "$ROOT/output"
  # Keeps keys added by hand (output_dir, candy_bake, ...).
  "$VENV/bin/python" - "$ROOT/config.json" "$(git -C "$BACKEND" rev-parse HEAD)" <<'PY'
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
config = json.loads(path.read_text()) if path.exists() else {}
config.update(backend='mps', trellis_silicon_commit=sys.argv[2])
path.write_text(json.dumps(config, indent=2))
PY
  info 'config.json written'
}

register_mcp() {
  step "6/6 Registering the MCP server '$MCP_NAME' with Claude Code"
  local server=("$VENV/bin/python" "$ROOT/trellis3d/server.py")

  if [ "$REGISTER_MCP" = 0 ]; then
    info 'skipped (--no-mcp)'
  elif ! command -v claude >/dev/null; then
    caution 'Claude Code ("claude" command) not found. See README, section "Registering by hand".'
    info "Command: ${server[*]}"
  elif confirm "Register MCP server '$MCP_NAME' for all your projects?"; then
    claude mcp remove "$MCP_NAME" --scope user >/dev/null 2>&1 || true
    claude mcp add --scope user "$MCP_NAME" -- "${server[@]}"
    info 'registered - available in new Claude sessions'
  fi
}

print_summary() {
  echo
  if [ "$ACCESS_STATE" = 2 ]; then
    printf '\033[33mAlmost done: DINOv3 access is still missing. Start the installer again once granted.\033[0m\n'
    return
  fi
  printf '\033[32mDone!\033[0m\n'
  echo '  - In Claude: drop an image into the chat and write "Turn this into a 3D model".'
  echo '  - Without Claude: put images into "input" and run ./generate.command'
  echo "  - Results: $ROOT/output"
}

# ---------------------------------------------------------------- main

main() {
  parse_args "$@"
  printf '\033[32mtrellis3d - local image-to-3D with TRELLIS.2 (Mac)\033[0m\nFolder: %s\n' "$ROOT"
  check_requirements
  install_backend
  connect_hugging_face
  download_models
  write_config
  register_mcp
  print_summary
}

main "$@"
