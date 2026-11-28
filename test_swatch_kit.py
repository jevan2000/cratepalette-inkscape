"""Tests for Swatch Kit.

Run with:

    set PYTHONPATH=M:\\InkScape\\share\\inkscape\\extensions
    M:\\InkScape\\bin\\python.exe -m unittest discover -s M:\\creative-workspace\\swatch-kit -p "test_*.py" -v
"""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from pathlib import Path

from swatch_core import lab
from swatch_core import generate as pg
from swatch_core import palettes
from swatch_core import document
from swatch_core import apply as core_apply
from swatch_core import recent
from swatch_core import ui_model

import inkex
from inkex.inx import InxFile
from inkex.tester import TestCase
from inkex.tester.inx import InxMixin

import swatch_apply as apply_entry
import swatch_kit


def hue_gap(a, b) -> float:
    difference = abs(lab.hue(a) - lab.hue(b)) % 360
    return min(difference, 360 - difference)


class LabTests(unittest.TestCase):
    def test_known_lightness_values(self):
        cases = {
            "#000000": 0.0,
            "#ffffff": 100.0,
            "#ff0000": 53.2408,
            "#00ff00": 87.7347,
            "#0000ff": 32.2970,
            "#808080": 53.5850,
        }
        for text, expected in cases.items():
            got = lab.lightness(lab.from_hex(text))
            self.assertAlmostEqual(got, expected, places=3, msg=text)

    def test_lab_round_trip(self):
        for text in ("#000000", "#ffffff", "#3366cc", "#f2b134", "#0a5c36"):
            rgb = lab.from_hex(text)
            back = lab.lab_to_srgb(lab.srgb_to_lab(rgb))
            for a, b in zip(rgb[:3], back):
                self.assertAlmostEqual(a, b, places=6, msg=text)

    def test_delta_e(self):
        self.assertAlmostEqual(lab.delta_e(lab.from_hex("#000000"), lab.from_hex("#000000")), 0.0)
        self.assertGreater(lab.delta_e(lab.from_hex("#ff0000"), lab.from_hex("#00ff00")), 50)

    def test_contrast(self):
        black = lab.from_hex("#000000")
        white = lab.from_hex("#ffffff")
        self.assertAlmostEqual(lab.contrast(black, white), 21.0, places=6)
        self.assertEqual(lab.wcag_grade(21.0), "AAA")
        self.assertEqual(lab.wcag_grade(4.6), "AA")
        self.assertEqual(lab.wcag_grade(2.0), "fail")

    def test_hex_round_trip(self):
        for text in ("#000000", "#ffffff", "#3366cc", "#f2b134"):
            self.assertEqual(lab.to_hex(lab.from_hex(text)), text)
        self.assertEqual(lab.to_hex((1.0, 0.0, 0.0, 0.5)), "#ff000080")

    def test_parse_colour(self):
        self.assertEqual(lab.round_rgb(lab.parse_colour("#3366cc")), (51, 102, 204))
        self.assertEqual(lab.round_rgb(lab.parse_colour("rgb(51, 102, 204)")), (51, 102, 204))
        self.assertEqual(lab.round_rgb(lab.parse_colour("red")), (255, 0, 0))
        self.assertEqual(lab.round_rgb(lab.parse_colour((51, 102, 204))), (51, 102, 204))
        with self.assertRaisesRegex(ValueError, "not a colour"):
            lab.parse_colour("definitely-not-a-colour")

    def test_hsl_round_trip(self):
        rgb = lab.from_hex("#3366cc")
        h, l, s = lab.hsl(rgb)
        back = lab.from_hsl(h, l, s)
        for a, b in zip(rgb[:3], back[:3]):
            self.assertAlmostEqual(a, b, places=6)

    def test_sort_by_lightness(self):
        colours = [lab.from_hex(t) for t in ("#ffffff", "#000000", "#808080")]
        ordered = lab.sort_by_lightness(colours)
        self.assertEqual([lab.to_hex(c) for c in ordered], ["#000000", "#808080", "#ffffff"])

    def test_no_numpy(self):
        # The bundled Inkscape Python happens to have numpy in this install, but
        # Swatch Kit must not depend on it: check the source, not the environment.
        root = Path(__file__).resolve().parent / "swatch_core"
        for path in root.glob("*.py"):
            self.assertNotIn("import numpy", path.read_text(encoding="utf-8"), path.name)
            self.assertNotIn("from numpy", path.read_text(encoding="utf-8"), path.name)


