#!/usr/bin/env python3
"""Render the standard dialog and preset dialogs from their .inx manifests.

The real dialogs are drawn inside Inkscape's own process, which this environment
cannot drive.  These renders use the same labels, fields, defaults and order as
the manifests, so the README can show the whole project.  They are labelled as
manifest renders, not screenshots.

Run with the bundled Inkscape Python:

    $env:PYTHONPATH = "M:\\InkScape\\share\\inkscape\\extensions"
    M:\\InkScape\\bin\\python.exe tools\\capture_manifests.py
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from PIL import Image, ImageChops, ImageDraw, ImageFont  # noqa: E402

NS = "{http://www.inkscape.org/namespace/inkscape/extension}"
PRESETS = [
    "swatch_apply_sequential.inx",
    "swatch_swap_fill_stroke.inx",
    "swatch_recolour_lightness.inx",
    "swatch_replace_colour.inx",
]


def text_of(element) -> str:
    return (element.text or "").strip()


def title_label(text: str, size: str = "large") -> Gtk.Label:
    label = Gtk.Label(xalign=0)
    label.set_markup(f"<span size='{size}' weight='bold'>{_escape(text)}</span>")
    label.set_margin_bottom(4)
    return label


def caption_label(text: str) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=0)
    label.set_line_wrap(True)
    label.set_max_width_chars(72)
    return label


def _escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def header_label(text: str) -> Gtk.Label:
    label = Gtk.Label(xalign=0)
    label.set_markup(f"<b>{_escape(text)}</b>")
    label.set_margin_top(8)
    label.set_margin_bottom(2)
    return label


def control_for(param) -> Gtk.Widget:
    ptype = param.get("type", "string")
    default = text_of(param)
    if ptype == "bool":
        check = Gtk.CheckButton(label=param.get("gui-text", ""))
        check.set_active(default.lower() != "false")
        return check
    if ptype == "int":
        low = int(param.get("min", 0))
        high = int(param.get("max", 100))
        value = int(default or low)
        spin = Gtk.SpinButton.new_with_range(low, high, 1)
        spin.set_value(value)
        spin.set_hexpand(True)
        return spin
    if ptype == "optiongroup":
        combo = Gtk.ComboBoxText()
        for option in param.findall(f"{NS}option"):
            combo.append_text(text_of(option))
        combo.set_active(0)
        combo.set_hexpand(True)
        return combo
    if ptype == "color":
        rgba = Gdk.RGBA()
        rgba.parse(default or "#000000")
        button = Gtk.ColorButton()
        button.set_rgba(rgba)
        button.set_hexpand(False)
        return button
    entry = Gtk.Entry()
    entry.set_text(default)
    entry.set_width_chars(24)
    entry.set_hexpand(True)
    return entry


def build_rows(parent) -> Gtk.Grid:
    grid = Gtk.Grid(column_spacing=10, row_spacing=8)
    row = 0
    for child in parent:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "label":
            text = text_of(child)
            if not text:
                continue
            widget = (
                header_label(text)
                if child.get("appearance") == "header"
                else caption_label(text)
            )
            grid.attach(widget, 0, row, 2, 1)
            row += 1
        elif tag == "param":
            if child.get("gui-hidden") == "true" or child.get("type") == "notebook":
                continue
            control = control_for(child)
            if isinstance(control, Gtk.CheckButton):
                grid.attach(control, 0, row, 2, 1)
            else:
                label = Gtk.Label(label=child.get("gui-text", ""), xalign=0)
                label.set_line_wrap(True)
                grid.attach(label, 0, row, 1, 1)
                grid.attach(control, 1, row, 1, 1)
            row += 1
    return grid


def page_box(page, title: str | None = None) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.set_margin_start(14)
    box.set_margin_end(14)
    box.set_margin_top(10)
    box.set_margin_bottom(10)
    if title:
        box.pack_start(title_label(title), False, False, 0)
    box.pack_start(build_rows(page), False, False, 0)
    return box


def parse(path: Path):
    root = ET.parse(path).getroot()
    name = text_of(root.find(f"{NS}name")) or path.stem
    notebook = root.find(f"{NS}param[@type='notebook']")
    return root, name, notebook


def capture_offscreen(widget, width: int, height: int) -> Image.Image:
    off = Gtk.OffscreenWindow()
    off.set_default_size(width, height)
    off.add(widget)
    off.show_all()
    for _ in range(40):
        Gtk.main_iteration_do(False)
    pixbuf = off.get_pixbuf()
    if pixbuf is None:
        raise RuntimeError("GTK did not render the offscreen window")
    data = pixbuf.get_pixels()
    image = Image.frombytes(
        "RGBA", (pixbuf.get_width(), pixbuf.get_height()), data
    ).convert("RGB")
    off.destroy()
    return trim(image)


def trim(image: Image.Image) -> Image.Image:
    background = Image.new("RGB", image.size, image.getpixel((image.width - 1, image.height - 1)))
    diff = ImageChops.difference(image, background)
    box = diff.getbbox()
    if box:
        image = image.crop((0, 0, image.width, min(image.height, box[3] + 16)))
    return image


def render_standard() -> None:
    root, name, notebook = parse(HERE / "swatch_kit.inx")
    pages = notebook.findall(f"{NS}page")
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    outer.set_margin_start(8)
    outer.set_margin_end(8)
    outer.set_margin_top(8)
    outer.pack_start(title_label(name), False, False, 0)
    tabs = Gtk.Notebook()
    for page in pages:
        tabs.append_page(
            page_box(page),
            Gtk.Label(label=page.get("gui-text", page.get("name", ""))),
        )
    outer.pack_start(tabs, True, True, 0)
    off = Gtk.OffscreenWindow()
    off.set_default_size(800, 1080)
    off.add(outer)
    off.show_all()
    for _ in range(40):
        Gtk.main_iteration_do(False)
    for index, page in enumerate(pages):
        slug = page.get("gui-text", page.get("name", str(index))).lower().replace(" ", "-")
        tabs.set_current_page(index)
        tabs.queue_draw()
        off.queue_draw()
        off.get_window().process_updates(True)
        for _ in range(20):
            Gtk.main_iteration_do(False)
        pixbuf = off.get_pixbuf()
        path = HERE / "screenshots" / f"standard-{slug}.png"
        pixbuf.savev(str(path), "png", [], [])
        image = trim(Image.open(path).convert("RGB"))
        image.save(path, "PNG")
        print(f"wrote {path} ({image.width}x{image.height})")
    off.destroy()


def render_presets() -> None:
    images = []
    for filename in PRESETS:
        root, name, _ = parse(HERE / filename)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_start(14)
        box.set_margin_end(14)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.pack_start(title_label(name, "medium"), False, False, 0)
        box.pack_start(build_rows(root), False, False, 0)
        image = capture_offscreen(box, 460, 500)
        images.append(image)

    gap = 18
    title_height = 44
    columns = 2
    cell_width = max(image.width for image in images) + gap
    rows = [images[index : index + columns] for index in range(0, len(images), columns)]
    row_heights = [max(image.height for image in row) for row in rows]
    width = cell_width * columns + gap
    height = title_height + sum(row_heights) + gap * (len(rows) + 1)
    canvas = Image.new("RGB", (width, height), "#f4f3f1")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 24)
    draw.text((gap, 10), "Swatch Kit preset dialogs", fill="#1b1b1b", font=font)
    y = title_height
    for row, row_height in zip(rows, row_heights):
        x = gap
        for image in row:
            canvas.paste(image, (x, y))
            x += cell_width
        y += row_height + gap
    path = HERE / "screenshots" / "preset-dialogs.png"
    canvas.save(path, "PNG")
    print(f"wrote {path} ({canvas.width}x{canvas.height})")


def main() -> int:
    (HERE / "screenshots").mkdir(exist_ok=True)
    render_standard()
    render_presets()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
