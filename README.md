# trellis3d – image in, 3D model and voxel model out. Local, no subscription.

Local image-to-3D with Microsoft's [TRELLIS.2](https://github.com/microsoft/TRELLIS.2): a textured GLB, a voxel model (`.vox`) and preview images, as an MCP server for Claude and as a command-line tool. One-click installers for Windows (NVIDIA, via WSL2) and macOS (Apple Silicon, via [trellis-silicon](https://github.com/sanchez-kim/trellis-silicon)).

> trellis3d is an independent community project. It is not affiliated with, endorsed by or supported by Microsoft. TRELLIS.2 is developed by Microsoft and published under the MIT license; this repository only installs and calls it.

---

Drop an image into a Claude chat and write "Turn this into a 3D model". A few minutes later a folder with everything is ready:

| File | Contents |
|---|---|
| `model.glb` | textured 3D model (PBR, PNG textures); opens in Blender, the Windows 3D Viewer, Godot, Unity, three.js … |
| `model.vox` | voxel model in MagicaVoxel format (160 voxels tall by default, up to 192 colours) |
| `preview.png` | the model from four sides |
| `voxel_preview.png` | the voxel model from the front, both sides at 45° and the back, lit |
| `info.json` | all settings and measurements |
| `image.<ext>` | the source image |
| `back.<ext>` | only if a back view was given (see [Character sheets](#character-sheets-front-and-back-view)) |
| `model.candy` | only if `candy_bake` is set in `config.json` (see [Settings](#settings-configjson)) |

Everything runs on your own computer. There is no account with a 3D service and no cost per model. You only need a free Hugging Face account to download the models.

## Requirements

| | Windows | Mac |
|---|---|---|
| Hardware | NVIDIA GPU (RTX 30/40/50), **8 GB** video memory or more, 16 GB recommended | **Apple Silicon** (M1 or newer), **24 GB** memory or more, 32 GB recommended |
| System | Windows 10/11 with WSL2, NVIDIA driver 570 or newer | current macOS, Xcode with the Metal Toolchain (see below), Python 3.11 or newer |
| Disk space | about 45 GB | about 30 GB |
| Backend | Microsoft's TRELLIS.2 in Ubuntu 22.04 (WSL2) | [trellis-silicon](https://github.com/sanchez-kim/trellis-silicon) (community port to Metal) |
| Time per model | about 1 min (resolution 512) to 3 min (1024_cascade) on an RTX 4080 | about 10 min (1024_cascade) on an M3 Pro with 36 GB; 512 is faster |
| Status | **tested** (RTX 4080, Windows 11) | **tested** (M3 Pro, 36 GB, macOS 26) |

Intel Macs and AMD GPUs do not work, because TRELLIS.2 needs CUDA or Apple's Metal.

**Mac: Metal Toolchain.** trellis-silicon compiles its own Metal shaders (for example in `mtlbvh`). Since Xcode 26 the Metal compiler is no longer part of Xcode itself but a separate download, and the command line tools alone are not enough. Before installing:

```bash
xcode-select -p                                   # must point to Xcode.app, not CommandLineTools
sudo xcode-select -s /Applications/Xcode.app/Contents/Developer   # only if it does not
xcodebuild -downloadComponent MetalToolchain      # about 700 MB
xcrun -sdk macosx metal --version                 # must print a version
```

## Installation

### 1. Prepare Hugging Face (both systems)

1. Create a free account on [huggingface.co](https://huggingface.co/join).
2. Request access to **DINOv3**: [facebook/dinov3-vitl16-pretrain-lvd1689m](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m). Meta approves requests by hand, which takes minutes to days. For "Affiliation" or "Company", "Independent" is fine for private use.
3. Windows only: accept the terms of [briaai/RMBG-2.0](https://huggingface.co/briaai/RMBG-2.0) (background removal, usually granted right away).

You can start the installation already. The installer asks you to log in and checks the access.

### 2a. Windows

1. Download this repository: **Code → Download ZIP** at the top, then unzip it. Or use `git clone`. A short path without spaces or special characters works best, e.g. `C:\trellis3d`. Ubuntu, the models and the results are stored there too.
2. **Double-click `install.bat`.**

The installer
- checks the GPU, driver, WSL2 and free disk space;
- installs Ubuntu 22.04 as a separate WSL distribution `trellis3d` **inside the repository folder** (`wsl\`);
- installs CUDA 12.4, Miniforge, PyTorch and TRELLIS.2 and compiles the CUDA extensions. The first time this takes 30–90 minutes;
- opens the Hugging Face pages and guides you through logging in;
- downloads the models (about 17 GB);
- registers the MCP server `trellis3d` with Claude Code, if it is installed.

If WSL2 is still missing, the installer tells you what to do: run `wsl --install --no-distribution` in a PowerShell **as administrator**, restart Windows, then run `install.bat` again.

If something went wrong, or the DINOv3 access came through later, **simply run `install.bat` again**. Finished steps are skipped.

Options for `install.bat`: `-Distro <name>` (another WSL distribution name), `-NoMcp` (do not register with Claude Code), `-Yes` (answer every question with yes).

### 2b. Mac (Apple Silicon)

```bash
git clone https://github.com/deejing/trellis3d-mcp.git ~/trellis3d
cd ~/trellis3d
bash install.command
```

Or download the ZIP, unzip it and start `install.command` with **right-click → Open**. macOS blocks a double-click the first time.

The installer
- checks the chip, memory, Python and the Xcode command line tools;
- fetches [trellis-silicon](https://github.com/sanchez-kim/trellis-silicon) into `backend/` and sets it up, and downloads the Metal Toolchain if it is missing; if that fails (no full Xcode), it continues with a slower fallback without the Metal backends (see [Requirements](#requirements));
- guides you through logging in to Hugging Face;
- downloads the models (about 17 GB);
- registers the MCP server `trellis3d` with Claude Code.

Here too: if there are problems or the access came through late, just run the installer again. Options: `--no-mcp`, `--yes`.

## Usage

### With Claude Code (desktop app, terminal or IDE)

In a **new** session after the installation:

> *(drop an image into the chat)* Turn this into a 3D model.

> Turn this into a 3D model, fast (512), with 60,000 triangles and a voxel model with 64 voxels and 16 colours.

> Recompute the voxel model of "lantern" with 32 voxels and stronger colours.

Claude shows you both preview images and names the folder. The tools of the MCP server:

| Tool | Purpose |
|---|---|
| `image_to_3d` | image → model folder (see above) |
| `revoxelize` | recompute only the voxel model with other settings (seconds) |
| `list_models` | all generated models |
| `unload_model` | free the memory right away (otherwise after 15 minutes idle) |

Parameters of `image_to_3d` (all optional except `image`):

| Parameter | Default | Meaning |
|---|---|---|
| `image` | – | path to the image, or a file name in the `input` folder |
| `name` | image file name | name of the output folder |
| `resolution` | `1024_cascade` (NVIDIA), `512` (Mac) | `512` fast, `1024`, `1024_cascade` detailed, `1536_cascade` very detailed (NVIDIA only, lots of memory) |
| `texture_size` | 2048 | texture size in pixels (at most 2048 on the Mac) |
| `faces` | 400000 | target triangle count; for game props rather 30000–80000 |
| `seed` | 42 | another value gives another variant |
| `voxel_resolution` | 160 | voxels along the longest axis (4–256); 48–64 for small, blocky props |
| `voxel_colors` | 192 | size of the palette (2–255) |
| `saturation` | 1.1 | colour saturation of the voxels (1.0 = as in the texture) |
| `fill_voxels` | true | fill cavities (solid model) |
| `back_image` | – | drawing of the back side; its colours are projected onto the back of the voxel model |
| `project_drawings` | false | project the colours of the input image onto the front of the voxel model |
| `min_depth` | 0 | e.g. `0.15`: retry up to three other seeds while the model comes out as a flat card (NVIDIA only) |

`revoxelize` takes `name` plus the voxel parameters, `back_image` and `project_drawings`.

### Character sheets (front and back view)

TRELLIS.2 sees only one image, so it has to guess the back. If you have a drawing of the back as well (a turnaround or character sheet), crop the front and the back view into two images of the same height and pass the back as `back_image`:

> Turn front.png into a 3D model, with back.png as back view.

The shape still comes from TRELLIS.2. The voxelizer projects the front image onto the voxels that face the viewer and the back image onto those facing away, fitted to the model's silhouette by height and centre. Faces, buttons and the back then look like the drawing. The voxels in between (sides, top) keep the texture colour, shifted towards the drawing's colours so there is no visible seam. Light, plain backgrounds (paper, guide lines) are removed automatically; a PNG with transparency is used as it is.

**Tips for good results:** a single object, fully in the picture, seen slightly from above, with a plain background. An image with a transparent background (PNG) skips the automatic background removal.

**Flat cards:** drawings, especially cut out with a hard edge and a light fringe, sometimes come out as a flat board with the picture printed on it. Put the drawing on a white background and let the background removal do its job, or set `min_depth` (about `0.15` for characters).

### Without Claude

- **Windows:** put images into `input\` and double-click `generate.bat`, or drag images onto `generate.bat`.
- **Mac:** put images into `input/` and run `./generate.command`.

Options work on the command line too, e.g. `generate.bat --resolution 512 --faces 60000 --voxel-resolution 64`. Available options: `--resolution`, `--texture-size`, `--faces`, `--seed`, `--voxel-resolution`, `--voxel-colors`, `--saturation`, `--hollow` (do not fill the voxel model), `--back-image`, `--project` and `--min-depth` (see above). `generate.bat --help` lists them. The results end up in `output\<name>\` as well.

On Windows, `windows\run.ps1` has more commands:

```powershell
powershell -File windows\run.ps1 generate photo.png --resolution 512
powershell -File windows\run.ps1 web     # Microsoft's web interface on http://localhost:7860
powershell -File windows\run.ps1 test    # runs every MCP tool once, without Claude
powershell -File windows\run.ps1 shell   # opens a shell in the Ubuntu distribution
```

### Registering with Claude by hand

The installers do this with `claude mcp add`. If that did not work, or for **Claude Desktop** (`claude_desktop_config.json`):

Windows (adjust the path):

```json
{
  "mcpServers": {
    "trellis3d": {
      "command": "wsl.exe",
      "args": ["-d", "trellis3d", "--", "bash", "-lc",
               "source ~/miniforge3/etc/profile.d/conda.sh && conda activate trellis2 && exec python '/mnt/c/trellis3d/trellis3d/server.py'"]
    }
  }
}
```

Mac (adjust the path):

```json
{
  "mcpServers": {
    "trellis3d": {
      "command": "/Users/YOU/trellis3d/backend/trellis-silicon/.venv/bin/python",
      "args": ["/Users/YOU/trellis3d/trellis3d/server.py"]
    }
  }
}
```

In Claude Desktop, images from the chat are not saved as files on disk. There, put the image into `input` and tell Claude the file name.

## Settings (`config.json`)

The installer writes `config.json` into the repository folder. You can add these keys by hand:

| Key | Meaning |
|---|---|
| `output_dir` | another output folder (default: `output` in the repository) |
| `default_resolution` | another default resolution, e.g. `"512"` |
| `candy_bake` | path to a `candy-bake` executable; then `model.candy` is created as well (for the author's own Candy engine, irrelevant for everyone else) |

## How it works

1. **TRELLIS.2** turns the image into a model made of "O-voxels" (shape and PBR material) and converts it into a textured mesh → `model.glb`.
2. The **voxelizer** (`trellis3d/voxel.py`) samples the surface densely (about 24 samples per surface cell) and reads the colour from the texture. Each cell takes the *dominant* colour of its samples rather than their average, so borders between colours stay sharp. Front and back drawings are projected if given. The colours are reduced to a palette by weighted k-means in OKLab (small, distinct details such as eyes keep their own colour), loose fragments and single stray voxels are removed, cavities are filled, and a MagicaVoxel `.vox` is written (Z up, as usual in MagicaVoxel).
3. The **previews** are rendered by TRELLIS.2's renderer on Windows, and on the Mac by a simple point renderer that needs no GPU (`trellis3d/preview.py`).

## Uninstalling

- **Windows:** `uninstall.bat`. Removes the Claude registration and the WSL distribution including the models; on request also the results.
- **Mac:** `bash uninstall.command`. Removes the Claude registration and `backend/`. The script tells you where the models in the Hugging Face cache are.

After that you can delete the repository folder.

## Troubleshooting

| Problem | Solution |
|---|---|
| `wsl --install … --location` is unknown | run `wsl --update`, then `install.bat` again |
| "access MISSING" | wait for the access on Hugging Face, then run the installer again |
| "Not logged in to Hugging Face" | run the installer again and log in at the Hugging Face step |
| Not enough video memory / very slow | use resolution `512` (`resolution` or `--resolution 512`) |
| Mac: `Building wheel for mtlbvh … error` with `cannot execute tool 'metal' due to missing Metal Toolchain` | the Metal Toolchain is missing: run `xcodebuild -downloadComponent MetalToolchain` (needs full Xcode, see [Requirements](#requirements)), check with `xcrun -sdk macosx metal --version`, then run the installer again |
| Mac: runs keep getting slower | the Mac is too hot; let it cool down (see trellis-silicon) |
| Claude does not know the tool | open a new session; `claude mcp list` shows whether `trellis3d` is connected |

## Security notes

- Everything runs on your computer. Images and models are not uploaded anywhere; the only network access is the installation (packages, models) and the Hugging Face login.
- Your Hugging Face token is stored by the `hf` tool inside the Ubuntu distribution (Windows) or in `~/.cache/huggingface` (Mac). It never ends up in this folder. The uninstaller removes the distribution including the token.
- The MCP server only accepts image files (`.png`, `.jpg`, `.jpeg`, `.webp`) as input and only writes into the output folder. Model names are checked so that no path outside it can be reached.
- On Windows, the model runs offline from the local cache after installation (`HF_HUB_OFFLINE=1`): the background removal model loads code from its Hugging Face repository, and this prevents silent updates of that code. Running the installer again updates the models on purpose.
- The installers use fixed versions (TRELLIS.2 and trellis-silicon at tested commits, pinned Python packages). The Windows installer creates its own WSL distribution; it does not change your other distributions.
- Microsoft's web interface (`run.ps1 web`) only listens on `localhost`.

## Licenses

The code in this repository is under the **MIT license** (see [LICENSE](LICENSE)). The models and some components that the installer downloads have **their own licenses**, and some of them do **not allow commercial use**. Details are in [THIRD_PARTY.md](THIRD_PARTY.md). Check them before you sell generated models.

Names such as Microsoft, TRELLIS, NVIDIA, CUDA, Meta, Apple, Claude and Hugging Face belong to their respective owners and are used here only to describe what the software works with.

## Thanks

- [microsoft/TRELLIS.2](https://github.com/microsoft/TRELLIS.2) – the model itself
- [sanchez-kim/trellis-silicon](https://github.com/sanchez-kim/trellis-silicon) and [shivampkumar/trellis-mac](https://github.com/shivampkumar/trellis-mac) – the Mac port
- [Model Context Protocol](https://modelcontextprotocol.io) – the connection to Claude
