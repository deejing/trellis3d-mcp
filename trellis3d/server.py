"""MCP server: image -> 3D model (GLB), voxel model (.vox) and previews (plus .candy if configured).

Speaks MCP over stdio. The installers register it with Claude Code as "trellis3d". To start it by hand:
    Windows: wsl -d trellis3d -- bash -lc "source ~/miniforge3/etc/profile.d/conda.sh && conda activate trellis2 && exec python <repo>/trellis3d/server.py"
    macOS:   <repo>/backend/trellis-silicon/.venv/bin/python <repo>/trellis3d/server.py
"""
from __future__ import annotations

import io
import os
import sys
import threading
from pathlib import Path

# MCP owns stdout. Everything TRELLIS.2, CUDA extensions or progress bars print must go to stderr instead.
_MCP_STDOUT = os.dup(1)
os.dup2(2, 1)
sys.stdout = sys.stderr

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import Context, FastMCP, Image  # noqa: E402

from trellis3d import config, core  # noqa: E402

IDLE_UNLOAD_SECONDS = 15 * 60

backend = core.make_backend()
_unload_timer: threading.Timer | None = None

mcp = FastMCP(
    'trellis3d',
    instructions=(
        'Local image-to-3D with TRELLIS.2. image_to_3d turns an image (a file path, e.g. an image dropped into the chat) '
        f'into a folder with a GLB model, a voxel model (.vox) and previews under {config.to_host(config.output_dir())}. '
        'A run takes a few minutes. revoxelize only recomputes the voxel model with other settings (seconds). '
        'Show the user both returned preview images and name the folder.'
    ),
)


def _thumbnail(path: Path, width: int = 1400) -> Image:
    from PIL import Image as PILImage

    picture = PILImage.open(path).convert('RGB')
    if picture.width > width:
        picture = picture.resize((width, round(picture.height * width / picture.width)), PILImage.LANCZOS)
    buffer = io.BytesIO()
    picture.save(buffer, format='JPEG', quality=85)
    return Image(data=buffer.getvalue(), format='jpeg')


def _schedule_unload() -> None:
    """Frees memory after a while without work (only the cuda backend keeps the model loaded)."""
    global _unload_timer
    if _unload_timer is not None:
        _unload_timer.cancel()

    def unload() -> None:
        with core.lock:
            if backend.unload():
                print('Model unloaded after idle time', file=sys.stderr)

    _unload_timer = threading.Timer(IDLE_UNLOAD_SECONDS, unload)
    _unload_timer.daemon = True
    _unload_timer.start()


def _back_image(path: str | None) -> Path | None:
    if not path:
        return None
    back = config.to_local(path)
    if not back.is_file() and Path(path).name == path:
        back = config.input_dir() / path
    if not back.is_file():
        raise ValueError(f'Back image not found: {path}')
    core.check_image(back)
    return back


@mcp.tool()
async def image_to_3d(
    image: str,
    ctx: Context,
    name: str | None = None,
    resolution: str | None = None,
    texture_size: int = 2048,
    faces: int = 400_000,
    seed: int = 42,
    voxel_resolution: int = 160,
    voxel_colors: int = 192,
    saturation: float = 1.1,
    fill_voxels: bool = True,
    back_image: str | None = None,
    project_drawings: bool = False,
    min_depth: float = 0.0,
) -> list:
    """Turns an image into a 3D model: GLB, voxel model (.vox) and two preview images.

    Args:
        image: Path to the image (e.g. C:\\...\\photo.png or /Users/.../photo.png) or a file name in the input folder.
               Works best with a single object; a transparent background skips background removal.
        name: Name of the output folder (default: the image's file name).
        resolution: '512' (fast), '1024', '1024_cascade' (detailed), '1536_cascade' (NVIDIA only).
                    Default: 1024_cascade with NVIDIA, 512 on the Mac.
        texture_size: Texture size in pixels (1024, 2048, 4096; at most 2048 on the Mac).
        faces: Target triangle count (game props: rather 30000-80000).
        seed: Random seed; another value gives another variant.
        voxel_resolution: Voxels along the longest axis (4-256).
        voxel_colors: Size of the voxel palette (2-255).
        saturation: Colour saturation of the voxels (1.0 = as in the texture).
        fill_voxels: Fill enclosed cavities (solid voxel model).
        back_image: Optional drawing of the same object seen from behind (e.g. the back view of a character
                    sheet). Its colours are projected onto the back of the voxel model; implies project_drawings.
        project_drawings: Paint the front of the voxel model with the colours of the input image (and the back
                          with back_image). Best for clean drawings seen straight from the front.
        min_depth: If above 0 (e.g. 0.15 for characters), retries up to three other seeds while the model comes
                   out flatter than this (smallest extent / largest), i.e. as a flat card. NVIDIA only.
    """
    import anyio

    source = config.to_local(image)
    if not source.is_file() and Path(image).name == image:   # a bare file name: look in the input folder
        source = config.input_dir() / image
    if not source.is_file():
        raise ValueError(f'Image not found: {image}')
    core.check_image(source)
    options = core.Options(resolution, texture_size, faces, seed, voxel_resolution, voxel_colors, saturation, fill_voxels,
                           _back_image(back_image), project_drawings, min_depth)
    options.check()

    folder = core.new_model_dir(name or source.stem)

    def progress(step: int, text: str) -> None:
        try:
            anyio.from_thread.run(ctx.report_progress, step, 4, text)
        except Exception as error:  # progress is a nicety, never a reason to fail
            print(f'Progress not sent: {error}', file=sys.stderr)

    info = await anyio.to_thread.run_sync(lambda: core.run(backend, source, folder, options, progress))
    _schedule_unload()
    return [core.summary(folder, info), _thumbnail(folder / 'preview.png'), _thumbnail(folder / 'voxel_preview.png')]


