#!/bin/bash
# Downloads the models (about 17 GB) into the Hugging Face cache.
# Gated models are skipped with a hint while access is still pending.
set -eo pipefail

source "$HOME/miniforge3/etc/profile.d/conda.sh"
conda activate trellis2

missing=0

download() {
  local repo="$1"
  shift
  if hf download "$repo" "$@" >/dev/null 2>&1; then
    echo "    OK       $repo"
  else
    echo "    MISSING  $repo  (request access at https://huggingface.co/$repo, then run the installer again)"
    missing=1
  fi
}

download microsoft/TRELLIS.2-4B
download microsoft/TRELLIS-image-large --include "ckpts/ss_dec_conv3d_16l8_fp16*"
download facebook/dinov3-vitl16-pretrain-lvd1689m
# Only what transformers loads (0.85 GB); the repository also holds ONNX variants and a .bin copy (~4 GB).
download briaai/RMBG-2.0 config.json preprocessor_config.json BiRefNet_config.py birefnet.py model.safetensors

if [ "$missing" = 0 ]; then
  echo "MODELS-OK"
fi
