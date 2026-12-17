"""GLB preview without a GPU: densely sampled surface with texture colours, a depth buffer and simple lighting.

Used on the Mac (TRELLIS.2's CUDA renderer is not available there) and as a fallback on Windows/Linux.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from .voxel import BACKGROUND, sample_surface

LIGHT = np.array([-0.4, 0.7, 0.6]) / np.linalg.norm([-0.4, 0.7, 0.6])


def render_glb(glb_path: Path, out: Path, size: int = 512, views: int = 4, points: int = 1_500_000) -> None:
    import trimesh

    mesh = trimesh.load(str(glb_path), force='mesh')
    positions, faces, colors = sample_surface(mesh, points, seed=2)
    normals = mesh.face_normals[faces]

    positions = positions - (mesh.bounds[0] + mesh.bounds[1]) / 2
    radius = float(np.linalg.norm(positions, axis=1).max()) or 1.0

    frames = [
        _render_view(positions, normals, colors.astype(np.float64), radius, yaw=np.pi / 2 - i * 2 * np.pi / views, pitch=0.35, size=size)
        for i in range(views)
    ]
    Image.fromarray(np.concatenate(frames, axis=1)).save(out)


def _render_view(points, normals, colors, radius, yaw, pitch, size):
    """Orthographic camera circling the Y axis, looking slightly down along -Z."""
    cy, sy, cp, sp = np.cos(yaw), np.sin(yaw), np.cos(pitch), np.sin(pitch)
    rotation = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ np.array([[cy, 0, -sy], [0, 1, 0], [sy, 0, cy]])
    p = points @ rotation.T
    n = normals @ rotation.T

    front = n[:, 2] > -0.05  # drop back faces
    p, n, colors = p[front], n[front], colors[front]
    shaded = np.clip(colors * (0.35 + 0.65 * np.clip(n @ LIGHT, 0, 1))[:, None], 0, 255)

    scale = size * 0.46 / radius
    px = np.round(size / 2 + p[:, 0] * scale).astype(int)
    py = np.round(size / 2 - p[:, 1] * scale).astype(int)
    depth = p[:, 2]  # larger = nearer

    image = np.tile(np.array(BACKGROUND, dtype=np.float64), (size, size, 1))
    zbuffer = np.full((size, size), -np.inf)
    order = np.argsort(depth)  # far first, near last: later writes win
    for dx in (0, 1):  # 2x2 splats close the gaps between samples
        for dy in (0, 1):
            x, y = px[order] + dx, py[order] + dy
            inside = (x >= 0) & (x < size) & (y >= 0) & (y < size)
            x, y, z, c = x[inside], y[inside], depth[order][inside], shaded[order][inside]
            nearer = z >= zbuffer[y, x]
            image[y[nearer], x[nearer]] = c[nearer]
            zbuffer[y[nearer], x[nearer]] = z[nearer]
    return image.astype(np.uint8)
