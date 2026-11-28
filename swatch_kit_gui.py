#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Menu entry: Swatch Kit (live window).

The standard ``swatch_kit.inx`` dialog is the safe front-end.  This entry opens
a real GTK window with live swatches, a Generate button and previews; the
document is written back when the window closes.
"""

from __future__ import annotations

import inkex


class SwatchKitGuiExtension(inkex.EffectExtension):
    """Open the live window and let it edit the document in memory."""

    def effect(self):
        try:
            from swatch_gui import run_window

            run_window(self.svg)
        except Exception as error:  # noqa: BLE001 - show a clear message, not a traceback
            raise inkex.AbortExtension(
                f"Swatch Kit could not open its window: {error}"
            ) from error


if __name__ == "__main__":
    SwatchKitGuiExtension().run()
