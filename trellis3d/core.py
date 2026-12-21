"""Image -> model folder with model.glb, preview.png, model.vox, voxel_preview.png, info.json (and model.candy if configured).

Two backends:
- cuda: Microsoft's TRELLIS.2 in this process (Windows via WSL2, Linux; NVIDIA GPU). Stays loaded between runs.
- mps:  trellis-silicon (community port for Apple Silicon), called as a command-line tool for each run.
"""
from __future__ import annotations

import gc
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import config, preview, voxel

RESOLUTIONS = ('512', '1024', '1024_cascade', '1536_cascade')
MAC_RESOLUTIONS = ('512', '1024', '1024_cascade')

ProgressCallback = Callable[[int, str], None]


@dataclass
class Options:
    resolution: str | None = None  # None = config.default_resolution()
    texture_size: int = 2048
    faces: int = 400_000
    seed: int = 42
    voxel_resolution: int = 160
    voxel_colors: int = 192
    saturation: float = 1.1
    fill_voxels: bool = True
    back_image: Path | None = None   # drawing of the back side (character sheets); copied into the folder
    project_drawings: bool = False   # paint the voxels with the colours of the input image (front) and back.*
    min_depth: float = 0.0           # >0: retry other seeds while the model is flatter than this (depth / height)

    def check(self) -> None:
        """Rejects values that would produce invalid files or exhaust memory."""
        _in_range('texture_size', self.texture_size, 256, 4096)
        _in_range('faces', self.faces, 1_000, 2_000_000)
        _in_range('voxel_resolution', self.voxel_resolution, 4, 256)   # .vox allows at most 256 per axis
        _in_range('voxel_colors', self.voxel_colors, 2, 255)           # .vox palette has 255 entries
        _in_range('saturation', self.saturation, 0.0, 4.0)
        _in_range('min_depth', self.min_depth, 0.0, 0.5)


def _in_range(name: str, value, low, high) -> None:
    if not low <= value <= high:
        raise ValueError(f'{name} must be between {low} and {high} (got {value}).')


IMAGE_TYPES = {'.png', '.jpg', '.jpeg', '.webp'}


def check_image(path: Path) -> None:
    """Accepts only real image files, so no other file ends up copied into the output folder."""
    from PIL import Image as PILImage

    if path.suffix.lower() not in IMAGE_TYPES:
        raise ValueError(f'Not a supported image type ({", ".join(sorted(IMAGE_TYPES))}): {path.name}')
    try:
        with PILImage.open(path) as picture:
            picture.verify()
    except Exception as error:
        raise ValueError(f'Not a readable image: {path.name} ({error})') from None


# ---------------------------------------------------------------- backends

