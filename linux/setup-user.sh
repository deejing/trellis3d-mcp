#!/bin/bash
# Setup, part 2 (as a normal user): Miniforge, Microsoft's TRELLIS.2 at a tested commit, the conda
# environment "trellis2", the CUDA extensions and this repository's Python packages.
#
# Safe to run again: finished parts are skipped.
set -eo pipefail   # no -u: conda's activation scripts use unset variables

REPO="$(cd "$(dirname "$0")/.." && pwd)"
TRELLIS_DIR="$HOME/TRELLIS.2"
TRELLIS_COMMIT=75fbf0183001ed9876c8dbb35de6b68552ee08bd   # tested on 2026-12-17

source /etc/profile.d/cuda.sh
export TORCH_CUDA_ARCH_LIST="${TORCH_CUDA_ARCH_LIST:-$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1)}"
export MAX_JOBS="${MAX_JOBS:-8}"
export CONDA_ALWAYS_YES=true   # TRELLIS.2's setup.sh calls "conda create" without -y

install_miniforge() {
  if [ -d "$HOME/miniforge3" ]; then
    return
  fi
  wget -q https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh -O /tmp/miniforge.sh
  bash /tmp/miniforge.sh -b -p "$HOME/miniforge3"
  "$HOME/miniforge3/bin/conda" init bash >/dev/null
}

checkout_trellis() {
  if [ ! -d "$TRELLIS_DIR" ]; then
    git clone --recursive https://github.com/microsoft/TRELLIS.2.git "$TRELLIS_DIR"
  fi
  git -C "$TRELLIS_DIR" checkout -q "$TRELLIS_COMMIT"
  git -C "$TRELLIS_DIR" submodule update --init --recursive -q
}

# TRELLIS.2's own setup.sh has to be sourced from its folder (it activates conda environments).
trellis_setup() {
  ( cd "$TRELLIS_DIR" && . ./setup.sh "$@" )
}

is_installed() {
  pip show "$1" >/dev/null 2>&1
}

create_environment() {
  if conda env list | grep -q '^trellis2 '; then
    conda activate trellis2
    is_installed pillow-simd || trellis_setup --basic
  else
    trellis_setup --new-env --basic
  fi
  conda activate trellis2
}

build_extensions() {
  # flash-attn has to see PyTorch while building, so no build isolation.
  is_installed flash-attn || pip install flash-attn==2.7.3 --no-build-isolation

  rm -rf /tmp/extensions
  local flag package
  for pair in nvdiffrast:nvdiffrast nvdiffrec:nvdiffrec_render cumesh:cumesh o-voxel:o_voxel flexgemm:flex_gemm; do
    flag="${pair%%:*}"
    package="${pair#*:}"
    is_installed "$package" || trellis_setup "--$flag"
  done
}

install_repo_packages() {
  # Versions the setup was tested with, plus fixes:
  #   opencv < 5: OpenCV 5 cannot read the EXR light maps used for previews
  #   mcp < 2:    this server uses the FastMCP API of the 1.x series
  # Exact versions reduce the risk of pulling in a broken or compromised new release.
  pip install -q "transformers==5.20.2" "opencv-python-headless==4.14.0.94" "mcp==1.30.0" \
    "trimesh==5.2.5" "scipy==1.15.3" "huggingface_hub==1.33.0"
  python "$REPO/linux/patch-trellis.py"
}

verify() {
  python - <<'PY'
import torch
print('torch', torch.__version__, '| CUDA', torch.version.cuda, '|', torch.cuda.get_device_name(0))
missing = []
for module in ['flash_attn', 'nvdiffrast', 'nvdiffrec_render', 'cumesh', 'flex_gemm', 'o_voxel', 'mcp', 'trimesh']:
    try:
        __import__(module)
    except Exception as error:
        missing.append(f'{module}: {error}')
if missing:
    raise SystemExit('MISSING: ' + '; '.join(missing))
print('All components OK')
PY
}

main() {
  echo "Building CUDA extensions for architecture $TORCH_CUDA_ARCH_LIST"
  install_miniforge
  source "$HOME/miniforge3/etc/profile.d/conda.sh"
  checkout_trellis
  create_environment
  build_extensions
  install_repo_packages
  verify
  echo "SETUP-USER-OK"
}

main
