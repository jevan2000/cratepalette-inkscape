#!/usr/bin/env python3
"""Render the live window's actual widgets to screenshots for the README.

This uses ``Gtk.OffscreenWindow`` so it works without a visible desktop window.
Run with the bundled Inkscape Python:

    $env:PYTHONPATH = "M:\\InkScape\\share\\inkscape\\extensions"
    M:\\InkScape\\bin\\python.exe tools\\capture_readme.py

Outputs: screenshots/live-generate.png and screenshots/live-swatches.png
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import inkex  # noqa: E402

from swatch_core import lab, palettes, recent, ui_model  # noqa: E402
from swatch_gui import SwatchKitWindow  # noqa: E402


def demo_palette():
    return [
        ("Colour 1", lab.from_hex("#4fe9e0")),
        ("Colour 2", lab.from_hex("#c40ac7")),
        ("Colour 3", lab.from_hex("#e9f509")),
        ("Colour 4", lab.from_hex("#0c919c")),
        ("Colour 5", lab.from_hex("#f16fed")),
    ]


def build_window():
    root = Path(tempfile.mkdtemp(prefix="swatch-readme-"))
    os.environ["INKSCAPE_PROFILE_DIR"] = str(root / "profile")
    (root / "profile").mkdir(parents=True)
    store = palettes.PaletteStore(
        root / "profile" / "palettes",
        root / "system",
        root / "profile" / "swatch_kit" / "palettes",
    )
    store.ensure()
    store.save("Studio teal", demo_palette(), {"source": "generated"})
    svg = inkex.load_svg(
        '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="300">'
        '<rect width="600" height="300" fill="#f7f4ee"/></svg>'
    ).getroot()
    model = ui_model.SwatchKitModel(
        svg,
        store,
        recent.RecentStore(root / "profile" / "swatch_kit" / "recent.json"),
        ui_model.StateStore(root / "profile" / "swatch_kit" / "state.json"),
    )
    window = SwatchKitWindow(model)
    window.harmony.set_active_id("triadic")
    window.family.set_active_id("any")
    window.style.set_active_id("vivid")
    window.seed.set_value(42)
    window.count.set_value(5)
    window.custom_hex.set_text("#1f6feb")
    window.add_custom_hex()
    window.custom_hex.set_text("#1f6feb")
    window.locked[2] = window.generated[2]
    window.generate()
    window.model.recents.add(
        [
            lab.from_hex("#3366cc"),
            lab.from_hex("#f2b134"),
            lab.from_hex("#e94f37"),
            lab.from_hex("#44bba4"),
            lab.from_hex("#8e44ad"),
            lab.from_hex("#2c3e50"),
        ],
        "apply",
    )
    window.refresh_recent()
    window.recent_harmonise.set_active(True)
    window.recent_harmony.set_active_id("complementary")
    window.preview_recent_harmony()
    return window


def main() -> int:
    window = build_window()
    # The content is moved into the offscreen window; capture Generate first.
    outer = window.window.get_child()
    window.window.remove(outer)
    off = Gtk.OffscreenWindow()
    off.set_default_size(1040, 900)
    off.add(outer)
    off.show_all()
    for _ in range(40):
        Gtk.main_iteration_do(False)

    for page, name in (
        (1, "live-generate.png"),
        (0, "live-swatches.png"),
        (2, "live-recent.png"),
    ):
        window.notebook.set_current_page(page)
        if page == 0:
            window.set_status(
                "Saved palettes appear in Inkscape's Swatches dialog and the bottom "
                "swatch bar after a restart."
            )
        elif page == 2:
            window.set_status(
                "Recent colours: before and after the harmonise preview."
            )
        window.notebook.queue_draw()
        off.queue_draw()
        off.get_window().process_updates(True)
        for _ in range(20):
            Gtk.main_iteration_do(False)
        pixbuf = off.get_pixbuf()
        if pixbuf is None:
            raise RuntimeError("GTK did not render the offscreen window")
        path = HERE / "screenshots" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        pixbuf.savev(str(path), "png", [], [])
        print(f"wrote {path} ({pixbuf.get_width()}x{pixbuf.get_height()})")
    off.destroy()
    window.window.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