class GenerateTests(unittest.TestCase):
    def test_every_harmony_family_and_style(self):
        for harmony in pg.HARMONIES:
            for family in ("any", "blue", "warm", "neutral"):
                for style in ("any", "pastel", "dark"):
                    colours = pg.generate(3, harmony, family, style)
                    self.assertEqual(len(colours), pg.COUNT, (harmony, family, style))
                    for colour in colours:
                        self.assertTrue(all(0.0 <= v <= 1.0 for v in colour), colour)
                    self.assertTrue(
                        all(x.startswith("#") and len(x) == 7 for x in pg.to_hex_list(colours))
                    )

    def test_same_seed_same_palette(self):
        self.assertEqual(
            pg.to_hex_list(pg.generate(42, "triadic", "teal", "vivid")),
            ["#4fe9e0", "#c40ac7", "#e9f509", "#0c919c", "#f16fed"],
        )
        self.assertNotEqual(
            pg.to_hex_list(pg.generate(42, "triadic")),
            pg.to_hex_list(pg.generate(43, "triadic")),
        )

    def test_harmonies_follow_the_wheel(self):
        mono = pg.generate(5, "monochromatic", style="vivid")
        self.assertTrue(all(hue_gap(mono[0], c) < 15 for c in mono))
        comp = pg.generate(5, "complementary", style="vivid")
        self.assertGreater(hue_gap(comp[0], comp[1]), 160)
        tri = pg.generate(5, "triadic", style="vivid")
        self.assertTrue(100 < hue_gap(tri[0], tri[1]) < 140)
        ana = pg.generate(5, "analogous", style="vivid")
        self.assertTrue(all(hue_gap(ana[0], c) < 45 for c in ana))

    def test_lightness_is_spread(self):
        light = sorted(pg.lightness(c) for c in pg.generate(9, "analogous", style="vivid"))
        self.assertGreater(light[-1] - light[0], 15)

    def test_family_sets_the_base_hue(self):
        for seed in range(10):
            base = pg.generate(seed, "analogous", "blue", "vivid")[0]
            self.assertTrue(185 <= lab.hue(base) <= 250, lab.hue(base))

    def test_bad_names(self):
        for kwargs, word in (
            ({"harmony": "clashing"}, "harmony"),
            ({"family": "plaid"}, "family"),
            ({"style": "loud"}, "style"),
        ):
            with self.assertRaisesRegex(ValueError, word):
                pg.generate(1, **kwargs)

    def test_count_can_grow(self):
        for count in (3, 4, 5, 6, 10):
            self.assertEqual(
                len(pg.generate(1, "triadic", "teal", "vivid", count=count)), count
            )
        with self.assertRaisesRegex(ValueError, "at least one"):
            pg.generate(1, count=0)

    def test_dark_yellow_is_not_bright(self):
        # HSL lightness alone lets a dark yellow look bright; the brightness clamp
        # must apply to harmony palettes, not only the random generator.
        for harmony in ("monochromatic", "analogous", "complementary", "triadic"):
            for colour in pg.generate(5, harmony, "yellow", "dark"):
                self.assertLessEqual(pg.lightness(colour), 34.5, (harmony, pg.describe(colour)))

    def test_pastel_stays_pastel(self):
        for harmony in ("analogous", "complementary", "triadic"):
            for colour in pg.generate(9, harmony, "blue", "pastel"):
                self.assertGreaterEqual(
                    pg.lightness(colour), 77.5, (harmony, pg.describe(colour))
                )

    def test_locked_slot_survives_a_new_seed(self):
        red = lab.from_hex("#ff0000")
        first = pg.generate(1, "triadic", "teal", "vivid", locked={1: red})
        second = pg.generate(2, "triadic", "teal", "vivid", locked={1: red})
        self.assertEqual(lab.to_hex(first[1]), "#ff0000")
        self.assertEqual(lab.to_hex(second[1]), "#ff0000")
        self.assertNotEqual(lab.to_hex(first[0]), lab.to_hex(second[0]))

    def test_all_locked_is_identity(self):
        locked = {
            0: lab.from_hex("#ff0000"),
            1: lab.from_hex("#00ff00"),
            2: lab.from_hex("#0000ff"),
        }
        out = pg.generate(9, "triadic", "teal", "vivid", count=3, locked=locked)
        self.assertEqual([lab.to_hex(c) for c in out], ["#ff0000", "#00ff00", "#0000ff"])

    def test_locked_sets_the_base_hue(self):
        red = lab.from_hex("#ff0000")
        out = pg.generate(3, "triadic", "any", "vivid", count=5, locked={0: red})
        self.assertEqual(lab.to_hex(out[0]), "#ff0000")
        offsets = pg.HARMONIES["triadic"]
        base = lab.hue(red)
        for index in range(1, 5):
            expected = (base + offsets[index % len(offsets)]) % 360
            self.assertLessEqual(
                hue_gap(out[index], lab.from_hsl(expected, 0.5, 0.8)),
                9,
                (index, expected, lab.hue(out[index])),
            )

    def test_locked_overrides_family_hue(self):
        blue = lab.from_hex("#0000ff")
        out = pg.generate(3, "complementary", "warm", "vivid", count=5, locked={0: blue})
        self.assertEqual(lab.to_hex(out[0]), "#0000ff")
        expected = (lab.hue(blue) + 180) % 360
        self.assertLessEqual(
            hue_gap(out[1], lab.from_hsl(expected, 0.5, 0.8)),
            9,
            (expected, lab.hue(out[1])),
        )

    def test_random_with_lock_avoids_it(self):
        red = lab.from_hex("#ff0000")
        out = pg.generate(7, "random", "any", "vivid", locked={0: red})
        self.assertEqual(lab.to_hex(out[0]), "#ff0000")
        for colour in out[1:]:
            self.assertGreater(lab.delta_e(colour, red), 10.0)

    def test_out_of_range_locks_are_dropped(self):
        expected = pg.generate(1, "triadic", "teal", "vivid", count=3)
        out = pg.generate(
            1, "triadic", "teal", "vivid", count=3, locked={5: lab.from_hex("#ff0000")}
        )
        self.assertEqual(pg.to_hex_list(out), pg.to_hex_list(expected))

    def test_locked_determinism(self):
        locked = {1: lab.from_hex("#3366cc"), 3: lab.from_hex("#f2b134")}
        self.assertEqual(
            pg.to_hex_list(pg.generate(42, "analogous", "any", "vivid", locked=locked)),
            pg.to_hex_list(pg.generate(42, "analogous", "any", "vivid", locked=locked)),
        )


class PaletteTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="swatch-palette-")
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.user = root / "profile" / "palettes"
        self.system = root / "system"
        self.sidecar = root / "profile" / "swatch_kit" / "palettes"
        self.user.mkdir(parents=True)
        self.system.mkdir(parents=True)
        self.store = palettes.PaletteStore(self.user, self.system, self.sidecar)
        self.colours = [
            ("red", lab.from_hex("#ff0000")),
            ("blue", lab.from_hex("#0000ff")),
            ("white", lab.from_hex("#ffffff")),
        ]

    def test_slugify(self):
        self.assertEqual(palettes.slugify("Sunset Beach"), "sunset-beach")
        self.assertEqual(palettes.slugify("Über uns / 2"), "uber-uns-2")
        with self.assertRaisesRegex(palettes.PaletteError, "letters or numbers"):
            palettes.slugify("!!!")

    def test_round_trip(self):
        path = self.user / "test.gpl"
        palette = palettes.Palette("Test", self.colours)
        palettes.write_gpl(path, palette)
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("GIMP Palette\nName: Test\n"))
        back = palettes.read_gpl(path)
        self.assertEqual(back.name, "Test")
        self.assertEqual(back.rgb(), [(255, 0, 0), (0, 0, 255), (255, 255, 255)])
        self.assertEqual([label for label, _ in back.colours], ["red", "blue", "white"])

    def test_bad_files(self):
        path = self.user / "bad.gpl"
        path.write_text("not a palette\n", encoding="utf-8")
        with self.assertRaisesRegex(palettes.PaletteFormatError, "not a GIMP palette"):
            palettes.read_gpl(path)
        path.write_text("GIMP Palette\nName: Bad\n#\n300 0 0 nope\n", encoding="utf-8")
        with self.assertRaisesRegex(palettes.PaletteFormatError, "outside 0-255"):
            palettes.read_gpl(path)
        path.write_text("GIMP Palette\nName: Empty\n#\n", encoding="utf-8")
        with self.assertRaisesRegex(palettes.PaletteFormatError, "no colours"):
            palettes.read_gpl(path)

    def test_save_list_and_load(self):
        saved = self.store.save("Sunset Beach", self.colours, {"harmony": "triadic"})
        self.assertTrue(saved.path.is_file())
        self.assertEqual(saved.path.name, "sunset-beach.gpl")
        self.assertTrue(self.store.sidecar_path("sunset-beach").is_file())
        names = [entry.name for entry in self.store.list_palettes()]
        self.assertIn("Sunset Beach", names)
        loaded = self.store.load("Sunset Beach")
        self.assertEqual(loaded.rgb(), [(255, 0, 0), (0, 0, 255), (255, 255, 255)])
        self.assertEqual(loaded.metadata.get("harmony"), "triadic")

    def test_refuses_shipped_names(self):
        (self.system / "Blues.gpl").write_text(
            "GIMP Palette\nName: Blues\n#\n0 0 255 blue\n", encoding="utf-8"
        )
        with self.assertRaisesRegex(palettes.ShippedPaletteError, "ships with Inkscape"):
            self.store.save("Blues", self.colours)
        with self.assertRaisesRegex(palettes.ShippedPaletteError, "ships with Inkscape"):
            self.store.append("Blues", self.colours)

    def test_refuses_overwrite_until_asked(self):
        self.store.save("Mine", self.colours)
        with self.assertRaisesRegex(palettes.PaletteExistsError, "already exists"):
            self.store.save("Mine", self.colours)
        self.store.save("Mine", self.colours[:2], replace=True)
        self.assertEqual(len(self.store.load("Mine")), 2)

    def test_append_dedupes(self):
        self.store.save("Mine", self.colours)
        added, skipped = self.store.append(
            "Mine",
            [
                ("same red", lab.from_hex("#ff0000")),
                ("new green", lab.from_hex("#00ff00")),
            ],
        )
        self.assertEqual((added, skipped), (1, 1))
        self.assertEqual(len(self.store.load("Mine")), 4)

    def test_find_by_name_stem_and_path(self):
        saved = self.store.save("Sunset Beach", self.colours)
        self.assertEqual(self.store.find("Sunset Beach"), saved.path)
        self.assertEqual(self.store.find("sunset-beach"), saved.path)
        self.assertEqual(self.store.find(str(saved.path)), saved.path)
        with self.assertRaisesRegex(palettes.PaletteNotFound, "No palette called"):
            self.store.find("missing")

    def test_read_gpl_accepts_bom_and_columns(self):
        path = self.user / "columns.gpl"
        path.write_bytes(
            "\ufeffGIMP Palette\nName: Columns\nColumns: 3\n#\n255 0 0 red\n".encode("utf-8")
        )
        palette = palettes.read_gpl(path)
        self.assertEqual(palette.name, "Columns")
        self.assertEqual(palette.metadata.get("columns"), 3)


