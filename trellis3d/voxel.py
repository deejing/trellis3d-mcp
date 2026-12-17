"""GLB -> voxel model (.vox, MagicaVoxel format) with a small palette, plus an isometric preview.

Axes: glTF is Y-up. In the .vox file Z is up (MagicaVoxel convention): vox_x = x, vox_y = -z, vox_z = y.
Y-up programs (game engines, for example) read it back as x, vox_z, -vox_y and get the glTF orientation again.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

BACKGROUND = (245, 242, 236)
MAX_SIZE = 256  # MagicaVoxel limit per axis


@dataclass
class VoxelGrid:
    """Cells in Y-up coordinates: index[x, y, z] is a palette index (0 = empty, otherwise 1..255)."""

    index: np.ndarray
    palette: np.ndarray  # (n, 3) uint8; entry i belongs to index i + 1

    @property
    def size(self) -> tuple[int, int, int]:
        return tuple(int(s) for s in self.index.shape)

    @property
    def count(self) -> int:
        return int(np.count_nonzero(self.index))


# ---------------------------------------------------------------- sampling

def texture_colors(mesh, faces: np.ndarray, bary: np.ndarray) -> np.ndarray:
    """sRGB colours (n x 3, uint8) at surface points, from the base colour texture and factor."""
    material = getattr(mesh.visual, 'material', None)
    factor = np.ones(4)
    image = None
    if material is not None:
        base = getattr(material, 'baseColorFactor', None)
        if base is not None:
            factor = np.asarray(base, dtype=np.float64)
            if factor.max() > 1.0:
                factor = factor / 255.0
        image = getattr(material, 'baseColorTexture', None) or getattr(material, 'image', None)

    uv = getattr(mesh.visual, 'uv', None)
    if image is None or uv is None:
        rgb = np.full((len(faces), 3), 200.0)
    else:
        texture = np.asarray(image.convert('RGB'), dtype=np.float64)
        height, width = texture.shape[:2]
        corner_uv = uv[mesh.faces[faces]]                      # (n, 3, 2)
        point_uv = (corner_uv * bary[:, :, None]).sum(axis=1)  # (n, 2)
        px = np.clip((point_uv[:, 0] % 1.0) * (width - 1), 0, width - 1).round().astype(int)
        py = np.clip((1.0 - point_uv[:, 1] % 1.0) * (height - 1), 0, height - 1).round().astype(int)
        rgb = texture[py, px]

    return np.clip(rgb * factor[:3], 0, 255).astype(np.uint8)


def sample_surface(mesh, count: int, seed: int = 1):
    """Random points on the surface with their face index and texture colour."""
    import trimesh

    points, faces = trimesh.sample.sample_surface(mesh, count, seed=seed)
    bary = trimesh.triangles.points_to_barycentric(mesh.triangles[faces], points)
    return points, faces, texture_colors(mesh, faces, bary)


# ---------------------------------------------------------------- voxelizing

def voxelize(glb_path: Path, resolution: int = 48, colors: int = 32, fill: bool = True,
             saturation: float = 1.3, samples_per_cell: int = 12) -> VoxelGrid:
    """Rasterizes the model's surface to `resolution` cells along its longest axis."""
    import trimesh

    resolution = int(np.clip(resolution, 4, MAX_SIZE))
    colors = int(np.clip(colors, 2, 255))

    mesh = trimesh.load(str(glb_path), force='mesh')
    low, high = mesh.bounds
    cell = float((high - low).max()) / resolution
    dims = np.minimum(np.ceil((high - low) / cell).astype(int) + 1, MAX_SIZE)

    # Dense enough that every surface cell gets several hits on average.
    count = int(np.clip(mesh.area / (cell * cell) * samples_per_cell, 200_000, 6_000_000))
    points, _, rgb = sample_surface(mesh, count)

    # Average colour per occupied cell.
    ijk = np.clip(((points - low) / cell).astype(int), 0, dims - 1)
    flat = np.ravel_multi_index(ijk.T, dims)
    cells, inverse, hits = np.unique(flat, return_inverse=True, return_counts=True)
    mean = np.zeros((len(cells), 3))
    np.add.at(mean, inverse, rgb.astype(np.float64))
    mean /= hits[:, None]

    labels, palette = _quantize(mean, colors, saturation)
    index = np.zeros(dims, dtype=np.uint8)
    index.reshape(-1)[cells] = labels
    if fill:
        index = _fill_inside(index)
    return VoxelGrid(index=index, palette=palette)


def _quantize(rgb: np.ndarray, colors: int, saturation: float) -> tuple[np.ndarray, np.ndarray]:
    """Reduces colours to a small palette (median cut, no dithering). Returns 1-based labels and the palette."""
    strip = Image.fromarray(rgb.round().astype(np.uint8)[None, :, :], 'RGB')
    if saturation != 1.0:
        # Base colour textures carry no lighting and look pale once averaged.
        strip = ImageEnhance.Color(strip).enhance(saturation)

    quantized = strip.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    labels = np.asarray(quantized)[0].astype(np.int32)
    full_palette = np.asarray(quantized.getpalette()[: 3 * colors], dtype=np.uint8).reshape(-1, 3)

    used = np.unique(labels)
    remap = np.zeros(len(full_palette), dtype=np.int32)
    remap[used] = np.arange(1, len(used) + 1)
    return remap[labels], full_palette[used]


