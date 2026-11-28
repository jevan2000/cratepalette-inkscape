"""One state/action API for both front-ends.

The standard ``.inx`` dialog and the GTK window are thin views over this class,
so a behaviour fixed here is fixed in both.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import apply as swatch_apply
from . import document, generate, lab, palettes, recent


@dataclass
class Report:
    """What happened, in a sentence the UI can show as-is."""

    message: str
    changed: int = 0
    palette: palettes.Palette | None = None
    colours: list = field(default_factory=list)


class StateStore:
    """The tiny JSON file that remembers the last palette used."""

    def __init__(self, path=None):
        self.path = Path(path) if path else (
            palettes.profile_directory() / "swatch_kit" / "state.json"
        )

    def load(self) -> dict:
        return palettes.read_json(self.path)

    def get(self, key, default=None):
        return self.load().get(key, default)

    def set(self, key, value) -> None:
        data = self.load()
        data[key] = value
        data["updated"] = palettes.now_text()
        palettes.write_json(self.path, data)


def _colours_only(items) -> list[tuple[float, float, float, float]]:
    """Accept ``[(name, rgba)]``, ``[rgba]`` or hex strings."""
    out = []
    for item in items:
        if (
            isinstance(item, (tuple, list))
            and len(item) == 2
            and isinstance(item[0], str)
        ):
            item = item[1]
        out.append(lab.parse_colour(item))
    return out


def _indices(value, limit: int) -> list[int]:
    if isinstance(value, str):
        return recent.parse_indices(value, limit)
    numbers = []
    for item in value or []:
        number = int(item)
        if not 1 <= number <= limit:
            raise ValueError(
                f"Choose recents with numbers 1-{limit}, for example '1,3,5' or 'all'."
            )
        if number not in numbers:
            numbers.append(number)
    if not numbers:
        raise ValueError(
            f"Choose recents with numbers 1-{limit}, for example '1,3,5' or 'all'."
        )
    return numbers


def trim_locks(locked, count: int) -> dict[int, tuple]:
    """Drop locks that no longer fit the palette (e.g. after lowering the count)."""
    out = {}
    for index, colour in (locked or {}).items():
        try:
            index = int(index)
        except (TypeError, ValueError):
            continue
        if 0 <= index < count:
            out[index] = lab.parse_colour(colour)
    return out


def locked_hex(locked) -> dict[str, str]:
    return {str(index): lab.to_hex(colour) for index, colour in sorted((locked or {}).items())}


def parse_locked_text(colours_text, positions_text: str = "", count: int = 5) -> dict[int, tuple]:
    """Parse the standard dialog's comma-separated locked colours and 1-based slots."""
    raw = [part for part in re.split(r"[,;\s]+", str(colours_text or "").strip()) if part]
    if not raw:
        return {}
    if len(raw) > count:
        raise ValueError(
            f"There are {len(raw)} locked colours but only {count} slots. "
            "Remove a lock or raise the number of colours."
        )
    if str(positions_text or "").strip():
        parts = [part for part in re.split(r"[,;\s]+", str(positions_text).strip()) if part]
        positions = []
        for part in parts:
            try:
                number = int(part)
            except ValueError as error:
                raise ValueError(
                    f"'{part}' is not a slot number. Use positions like 1,3,5."
                ) from error
            if not 1 <= number <= count:
                raise ValueError(
                    f"Slot {number} is outside 1-{count}. Use positions like 1,3,5."
                )
            if number in positions:
                raise ValueError(f"Slot {number} is listed twice.")
            positions.append(number)
        if len(positions) != len(raw):
            raise ValueError(
                "Give one slot number for each locked colour, or leave the slots blank."
            )
    else:
        positions = list(range(1, len(raw) + 1))
    return {
        position - 1: lab.parse_colour(text)
        for position, text in zip(positions, raw)
    }


def place_locked_colour(locked, count: int, colour):
    """Put a custom colour in the first unlocked slot.

    Returns ``(new_locked, new_count)``.  If every slot is locked it appends one
    (up to ``generate.MAX_COUNT``); otherwise it raises a message the UI can show.
    """
    locked = trim_locks(locked, count)
    colour = lab.parse_colour(colour)
    for index in range(count):
        if index not in locked:
            locked[index] = colour
            return locked, count
    if count < generate.MAX_COUNT:
        locked[count] = colour
        return locked, count + 1
    raise ValueError(
        "All swatches are locked. Unlock one or raise the number of colours before adding another."
    )