class CudaBackend:
    """TRELLIS.2 in-process. The pipeline stays loaded until unload()."""

    name = 'cuda'

    def __init__(self) -> None:
        os.environ.setdefault('OPENCV_IO_ENABLE_OPENEXR', '1')
        os.environ.setdefault('PYTORCH_CUDA_ALLOC_CONF', 'expandable_segments:True')
        # Use only the models the installer downloaded. The background removal model is loaded with
        # trust_remote_code, so a silent update could run new code; set HF_HUB_OFFLINE=0 to allow downloads.
        os.environ.setdefault('HF_HUB_OFFLINE', '1')
        trellis_dir = config.trellis_dir()
        if str(trellis_dir) not in sys.path:
            sys.path.insert(0, str(trellis_dir))
        os.chdir(trellis_dir)  # TRELLIS.2 expects its own folder as working directory
        self._pipeline = None
        self._envmap = None

    @property
    def loaded(self) -> bool:
        return self._pipeline is not None

    def generate(self, image: Path, folder: Path, options: Options) -> dict:
        import o_voxel
        import torch
        from PIL import Image

        started = time.time()
        was_loaded = self.loaded
        pipeline = self._load()
        load_seconds = round(time.time() - started, 1)

        torch.cuda.reset_peak_memory_stats()
        started = time.time()
        picture = Image.open(image)
        # Drawings sometimes come out as a flat card (the figure printed on a board). With min_depth set,
        # other seeds are tried while the shallowest extent stays below min_depth times the largest.
        attempts = [options.seed + i * 1000 for i in range(4)] if options.min_depth > 0 else [options.seed]
        for seed in attempts:
            mesh = pipeline.run(picture, seed=seed, pipeline_type=options.resolution)[0]
            v = mesh.vertices.detach().float().cpu()
            extent = (v.max(dim=0).values - v.min(dim=0).values)
            depth = float(extent.min() / extent.max())
            if depth >= options.min_depth or seed == attempts[-1]:
                break
            print(f'Seed {seed}: flat model (depth {depth:.2f}), trying another seed', file=sys.stderr)
            del mesh
            gc.collect()
            torch.cuda.empty_cache()
        mesh.simplify(16_777_216)  # nvdiffrast limit
        glb = o_voxel.postprocess.to_glb(
            vertices=mesh.vertices,
            faces=mesh.faces,
            attr_volume=mesh.attrs,
            coords=mesh.coords,
            attr_layout=mesh.layout,
            voxel_size=mesh.voxel_size,
            aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]],
            decimation_target=options.faces,
            texture_size=options.texture_size,
            remesh=True,
            remesh_band=1,
            remesh_project=0,
        )
        # PNG instead of WebP textures: some tools (candy-bake, older viewers) do not support EXT_texture_webp.
        glb.export(str(folder / 'model.glb'), extension_webp=False)
        stats = {
            'seed_used': seed,
            'depth': round(depth, 2),
            'faces': int(len(glb.faces)),
            'seconds': round(time.time() - started),
            'peak_vram_gb': round(torch.cuda.max_memory_allocated() / 2**30, 1),
            'load_seconds': None if was_loaded else load_seconds,
        }

        try:
            self._render_preview(mesh, folder / 'preview.png')
        except Exception as error:  # a failed preview must not cost the model
            print(f'TRELLIS.2 preview failed ({error}), using the simple preview', file=sys.stderr)
            preview.render_glb(folder / 'model.glb', folder / 'preview.png')

        del mesh, glb
        gc.collect()
        torch.cuda.empty_cache()
        return stats

    def unload(self) -> bool:
        if self._pipeline is None:
            return False
        import torch

        self._pipeline = None
        self._envmap = None
        gc.collect()
        torch.cuda.empty_cache()
        return True

    def _load(self):
        if self._pipeline is None:
            import cv2
            import torch
            from trellis2.pipelines import Trellis2ImageTo3DPipeline
            from trellis2.renderers import EnvMap

            self._pipeline = Trellis2ImageTo3DPipeline.from_pretrained('microsoft/TRELLIS.2-4B')
            self._pipeline.cuda()
            hdri = cv2.imread(str(config.trellis_dir() / 'assets/hdri/studio.exr'), cv2.IMREAD_UNCHANGED)
            self._envmap = EnvMap(torch.tensor(cv2.cvtColor(hdri, cv2.COLOR_BGR2RGB), dtype=torch.float32, device='cuda'))
        return self._pipeline

    def _render_preview(self, mesh, out: Path) -> None:
        import numpy as np
        from PIL import Image
        from trellis2.utils import render_utils

        frames = render_utils.render_video(mesh, resolution=512, num_frames=4, envmap=self._envmap, verbose=False)
        background = np.array(voxel.BACKGROUND, dtype=np.float32)
        views = []
        for rgb, alpha in zip(frames['shaded'], frames['alpha']):
            rgb = np.asarray(rgb, dtype=np.float32)[..., :3]
            alpha = np.asarray(alpha, dtype=np.float32)
            alpha = (alpha[..., :1] if alpha.ndim == 3 else alpha[..., None]) / 255.0
            views.append((rgb * alpha + background * (1 - alpha)).astype(np.uint8))
        Image.fromarray(np.concatenate(views, axis=1)).save(out)