SVG_HEAD = """<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
     width="600" height="200" viewBox="0 0 600 200">
<defs>
  <linearGradient id="grad">
    <stop id="stop1" offset="0" stop-color="#ff0000"/>
    <stop id="stop2" offset="1" stop-color="#0000ff"/>
  </linearGradient>
</defs>
{body}
</svg>
"""


def svg_document(body: str):
    return inkex.load_svg(SVG_HEAD.format(body=body)).getroot()


SIX_RECTS = """
<rect id="a" x="0" y="0" width="40" height="40" fill="#000000"/>
<rect id="b" x="50" y="0" width="40" height="40" fill="#333333"/>
<rect id="c" x="100" y="0" width="40" height="40" fill="#777777"/>
<rect id="d" x="150" y="0" width="40" height="40" fill="#aaaaaa"/>
<rect id="e" x="200" y="0" width="40" height="40" fill="#dddddd"/>
<rect id="f" x="250" y="0" width="40" height="40" fill="#ffffff"/>
"""


class DocumentTests(unittest.TestCase):
    def test_selection_targets_expand_groups_in_document_order(self):
        svg = svg_document(
            '<g id="group"><rect id="one" width="10" height="10" fill="#ff0000"/>'
            '<rect id="two" width="10" height="10" fill="#00ff00"/></g>'
        )
        group = svg.getElementById("group")
        svg.selection.set(group)
        targets = document.selection_targets(svg)
        self.assertEqual([element.get_id() for element in targets], ["one", "two"])

    def test_selection_targets_refuses_empty(self):
        svg = svg_document(SIX_RECTS)
        with self.assertRaisesRegex(ValueError, "Select at least one object"):
            document.selection_targets(svg)

    def test_extract_colours_counts_and_orders(self):
        svg = svg_document(
            '<rect id="a" width="10" height="10" fill="#ff0000"/>'
            '<rect id="b" width="10" height="10" fill="#ff0000"/>'
            '<rect id="c" width="10" height="10" fill="#0000ff"/>'
            '<rect id="d" width="10" height="10" fill="url(#grad)"/>'
        )
        found = document.document_colours(svg)
        by_hex = {item.hex: item for item in found}
        self.assertEqual(by_hex["#ff0000"].count, 3)  # two rects and the gradient's first stop
        self.assertEqual(by_hex["#0000ff"].count, 2)  # one rect and the gradient's second stop
        self.assertEqual(found[0].hex, "#ff0000")

    def test_linked_swatches_are_reused(self):
        svg = svg_document(SIX_RECTS)
        first = svg.getElementById("a")
        second = svg.getElementById("b")
        red = lab.from_hex("#ff0000")
        document.set_paint(first, red, linked=True, name="red", svg=svg)
        document.set_paint(second, red, linked=True, name="red", svg=svg)
        self.assertTrue(first.style["fill"].startswith("url(#swatch_"))
        self.assertEqual(first.style["fill"], second.style["fill"])
        swatches = [
            element
            for element in svg.iter()
            if isinstance(element, inkex.Gradient)
            and element.get("inkscape:swatch") == "solid"
        ]
        self.assertEqual(len(swatches), 1)
        self.assertEqual(document.find_swatch(svg, red), swatches[0])

    def test_draw_strip(self):
        svg = svg_document(SIX_RECTS)
        group = document.draw_strip(
            svg, [lab.from_hex("#ff0000"), lab.from_hex("#00ff00")], "Test"
        )
        self.assertEqual(group.get("inkscape:label"), "Swatch Kit — Test")
        self.assertEqual(len([e for e in group.iter() if isinstance(e, inkex.Rectangle)]), 2)


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.svg = svg_document(SIX_RECTS)
        self.elements = [self.svg.getElementById(name) for name in "abcdef"]
        self.palette = [
            lab.from_hex(text)
            for text in ("#101010", "#303030", "#606060", "#909090", "#f0f0f0")
        ]

    def fill_of(self, element):
        return lab.to_hex(document._colour_floats(element.specified_style()("fill")))

    def test_sequential_cycles(self):
        changed = core_apply.apply_sequential(self.svg, self.elements, self.palette)
        self.assertEqual(changed, 6)
        self.assertEqual(self.fill_of(self.elements[0]), "#101010")
        self.assertEqual(self.fill_of(self.elements[4]), "#f0f0f0")
        self.assertEqual(self.fill_of(self.elements[5]), "#101010")

    def test_lightness_ramp(self):
        core_apply.apply_lightness(self.svg, self.elements, self.palette)
        self.assertEqual(self.fill_of(self.elements[0]), "#101010")  # darkest object
        self.assertEqual(self.fill_of(self.elements[5]), "#f0f0f0")  # lightest object
        lights = [lab.lightness(document._colour_floats(e.specified_style()("fill"))) for e in self.elements]
        self.assertEqual(lights, sorted(lights))

    def test_swap_fill_and_stroke(self):
        element = self.svg.getElementById("a")
        element.style["fill"] = "#ff0000"
        element.style["stroke"] = "#0000ff"
        core_apply.swap_fill_stroke(self.svg, [element])
        self.assertEqual(self.fill_of(element), "#0000ff")
        self.assertEqual(
            lab.to_hex(document._colour_floats(element.specified_style()("stroke"))),
            "#ff0000",
        )

    def test_replace_colour_including_gradient_stops(self):
        svg = svg_document(
            '<rect id="a" width="10" height="10" fill="#ff0000"/>'
            '<rect id="b" width="10" height="10" fill="#fe0000"/>'
            '<rect id="c" width="10" height="10" fill="url(#grad)"/>'
        )
        changed = core_apply.replace_colour(svg, "#ff0000", "#00ff00")
        self.assertEqual(changed, 2)  # the rect and the first gradient stop
        self.assertEqual(
            lab.to_hex(document._colour_floats(svg.getElementById("a").specified_style()("fill"))),
            "#00ff00",
        )
        self.assertEqual(
            lab.to_hex(document._colour_floats(svg.getElementById("stop1").specified_style()("stop-color"))),
            "#00ff00",
        )
        self.assertEqual(
            lab.to_hex(document._colour_floats(svg.getElementById("b").specified_style()("fill"))),
            "#fe0000",
        )


class RecentTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="swatch-recent-")
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.recent = recent.RecentStore(root / "recent.json")
        self.palettes = palettes.PaletteStore(
            root / "profile" / "palettes",
            root / "system",
            root / "profile" / "swatch_kit" / "palettes",
        )
        self.palettes.ensure()

    def test_newest_first_and_capped(self):
        colours = [lab.from_hex(f"#{index:02x}0000") for index in range(12)]
        self.recent.add(colours)
        items = self.recent.load()
        self.assertEqual(len(items), recent.RECENT_LIMIT)
        self.assertEqual(items[0].hex, "#0b0000")
        self.assertEqual(items[-1].hex, "#020000")

    def test_dedupe_moves_to_front(self):
        red = lab.from_hex("#ff0000")
        blue = lab.from_hex("#0000ff")
        self.recent.add([red, blue])
        self.recent.add([red])
        items = self.recent.load()
        self.assertEqual([item.hex for item in items], ["#ff0000", "#0000ff"])

    def test_parse_indices(self):
        self.assertEqual(recent.parse_indices("all", 4), [1, 2, 3, 4])
        self.assertEqual(recent.parse_indices("1,3,5", 5), [1, 3, 5])
        self.assertEqual(recent.parse_indices("2-4", 5), [2, 3, 4])
        with self.assertRaisesRegex(ValueError, "numbers 1-5"):
            recent.parse_indices("6", 5)

    def test_pull_dedupes_and_reports(self):
        red = lab.from_hex("#ff0000")
        green = lab.from_hex("#00ff00")
        blue = lab.from_hex("#0000ff")
        self.recent.add([red, green, blue])
        self.palettes.save("Mine", [red])
        added, skipped, _ = self.recent.pull(self.palettes, "Mine", [1, 2, 3])
        self.assertEqual((added, skipped), (2, 1))
        self.assertEqual(len(self.palettes.load("Mine")), 3)

    def test_harmonise_snaps_hue(self):
        colour = lab.from_hsl(170, 0.5, 0.6)  # closer to 180 than to 0
        snapped = recent.harmonise(colour, 0, "complementary")
        self.assertAlmostEqual(lab.hue(snapped), 180, places=3)
        _, lightness, saturation = lab.hsl(colour)
        _, snapped_lightness, snapped_saturation = lab.hsl(snapped)
        self.assertAlmostEqual(snapped_lightness, lightness, places=6)
        self.assertAlmostEqual(snapped_saturation, saturation, places=6)

    def test_pull_with_harmony_reports_before_and_after(self):
        self.recent.add([lab.from_hsl(170, 0.5, 0.6)])
        self.palettes.save("Mine", [lab.from_hex("#00ff00")])
        added, skipped, changes = self.recent.pull(
            self.palettes, "Mine", [1], use_harmony=True, harmony="complementary", base_hue=0
        )
        self.assertEqual((added, skipped), (1, 0))
        self.assertEqual(len(changes), 1)
        self.assertNotEqual(changes[0][0], changes[0][1])


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="swatch-model-")
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.svg = svg_document(SIX_RECTS)
        self.svg.selection.set(*[self.svg.getElementById(name) for name in "abcdef"])
        self.store = palettes.PaletteStore(
            root / "profile" / "palettes",
            root / "system",
            root / "profile" / "swatch_kit" / "palettes",
        )
        self.store.ensure()
        self.model = ui_model.SwatchKitModel(
            self.svg,
            self.store,
            recent.RecentStore(root / "profile" / "swatch_kit" / "recent.json"),
            ui_model.StateStore(root / "profile" / "swatch_kit" / "state.json"),
        )

    def test_save_selection_palette_and_recents(self):
        report = self.model.save_document_palette("Six greys", "selection")
        self.assertIn("Restart Inkscape", report.message)
        self.assertEqual(len(self.store.load("Six greys")), 6)
        self.assertTrue(self.model.recent_items())
        self.assertEqual(self.model.last_palette(), "Six greys")

    def test_generate_and_apply(self):
        colours = self.model.generate("triadic", "teal", "vivid", 42, 5)
        report = self.model.apply_colours(colours)
        self.assertEqual(report.changed, 6)
        self.assertEqual(len(self.model.recent_items()), 5)

    def test_apply_saved_palette(self):
        self.model.save_document_palette("Greys", "selection")
        report = self.model.apply_palette("Greys")
        self.assertEqual(report.changed, 6)

    def test_pull_from_document_colours(self):
        self.model.save_document_palette("Target", "selection")
        report = self.model.pull_recents("Target", "1-2", source="document")
        self.assertIn("Added", report.message)

    def test_replace(self):
        report = self.model.replace_colour("#000000", "#123456")
        self.assertEqual(report.changed, 1)

    def test_generate_with_locks(self):
        red = lab.from_hex("#ff0000")
        colours = self.model.generate("triadic", "any", "vivid", 3, 5, locked={2: red})
        self.assertEqual(lab.to_hex(colours[2]), "#ff0000")

    def test_place_locked_colour(self):
        red = lab.from_hex("#ff0000")
        blue = lab.from_hex("#0000ff")
        locked, count = ui_model.place_locked_colour({0: red}, 5, blue)
        self.assertEqual((count, lab.to_hex(locked[1])), (5, "#0000ff"))

    def test_place_locked_colour_appends_when_full(self):
        full = {index: lab.from_hex("#ff0000") for index in range(5)}
        locked, count = ui_model.place_locked_colour(full, 5, "#00ff00")
        self.assertEqual(count, 6)
        self.assertEqual(lab.to_hex(locked[5]), "#00ff00")
        maximum = {index: lab.from_hex("#ff0000") for index in range(10)}
        with self.assertRaisesRegex(ValueError, "All swatches are locked"):
            ui_model.place_locked_colour(maximum, 10, "#00ff00")

    def test_trim_locks(self):
        red = lab.from_hex("#ff0000")
        self.assertEqual(ui_model.trim_locks({0: red, 4: red}, 3), {0: red})

    def test_generated_metadata_has_locks(self):
        red = lab.from_hex("#ff0000")
        report = self.model.save_generated_palette(
            "Locked", [red, red, red, red, red], "triadic", "any", "vivid", 3, 5,
            locked={1: red},
        )
        self.assertIsNotNone(report.palette)
        metadata = self.model.store.read_metadata(report.palette.path.stem)
        self.assertEqual(metadata.get("locked"), {"1": "#ff0000"})

    def test_parse_locked_text(self):
        red = lab.from_hex("#ff0000")
        green = lab.from_hex("#00ff00")
        self.assertEqual(
            ui_model.parse_locked_text("#ff0000, #00ff00", "", 5),
            {0: red, 1: green},
        )
        self.assertEqual(
            ui_model.parse_locked_text("#ff0000, #00ff00", "2,4", 5),
            {1: red, 3: green},
        )
        with self.assertRaisesRegex(ValueError, "one slot number"):
            ui_model.parse_locked_text("#ff0000, #00ff00", "1", 5)
        with self.assertRaisesRegex(ValueError, "outside 1-5"):
            ui_model.parse_locked_text("#ff0000", "9", 5)
        with self.assertRaisesRegex(ValueError, "listed twice"):
            ui_model.parse_locked_text("#ff0000, #00ff00", "1,1", 5)
        with self.assertRaisesRegex(ValueError, "not a colour"):
            ui_model.parse_locked_text("definitely-not-a-colour", "", 5)


