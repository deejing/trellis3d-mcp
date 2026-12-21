"""Runs every tool of the MCP server once, without Claude.

    python trellis3d/testclient.py [resolution] [image]

Default image: the example image of Microsoft's TRELLIS.2 (only present with the cuda backend).
"""
import asyncio
import base64
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trellis3d import config  # noqa: E402

RESOLUTION = sys.argv[1] if len(sys.argv) > 1 else '512'
IMAGE = sys.argv[2] if len(sys.argv) > 2 else str(config.trellis_dir() / 'assets' / 'example_image' / 'T.png')


def show(result) -> None:
    for content in result.content:
        if content.type == 'text':
            print(content.text)
        elif content.type == 'image':
            print(f'[image {content.mimeType}, {len(base64.b64decode(content.data)) // 1024} KiB]')
    if result.isError:
        print('TOOL ERROR')


async def progress(step, total, message) -> None:
    print(f'  progress {step}/{total} {message}')


async def main() -> None:
    server = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve().parent / 'server.py')])
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print('tools:', [tool.name for tool in tools.tools])

            started = time.time()
            result = await session.call_tool('image_to_3d', {'image': IMAGE, 'name': 'test_mcp', 'resolution': RESOLUTION},
                                             progress_callback=progress)
            print(f'--- image_to_3d ({time.time() - started:.0f} s)')
            show(result)
            if result.isError:
                raise SystemExit('image_to_3d failed')
            # The server picks test_mcp_2, _3 ... if the folder exists; re-voxelize the one just made.
            folder_line = result.content[0].text.splitlines()[0]          # "Folder: <path>"
            name = folder_line.replace('\\', '/').rstrip('/').rsplit('/', 1)[-1]

            print('--- revoxelize')
            show(await session.call_tool('revoxelize', {'name': name, 'voxel_resolution': 32, 'voxel_colors': 16}))
            print('--- list_models')
            show(await session.call_tool('list_models', {}))
            print('--- unload_model')
            show(await session.call_tool('unload_model', {}))


asyncio.run(main())
