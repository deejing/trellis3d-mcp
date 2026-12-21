#!/bin/bash
# Turns every new image in "input" into a model folder in "output".
# Or: ./generate.command photo.png --resolution 512 --voxel-resolution 64
cd "$(dirname "$0")"
PYTHON=backend/trellis-silicon/.venv/bin/python
if [ ! -x "$PYTHON" ]; then
  echo "Not installed yet: please run install.command first."
  exit 1
fi
PYTORCH_ENABLE_MPS_FALLBACK=1 exec "$PYTHON" -m trellis3d.cli "$@"