class InxTests(InxMixin, TestCase):
    """The manifests are valid XML and agree with their Python entry points."""

    def path(self, name):
        return str(Path(__file__).resolve().parent / name)

    def test_schemas(self):
        for name in (
            "swatch_kit.inx",
            "swatch_apply_sequential.inx",
            "swatch_swap_fill_stroke.inx",
            "swatch_recolour_lightness.inx",
            "swatch_replace_colour.inx",
            "swatch_kit_gui.inx",
        ):
            self.assertInxSchemaValid(self.path(name))

    def _args(self, cls):
        parser = cls().arg_parser
        return {
            option[2:]
            for action in parser._optionals._actions  # pylint: disable=protected-access
            for option in action.option_strings
            if option.startswith("--")
        }

    def test_main_params_match_script(self):
        declared = {param.name for param in InxFile(self.path("swatch_kit.inx")).params}
        internal = {"help", "output", "id", "selected-nodes"}
        self.assertEqual(declared, self._args(swatch_kit.SwatchKitExtension) - internal)

    def test_main_defaults_match_script(self):
        inx = InxFile(self.path("swatch_kit.inx"))
        params = {
            param.name: self.parse_param(param)
            for param in inx.params
            if param.name != "tab"  # the notebook type is not an argparse type
        }
        args = dict(self.introspect_arg_parser(swatch_kit.SwatchKitExtension().arg_parser))
        for name, info in params.items():
            self.assertIn(name, args)
            if info["type"] and args[name]["type"]:
                self.assertEqual(info["type"], args[name]["type"], name)
            inxdefault = info["default"]
            argsdefault = args[name]["default"]
            if inxdefault and argsdefault:
                if info["type"] == "bool":
                    argsdefault = str(argsdefault).lower()
                elif info["type"] not in ["string", None, "color"] or args[name]["type"] in [
                    "int",
                    "float",
                ]:
                    inxdefault = float(inxdefault)
                self.assertEqual(argsdefault, inxdefault, name)
            if args[name]["choices"]:
                self.assertTrue(
                    set(info["choices"]).issubset(args[name]["choices"]),
                    (name, info["choices"], args[name]["choices"]),
                )

    def test_preset_params_are_known_to_their_script(self):
        cases = {
            "swatch_apply_sequential.inx": apply_entry.SequentialExtension,
            "swatch_swap_fill_stroke.inx": apply_entry.SwapExtension,
            "swatch_recolour_lightness.inx": apply_entry.LightnessExtension,
            "swatch_replace_colour.inx": apply_entry.ReplaceExtension,
        }
        for name, cls in cases.items():
            declared = {param.name for param in InxFile(self.path(name)).params}
            self.assertTrue(declared <= self._args(cls), (name, declared - self._args(cls)))
            self.assertParams(InxFile(self.path(name)), cls)


