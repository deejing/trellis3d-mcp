"""Small fix for Microsoft's TRELLIS.2 (commit 75fbf01) with transformers >= 5.

transformers 5 moved the DINOv3 layers from `model.layer` to `model.model.layer`. Safe to run again.
"""
from pathlib import Path

TARGET = Path.home() / 'TRELLIS.2/trellis2/modules/image_feature_extractor.py'
OLD = 'for i, layer_module in enumerate(self.model.layer):'
NEW = "for i, layer_module in enumerate(self.model.layer if hasattr(self.model, 'layer') else self.model.model.layer):"

source = TARGET.read_text()
if NEW in source:
    print('TRELLIS.2 patch: already applied')
elif OLD in source:
    TARGET.write_text(source.replace(OLD, NEW))
    print('TRELLIS.2 patch: applied')
else:
    raise SystemExit('TRELLIS.2 patch: line not found (different TRELLIS.2 version?)')
