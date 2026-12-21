"""Settings and paths.

Nothing is tied to a drive letter: everything is relative to the repository folder and `config.json`,
which the installer writes there.

config.json keys:
    backend             "cuda" (Windows via WSL2, Linux) or "mps" (macOS on Apple Silicon)
    distro              Windows only: name of the WSL distribution
    output_dir          optional, default: <repo>/output
    default_resolution  optional, default: "1024_cascade" (cuda) or "512" (mps)
    candy_bake          optional path to a candy-bake executable; adds model.candy to every result
    trellis_dir         cuda only: Microsoft's TRELLIS.2 checkout, default ~/TRELLIS.2

The environment variables TRELLIS3D_OUTPUT and CANDY_BAKE override the file.
"""
from __future__ import annotations

import json
import os
import platform
import re
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def in_wsl() -> bool:
    try:
        return 'microsoft' in Path('/proc/version').read_text().lower()
    except OSError:
        return False


def to_local(path: str) -> Path:
    """Turns a user-supplied path (including a Windows path like C:\\... when running in WSL) into a local path."""
    text = path.strip().strip('"').strip("'")
    match = re.match(r'^([A-Za-z]):[\\/](.*)$', text)
    if match and in_wsl():
        return Path('/mnt') / match.group(1).lower() / match.group(2).replace('\\', '/')
    return Path(text).expanduser()


def to_host(path: Path) -> str:
    """Path as the user sees it: a Windows path (F:\\...) when running in WSL, unchanged otherwise."""
    text = str(path)
    if in_wsl():
        match = re.match(r'^/mnt/([a-z])/(.*)$', text)
        if match:
            return f'{match.group(1).upper()}:\\' + match.group(2).replace('/', '\\')
    return text


@lru_cache(maxsize=1)
def settings() -> dict:
    path = REPO / 'config.json'
    data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    data.setdefault('backend', 'mps' if platform.system() == 'Darwin' else 'cuda')
    return data


def output_dir() -> Path:
    value = os.environ.get('TRELLIS3D_OUTPUT') or settings().get('output_dir')
    folder = to_local(value) if value else REPO / 'output'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def input_dir() -> Path:
    return REPO / 'input'


def candy_bake() -> Path | None:
    value = os.environ.get('CANDY_BAKE') or settings().get('candy_bake')
    if not value:
        return None
    path = to_local(value)
    return path if path.exists() else None


def trellis_dir() -> Path:
    return to_local(settings().get('trellis_dir', '~/TRELLIS.2'))


def default_resolution() -> str:
    # On Apple Silicon, 1024_cascade needs about 24 GB of unified memory; 512 also fits smaller Macs.
    fallback = '512' if settings()['backend'] == 'mps' else '1024_cascade'
    return settings().get('default_resolution') or fallback