class EffectTests(TestCase):
    """Run the real entry points on a real SVG, using a throw-away profile."""

    stderr_protect = False

    def setUp(self):
        super().setUp()
        self.folder = tempfile.TemporaryDirectory(prefix="swatch-effect-")
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.profile = self.root / "profile"
        self.profile.mkdir()
        self.old_profile = os.environ.get("INKSCAPE_PROFILE_DIR")
        os.environ["INKSCAPE_PROFILE_DIR"] = str(self.profile)
        self.addCleanup(self.restore_profile)
        self.svg_path = self.root / "test.svg"
        self.svg_path.write_text(SVG_HEAD.format(body=SIX_RECTS), encoding="utf-8")

    def restore_profile(self):
        if self.old_profile is None:
            os.environ.pop("INKSCAPE_PROFILE_DIR", None)
        else:
            os.environ["INKSCAPE_PROFILE_DIR"] = self.old_profile

    def run_effect(self, cls, *args):
        old = self.effect_class
        self.effect_class = cls
        try:
            effect = self.assertEffect(str(self.svg_path), args=list(args))
        finally:
            self.effect_class = old
        data = effect.test_output.getvalue()
        if not data:
            return None
        return inkex.load_svg(io.BytesIO(data)).getroot()

    def write_palette(self, name, colours):
        path = self.profile / "palettes" / f"{name.lower().replace(' ', '-')}.gpl"
        path.parent.mkdir(parents=True, exist_ok=True)
        palettes.write_gpl(path, palettes.Palette(name, [(lab.to_hex(c), c) for c in colours]))
        return path

    def test_draw_generate_page(self):
        out = self.run_effect(
            swatch_kit.SwatchKitExtension,
            "--tab=generate_page",
            "--generate_action=draw",
            "--harmony=triadic",
            "--family=teal",
            "--style=vivid",
            "--seed=42",
            "--count=5",
        )
        groups = [
            element
            for element in out.iter()
            if isinstance(element, inkex.Group)
            and str(element.get("inkscape:label", "")).startswith("Swatch Kit")
        ]
        self.assertEqual(len(groups), 1)
        self.assertEqual(
            len([element for element in groups[0].iter() if isinstance(element, inkex.Rectangle)]),
            5,
        )

    def test_apply_saved_palette_to_selection(self):
        colours = [
            lab.from_hex(text)
            for text in ("#101010", "#303030", "#606060", "#909090", "#f0f0f0")
        ]
        self.write_palette("Test", colours)
        args = [
            "--tab=swatches_page",
            "--swatch_action=load",
            "--load_palette=Test",
            "--linked_swatches=false",
        ]
        args += [f"--id={name}" for name in "abcdef"]
        out = self.run_effect(swatch_kit.SwatchKitExtension, *args)
        fills = [
            lab.to_hex(document._colour_floats(out.getElementById(name).specified_style()("fill")))
            for name in "abcdef"
        ]
        self.assertEqual(fills, ["#101010", "#303030", "#606060", "#909090", "#f0f0f0", "#101010"])

    def test_save_document_palette(self):
        self.run_effect(
            swatch_kit.SwatchKitExtension,
            "--tab=swatches_page",
            "--swatch_action=save_document",
            "--save_name=Saved",
        )
        path = self.profile / "palettes" / "saved.gpl"
        self.assertTrue(path.is_file())
        self.assertEqual(len(palettes.read_gpl(path)), 6)
        self.assertTrue((self.profile / "swatch_kit" / "recent.json").is_file())

    def test_replace_colour_entry_point(self):
        out = self.run_effect(
            apply_entry.ReplaceExtension,
            "--from_color=#000000",
            "--to_color=#123456",
        )
        fill = lab.to_hex(
            document._colour_floats(out.getElementById("a").specified_style()("fill"))
        )
        self.assertEqual(fill, "#123456")

    def _strip_rects(self, out):
        groups = [
            element
            for element in out.iter()
            if isinstance(element, inkex.Group)
            and str(element.get("inkscape:label", "")).startswith("Swatch Kit")
        ]
        self.assertEqual(len(groups), 1)
        return [
            element for element in groups[0].iter() if isinstance(element, inkex.Rectangle)
        ]

    def test_generate_draw_with_locked_slot(self):
        out = self.run_effect(
            swatch_kit.SwatchKitExtension,
            "--tab=generate_page",
            "--generate_action=draw",
            "--harmony=triadic",
            "--family=any",
            "--style=vivid",
            "--seed=3",
            "--count=5",
            "--locked_colours=#ff0000",
            "--locked_positions=2",
        )
        rects = self._strip_rects(out)
        self.assertEqual(len(rects), 5)
        self.assertEqual(rects[1].style["fill"], "#ff0000")

    def test_generate_draw_with_custom_hex(self):
        out = self.run_effect(
            swatch_kit.SwatchKitExtension,
            "--tab=generate_page",
            "--generate_action=draw",
            "--harmony=triadic",
            "--family=any",
            "--style=vivid",
            "--seed=3",
            "--count=5",
            "--custom_hex=#00ff00",
        )
        rects = self._strip_rects(out)
        self.assertEqual(rects[0].style["fill"], "#00ff00")


