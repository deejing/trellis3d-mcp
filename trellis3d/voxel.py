"""GLB -> voxel model (.vox, MagicaVoxel format) with a fitted palette, plus a lit preview from several sides.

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

def voxelize(glb_path: Path, resolution: int = 160, colors: int = 192, fill: bool = True,
             saturation: float = 1.1, samples_per_cell: int = 24, clean: bool = True,
             front: Path | None = None, back: Path | None = None) -> VoxelGrid:
    """Rasterizes the model's surface to `resolution` cells along its longest axis.

    Each cell takes the dominant colour of the surface samples inside it (not their average), so edges between
    two colours stay sharp instead of turning muddy. The palette comes from k-means in OKLab.

    `front` and `back` are optional drawings of the model seen straight from the front and from behind (for
    example a character sheet). Their colours are projected onto the voxels that face the viewer, so faces and
    the back look like the drawing instead of the texture TRELLIS.2 guessed for them.
    """
    import trimesh

    resolution = int(np.clip(resolution, 4, MAX_SIZE))
    colors = int(np.clip(colors, 2, 255))

    mesh = trimesh.load(str(glb_path), force='mesh')
    low, high = mesh.bounds
    cell = float((high - low).max()) / resolution
    dims = np.minimum(np.ceil((high - low) / cell).astype(int) + 1, MAX_SIZE)

    # Dense enough that every surface cell gets many hits, also on thin parts.
    count = int(np.clip(mesh.area / (cell * cell) * samples_per_cell, 300_000, 12_000_000))
    points, _, rgb = sample_surface(mesh, count)

    ijk = np.clip(((points - low) / cell).astype(int), 0, dims - 1)
    flat = np.ravel_multi_index(ijk.T, dims)
    cells, inverse = np.unique(flat, return_inverse=True)
    dominant = _dominant_colors(inverse, rgb, len(cells))
    if saturation != 1.0:
        strip = Image.fromarray(dominant.round().astype(np.uint8)[None, :, :], 'RGB')
        dominant = np.asarray(ImageEnhance.Color(strip).enhance(saturation))[0].astype(np.float64)
    if front is not None or back is not None:
        guessed = dominant.copy()
        painted = np.zeros(len(cells), dtype=bool)
        for drawing, side in ((front, 1), (back, -1)):
            if drawing is not None:
                painted[_project_drawing(Path(drawing), side, cells, dims, dominant)] = True
        _match_unpainted(guessed, dominant, painted)

    labels, palette = _kmeans_palette(dominant, colors)
    index = np.zeros(dims, dtype=np.uint8)
    index.reshape(-1)[cells] = labels
    if clean:
        index = _drop_fragments(index)
        index = _fix_specks(index, palette)
    if fill:
        index = _fill_inside(index)
    return VoxelGrid(index=index, palette=palette)


def _dominant_colors(cell_of: np.ndarray, rgb: np.ndarray, cells: int) -> np.ndarray:
    """Per cell: the most frequent colour bin (4 bits per channel), then the mean of the samples in that bin."""
    bins = ((rgb[:, 0].astype(np.int64) >> 4) << 8) | ((rgb[:, 1].astype(np.int64) >> 4) << 4) | (rgb[:, 2] >> 4)
    key = cell_of.astype(np.int64) * 4096 + bins
    keys, key_of, hits = np.unique(key, return_inverse=True, return_counts=True)
    key_cell = keys // 4096
    # Sorted by cell, then by hits descending: the first entry per cell is its dominant bin.
    order = np.lexsort((-hits, key_cell))
    first = order[np.r_[True, key_cell[order][1:] != key_cell[order][:-1]]]
    sums = np.zeros((len(keys), 3))
    np.add.at(sums, key_of, rgb.astype(np.float64))
    out = np.zeros((cells, 3))
    out[key_cell[first]] = sums[first] / hits[first, None]
    return out


def load_drawing(path: Path, erode: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """RGB pixels and figure mask of a drawing. Uses the alpha channel if there is one, otherwise everything
    light and grey that is connected to the border counts as background (paper, guide lines)."""
    from scipy import ndimage

    picture = Image.open(path)
    rgba = np.asarray(picture.convert('RGBA'))
    rgb = rgba[:, :, :3]
    if picture.mode in ('RGBA', 'LA') and (rgba[:, :, 3] < 250).any():
        mask = rgba[:, :, 3] > 128
    else:
        light = (rgb.min(axis=2) > 165) & (rgb.max(axis=2).astype(int) - rgb.min(axis=2) < 32)
        parts, _ = ndimage.label(light)
        border = np.unique(np.concatenate([parts[0], parts[-1], parts[:, 0], parts[:, -1]]))
        mask = ~np.isin(parts, border[border > 0])
        mask = ndimage.binary_fill_holes(ndimage.binary_opening(mask, iterations=2))
    parts, n = ndimage.label(mask)
    if n > 1:  # only the largest figure (crops often cut into the neighbouring one)
        mask = parts == np.argmax(np.bincount(parts.reshape(-1))[1:]) + 1
    if erode:  # stay off the outline at the silhouette
        mask = ndimage.binary_erosion(mask, iterations=erode)
    return rgb, mask


def _project_drawing(path: Path, side: int, cells: np.ndarray, dims: np.ndarray, colors: np.ndarray,
                     max_slope: float = 1.3) -> int:
    """Paints `colors` (per occupied cell, changed in place) with the drawing seen from +z (side 1) or -z (-1).

    The drawing is fitted to the model's silhouette by its height and horizontal centre. Only the first voxel of
    each column gets the colour, and only where the surface faces the viewer (depth slope <= max_slope).
    Returns the number of recoloured voxels.
    """
    from scipy import ndimage

    rgb, mask = load_drawing(path)
    occupied = np.zeros(dims, dtype=bool)
    occupied.reshape(-1)[cells] = True
    sx, sy, sz = occupied.shape
    has = occupied.any(axis=2)
    z = np.arange(sz)
    if side > 0:
        depth = np.where(occupied, z, -1).max(axis=2).astype(np.float64)
    else:
        depth = np.where(occupied, sz - 1 - z, -1).max(axis=2).astype(np.float64)  # distance from the back
    # Surface slope seen from the viewer; smooth a little so single steps do not count as steep.
    filled = np.where(has, depth, ndimage.grey_dilation(depth, size=3))
    smooth = ndimage.uniform_filter(filled, size=3)
    gx, gy = np.gradient(smooth)
    facing = has & (np.hypot(gx, gy) <= max_slope)

    # Fit: figure height to model height, centres on top of each other.
    vs, us = np.nonzero(mask)
    xs, ys = np.nonzero(has)
    scale = (ys.max() + 1 - ys.min()) / (vs.max() + 1 - vs.min())
    u_mid, x_mid = (us.min() + us.max() + 1) / 2, (xs.min() + xs.max() + 1) / 2
    gx_ = (us + 0.5 - u_mid) * scale
    gx_ = x_mid + (gx_ if side > 0 else -gx_)     # seen from behind, image right is model left
    gy_ = ys.min() + (vs.max() + 1 - (vs + 0.5)) * scale
    cx = np.clip(gx_.astype(int), 0, sx - 1)
    cy = np.clip(gy_.astype(int), 0, sy - 1)

    column = cx * sy + cy
    keys, inverse = np.unique(column, return_inverse=True)
    painted = _dominant_colors(inverse, rgb[vs, us], len(keys)).round()
    kx, ky = keys // sy, keys % sy
    use = facing[kx, ky]
    kx, ky, painted = kx[use], ky[use], painted[use]
    kz = depth[kx, ky].astype(int)
    if side < 0:
        kz = sz - 1 - kz
    flat = np.ravel_multi_index((kx, ky, kz), tuple(dims))
    where = np.searchsorted(cells, flat)
    colors[where] = painted
    return where


def _match_unpainted(guessed: np.ndarray, colors: np.ndarray, painted: np.ndarray, groups: int = 40) -> None:
    """Shifts the colours of voxels the drawings did not reach (sides, top) towards the drawing's colours.

    The texture colours are grouped; for each group the mean OKLab difference between drawing and texture on the
    painted voxels is applied to the unpainted voxels of the same group. Groups with too few painted voxels
    stay as they are, so no colour is invented.
    """
    if not painted.any() or painted.all():
        return
    labels, _ = _kmeans_palette(guessed, groups, rounds=8)
    before, after = _srgb_to_oklab(guessed), _srgb_to_oklab(colors)
    n = labels.max() + 1
    hits = np.bincount(labels[painted], minlength=n)
    shift = np.zeros((n, 3))
    np.add.at(shift, labels[painted], after[painted] - before[painted])
    ok = hits >= 25
    shift[ok] /= hits[ok, None]
    shift[~ok] = 0
    rest = ~painted
    colors[rest] = _oklab_to_srgb(before[rest] + shift[labels[rest]])


def _srgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    c = rgb / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    lms = lin @ np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                          [0.2119034982, 0.6806995451, 0.1073969566],
                          [0.0883024619, 0.2817188376, 0.6299787005]]).T
    return np.cbrt(lms) @ np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                                    [1.9779984951, -2.4285922050, 0.4505937099],
                                    [0.0259040371, 0.7827717662, -0.8086757660]]).T


def _oklab_to_srgb(lab: np.ndarray) -> np.ndarray:
    lms = lab @ np.linalg.inv(np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                                        [1.9779984951, -2.4285922050, 0.4505937099],
                                        [0.0259040371, 0.7827717662, -0.8086757660]])).T
    lin = (lms ** 3) @ np.linalg.inv(np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                                               [0.2119034982, 0.6806995451, 0.1073969566],
                                               [0.0883024619, 0.2817188376, 0.6299787005]])).T
    lin = np.clip(lin, 0, 1)
    return 255 * np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)


def _kmeans_palette(rgb: np.ndarray, colors: int, rounds: int = 16) -> tuple[np.ndarray, np.ndarray]:
    """Palette by weighted k-means in OKLab. Returns 1-based labels per input colour and the palette (uint8).

    Clustering runs on the distinct colours (rounded to 5 bits) weighted by the square root of their frequency,
    so small but distinct details (eyes, buttons) keep their own colour instead of being swallowed by large areas.
    """
    q = np.clip(rgb.round(), 0, 255).astype(np.int64) >> 3
    keys, inverse, freq = np.unique((q[:, 0] << 10) | (q[:, 1] << 5) | q[:, 2], return_inverse=True, return_counts=True)
    sums = np.zeros((len(keys), 3))
    np.add.at(sums, inverse, rgb)
    distinct = sums / freq[:, None]
    lab = _srgb_to_oklab(distinct)
    weight = np.sqrt(freq)

    k = min(colors, len(distinct))
    # k-means++ seeding on the weighted distinct colours.
    rng = np.random.default_rng(1)
    centres = [lab[np.argmax(weight)]]
    nearest = ((lab - centres[0]) ** 2).sum(axis=1)
    for _ in range(1, k):
        p = nearest * weight
        if p.sum() <= 0:
            break
        centres.append(lab[rng.choice(len(lab), p=p / p.sum())])
        nearest = np.minimum(nearest, ((lab - centres[-1]) ** 2).sum(axis=1))
    centres = np.array(centres)

    for _ in range(rounds):
        label = _nearest(lab, centres)
        totals = np.zeros_like(centres)
        np.add.at(totals, label, lab * weight[:, None])
        mass = np.bincount(label, weights=weight, minlength=len(centres))
        moved = mass > 0
        centres[moved] = totals[moved] / mass[moved, None]
    label = _nearest(lab, centres)

    # Palette colour = weighted mean sRGB of its members (exact colours, no round trip through OKLab).
    used = np.unique(label)
    remap = np.zeros(len(centres), dtype=np.int32)
    remap[used] = np.arange(1, len(used) + 1)
    totals = np.zeros((len(centres), 3))
    np.add.at(totals, label, distinct * freq[:, None])
    palette = (totals[used] / np.bincount(label, weights=freq, minlength=len(centres))[used, None]).round()
    return remap[label][inverse], np.clip(palette, 0, 255).astype(np.uint8)


def _nearest(points: np.ndarray, centres: np.ndarray, chunk: int = 65536) -> np.ndarray:
    out = np.empty(len(points), dtype=np.int64)
    for i in range(0, len(points), chunk):
        d = ((points[i:i + chunk, None, :] - centres[None, :, :]) ** 2).sum(axis=2)
        out[i:i + chunk] = d.argmin(axis=1)
    return out


def _drop_fragments(index: np.ndarray, keep_ratio: float = 0.002) -> np.ndarray:
    """Removes small loose bits (sampling noise, stray specks floating next to the model)."""
    from scipy import ndimage

    parts, n = ndimage.label(index > 0, structure=np.ones((3, 3, 3)))
    if n <= 1:
        return index
    sizes = np.bincount(parts.reshape(-1))
    sizes[0] = 0
    small = sizes < max(4, sizes.max() * keep_ratio)
    out = index.copy()
    out[small[parts]] = 0
    return out


def _fix_specks(index: np.ndarray, palette: np.ndarray, threshold: float = 0.09) -> np.ndarray:
    """Recolours single voxels that differ strongly from all of their 26 neighbours (texture noise, dark seams).

    Lines and spots of two or more voxels (eyes, buttons, outlines) keep their colour.
    """
    lab = np.vstack([np.zeros((1, 3)), _srgb_to_oklab(palette.astype(np.float64))])
    pad = np.pad(index, 1)
    own = lab[index]
    solid = index > 0
    best = np.full(index.shape, np.inf)
    best_index = index.copy()
    sx, sy, sz = index.shape
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if dx == dy == dz == 0:
                    continue
                other = pad[1 + dx:1 + dx + sx, 1 + dy:1 + dy + sy, 1 + dz:1 + dz + sz]
                d = np.sqrt(((lab[other] - own) ** 2).sum(axis=-1))
                d[other == 0] = np.inf
                closer = d < best
                best[closer] = d[closer]
                best_index[closer] = other[closer]
    speck = solid & (best > threshold) & np.isfinite(best)
    out = index.copy()
    out[speck] = best_index[speck]
    return out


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

# Six face directions: (axis, sign) and their outward normal.
_FACES = [(axis, sign) for axis in range(3) for sign in (1, -1)]


def render_preview(grid: VoxelGrid, path: Path, cell_px: int | None = None,
                   yaws: tuple[float, ...] = (0, 45, 135, 180, 225, 315), pitch: float = 20) -> None:
    """Orthographic views around the model (front = 0 degrees), lit, with ambient occlusion per face."""
    cell_px = cell_px or max(2, min(8, 900 // max(grid.size)))
    views = [render_view(grid, yaw, pitch, cell_px) for yaw in yaws]
    gap = 12
    height = max(view.height for view in views)
    sheet = Image.new('RGB', (sum(view.width for view in views) + gap * (len(views) - 1), height), BACKGROUND)
    x = 0
    for view in views:
        sheet.paste(view, (x, height - view.height))
        x += view.width + gap
    sheet.save(path)


def render_view(grid: VoxelGrid, yaw: float, pitch: float, cell_px: int) -> Image.Image:
    """One orthographic view. yaw 0 looks at the model's front (+z side in glTF), positive yaw turns the camera left."""
    index = grid.index
    solid = index > 0
    padded = np.pad(solid, 1)
    sx, sy, sz = index.shape
    centre = np.array([sx, sy, sz]) / 2

    a, b = np.radians(yaw), np.radians(pitch)
    # Camera basis: right, up, towards the viewer.
    toward = np.array([np.sin(a) * np.cos(b), np.sin(b), np.cos(a) * np.cos(b)])
    right = np.array([np.cos(a), 0.0, -np.sin(a)])
    up = np.cross(toward, right)

    # The light turns with the camera (from the upper left of the viewer), so every view is lit alike.
    light_dir = -0.45 * right + 0.75 * np.array([0.0, 1.0, 0.0]) + 0.5 * toward
    light_dir /= np.linalg.norm(light_dir)

    polys, depths, shades = [], [], []
    for axis, sign in _FACES:
        normal = np.zeros(3)
        normal[axis] = sign
        facing = normal @ toward
        if facing <= 1e-6:
            continue
        shift = [slice(1, -1)] * 3
        shift[axis] = slice(2, None) if sign > 0 else slice(0, -2)
        open_face = solid & ~padded[tuple(shift)]
        xs, ys, zs = np.nonzero(open_face)
        if len(xs) == 0:
            continue
        base = grid.palette[index[xs, ys, zs] - 1].astype(np.float64)
        light = 0.72 + 0.3 * max(0.0, float(normal @ light_dir))  # bright ambient: colours read as in the palette
        ao = _face_occlusion(padded, xs, ys, zs, axis, sign)
        shades.append(np.clip(base * (light * ao)[:, None], 0, 255))

        # Four corners of each face.
        other = [i for i in range(3) if i != axis]
        corners = []
        for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
            c = np.stack([xs, ys, zs], axis=1).astype(np.float64)
            c[:, axis] += 1 if sign > 0 else 0
            c[:, other[0]] += du
            c[:, other[1]] += dv
            corners.append(c - centre)
        corners = np.stack(corners, axis=1)  # (n, 4, 3)
        polys.append(np.stack([corners @ right, -(corners @ up)], axis=2))
        depths.append(corners.mean(axis=1) @ toward)

    polys = np.concatenate(polys) * cell_px
    depths = np.concatenate(depths)
    shades = np.concatenate(shades).astype(np.uint8)
    low = polys.reshape(-1, 2).min(axis=0) - 4
    high = polys.reshape(-1, 2).max(axis=0) + 4
    polys -= low
    image = Image.new('RGB', tuple(int(v) + 1 for v in (high - low)), BACKGROUND)
    draw = ImageDraw.Draw(image)
    for i in np.argsort(depths, kind='stable'):  # far first
        draw.polygon([tuple(p) for p in polys[i]], fill=tuple(int(v) for v in shades[i]))
    return image


def _face_occlusion(padded: np.ndarray, xs, ys, zs, axis: int, sign: int) -> np.ndarray:
    """Darkens faces next to occupied cells in the layer in front of them (cheap ambient occlusion)."""
    other = [i for i in range(3) if i != axis]
    pos = np.stack([xs, ys, zs], axis=1) + 1
    pos[:, axis] += sign
    weight = np.zeros(len(xs))
    for du in (-1, 0, 1):
        for dv in (-1, 0, 1):
            if du == dv == 0:
                continue
            p = pos.copy()
            p[:, other[0]] += du
            p[:, other[1]] += dv
            p = np.clip(p, 0, np.array(padded.shape) - 1)
            weight += padded[p[:, 0], p[:, 1], p[:, 2]] * (1.0 if du == 0 or dv == 0 else 0.5)
    return 1.0 - 0.045 * weight
