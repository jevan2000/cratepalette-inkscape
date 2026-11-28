#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The four swatch-application presets, as separate menu items.

Each ``.inx`` points at one of the small entry scripts beside this file; they
all import the classes here so the behaviour stays in one place.
"""

from __future__ import annotations

import inkex

from swatch_core import apply as swatch_apply
from swatch_core import document, palettes, ui_model


def _model(svg):
    return ui_model.SwatchKitModel(svg)


def _palette_name(options, model) -> str:
    name = str(getattr(options, "palette", "") or "").strip() or model.last_palette()
    if not name:
        raise ValueError("Choose a palette: type its name, or pick a .gpl file.")
    return name


class SequentialExtension(inkex.EffectExtension):
    """Palette colours onto the selected objects in order, cycling if needed."""

    def add_arguments(self, parser):
        parser.add_argument("--palette", default="")
        parser.add_argument("--target", default="fill", choices=["fill", "stroke"])
        parser.add_argument("--linked", type=inkex.Boolean, default=False)

    def effect(self):
        model = _model(self.svg)
        try:
            report = model.apply_palette(
                _palette_name(self.options, model),
                "sequential",
                self.options.target,
                self.options.linked,
            )
        except (ValueError, palettes.PaletteError) as error:
            raise inkex.AbortExtension(str(error)) from error
        self.msg(report.message + "\n")


class SwapExtension(inkex.EffectExtension):
    """Swap each selected object's fill and stroke paint."""

    def effect(self):
        try:
            elements = document.selection_targets(self.svg)
            changed = swatch_apply.swap_fill_stroke(self.svg, elements)
        except (ValueError, palettes.PaletteError) as error:
            raise inkex.AbortExtension(str(error)) from error
        self.msg(f"Swapped fills and strokes on {changed} objects.\n")


class LightnessExtension(inkex.EffectExtension):
    """Pair the objects and the palette by perceived lightness."""

    def add_arguments(self, parser):
        parser.add_argument("--palette", default="")
        parser.add_argument("--target", default="fill", choices=["fill", "stroke"])
        parser.add_argument("--linked", type=inkex.Boolean, default=False)

    def effect(self):
        model = _model(self.svg)
        try:
            report = model.apply_palette(
                _palette_name(self.options, model),
                "lightness",
                self.options.target,
                self.options.linked,
            )
        except (ValueError, palettes.PaletteError) as error:
            raise inkex.AbortExtension(str(error)) from error
        self.msg(report.message + "\n")


class ReplaceExtension(inkex.EffectExtension):
    """Replace one colour everywhere, gradient stops included."""

    def add_arguments(self, parser):
        parser.add_argument(
            "--from_color", type=inkex.Color, default=inkex.Color("black")
        )
        parser.add_argument("--to_color", type=inkex.Color, default=inkex.Color("red"))
        parser.add_argument("--ignore_opacity", type=inkex.Boolean, default=True)
        parser.add_argument("--include_gradients", type=inkex.Boolean, default=True)

    def effect(self):
        model = _model(self.svg)
        try:
            report = model.replace_colour(
                self.options.from_color,
                self.options.to_color,
                self.options.ignore_opacity,
                self.options.include_gradients,
            )
        except (ValueError, palettes.PaletteError) as error:
            raise inkex.AbortExtension(str(error)) from error
        self.msg(report.message + "\n")