@mcp.tool()
async def revoxelize(
    name: str,
    voxel_resolution: int = 160,
    voxel_colors: int = 192,
    saturation: float = 1.1,
    fill_voxels: bool = True,
    back_image: str | None = None,
    project_drawings: bool = False,
) -> list:
    """Recomputes only the voxel model (model.vox, voxel_preview.png) of an existing model with other settings.

    Args:
        name: Name of the model folder (see list_models).
        voxel_resolution: Voxels along the longest axis (4-256).
        voxel_colors: Size of the palette (2-255).
        saturation: Colour saturation (1.0 = as in the texture).
        fill_voxels: Fill enclosed cavities.
        back_image: Drawing of the back side; stored in the folder and projected (implies project_drawings).
        project_drawings: Project the colours of the source image (front) and a stored back image.
    """
    import anyio

    folder = core.find_model_dir(name)
    options = core.Options(voxel_resolution=voxel_resolution, voxel_colors=voxel_colors,
                           saturation=saturation, fill_voxels=fill_voxels,
                           back_image=_back_image(back_image), project_drawings=project_drawings)
    core.store_back_image(folder, options)
    info = core.read_info(folder)
    info['voxel'] = await anyio.to_thread.run_sync(core.make_voxels, folder, options)
    core.write_info(folder, info)
    return [core.summary(folder, {'voxel': info['voxel']}), _thumbnail(folder / 'voxel_preview.png')]


@mcp.tool()
def list_models() -> str:
    """Lists all generated models, newest first, with date, resolution and voxel size."""
    root = config.output_dir()
    rows = []
    for folder in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True):
        info = core.read_info(folder)
        if not info:
            continue
        model, voxels = info.get('model', {}), info.get('voxel', {})
        size = 'x'.join(str(s) for s in voxels.get('size_xyz', [])) or '-'
        files = ', '.join(sorted(p.name for p in folder.iterdir() if p.suffix in {'.glb', '.candy', '.vox'}))
        rows.append(f"- {folder.name}: {info.get('created', '?')}, {model.get('resolution', '?')}, voxels {size} - {files}")
    return '\n'.join(rows) if rows else f'No models yet in {config.to_host(root)}.'


@mcp.tool()
def unload_model() -> str:
    """Unloads TRELLIS.2 from memory right away (otherwise after 15 minutes without work)."""
    with core.lock:
        return 'TRELLIS.2 unloaded.' if backend.unload() else 'No model loaded.'


async def _serve() -> None:
    """Like FastMCP.run_stdio_async, but on the saved real stdout; sys.stdout stays redirected to stderr."""
    import anyio
    from mcp.server.stdio import stdio_server

    stdout = io.TextIOWrapper(os.fdopen(_MCP_STDOUT, 'wb', buffering=0), encoding='utf-8', line_buffering=True)
    async with stdio_server(stdout=anyio.wrap_file(stdout)) as (read_stream, write_stream):
        server = mcp._mcp_server
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == '__main__':
    import anyio

    anyio.run(_serve)