class MpsBackend:
    """trellis-silicon (github.com/sanchez-kim/trellis-silicon) as a subprocess; loads the model on every run."""

    name = 'mps'
    loaded = False

    def generate(self, image: Path, folder: Path, options: Options) -> dict:
        if options.resolution not in MAC_RESOLUTIONS:
            raise ValueError(f'On the Mac, resolution must be one of {", ".join(MAC_RESOLUTIONS)}.')
        texture_size = min(options.texture_size, 2048)  # trellis-silicon supports 512, 1024 and 2048
        command = [
            str(self._executable()), str(image),
            '--output', 'model',
            '--seed', str(options.seed),
            '--pipeline-type', options.resolution,
            '--texture-size', str(texture_size),
        ]
        env = dict(os.environ, PYTORCH_ENABLE_MPS_FALLBACK='1', BAKE_MAX_FACES=str(options.faces))

        started = time.time()
        result = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True)
        sys.stderr.write(result.stdout[-4000:] + result.stderr[-4000:])
        if result.returncode != 0:
            raise RuntimeError(f'trellis-silicon failed ({result.returncode}): {(result.stderr or result.stdout)[-800:]}')

        glb = self._find_output(folder, started)
        preview.render_glb(glb, folder / 'preview.png')

        import trimesh
        faces = len(trimesh.load(str(glb), force='mesh').faces)
        return {'faces': int(faces), 'seconds': round(time.time() - started), 'texture_size_used': texture_size}

    def unload(self) -> bool:
        return False

    @staticmethod
    def _executable() -> Path:
        candidate = Path(sys.executable).parent / 'trellis-silicon'
        if candidate.exists():
            return candidate
        found = shutil.which('trellis-silicon')
        if not found:
            raise RuntimeError('trellis-silicon not found. Please run install.command again.')
        return Path(found)

    @staticmethod
    def _find_output(folder: Path, started: float) -> Path:
        glb = folder / 'model.glb'
        if glb.exists():
            return glb
        fresh = sorted((p for p in folder.rglob('*.glb') if p.stat().st_mtime >= started), key=lambda p: p.stat().st_mtime)
        if not fresh:
            raise RuntimeError('trellis-silicon did not write a GLB file.')
        shutil.move(str(fresh[-1]), glb)
        return glb


def make_backend() -> CudaBackend | MpsBackend:
    return MpsBackend() if config.settings()['backend'] == 'mps' else CudaBackend()


# ---------------------------------------------------------------- model folders

lock = threading.Lock()  # one generation at a time


def new_model_dir(name: str) -> Path:
    base = re.sub(r'[^\w\-]+', '_', name).strip('_') or 'model'
    root = config.output_dir()
    folder, n = root / base, 2
    while folder.exists():
        folder, n = root / f'{base}_{n}', n + 1
    folder.mkdir(parents=True)
    return folder


def find_model_dir(name: str) -> Path:
    # Only plain folder names: no paths, no "..", so nothing outside the output folder is touched.
    if not re.fullmatch(r'[\w\-]+', name):
        raise ValueError(f'Invalid model name "{name}" (letters, digits, "_" and "-" only; see list_models).')
    folder = config.output_dir() / name
    if not folder.is_dir():
        raise ValueError(f'No model folder "{name}" in {config.to_host(config.output_dir())}.')
    return folder


def read_info(folder: Path) -> dict:
    path = folder / 'info.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}


def write_info(folder: Path, info: dict) -> None:
    (folder / 'info.json').write_text(json.dumps(info, indent=2), encoding='utf-8')


# ---------------------------------------------------------------- steps

def run(backend, image: Path, folder: Path, options: Options, progress: ProgressCallback = lambda step, text: None) -> dict:
    """The whole job for one image. `progress(step, text)` reports steps 0..4."""
    options.resolution = options.resolution or config.default_resolution()
    if options.resolution not in RESOLUTIONS:
        raise ValueError(f'resolution must be one of {", ".join(RESOLUTIONS)}.')
    options.check()
    check_image(image)

    shutil.copy2(image, folder / f'image{image.suffix.lower()}')
    store_back_image(folder, options)
    info: dict = {
        'created': datetime.now().isoformat(timespec='seconds'),
        'source': str(image),
        'backend': backend.name,
    }

    progress(0, f'TRELLIS.2 is generating the model ({options.resolution})')
    with lock:
        stats = backend.generate(image, folder, options)
    info['model'] = {'resolution': options.resolution, 'seed': options.seed, 'texture_size': options.texture_size, **stats}

    progress(2, 'candy-bake')
    candy = bake_candy(folder)
    if candy is not None:
        info['candy'] = candy

    progress(3, 'Voxel model')
    info['voxel'] = make_voxels(folder, options)
    write_info(folder, info)
    progress(4, 'Done')
    return info


