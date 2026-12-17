#!/bin/bash
# Setup, part 1 (as root): user account (WSL only), build tools and the CUDA 12.4 toolkit.
#
# Usage: setup-root.sh [user-name]
#
# In WSL2 the toolkit comes from NVIDIA's "wsl-ubuntu" repository (no driver: Windows provides it);
# on native Linux from "ubuntu2204". Safe to run again.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

USER_NAME="${1:-trellis}"
CUDA_VERSION=12-4
CUDA_HOME_DIR=/usr/local/cuda-12.4

is_wsl() {
  grep -qi microsoft /proc/version
}

create_wsl_user() {
  id "$USER_NAME" >/dev/null 2>&1 || useradd --create-home --shell /bin/bash "$USER_NAME"
  echo "$USER_NAME ALL=(ALL) NOPASSWD:ALL" > "/etc/sudoers.d/$USER_NAME"
  printf '[user]\ndefault=%s\n[boot]\nsystemd=false\n' "$USER_NAME" > /etc/wsl.conf
}

install_build_tools() {
  apt-get update
  apt-get install -y \
    build-essential git wget curl ca-certificates ninja-build libgl1 libglib2.0-0 \
    libjpeg-dev zlib1g-dev libpng-dev libtiff-dev libfreetype-dev libwebp-dev
}

install_cuda_toolkit() {
  if [ -x "$CUDA_HOME_DIR/bin/nvcc" ]; then
    echo "CUDA toolkit already installed"
    return
  fi
  local repo=ubuntu2204
  is_wsl && repo=wsl-ubuntu
  wget -q "https://developer.download.nvidia.com/compute/cuda/repos/${repo}/x86_64/cuda-keyring_1.1-1_all.deb" -O /tmp/cuda-keyring.deb
  dpkg -i /tmp/cuda-keyring.deb
  apt-get update
  apt-get install -y "cuda-toolkit-${CUDA_VERSION}"
}

write_cuda_environment() {
  # In WSL, libcuda lives in /usr/lib/wsl/lib; the linker has to find it there.
  cat > /etc/profile.d/cuda.sh <<EOF
export CUDA_HOME=$CUDA_HOME_DIR
export PATH=\$CUDA_HOME/bin:\$PATH
export LIBRARY_PATH=/usr/lib/wsl/lib:\${LIBRARY_PATH:-}
export LD_LIBRARY_PATH=/usr/lib/wsl/lib:\$CUDA_HOME/lib64:\${LD_LIBRARY_PATH:-}
EOF
}

restore_wsl_interop() {
  # Some package installs run systemd-binfmt, which clears the binfmt table of the whole WSL VM.
  # Without the WSLInterop entry no distribution can start Windows programs until "wsl --shutdown".
  local table=/proc/sys/fs/binfmt_misc
  if [ -d "$table" ] && [ ! -e "$table/WSLInterop" ]; then
    echo ':WSLInterop:M::MZ::/init:PF' > "$table/register" && echo "WSL interop restored"
  fi
}

main() {
  is_wsl && create_wsl_user
  install_build_tools
  install_cuda_toolkit
  is_wsl && restore_wsl_interop
  write_cuda_environment
  "$CUDA_HOME_DIR/bin/nvcc" --version | tail -1
  echo "SETUP-ROOT-OK"
}

main
