"""GIMP ``.gpl`` palettes, sidecar metadata and the user palette folder.

Inkscape reads ``.gpl`` files from ``<profile>/palettes`` at startup, so a
palette written here appears in its own swatch bar after a restart.  The sidecar
JSON lives outside that folder (``<profile>/swatch_kit/palettes``) so Inkscape
never sees a file it cannot parse.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import lab

PALETTE_SUFFIX = ".gpl"
SIDECAR_VERSION = 1


class PaletteError(Exception):
    """Base class for messages that are safe to show to the user."""


class PaletteNotFound(PaletteError):
    pass


class ShippedPaletteError(PaletteError):
    pass


class PaletteExistsError(PaletteError):
    pass


class PaletteFormatError(PaletteError):
    pass


def now_text() -> str:
    """Local time in ISO 8601, seconds precision."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(name: str) -> str:
    """A safe filename stem from a palette name; raises when nothing is left."""
    text = unicodedata.normalize("NFKD", str(name))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    if not text:
        raise PaletteError("Give the palette a name using letters or numbers.")
    return text


@dataclass
class Palette:
    """A named list of colours, in file order."""

    name: str
    colours: list[tuple[str, tuple[float, float, float, float]]] = field(default_factory=list)
    path: Path | None = None
    metadata: dict = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.colours)

    def hexes(self) -> list[str]:
        return [lab.to_hex(colour) for _, colour in self.colours]

    def rgb(self) -> list[tuple[int, int, int]]:
        return [lab.round_rgb(colour) for _, colour in self.colours]

    def items(self) -> list[tuple[str, tuple[float, float, float, float]]]:
        return list(self.colours)


@dataclass
class PaletteInfo:
    """One entry in the palette list, without loading every colour."""

    name: str
    slug: str
    path: Path
    source: str  # "user" or "shipped"
    metadata: dict = field(default_factory=dict)


def _normalise_colours(colours) -> list[tuple[str, tuple[float, float, float, float]]]:
    out = []
    for item in colours:
        if isinstance(item, str):
            colour = lab.parse_colour(item)
            out.append((lab.to_hex(colour), colour))
        elif isinstance(item, (tuple, list)) and len(item) == 2 and isinstance(item[0], str):
            colour = lab.parse_colour(item[1])
            out.append((item[0], colour))
        else:
            colour = lab.parse_colour(item)
            out.append((lab.to_hex(colour), colour))
    return out


def read_gpl(path) -> Palette:
    """Read a GIMP palette.  Raises ``PaletteFormatError`` with a clear message."""
    path = Path(path)
    if not path.is_file():
        raise PaletteNotFound(f"Palette file '{path}' does not exist.")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as error:
        raise PaletteError(f"Cannot read '{path}': {error}") from error

    lines = text.splitlines()
    first = next((line.strip() for line in lines if line.strip()), "")
    if first.lower() != "gimp palette":
        raise PaletteFormatError(
            f"'{path.name}' is not a GIMP palette (.gpl) file. "
            "The first line must be 'GIMP Palette'."
        )

    name = path.stem
    columns = 0
    colours = []
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("name:"):
            name = line.split(":", 1)[1].strip() or name
            continue
        if line.lower().startswith("columns:"):
            try:
                columns = int(line.split(":", 1)[1].strip())
            except ValueError:
                columns = 0
            continue
        if line.lower() == "gimp palette":
            continue
        parts = line.split(None, 3)
        if len(parts) < 3:
            raise PaletteFormatError(
                f"'{path.name}' line {number} is not a colour: {raw!r}"
            )
        try:
            red, green, blue = (int(parts[i]) for i in range(3))
        except ValueError as error:
            raise PaletteFormatError(
                f"'{path.name}' line {number} is not a colour: {raw!r}"
            ) from error
        if not all(0 <= value <= 255 for value in (red, green, blue)):
            raise PaletteFormatError(
                f"'{path.name}' line {number} has a colour value outside 0-255: {raw!r}"
            )
        label = parts[3].strip() if len(parts) > 3 else f"#{red:02x}{green:02x}{blue:02x}"
        colours.append(
            (label, (red / 255, green / 255, blue / 255, 1.0))
        )

    if not colours:
        raise PaletteFormatError(f"'{path.name}' has no colours.")

    palette = Palette(name=name, colours=colours, path=path)
    palette.metadata = {"columns": columns} if columns else {}
    return palette


