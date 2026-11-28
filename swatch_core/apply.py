"""The four swatch-application presets.

Each function takes an ``inkex`` SVG tree and the drawable elements it should
touch, and returns how many elements changed.  They are shared by the menu
items, the standard dialog and the GTK window.
"""

from __future__ import annotations

import inkex

from . import document, lab


def _check(colours):
    if not colours:
        raise ValueError("The palette has no colours.")
    return list(colours)


def apply_sequential(svg, elements, colours, target: str = "fill",
                     linked: bool = False) -> int:
    """Palette colours onto the objects in order, cycling if there are more objects."""
    colours = _check(colours)
    count = 0
    for index, element in enumerate(elements):
        colour = colours[index % len(colours)]
        name = document.colour_name(colour, index + 1)
        document.set_paint(element, colour, target, linked, name, svg)
        count += 1
    return count


def apply_lightness(svg, elements, colours, target: str = "fill",
                    linked: bool = False) -> int:
    """Sort objects and palette by L*, then pair them so a dark-to-light ramp
    lands in order regardless of the objects' original colours."""
    colours = _check(colours)
    palette = sorted(colours, key=lab.lightness)
    order = {id(element): index for index, element in enumerate(svg.iter())}

    def key(element):
        lightness = document.paint_lightness(element, target)
        return (lightness if lightness is not None else 50.0, order.get(id(element), 10**9))

    objects = sorted(elements, key=key)
    count = 0
    for index, element in enumerate(objects):
        if len(objects) == 1:
            palette_index = 0
        else:
            palette_index = round(index * (len(palette) - 1) / (len(objects) - 1))
        colour = palette[palette_index]
        name = document.colour_name(colour, palette_index + 1)
        document.set_paint(element, colour, target, linked, name, svg)
        count += 1
    return count


def _paint_text(element, prop: str) -> str | None:
    """The paint value as it should be written back (url(...), hex, none...)."""
    try:
        value = element.specified_style().get(prop)
    except Exception:
        value = None
    if value is None:
        value = element.style.get(prop)
    if value is None:
        value = element.get(prop)
    if value is None:
        return None
    return str(value)


def swap_fill_stroke(svg, elements) -> int:
    """Swap each object's fill and stroke paint, keeping the colours themselves."""
    count = 0
    for element in elements:
        fill = _paint_text(element, "fill")
        stroke = _paint_text(element, "stroke")
        if fill is None and stroke is None:
            continue
        document.set_style_property(element, "fill", stroke or "none")
        document.set_style_property(element, "stroke", fill or "none")
        count += 1
    return count


def replace_colour(svg, old, new, ignore_opacity: bool = True,
                   include_gradients: bool = True) -> int:
    """Replace one colour everywhere in the document, gradient stops included."""
    old = lab.parse_colour(old)
    new = lab.parse_colour(new)
    old_key = lab.round_rgb(old)
    new_hex = lab.to_hex(new)
    changed = 0

    for element in svg.iter():
        if isinstance(element, inkex.Stop):
            continue  # handled below, once per stop
        try:
            style = element.specified_style()
        except Exception:
            continue
        for prop in inkex.Style.color_props:
            if prop not in style:
                continue
            try:
                value = style(prop)
            except Exception:
                continue
            if not isinstance(value, inkex.Color):
                continue  # gradients are handled through their stops
            colour = document._colour_floats(value)  # noqa: SLF001 - shared helper
            if lab.round_rgb(colour) != old_key:
                continue
            if not ignore_opacity and abs(colour[3] - old[3]) > 0.01:
                continue
            document.set_style_property(element, prop, new_hex)
            changed += 1

    if include_gradients:
        for stop in svg.iter():
            if not isinstance(stop, inkex.Stop):
                continue
            try:
                style = stop.specified_style()
                if "stop-color" not in style:
                    continue
                value = style("stop-color")
            except Exception:
                continue
            if not isinstance(value, inkex.Color):
                continue
            colour = document._colour_floats(value)  # noqa: SLF001
            if lab.round_rgb(colour) != old_key:
                continue
            if not ignore_opacity:
                try:
                    opacity = float(style("stop-opacity") or 1)
                except Exception:
                    opacity = 1.0
                if abs(opacity - old[3]) > 0.01:
                    continue
            document.set_style_property(stop, "stop-color", new_hex)
            changed += 1
    return changed
