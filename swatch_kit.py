#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Swatch Kit — the standard Inkscape dialog front-end.

The menu item opens a three-tab notebook.  Inkscape passes the selected page as
``--tab=<page name>``; the page decides which action runs.  All behaviour lives
in ``swatch_core.ui_model`` so the live GTK window can share it.
"""

from __future__ import annotations

import random

import inkex

from swatch_core import generate, palettes, recent, ui_model


class SwatchKitExtension(inkex.EffectExtension):
    """Save, load and generate palettes, and pull recent colours back in."""

    def add_arguments(self, parser):
        parser.add_argument("--tab", default="swatches_page")
        # Swatches page
        parser.add_argument(
            "--swatch_action",
            default="save_selection",
            choices=["save_selection", "save_document", "load"],
        )
        parser.add_argument("--save_name", default="My palette")
        parser.add_argument("--include_strokes", type=inkex.Boolean, default=True)
        parser.add_argument("--replace_existing", type=inkex.Boolean, default=False)
        parser.add_argument("--load_palette", default="")
        parser.add_argument(
            "--load_method", default="sequential", choices=["sequential", "lightness"]
        )
        parser.add_argument("--load_target", default="fill", choices=["fill", "stroke"])
        parser.add_argument("--linked_swatches", type=inkex.Boolean, default=True)
        # Generate page
        parser.add_argument("--harmony", default="random", choices=list(generate.HARMONIES))
        parser.add_argument("--family", default="any", choices=list(generate.FAMILIES))
        parser.add_argument("--style", default="any", choices=list(generate.STYLES))
        parser.add_argument("--seed", type=int, default=0)
        parser.add_argument("--random_seed", type=inkex.Boolean, default=False)
        parser.add_argument("--count", type=int, default=5)
        parser.add_argument("--locked_colours", default="")
        parser.add_argument("--locked_positions", default="")
        parser.add_argument("--custom_hex", default="")
        parser.add_argument(
            "--generate_action", default="apply", choices=["apply", "draw", "save"]
        )
        parser.add_argument(
            "--generate_method",
            default="sequential",
            choices=["sequential", "lightness"],
        )
        parser.add_argument(
            "--generate_target", default="fill", choices=["fill", "stroke"]
        )
        parser.add_argument("--generate_linked", type=inkex.Boolean, default=False)
        parser.add_argument("--generate_name", default="Generated palette")
        parser.add_argument("--replace_generated", type=inkex.Boolean, default=False)
        # Recent page
        parser.add_argument(
            "--recent_source", default="own", choices=["own", "document"]
        )
        parser.add_argument("--recent_which", default="all")
        parser.add_argument(
            "--recent_action", default="pull", choices=["pull", "apply", "draw", "save"]
        )
        parser.add_argument("--recent_palette", default="")
        parser.add_argument("--recent_harmonise", type=inkex.Boolean, default=False)
        parser.add_argument(
            "--recent_harmony",
            default="analogous",
            choices=[
                name for name in generate.HARMONIES if name != "random"
            ],
        )
        parser.add_argument(
            "--recent_method", default="sequential", choices=["sequential", "lightness"]
        )
        parser.add_argument("--recent_target", default="fill", choices=["fill", "stroke"])
        parser.add_argument("--recent_linked", type=inkex.Boolean, default=False)
        parser.add_argument("--recent_name", default="Recent colours")
        parser.add_argument("--replace_recent", type=inkex.Boolean, default=False)

    def effect(self):
        model = ui_model.SwatchKitModel(self.svg)
        try:
            tab = str(self.options.tab or "").strip().lower()
            if tab in ("generate", "generate_page"):
                report = self.do_generate(model)
            elif tab in ("recent", "recent_page"):
                report = self.do_recent(model)
            else:
                report = self.do_swatches(model)
        except (ValueError, palettes.PaletteError) as error:
            raise inkex.AbortExtension(str(error)) from error
        if report and report.message:
            self.msg(report.message + "\n")

    def do_swatches(self, model):
        action = self.options.swatch_action
        if action == "load":
            name = (self.options.load_palette or "").strip() or model.last_palette()
            if not name:
                raise ValueError(
                    "Choose a palette to load: type its name, or pick a .gpl file."
                )
            return model.apply_palette(
                name,
                self.options.load_method,
                self.options.load_target,
                self.options.linked_swatches,
            )
        source = "selection" if action == "save_selection" else "document"
        return model.save_document_palette(
            self.options.save_name,
            source,
            self.options.include_strokes,
            self.options.replace_existing,
        )

    def do_generate(self, model):
        seed = int(self.options.seed)
        if self.options.random_seed:
            seed = random.randrange(0, 2**31)
        count = int(self.options.count)
        locked = ui_model.parse_locked_text(
            self.options.locked_colours, self.options.locked_positions, count
        )
        if str(self.options.custom_hex or "").strip():
            locked, count = ui_model.place_locked_colour(
                locked, count, self.options.custom_hex
            )
        colours = model.generate(
            self.options.harmony,
            self.options.family,
            self.options.style,
            seed,
            count,
            locked=locked,
        )
        title = (
            f"{self.options.harmony} / {self.options.family} / "
            f"{self.options.style} / seed {seed}"
        )
        if locked:
            title += f" / {len(locked)} locked"
        action = self.options.generate_action
        if action == "apply":
            report = model.apply_colours(
                colours,
                self.options.generate_method,
                self.options.generate_target,
                self.options.generate_linked,
            )
        elif action == "draw":
            model.draw_strip(colours, title)
            report = ui_model.Report(
                f"Drew {len(colours)} swatches on the canvas ({title}).",
                len(colours),
                colours=colours,
            )
        else:
            report = model.save_generated_palette(
                self.options.generate_name,
                colours,
                self.options.harmony,
                self.options.family,
                self.options.style,
                seed,
                count,
                self.options.replace_generated,
                locked=locked,
            )
        if self.options.random_seed:
            report.message += f" Seed: {seed}."
        if count != int(self.options.count):
            report.message += f" Count raised to {count} to fit the custom colour."
        return report

    def _recent_items(self, model):
        if self.options.recent_source == "document":
            items = model.document_colour_items()
            if not items:
                raise ValueError("This document has no colours to show.")
            return items
        items = model.recent_items()
        if not items:
            raise ValueError(
                "There are no recent colours yet. Apply or save a palette first."
            )
        return items

    def do_recent(self, model):
        items = self._recent_items(model)
        numbers = recent.parse_indices(self.options.recent_which, len(items))
        selected = [items[number - 1].colour for number in numbers]
        action = self.options.recent_action
        if action == "pull":
            palette = (self.options.recent_palette or "").strip() or model.last_palette()
            if not palette:
                raise ValueError(
                    "Choose a palette to pull into: type its name, or pick a .gpl file."
                )
            return model.pull_recents(
                palette,
                numbers,
                self.options.recent_harmonise,
                self.options.recent_harmony,
                self.options.recent_source,
            )
        if action == "apply":
            return model.apply_colours(
                selected,
                self.options.recent_method,
                self.options.recent_target,
                self.options.recent_linked,
            )
        if action == "draw":
            model.draw_strip(selected, "Recent colours")
            return ui_model.Report(
                f"Drew {len(selected)} recent colours on the canvas.",
                len(selected),
                colours=selected,
            )
        return model.save_palette(
            self.options.recent_name,
            selected,
            {"source": "recent", "from": self.options.recent_source, "count": len(selected)},
            self.options.replace_recent,
        )


if __name__ == "__main__":
    SwatchKitExtension().run()
