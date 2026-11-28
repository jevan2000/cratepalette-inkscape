"""Reading colours from the document and writing colours back to it.

The document is an ``inkex`` SVG tree.  Nothing here imports numpy.  The
functions are deliberately small so the standard dialog and the GTK window can
share exactly the same behaviour.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import inkex

from . import lab
from .palettes import slugify

# Elements that describe the drawing rather than being part of it.
_SKIP_TAGS = {
    "defs",
    "metadata",
    "namedview",
    "style",
    "script",
    "title",
    "desc",
}
_DRAWABLE_TAGS = {
    "path",
    "rect",
    "circle",
    "ellipse",
    "line",
    "polyline",
    "polygon",
    "text",
    "tspan",
    "use",
    "image",
    "foreignObject",
}
_CONTAINER_TAGS = {
    "svg",
    "g",
    "a",
    "switch",
    "symbol",
    "defs",
    "layer",
}
_NAMED_CACHE: dict[tuple[int, int, int], str] | None = None


@dataclass
class ColourUse:
    """One distinct colour and how many times it appears."""

    name: str
    colour: tuple[float, float, float, float]
    count: int = 1

    @property
    def hex(self) -> str:
        return lab.to_hex(self.colour)


def _local_name(element) -> str:
    tag = getattr(element, "tag", "")
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _is_skipped(element) -> bool:
    if _local_name(element) in _SKIP_TAGS:
        return True
    try:
        return any(_local_name(parent) in _SKIP_TAGS for parent in element.iterancestors())
    except AttributeError:
        return False


def visible_elements(svg):
    """Every element that is part of the drawing, in document order."""
    for element in svg.iter():
        if element is svg:
            continue
        if _is_skipped(element):
            continue
        if _local_name(element) in _CONTAINER_TAGS:
            continue
        yield element


def is_drawable(element) -> bool:
    name = _local_name(element)
    if name in _CONTAINER_TAGS:
        return False
    return name in _DRAWABLE_TAGS or isinstance(
        element, (inkex.ShapeElement, inkex.TextElement)
    )


def selection_targets(svg) -> list:
    """The drawable elements inside the selection, in document order.

    Selecting a group expands to its drawable children; selecting a leaf keeps
    the leaf.  Raises ``ValueError`` with a message the UI can show directly.
    """
    selected = list(svg.selection)
    if not selected:
        raise ValueError("Select at least one object first.")
    order = {id(element): index for index, element in enumerate(svg.iter())}
    targets = []
    seen = set()
    for element in selected:
        candidates = [element] + list(element.iterdescendants())
        for candidate in candidates:
            if id(candidate) in seen:
                continue
            if is_drawable(candidate):
                targets.append(candidate)
                seen.add(id(candidate))
    targets.sort(key=lambda element: order.get(id(element), 10**9))
    if not targets:
        raise ValueError("The selection has no drawable objects.")
    return targets


def _colour_floats(colour: inkex.Color) -> tuple[float, float, float, float]:
    channels = list(colour.to_rgb())[:3]
    if channels and max(channels) > 1:
        rgb = [float(value) / 255 for value in channels]
    else:
        rgb = [float(value) for value in channels]
    return rgb[0], rgb[1], rgb[2], float(colour.alpha)


def _stop_colours(gradient) -> list[tuple[float, float, float, float]]:
    out = []
    for stop in gradient.stops:
        try:
            style = stop.specified_style()
            value = style("stop-color")
        except Exception:
            value = None
        if not isinstance(value, inkex.Color):
            continue
        try:
            opacity = float(style("stop-opacity") or 1)
        except Exception:
            opacity = 1.0
        if opacity <= 0:
            continue
        out.append(_colour_floats(value))
    return out


def paint_colours(element, prop: str = "fill") -> list[tuple[float, float, float, float]]:
    """The solid colours a paint property contributes (gradient stops included)."""
    try:
        style = element.specified_style()
        if prop not in style:
            return []
        value = style(prop)
    except Exception:
        return []
    if isinstance(value, inkex.Color):
        colour = _colour_floats(value)
        return [colour] if colour[3] > 0 else []
    if isinstance(value, inkex.Gradient):
        return _stop_colours(value)
    return []


def paint_lightness(element, prop: str = "fill") -> float | None:
    colours = paint_colours(element, prop)
    if not colours:
        return None
    return sum(lab.lightness(colour) for colour in colours) / len(colours)


def element_colours(element, include_strokes: bool = True,
                    seen: set[int] | None = None) -> list[tuple[float, float, float, float]]:
    """Every colour one element contributes, following clone references."""
    seen = seen if seen is not None else set()
    if id(element) in seen:
        return []
    seen.add(id(element))
    out = paint_colours(element, "fill")
    if include_strokes:
        out.extend(paint_colours(element, "stroke"))
    href = getattr(element, "href", None)
    if href is not None and not isinstance(href, (inkex.Gradient, inkex.Pattern)):
        out.extend(element_colours(href, include_strokes, seen))
    return out


def _css_names() -> dict[tuple[int, int, int], str]:
    global _NAMED_CACHE
    if _NAMED_CACHE is not None:
        return _NAMED_CACHE
    names: dict[tuple[int, int, int], str] = {}
    try:
        path = Path(inkex.__file__).resolve().parent.parent / "colors.xml"
        tree = ET.parse(path)
        for node in tree.getroot():
            name = node.get("name")
            text = node.get("hex") or ""
            if not name or not text.startswith("#"):
                continue
            try:
                names[lab.round_rgb(lab.from_hex(text))] = name
            except ValueError:
                continue
    except Exception:
        names = {}
    _NAMED_CACHE = names
    return names


def colour_name(colour, index: int | None = None) -> str:
    """A CSS name when the colour has one, otherwise ``Colour N``."""
    name = _css_names().get(lab.round_rgb(colour))
    if name:
        return name
    return f"Colour {index}" if index else lab.to_hex(colour)


def extract_colours(svg, elements=None, include_strokes: bool = True) -> list[ColourUse]:
    """Distinct colours with use counts, ordered by count then hue."""
    counts: dict[tuple[int, int, int], list] = {}
    for element in elements if elements is not None else visible_elements(svg):
        for colour in element_colours(element, include_strokes):
            key = lab.round_rgb(colour)
            entry = counts.setdefault(key, [colour, 0])
            entry[1] += 1
    ordered = []
    for key, (colour, count) in counts.items():
        ordered.append((colour, count))
    ordered.sort(key=lambda item: (-item[1], lab.hue(item[0]), lab.to_hex(item[0])))
    return [
        ColourUse(colour_name(colour, index), colour, count)
        for index, (colour, count) in enumerate(ordered, 1)
    ]


def document_colours(svg, include_strokes: bool = True) -> list[ColourUse]:
    return extract_colours(svg, None, include_strokes)


def selection_colours(svg, include_strokes: bool = True) -> list[ColourUse]:
    return extract_colours(svg, selection_targets(svg), include_strokes)


def _unique_id(svg, base: str) -> str:
    candidate = base
    number = 2
    while svg.getElementById(candidate) is not None:
        candidate = f"{base}_{number}"
        number += 1
    return candidate


def find_swatch(svg, colour) -> inkex.Gradient | None:
    """An existing solid document swatch with this rounded RGB, if any."""
    key = lab.round_rgb(colour)
    for element in svg.iter():
        if not isinstance(element, inkex.Gradient):
            continue
        if element.get("inkscape:swatch") != "solid":
            continue
        stops = element.stops
        if len(stops) != 1:
            continue
        stop_colours = _stop_colours(element)
        if stop_colours and lab.round_rgb(stop_colours[0]) == key:
            return element
    return None


def ensure_swatch(svg, colour, name: str | None = None) -> inkex.Gradient:
    """A one-stop gradient marked as an Inkscape document swatch."""
    existing = find_swatch(svg, colour)
    if existing is not None:
        return existing
    name = name or colour_name(colour)
    try:
        base = "swatch_" + slugify(name)
    except Exception:
        base = "swatch"
    gradient = inkex.LinearGradient()
    gradient.set("id", _unique_id(svg, base))
    gradient.set("inkscape:swatch", "solid")
    gradient.set("inkscape:label", name)
    stop = inkex.Stop()
    stop.set("offset", "0")
    stop.style["stop-color"] = lab.to_hex(colour)
    stop.style["stop-opacity"] = "1"
    gradient.append(stop)
    svg.defs.append(gradient)
    return gradient


def set_style_property(element, prop: str, value: str) -> None:
    """Set a style property and drop the now-shadowed presentation attribute."""
    element.style[prop] = value
    if element.get(prop) is not None:
        element.attrib.pop(prop, None)


def set_paint(element, colour, prop: str = "fill", linked: bool = False,
              name: str | None = None, svg=None) -> None:
    """Set ``fill`` or ``stroke`` to a plain hex or a linked document swatch."""
    if linked:
        if svg is None:
            raise ValueError("A document is needed to create a linked swatch.")
        swatch = ensure_swatch(svg, colour, name)
        set_style_property(element, prop, f"url(#{swatch.get_id()})")
    else:
        set_style_property(element, prop, lab.to_hex(colour))


def _page_rect(svg) -> tuple[float, float, float, float]:
    try:
        box = svg.get_page_bbox()
        if box is not None and box.width and box.height:
            return box.left, box.top, box.width, box.height
    except Exception:
        pass
    viewbox = svg.get_viewbox() or [0, 0, 100, 100]
    return viewbox[0], viewbox[1], viewbox[2], viewbox[3]


def draw_strip(svg, colours, title: str = "Swatch Kit", before=None,
               cell: int = 72, gap: int = 8, padding: int = 16) -> inkex.Group:
    """Draw a labelled row of swatches on the canvas (the closest a standard
    extension can get to clickable in-dialog swatches).  ``before`` adds a
    second row, so a harmonise pass can show before and after."""
    rows = []
    if before is not None:
        rows.append(("Before", list(before)))
    rows.append(("After" if before is not None else title, list(colours)))
    row_height = cell + 30
    height = padding * 2 + row_height * len(rows) + (padding * 0.5) * (len(rows) - 1)
    page_x, page_y, _, page_h = _page_rect(svg)
    x = page_x
    y = page_y - height - padding
    if y < page_y - page_h:
        y = page_y + page_h + padding

    group = inkex.Group()
    group.set("inkscape:label", f"Swatch Kit — {title}")

    for row_index, (label, colours_row) in enumerate(rows):
        row_y = y + padding + row_index * (row_height + padding * 0.5)
        text = inkex.TextElement()
        text.set("x", str(x + padding))
        text.set("y", str(row_y + 12))
        text.style["font-size"] = "12px"
        text.style["font-family"] = "sans-serif"
        text.style["fill"] = "#222222"
        text.text = label
        group.append(text)
        for index, colour in enumerate(colours_row):
            swatch_x = x + padding + index * (cell + gap)
            swatch_y = row_y + 20
            rect = inkex.Rectangle()
            rect.set("x", str(swatch_x))
            rect.set("y", str(swatch_y))
            rect.set("width", str(cell))
            rect.set("height", str(cell))
            rect.set("rx", "4")
            rect.style["fill"] = lab.to_hex(colour)
            rect.style["stroke"] = "#444444"
            rect.style["stroke-width"] = "1"
            group.append(rect)
            name = inkex.TextElement()
            name.set("x", str(swatch_x))
            name.set("y", str(swatch_y + cell + 13))
            name.style["font-size"] = "10px"
            name.style["font-family"] = "sans-serif"
            name.style["fill"] = "#222222"
            name.text = lab.to_hex(colour)
            group.append(name)

    try:
        layer = svg.get_current_layer()
    except Exception:
        layer = None
    parent = layer if layer is not None else svg
    parent.append(group)
    return group
