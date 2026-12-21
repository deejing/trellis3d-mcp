"""Without Claude: creates one model folder per image, exactly like the MCP server.

    python -m trellis3d.cli [image ...] [--resolution 512] [--faces 80000] [--voxel-resolution 64] [--voxel-colors 16] ...

Without images: every image in the input folder that has no model folder yet.
On Windows, run.ps1 hands the arguments over as JSON in the environment variable TRELLIS3D_ARGV, so file
names never pass through a shell command line.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from trellis3d import config, core  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Image -> 3D model (GLB), voxel model (.vox) and previews')
    parser.add_argument('images', nargs='*', help='image files (default: new images in the input folder)')
    parser.add_argument('--resolution', choices=core.RESOLUTIONS, help=f'default: {config.default_resolution()}')
    parser.add_argument('--texture-size', type=int, default=2048)
    parser.add_argument('--faces', type=int, default=400_000, help='target triangle count')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--voxel-resolution', type=int, default=160, help='voxels along the longest axis')
    parser.add_argument('--voxel-colors', type=int, default=192, help='size of the voxel palette')
    parser.add_argument('--saturation', type=float, default=1.1)
    parser.add_argument('--hollow', action='store_true', help='do not fill the voxel model')
    parser.add_argument('--back-image', help='drawing of the back side, projected onto the voxel model (one image only)')
    parser.add_argument('--project', action='store_true', help='project the colours of the image onto the voxel front')
    parser.add_argument('--min-depth', type=float, default=0.0, help='retry other seeds while the model is flatter (e.g. 0.15)')
    argv = json.loads(os.environ['TRELLIS3D_ARGV']) if os.environ.get('TRELLIS3D_ARGV') else None
    return parser.parse_args(argv)


def pending_images() -> list[Path]:
    done = {folder.name for folder in config.output_dir().iterdir() if folder.is_dir()}
    return sorted(f for f in config.input_dir().iterdir() if f.suffix.lower() in core.IMAGE_TYPES and f.stem not in done)


def main() -> None:
    args = parse_args()
    images = [config.to_local(i) for i in args.images] if args.images else pending_images()
    if not images:
        print(f'No new images in {config.to_host(config.input_dir())}.')
        return

    backend = core.make_backend()
    for image in images:
        if not image.is_file():
            print(f'Not found: {image}')
            continue
        print(f'--- {image.name}')
        options = core.Options(args.resolution, args.texture_size, args.faces, args.seed,
                               args.voxel_resolution, args.voxel_colors, args.saturation, not args.hollow,
                               config.to_local(args.back_image) if args.back_image else None, args.project,
                               args.min_depth)
        try:
            core.check_image(image)
            options.check()
        except ValueError as error:
            print(f'    skipped: {error}')
            continue
        folder = core.new_model_dir(image.stem)
        info = core.run(backend, image, folder, options, lambda step, text: print(f'    {text}', flush=True))
        print(core.summary(folder, info))


if __name__ == '__main__':
    main()
