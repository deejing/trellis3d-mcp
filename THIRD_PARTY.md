# Third-party components and their licenses

This repository contains **no** third-party models or third-party code. The installers download everything below
from the original sources, and each component keeps its own license. Check them, especially before any
**commercial use** of the generated models. This overview is not legal advice; the linked texts are what counts.

During installation, `linux/patch-trellis.py` makes a small compatibility change to the downloaded TRELLIS.2 code
(MIT license) on your machine. The changed code is not redistributed by this repository.

## Models (Hugging Face)

| Model | Used for | License | Commercial use? |
|---|---|---|---|
| [microsoft/TRELLIS.2-4B](https://huggingface.co/microsoft/TRELLIS.2-4B), [microsoft/TRELLIS-image-large](https://huggingface.co/microsoft/TRELLIS-image-large) | Image to 3D | MIT | yes |
| [facebook/dinov3-vitl16-pretrain-lvd1689m](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m) | Image features | DINOv3 License (Meta), access must be requested | read Meta's terms |
| [briaai/RMBG-2.0](https://huggingface.co/briaai/RMBG-2.0) (Windows/Linux only) | Background removal | CC BY-NC 4.0 | **no** (workaround: use images with a transparent background) |
| [ZhengPeng7/BiRefNet](https://huggingface.co/ZhengPeng7/BiRefNet) (Mac only) | Background removal | MIT | yes |

## Software

| Component | Source | License |
|---|---|---|
| TRELLIS.2 (code, incl. o-voxel) | [microsoft/TRELLIS.2](https://github.com/microsoft/TRELLIS.2) | MIT |
| nvdiffrast | [NVlabs/nvdiffrast](https://github.com/NVlabs/nvdiffrast) | NVIDIA Source Code License, **non-commercial only** |
| nvdiffrec (renderutils) | [NVlabs/nvdiffrec](https://github.com/NVlabs/nvdiffrec) | NVIDIA Source Code License, **non-commercial only** |
| CuMesh, FlexGEMM | [JeffreyXiang](https://github.com/JeffreyXiang) | see the respective repository |
| flash-attention | [Dao-AILab/flash-attention](https://github.com/Dao-AILab/flash-attention) | BSD-3-Clause |
| trellis-silicon (Mac) | [sanchez-kim/trellis-silicon](https://github.com/sanchez-kim/trellis-silicon) | MIT |
| PyTorch | [pytorch.org](https://pytorch.org) | BSD-3-Clause |
| CUDA Toolkit | [NVIDIA](https://developer.nvidia.com/cuda-toolkit) | NVIDIA CUDA EULA |
| Miniforge | [conda-forge/miniforge](https://github.com/conda-forge/miniforge) | BSD-3-Clause |
| trimesh, MCP Python SDK | PyPI | MIT |
| Ubuntu 22.04 (WSL) | Canonical | various free licenses |

On Windows/Linux, nvdiffrast and nvdiffrec bake the textures. This means that **generating models with this
installation is only covered for non-commercial purposes**, unless you have your own license from NVIDIA.
