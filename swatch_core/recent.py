"""The extension's own recent-colour list.

Inkscape 1.4 does not keep a list of recently used colours (its palette bar has
pinned colours, document swatches and the per-document "Auto" palette, but no
recents).  Swatch Kit therefore keeps this list itself and labels it honestly in
the UI.  ``RECENT_LIMIT`` is the single place the size is defined.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import generate, lab, palettes

RECENT_LIMIT = 10


@dataclass
class RecentColour:
    """One remembered colour."""

    hex: str
    when: str = ""
    source: str = "apply"

    @property
    def colour(self) -> tuple[float, float, float, float]:
        return lab.from_hex(self.hex)


def parse_indices(text: str, limit: int = RECENT_LIMIT) -> list[int]:
    """Parse ``all``, ``1,3,5`` or ``2-4`` into 1-based indices."""
    text = str(text or "").strip().lower()
    if text in ("", "all", "*"):
        return list(range(1, limit + 1))
    indices = []
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            start, end = part.split("-", 1)
            try:
                first, last = int(start), int(end)
            except ValueError as error:
                raise ValueError(
                    f"Choose recents with numbers 1-{limit}, for example '1,3,5' or 'all'."
                ) from error
            if first > last:
                first, last = last, first
            numbers = range(first, last + 1)
        else:
            try:
                numbers = [int(part)]
            except ValueError as error:
                raise ValueError(
                    f"Choose recents with numbers 1-{limit}, for example '1,3,5' or 'all'."
                ) from error
        for number in numbers:
            if not 1 <= number <= limit:
                raise ValueError(
                    f"Choose recents with numbers 1-{limit}, for example '1,3,5' or 'all'."
                )
            if number not in indices:
                indices.append(number)
    if not indices:
        raise ValueError(
            f"Choose recents with numbers 1-{limit}, for example '1,3,5' or 'all'."
        )
    return indices


def circular_distance(a: float, b: float) -> float:
    difference = abs((a - b) % 360)
    return min(difference, 360 - difference)


def harmonise(colour, base_hue: float, harmony: str = "analogous"):
    """Snap a colour's hue to the nearest hue in a harmony, keeping S and L."""
    offsets = generate.HARMONIES.get(harmony)
    if not offsets:
        return colour
    h, l, s = lab.hsl(colour)
    candidates = [(float(base_hue) + offset) % 360 for offset in offsets]
    target = min(candidates, key=lambda candidate: circular_distance(h, candidate))
    return lab.from_hsl(target, l, s)


class RecentStore:
    """A JSON list beside the sidecar palettes, newest first."""

    def __init__(self, path=None):
        self.path = Path(path) if path else (
            palettes.profile_directory() / "swatch_kit" / "recent.json"
        )

    def _read(self) -> list[RecentColour]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        items = data.get("colours", []) if isinstance(data, dict) else []
        out = []
        for item in items:
            if not isinstance(item, dict):
                continue
            text = item.get("hex")
            if not isinstance(text, str):
                continue
            try:
                lab.from_hex(text)
            except ValueError:
                continue
            out.append(
                RecentColour(
                    hex=lab.to_hex(lab.from_hex(text)),
                    when=str(item.get("when", "")),
                    source=str(item.get("source", "apply")),
                )
            )
        return out[:RECENT_LIMIT]

    def _write(self, items: list[RecentColour]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "swatch_kit": 1,
            "updated": palettes.now_text(),
            "colours": [
                {"hex": item.hex, "when": item.when, "source": item.source}
                for item in items
            ],
        }
        handle, temporary = tempfile.mkstemp(
            prefix=self.path.name, suffix=".tmp", dir=self.path.parent
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(data, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
            os.replace(temporary, self.path)
        except Exception:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def load(self) -> list[RecentColour]:
        return self._read()

    def add(self, colours, source: str = "apply") -> list[RecentColour]:
        """Put colours at the front, dedupe by rounded RGB and cap the list."""
        items = self._read()
        existing = {lab.round_rgb(item.colour) for item in items}
        for colour in colours:
            colour = lab.parse_colour(colour)
            key = lab.round_rgb(colour)
            if key in existing:
                items = [item for item in items if lab.round_rgb(item.colour) != key]
            items.insert(
                0,
                RecentColour(hex=lab.to_hex(colour), when=palettes.now_text(), source=source),
            )
            existing.add(key)
        items = items[:RECENT_LIMIT]
        self._write(items)
        return items

    def clear(self) -> None:
        self._write([])

    def pull(self, store: palettes.PaletteStore, palette_name, indices,
             use_harmony: bool = False, harmony: str = "analogous",
             base_hue: float | None = None) -> tuple[int, int, list[tuple[str, str]]]:
        """Append selected recents to a palette; returns (added, skipped, changes)."""
        items = self._read()
        if not items:
            raise ValueError("There are no recent colours to pull yet.")
        if not indices:
            raise ValueError("Choose at least one recent colour.")
        selected = []
        for index in indices:
            if not 1 <= int(index) <= len(items):
                raise ValueError(
                    f"Choose recents with numbers 1-{len(items)}, for example '1,3,5' or 'all'."
                )
            selected.append(items[int(index) - 1])
        if base_hue is None:
            base_hue = lab.hue(selected[0].colour)
        changes = []
        colours = []
        for item in selected:
            colour = item.colour
            if use_harmony:
                snapped = harmonise(colour, base_hue, harmony)
                changes.append((lab.to_hex(colour), lab.to_hex(snapped)))
                colour = snapped
            colours.append(colour)
        added, skipped = store.append(palette_name, colours)
        return added, skipped, changes