class GuiTests(unittest.TestCase):
    def test_gui_module_imports_without_opening_a_window(self):
        import swatch_kit_gui

        self.assertTrue(hasattr(swatch_kit_gui, "SwatchKitGuiExtension"))

    def _window(self, geometry=None):
        try:
            import gi

            gi.require_version("Gtk", "3.0")
            gi.require_version("Gdk", "3.0")
            from gi.repository import Gdk, Gtk
            from swatch_gui import SwatchKitWindow
        except Exception as error:  # pragma: no cover - depends on the machine
            self.skipTest(f"GTK is not available: {error}")
        ok, _ = Gtk.init_check()
        if not ok:  # pragma: no cover - depends on the machine
            self.skipTest("No display available for GTK")
        folder = tempfile.TemporaryDirectory(prefix="swatch-gui-")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        svg = svg_document(SIX_RECTS)
        store = palettes.PaletteStore(
            root / "profile" / "palettes",
            root / "system",
            root / "profile" / "swatch_kit" / "palettes",
        )
        store.ensure()
        model = ui_model.SwatchKitModel(
            svg,
            store,
            recent.RecentStore(root / "profile" / "swatch_kit" / "recent.json"),
            ui_model.StateStore(root / "profile" / "swatch_kit" / "state.json"),
        )
        if geometry:
            model.state.set("window", geometry)
        return SwatchKitWindow(model), model, Gdk

    def test_window_constructs_when_a_display_is_available(self):
        window, _, Gdk = self._window()
        self.assertIsNotNone(window.window)
        self.assertEqual(window.window.get_type_hint(), Gdk.WindowTypeHint.UTILITY)
        self.assertTrue(window.keep_above)
        window.window.destroy()

    def test_window_remembers_geometry_and_on_top(self):
        window, _, _ = self._window(
            {"width": 820, "height": 620, "keep_above": False}
        )
        self.assertEqual(window.window.get_default_size(), (820, 620))
        self.assertFalse(window.keep_above)
        window.window.destroy()

    def test_generate_locks_and_custom_hex(self):
        window, _, _ = self._window()
        original = window.generated[1]
        window.locked = {1: original}
        window.seed.set_value(1234)
        window.generate()
        self.assertEqual(lab.to_hex(window.generated[1]), lab.to_hex(original))
        self.assertIn(1, window.locked)

        window.custom_hex.set_text("#00ff00")
        window.add_custom_hex()
        self.assertEqual(lab.to_hex(window.generated[0]), "#00ff00")
        self.assertIn(0, window.locked)

        window.unlock_all()
        self.assertEqual(window.locked, {})
        window.window.destroy()


if __name__ == "__main__":
    unittest.main()