def _fill_inside(index: np.ndarray) -> np.ndarray:
    """Fills enclosed cavities with the colour of the nearest surface voxel (solid model)."""
    from scipy import ndimage

    solid = index > 0
    inside = ndimage.binary_fill_holes(solid) & ~solid
    if not inside.any():
        return index
    _, (ix, iy, iz) = ndimage.distance_transform_edt(~solid, return_indices=True)
    filled = index.copy()
    filled[inside] = index[ix[inside], iy[inside], iz[inside]]
    return filled


# ---------------------------------------------------------------- .vox file

def write_vox(grid: VoxelGrid, path: Path) -> None:
    """Writes MagicaVoxel .vox (version 150) with SIZE, XYZI and RGBA chunks, Z up."""
    size_x, size_y, size_z = grid.size  # Y-up
    xs, ys, zs = np.nonzero(grid.index)
    values = grid.index[xs, ys, zs]
    xyzi = np.stack([xs, (size_z - 1) - zs, ys, values], axis=1).astype(np.uint8)

    def chunk(chunk_id: bytes, content: bytes, children: bytes = b'') -> bytes:
        return chunk_id + struct.pack('<ii', len(content), len(children)) + content + children

    rgba = np.zeros((256, 4), dtype=np.uint8)
    rgba[:, 3] = 255
    rgba[: len(grid.palette), :3] = grid.palette

    body = (chunk(b'SIZE', struct.pack('<iii', size_x, size_z, size_y))
            + chunk(b'XYZI', struct.pack('<i', len(xyzi)) + xyzi.tobytes())
            + chunk(b'RGBA', rgba.tobytes()))
    path.write_bytes(b'VOX ' + struct.pack('<i', 150) + chunk(b'MAIN', b'', body))


# ---------------------------------------------------------------- preview

def render_preview(grid: VoxelGrid, path: Path, cell_px: int | None = None) -> None:
    """Four isometric views (turned by 90 degrees each) side by side; cubes with three shades."""
    cell_px = cell_px or max(3, min(12, 480 // max(grid.size)))
    views = [_render_isometric(np.rot90(grid.index, k=turn, axes=(0, 2)), grid.palette, cell_px) for turn in range(4)]

    gap = 20
    height = max(view.height for view in views)
    sheet = Image.new('RGB', (sum(view.width for view in views) + gap * 3, height), BACKGROUND)
    x = 0
    for view in views:
        sheet.paste(view, (x, (height - view.height) // 2))
        x += view.width + gap
    sheet.save(path)


def _render_isometric(index: np.ndarray, palette: np.ndarray, s: int) -> Image.Image:
    size_x, size_y, size_z = index.shape
    cx, cy = s * 0.866, s * 0.5
    width = int((size_x + size_z) * cx) + 4
    height = int((size_x + size_z) * cy + size_y * s) + 4
    image = Image.new('RGB', (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    origin_x, origin_y = size_z * cx + 2, size_y * s + 2

    def project(x, y, z):
        return origin_x + (x - z) * cx, origin_y + (x + z) * cy - y * s

    # The camera looks from +x, +y, +z: draw only faces whose neighbour on that side is empty.
    solid = index > 0
    padded = np.pad(solid, 1)
    open_top = solid & ~padded[1:-1, 2:, 1:-1]
    open_x = solid & ~padded[2:, 1:-1, 1:-1]
    open_z = solid & ~padded[1:-1, 1:-1, 2:]

    xs, ys, zs = np.nonzero(open_top | open_x | open_z)
    for i in np.argsort(xs + ys + zs, kind='stable'):  # back to front
        x, y, z = int(xs[i]), int(ys[i]), int(zs[i])
        base = palette[index[x, y, z] - 1].astype(np.float64)
        if open_top[x, y, z]:
            quad = [project(x, y + 1, z), project(x + 1, y + 1, z), project(x + 1, y + 1, z + 1), project(x, y + 1, z + 1)]
            draw.polygon(quad, fill=tuple(base.astype(int)))
        if open_x[x, y, z]:
            quad = [project(x + 1, y, z), project(x + 1, y + 1, z), project(x + 1, y + 1, z + 1), project(x + 1, y, z + 1)]
            draw.polygon(quad, fill=tuple((base * 0.78).astype(int)))
        if open_z[x, y, z]:
            quad = [project(x, y, z + 1), project(x + 1, y, z + 1), project(x + 1, y + 1, z + 1), project(x, y + 1, z + 1)]
            draw.polygon(quad, fill=tuple((base * 0.62).astype(int)))
    return image