def write_gpl(path, palette: Palette) -> Path:
    """Write a palette atomically.  Returns the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = int(palette.metadata.get("columns") or len(palette.colours) or 1)
    lines = ["GIMP Palette", f"Name: {palette.name}", f"Columns: {columns}", "#"]
    for label, colour in palette.colours:
        red, green, blue = lab.round_rgb(colour)
        label = str(label or lab.to_hex(colour)).replace("\n", " ").strip()
        lines.append(f"{red:3d} {green:3d} {blue:3d}\t{label}")
    text = "\n".join(lines) + "\n"
    handle, temporary = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    return path


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def read_json(path) -> dict:
    """Public helper for the small state files beside the palettes."""
    return _read_json(Path(path))


def write_json(path, data: dict) -> None:
    _write_json(Path(path), data)


def profile_directory() -> Path:
    """Inkscape's user profile (the folder that contains ``palettes``)."""
    profile = os.environ.get("INKSCAPE_PROFILE_DIR")
    if not profile:
        try:
            from inkex.utils import get_user_directory  # type: ignore

            user_extensions = get_user_directory()
            if user_extensions:
                profile = str(Path(user_extensions).parent)
        except Exception:
            profile = None
    if not profile:
        if os.name == "nt":
            base = os.environ.get("APPDATA") or str(Path.home())
            profile = str(Path(base) / "inkscape")
        else:
            base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
            profile = str(Path(base) / "inkscape")
    return Path(profile)


def user_palettes_directory() -> Path:
    return profile_directory() / "palettes"


def system_palettes_directory() -> Path | None:
    """The palettes shipped with this Inkscape, if it can be found."""
    try:
        from inkex.utils import get_inkscape_directory  # type: ignore

        return Path(get_inkscape_directory()).parent / "palettes"
    except Exception:
        pass
    try:
        import inkex  # type: ignore

        return Path(inkex.__file__).resolve().parent.parent.parent / "palettes"
    except Exception:
        return None


