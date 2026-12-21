"""Checks the Hugging Face login and access to the gated models.

    python -m trellis3d.check_access cuda|mps

Exit code: 0 = all set, 1 = not logged in, 2 = access to a gated model is missing.
"""
from __future__ import annotations

import sys

GATED_MODELS = {
    'cuda': ['facebook/dinov3-vitl16-pretrain-lvd1689m', 'briaai/RMBG-2.0'],
    'mps': ['facebook/dinov3-vitl16-pretrain-lvd1689m'],  # trellis-silicon uses BiRefNet (not gated) instead of RMBG
}


def main() -> int:
    from huggingface_hub import auth_check, whoami

    backend = sys.argv[1] if len(sys.argv) > 1 else 'cuda'
    try:
        print('Hugging Face: logged in as', whoami()['name'])
    except Exception:
        print('Hugging Face: NOT logged in')
        return 1

    missing = []
    for repo in GATED_MODELS[backend]:
        try:
            auth_check(repo)
            print('  access OK       ', repo)
        except Exception:
            print('  access MISSING  ', repo, f'-> https://huggingface.co/{repo}')
            missing.append(repo)
    return 2 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
