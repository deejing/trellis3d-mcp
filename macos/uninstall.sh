#!/bin/bash
# Removes trellis3d on macOS: the MCP registration, backend/ (trellis-silicon with its environment) and config.json.
# The results in output/ stay unless you choose to delete them as well.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "This removes the MCP server 'trellis3d' from Claude Code and $ROOT/backend"
echo "(trellis-silicon with its Python environment). This cannot be undone."
echo "The models in the Hugging Face cache (~/.cache/huggingface, about 17 GB) stay; remove them with:"
echo "  rm -rf ~/.cache/huggingface/hub/models--microsoft--TRELLIS*"

read -r -p 'Remove it? [y/N] ' answer
if [[ ! "$answer" =~ ^[yY] ]]; then
  echo 'Cancelled.'
  exit 0
fi

if command -v claude >/dev/null; then
  claude mcp remove trellis3d --scope user || true
fi
rm -rf "$ROOT/backend" "$ROOT/config.json"

read -r -p "Also delete the results in $ROOT/output? [y/N] " answer
if [[ "$answer" =~ ^[yY] ]]; then
  rm -rf "$ROOT/output"
fi
echo 'Removed. You can delete the repository folder now.'