class PaletteStore:
    """Read, write and resolve palettes in the user and shipped folders."""

    def __init__(self, user_dir=None, system_dir=None, sidecar_dir=None):
        self.user_dir = Path(user_dir) if user_dir else user_palettes_directory()
        if system_dir is None:
            system_dir = system_palettes_directory()
        self.system_dir = Path(system_dir) if system_dir else None
        if sidecar_dir is None:
            sidecar_dir = self.user_dir.parent / "swatch_kit" / "palettes"
        self.sidecar_dir = Path(sidecar_dir)

    def ensure(self) -> None:
        self.user_dir.mkdir(parents=True, exist_ok=True)
        self.sidecar_dir.mkdir(parents=True, exist_ok=True)

    def sidecar_path(self, slug: str) -> Path:
        return self.sidecar_dir / f"{slug}.json"

    def read_metadata(self, slug_or_path) -> dict:
        slug = slugify(Path(str(slug_or_path)).stem if str(slug_or_path).endswith(PALETTE_SUFFIX)
                       else str(slug_or_path))
        return _read_json(self.sidecar_path(slug))

    def write_metadata(self, slug: str, metadata: dict) -> None:
        path = self.sidecar_path(slug)
        current = _read_json(path)
        current.update(metadata)
        current["swatch_kit"] = SIDECAR_VERSION
        current["updated"] = now_text()
        _write_json(path, current)

    def _scan(self, folder: Path | None, source: str) -> list[PaletteInfo]:
        if not folder or not folder.is_dir():
            return []
        found = []
        for path in sorted(folder.glob(f"*{PALETTE_SUFFIX}")):
            try:
                palette = read_gpl(path)
            except PaletteError:
                continue
            try:
                slug = slugify(path.stem)
            except PaletteError:
                slug = path.stem.lower() or "palette"
            found.append(
                PaletteInfo(
                    name=palette.name,
                    slug=slug,
                    path=path,
                    source=source,
                    metadata=self.read_metadata(slug),
                )
            )
        return found

    def list_palettes(self) -> list[PaletteInfo]:
        """Every readable palette, user first, duplicates hidden behind the user copy."""
        entries = self._scan(self.user_dir, "user") + self._scan(self.system_dir, "shipped")
        seen = set()
        unique = []
        for entry in entries:
            key = entry.name.lower()
            if key in seen:
                continue
            seen.add(key)
            unique.append(entry)
        return unique

    def names(self) -> list[str]:
        return [entry.name for entry in self.list_palettes()]

    def is_shipped(self, name_or_path) -> bool:
        text = str(name_or_path)
        path = Path(text)
        if path.is_file() and self.system_dir:
            try:
                path.resolve().relative_to(self.system_dir.resolve())
                return True
            except ValueError:
                pass
        try:
            slug = slugify(Path(text).stem if text.lower().endswith(PALETTE_SUFFIX) else text)
        except PaletteError:
            slug = ""
        if self.system_dir and self.system_dir.is_dir():
            if slug and (self.system_dir / f"{slug}{PALETTE_SUFFIX}").exists():
                return True
            lowered = str(text).strip().lower()
            for candidate in self.system_dir.glob(f"*{PALETTE_SUFFIX}"):
                try:
                    if read_gpl(candidate).name.strip().lower() == lowered:
                        return True
                except PaletteError:
                    continue
        return False

    def find(self, name_or_path) -> Path:
        """Resolve a name, a filename or a path to an existing ``.gpl`` file."""
        text = str(name_or_path).strip()
        if not text:
            raise PaletteNotFound(
                "Choose a palette: type its name, or pick a .gpl file."
            )
        path = Path(text)
        if path.is_file():
            return path
        try:
            slug = slugify(Path(text).stem if text.lower().endswith(PALETTE_SUFFIX) else text)
        except PaletteError:
            slug = ""
        for folder in (self.user_dir, self.system_dir):
            if not folder or not folder.is_dir():
                continue
            candidate = folder / f"{slug}{PALETTE_SUFFIX}"
            if slug and candidate.is_file():
                return candidate
        lowered = text.lower()
        for folder in (self.user_dir, self.system_dir):
            if not folder or not folder.is_dir():
                continue
            for candidate in folder.glob(f"*{PALETTE_SUFFIX}"):
                try:
                    palette = read_gpl(candidate)
                except PaletteError:
                    continue
                if palette.name.strip().lower() == lowered or candidate.stem.lower() == lowered:
                    return candidate
        raise PaletteNotFound(
            f"No palette called '{text}'. Type a palette name from your palettes folder, "
            "or choose a .gpl file."
        )

    def load(self, name_or_path) -> Palette:
        path = self.find(name_or_path)
        palette = read_gpl(path)
        try:
            slug = slugify(path.stem)
        except PaletteError:
            slug = ""
        if slug:
            palette.metadata.update(self.read_metadata(slug))
        return palette

    def save(self, name: str, colours, metadata: dict | None = None,
             replace: bool = False) -> Palette:
        """Write a new user palette.  Refuses shipped names and existing files."""
        name = str(name).strip()
        if not name:
            raise PaletteError("Give the palette a name.")
        if self.is_shipped(name):
            raise ShippedPaletteError(
                f"'{name}' is a palette that ships with Inkscape. Choose another name; "
                "saved palettes go in your own palettes folder."
            )
        slug = slugify(name)
        target = self.user_dir / f"{slug}{PALETTE_SUFFIX}"
        if target.exists() and not replace:
            raise PaletteExistsError(
                f"A palette called '{name}' already exists. Tick 'Replace it' to overwrite."
            )
        palette = Palette(name=name, colours=_normalise_colours(colours))
        if not palette.colours:
            raise PaletteError("There are no colours to save.")
        self.ensure()
        write_gpl(target, palette)
        info = dict(metadata or {})
        info.setdefault("name", name)
        info.setdefault("created", now_text())
        info["source"] = info.get("source", "document")
        self.write_metadata(slug, info)
        palette.path = target
        palette.metadata.update(info)
        return palette

    def append(self, name_or_path, colours) -> tuple[int, int]:
        """Append colours to an existing user palette; returns (added, skipped)."""
        path = self.find(name_or_path)
        if self.is_shipped(path):
            raise ShippedPaletteError(
                f"'{path.stem}' is a palette that ships with Inkscape. Save a copy under "
                "a new name before adding colours to it."
            )
        palette = read_gpl(path)
        existing = {lab.round_rgb(colour) for _, colour in palette.colours}
        added = 0
        skipped = 0
        for _, colour in _normalise_colours(colours):
            key = lab.round_rgb(colour)
            if key in existing:
                skipped += 1
                continue
            existing.add(key)
            palette.colours.append((lab.to_hex(colour), colour))
            added += 1
        if added:
            write_gpl(path, palette)
            self.write_metadata(slugify(path.stem), {"colours": len(palette.colours)})
        return added, skipped