def bake_candy(folder: Path) -> str | None:
    """Optional: model.glb -> model.candy with a configured candy-bake executable."""
    tool = config.candy_bake()
    if tool is None:
        return None
    glb, out = folder / 'model.glb', folder / 'model.candy'
    if tool.suffix == '.exe':  # Windows program called from WSL: hand it Windows paths
        args = [str(tool), config.to_host(glb), config.to_host(out)]
    else:
        args = [str(tool), str(glb), str(out)]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.TimeoutExpired) as error:  # e.g. WSL cannot start .exe files right now
        return f'failed: {error}'
    text = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        return f'failed ({result.returncode}): {text[-500:]}'
    return text.splitlines()[-1] if text else 'ok'


def store_back_image(folder: Path, options: Options) -> None:
    """Copies the back view into the model folder as back.<ext> (replacing an older one)."""
    if options.back_image is None:
        return
    check_image(options.back_image)
    for old in folder.glob('back.*'):
        old.unlink()
    shutil.copy2(options.back_image, folder / f'back{options.back_image.suffix.lower()}')


def _folder_image(folder: Path, stem: str) -> Path | None:
    return next((p for p in sorted(folder.glob(f'{stem}.*')) if p.suffix.lower() in IMAGE_TYPES), None)


def make_voxels(folder: Path, options: Options) -> dict:
    options.check()
    started = time.time()
    front = back = None
    if options.project_drawings or options.back_image is not None:
        front = _folder_image(folder, 'image')
        back = _folder_image(folder, 'back')
    grid = voxel.voxelize(
        folder / 'model.glb',
        resolution=options.voxel_resolution,
        colors=options.voxel_colors,
        saturation=options.saturation,
        fill=options.fill_voxels,
        front=front,
        back=back,
    )
    voxel.write_vox(grid, folder / 'model.vox')
    voxel.render_preview(grid, folder / 'voxel_preview.png')
    return {
        'resolution': options.voxel_resolution,
        'colors': int(len(grid.palette)),
        'saturation': options.saturation,
        'filled': options.fill_voxels,
        'projected': [p.name for p in (front, back) if p is not None],
        'size_xyz': list(grid.size),
        'voxels': grid.count,
        'seconds': round(time.time() - started, 1),
    }


def summary(folder: Path, info: dict) -> str:
    lines = [f'Folder: {config.to_host(folder)}']
    if 'model' in info:
        m = info['model']
        vram = f", peak VRAM {m['peak_vram_gb']} GB" if 'peak_vram_gb' in m else ''
        texture = m.get('texture_size_used', m['texture_size'])
        lines.append(f"GLB: model.glb ({m['resolution']}, seed {m['seed']}, texture {texture}, "
                     f"{m['faces']:,} faces, {m['seconds']} s{vram})")
    if 'candy' in info:
        lines.append(f"Engine: model.candy - {info['candy']}")
    if 'voxel' in info:
        v = info['voxel']
        x, y, z = v['size_xyz']
        lines.append(f"Voxels: model.vox ({x}x{y}x{z}, Y up, {v['voxels']:,} voxels, {v['colors']} colours, "
                     f"saturation {v['saturation']}, {'solid' if v['filled'] else 'hollow'})")
        if v.get('projected'):
            lines.append(f"Colours projected from: {', '.join(v['projected'])}")
    lines.append('Previews: preview.png (model, 4 sides), voxel_preview.png (voxels, front, sides and back)')
    return '\n'.join(lines)
