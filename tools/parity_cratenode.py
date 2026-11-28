#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compare Swatch Kit's palette generator with CrateNode-Comfy.

Run this with the workspace Python that has numpy (CrateNode needs it), not the
bundled Inkscape Python:

    python tools/parity_cratenode.py

The default grid is every harmony, family and style at three seeds (2,496
palettes).  Exit code 0 means every palette matched exactly.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "cratenode-comfy"))

from swatch_core import generate as ours  # noqa: E402


def main() -> int:
    try:
        from cratenode_comfy import color as their_color  # noqa: E402
        from cratenode_comfy import palettegen as theirs  # noqa: E402
    except Exception as error:  # noqa: BLE001
        print(f"Cannot import CrateNode-Comfy: {error}")
        print("Run this with the workspace Python that has numpy installed.")
        return 2

    total = 0
    mismatches = 0
    for harmony in ours.HARMONIES:
        for family in ours.FAMILIES:
            for style in ours.STYLES:
                for seed in (0, 1, 42):
                    total += 1
                    left = ours.to_hex_list(ours.generate(seed, harmony, family, style))
                    right = [
                        their_color.to_hex(colour)
                        for colour in theirs.generate(seed, harmony, family, style)
                    ]
                    if left != right:
                        mismatches += 1
                        if mismatches <= 20:
                            print(
                                f"MISMATCH {harmony!r} {family!r} {style!r} seed {seed}\n"
                                f"  ours:   {left}\n"
                                f"  theirs: {right}"
                            )
        print(f"  {harmony}: {total} checked, {mismatches} mismatched")
    print(f"{total - mismatches}/{total} palettes match exactly")
    return 0 if mismatches == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
