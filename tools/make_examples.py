#!/usr/bin/env python3
"""Generate the example palettes and the README gallery.

Run with the bundled Inkscape Python:

    $env:PYTHONPATH = "M:\\InkScape\\share\\inkscape\\extensions"
    M:\\InkScape\\bin\\python.exe tools\\make_examples.py

Writes examples/*.gpl, examples/README.md and screenshots/palette-examples.png.
The strips are rendered by Inkscape itself from the extension's ``draw_strip``.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import inkex  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from swatch_core import apply as swatch_apply  # noqa: E402
from swatch_core import document, generate as pg, lab, palettes  # noqa: E402

EXAMPLES = [
    {
        "slug": "teal-triadic",
        "name": "Teal Triadic",
        "title": "Teal triadic · seed 42",
        "seed": 42,
        "harmony": "triadic",
        "family": "teal",
        "style": "vivid",
        "locked": None,
    },
    {
        "slug": "pastel-analogous",
        "name": "Pastel Analogous",
        "title": "Pastel analogous · seed 3",
        "seed": 3,
        "harmony": "analogous",
        "family": "any",
        "style": "pastel",
        "locked": None,
    },
    {
        "slug": "locked-blue",
        "name": "Locked Blue",
        "title": "Locked #1f6feb · triadic · seed 5",
        "seed": 5,
        "harmony": "triadic",
        "family": "any",
        "style": "vivid",
        "locked": {0: lab.from_hex("#1f6feb")},
    },
    {
        "slug": "jewel-complementary",
        "name": "Jewel Complementary",
        "title": "Jewel complementary · warm · seed 9",
        "seed": 9,
        "harmony": "complementary",
        "family": "warm",
        "style": "jewel",
        "locked": None,
    },
]


def inkscape_executable() -> str | None:
    candidate = Path(sys.executable).with_name("inkscape.exe")
    if candidate.is_file():
        return str(candidate)
    return shutil.which("inkscape")


def render_strip(colours, title: str, folder: Path, name: str) -> Path:
    svg = inkex.load_svg(
        '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="200" '
        'viewBox="0 0 600 200"></svg>'
    ).getroot()
    document.draw_strip(svg, colours, title)
    svg_path = folder / f"{name}.svg"
    png_path = folder / f"{name}.png"
    svg_path.write_text(inkex.etree.tostring(svg, encoding="unicode"), encoding="utf-8")
    executable = inkscape_executable()
    if not executable:
        raise RuntimeError("Inkscape executable not found next to the Python interpreter")
    subprocess.run(
        [
            executable,
            str(svg_path),
            "--export-type=png",
            f"--export-filename={png_path}",
            "--export-area-drawing",
            "--export-dpi=192",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return png_path


def render_page(svg, png_path: Path, dpi: int = 144) -> Path:
    svg_path = png_path.with_suffix(".svg")
    svg_path.write_text(inkex.etree.tostring(svg, encoding="unicode"), encoding="utf-8")
    executable = inkscape_executable()
    if not executable:
        raise RuntimeError("Inkscape executable not found next to the Python interpreter")
    subprocess.run(
        [
            executable,
            str(svg_path),
            "--export-type=png",
            f"--export-filename={png_path}",
            "--export-area-page",
            f"--export-dpi={dpi}",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    svg_path.unlink(missing_ok=True)
    return png_path


def build_linked_example() -> None:
    """Render the demo document with linked document swatches applied."""
    sample = HERE / "sample" / "swatch-demo.svg"
    svg = inkex.load_svg(sample.read_bytes()).getroot()
    elements = [
        svg.getElementById(f"square-{index}") for index in range(1, 7)
    ]
    colours = pg.generate(42, "triadic", "teal", "vivid", 5)
    swatch_apply.apply_sequential(svg, elements, colours, linked=True)
    output = HERE / "screenshots" / "linked-swatches.png"
    render_page(svg, output)
    print(f"wrote {output}")


def font(size: int):
    for name in ("segoeui.ttf", "arial.ttf"):
        path = Path("C:/Windows/Fonts") / name
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def build_gallery(images: list[Path], output: Path) -> None:
    opened = [Image.open(path).convert("RGBA") for path in images]
    width = max(image.width for image in opened) + 48
    heading = 64
    gap = 12
    height = heading + sum(image.height + gap for image in opened) + 24
    canvas = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 18), "Swatch Kit — generated examples", fill="#1b1b1b", font=font(28))
    y = heading
    for image in opened:
        background = Image.new("RGBA", image.size, "white")
        background.alpha_composite(image)
        canvas.paste(background.convert("RGB"), (24, y))
        y += image.height + gap
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, "PNG")
    print(f"wrote {output} ({canvas.width}x{canvas.height})")


def write_examples_readme(rows: list[dict]) -> None:
    lines = [
        "# Swatch Kit examples",
        "",
        "These palettes are generated by the same code the extension uses. "
        "Open a `.gpl` in Inkscape's Swatches dialog, or save it in the user "
        "palettes folder to see it in the swatch bar after a restart.",
        "",
        "| Palette | Seed | Harmony | Family | Style | Locks | Colours |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        locks = ", ".join(f"{index + 1}: {lab.to_hex(c)}" for index, c in (row["locked"] or {}).items())
        lines.append(
            f"| [{row['name']}]({row['slug']}.gpl) | {row['seed']} | {row['harmony']} | "
            f"{row['family']} | {row['style']} | {locks or '—'} | "
            f"{' '.join(row['hexes'])} |"
        )
    lines += [
        "",
        "Regenerate everything with:",
        "",
        "```powershell",
        '$env:PYTHONPATH = "M:\\InkScape\\share\\inkscape\\extensions"',
        "M:\\InkScape\\bin\\python.exe tools\\make_examples.py",
        "```",
        "",
    ]
    (HERE / "examples" / "README.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    examples_folder = HERE / "examples"
    examples_folder.mkdir(parents=True, exist_ok=True)
    images = []
    rows = []
    with tempfile.TemporaryDirectory(prefix="swatch-examples-") as temporary:
        folder = Path(temporary)
        for example in EXAMPLES:
            colours = pg.generate(
                example["seed"],
                example["harmony"],
                example["family"],
                example["style"],
                5,
                locked=example["locked"],
            )
            palette = palettes.Palette(
                example["name"],
                [(f"Colour {index}", colour) for index, colour in enumerate(colours, 1)],
            )
            path = examples_folder / f"{example['slug']}.gpl"
            palettes.write_gpl(path, palette)
            images.append(
                render_strip(colours, example["title"], folder, example["slug"])
            )
            rows.append({**example, "hexes": pg.to_hex_list(colours)})
            print(f"{example['slug']}: {pg.to_hex_list(colours)}")
        build_gallery(images, HERE / "screenshots" / "palette-examples.png")
    build_linked_example()
    write_examples_readme(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