class SwatchKitModel:
    """All Swatch Kit actions, independent of the dialog toolkit."""

    def __init__(self, svg, store=None, recents=None, state=None):
        self.svg = svg
        self.store = store or palettes.PaletteStore()
        self.recents = recents or recent.RecentStore()
        self.state = state or StateStore()

    # -- palettes ---------------------------------------------------------- #

    def palette_infos(self) -> list[palettes.PaletteInfo]:
        return self.store.list_palettes()

    def palette_names(self) -> list[str]:
        return self.store.names()

    def load_palette(self, name_or_path) -> palettes.Palette:
        palette = self.store.load(name_or_path)
        self.state.set("last_palette", palette.name)
        return palette

    def last_palette(self) -> str:
        return str(self.state.get("last_palette", "") or "")

    def save_palette(self, name, colours, metadata=None, replace=False,
                     remember=True) -> Report:
        palette = self.store.save(name, colours, metadata, replace)
        plain = _colours_only(palette.colours)
        self.recents.add(plain, "save")
        if remember:
            self.state.set("last_palette", palette.name)
        message = (
            f"Saved '{palette.name}' to {palette.path}. "
            "Restart Inkscape to see it in the swatch bar."
        )
        return Report(message, len(palette.colours), palette, plain)

    def save_document_palette(self, name, source="selection", include_strokes=True,
                              replace=False) -> Report:
        found = (
            document.selection_colours(self.svg, include_strokes)
            if source == "selection"
            else document.document_colours(self.svg, include_strokes)
        )
        if not found:
            raise ValueError("No colours were found. Select something or check the document.")
        colours = [(item.name, item.colour) for item in found]
        metadata = {
            "source": "document",
            "from": source,
            "count": len(colours),
            "include_strokes": bool(include_strokes),
        }
        return self.save_palette(name, colours, metadata, replace)

    # -- generate ---------------------------------------------------------- #

    def generate(self, harmony="random", family="any", style="any",
                 seed=0, count=5, locked=None) -> list[tuple[float, float, float, float]]:
        return generate.generate(
            int(seed), harmony, family, style, int(count), trim_locks(locked, int(count))
        )

    def save_generated_palette(self, name, colours, harmony, family, style,
                               seed, count, replace=False, locked=None) -> Report:
        metadata = {
            "source": "generated",
            "harmony": harmony,
            "family": family,
            "style": style,
            "seed": int(seed),
            "count": int(count),
        }
        locks = locked_hex(locked)
        if locks:
            metadata["locked"] = locks
        return self.save_palette(name, colours, metadata, replace)

    # -- apply ------------------------------------------------------------- #

    def apply_palette(self, name_or_path, method="sequential", target="fill",
                      linked=False) -> Report:
        palette = self.store.load(name_or_path)
        self.state.set("last_palette", palette.name)
        return self.apply_colours(
            _colours_only(palette.colours), method, target, linked, palette.name
        )

    def apply_colours(self, colours, method="sequential", target="fill",
                      linked=False, palette_name=None) -> Report:
        colours = _colours_only(colours)
        if not colours:
            raise ValueError("The palette has no colours.")
        elements = document.selection_targets(self.svg)
        if method == "lightness":
            changed = swatch_apply.apply_lightness(
                self.svg, elements, colours, target, linked
            )
        elif method == "sequential":
            changed = swatch_apply.apply_sequential(
                self.svg, elements, colours, target, linked
            )
        else:
            raise ValueError(f"Unknown apply method '{method}'.")
        self.recents.add(colours, "apply")
        if palette_name:
            self.state.set("last_palette", palette_name)
        detail = " with linked document swatches" if linked else ""
        return Report(
            f"Applied {len(colours)} colours to {changed} objects{detail}.",
            changed,
            colours=colours,
        )

    def replace_colour(self, old, new, ignore_opacity=True, include_gradients=True) -> Report:
        changed = swatch_apply.replace_colour(
            self.svg, old, new, ignore_opacity, include_gradients
        )
        return Report(
            f"Replaced {lab.to_hex(lab.parse_colour(old))} with "
            f"{lab.to_hex(lab.parse_colour(new))} in {changed} places.",
            changed,
        )

    def draw_strip(self, colours, title="Swatch Kit", before=None):
        return document.draw_strip(self.svg, _colours_only(colours), title, before)

    # -- recents ----------------------------------------------------------- #

    def recent_items(self) -> list[recent.RecentColour]:
        return self.recents.load()

    def document_colour_items(self) -> list[recent.RecentColour]:
        found = document.document_colours(self.svg)
        return [
            recent.RecentColour(hex=item.hex, when="", source="document")
            for item in found[: recent.RECENT_LIMIT]
        ]

    def pull_recents(self, palette_name, indices, use_harmony=False,
                     harmony="analogous", source="own") -> Report:
        if source == "document":
            items = self.document_colour_items()
            if not items:
                raise ValueError("This document has no colours to pull.")
            numbers = _indices(indices, len(items))
            selected = [items[number - 1] for number in numbers]
            base_hue = lab.hue(selected[0].colour)
            changes = []
            colours = []
            for item in selected:
                colour = item.colour
                if use_harmony:
                    snapped = recent.harmonise(colour, base_hue, harmony)
                    changes.append((lab.to_hex(colour), lab.to_hex(snapped)))
                    colour = snapped
                colours.append(colour)
            added, skipped = self.store.append(palette_name, colours)
            self.recents.add(colours, "pull")
        else:
            items = self.recents.load()
            if not items:
                raise ValueError("There are no recent colours to pull yet.")
            numbers = _indices(indices, len(items))
            selected = [items[number - 1] for number in numbers]
            base_hue = lab.hue(selected[0].colour)
            final = [
                recent.harmonise(item.colour, base_hue, harmony)
                if use_harmony
                else item.colour
                for item in selected
            ]
            added, skipped, changes = self.recents.pull(
                self.store,
                palette_name,
                numbers,
                use_harmony,
                harmony,
                base_hue,
            )
            self.recents.add(final, "pull")
        self.state.set("last_palette", str(palette_name))
        message = (
            f"Added {added} colours to '{palette_name}'; "
            f"skipped {skipped} duplicates."
        )
        if changes:
            message += " Harmonised: " + ", ".join(
                f"{before} → {after}" for before, after in changes
            ) + "."
        return Report(message, added, colours=[])
