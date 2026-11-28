"""Colour maths: sRGB <-> CIELAB (D65), perceived lightness, WCAG contrast.

Pure Python, no numpy.  The formulae are the same ones CrateNode-Comfy uses in
``cratenode_comfy/color.py`` so a palette generated here matches a palette
generated there for the same seed and options.

Colours are 3- or 4-tuples of floats in 0..1 (red, green, blue, alpha).  Alpha
is ignored by every function in this module.
"""

from __future__ import annotations

import colorsys
import math
import re

# D65 white point, as used by the sRGB specification.
_WHITE_X = 0.95047
_WHITE_Z = 1.08883

# sRGB -> XYZ (D65), row per output component.
_RGB_TO_XYZ = (
    (0.4124564, 0.3575761, 0.1804375),
    (0.2126729, 0.7151522, 0.0721750),
    (0.0193339, 0.1191920, 0.9503041),
)
# XYZ (D65) -> sRGB.
_XYZ_TO_RGB = (
    (3.2404542, -1.5371385, -0.4985314),
    (-0.9692660, 1.8760108, 0.0415560),
    (0.0556434, -0.2040259, 1.0572252),
)

_EPSILON = 216 / 24389
_KAPPA = 24389 / 27

_HEX = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_RGB = re.compile(
    r"^rgba?\(\s*([0-9.]+%?)\s*[, ]\s*([0-9.]+%?)\s*[, ]\s*([0-9.]+%?)"
    r"(?:\s*[,/]\s*([0-9.]+%?))?\s*\)$",
    re.IGNORECASE,
)

# A small built-in set so the module still works without inkex.  The full CSS
# list is read from Inkscape's colors.xml by the document layer.
_NAMED = {
    "black": (0.0, 0.0, 0.0),
    "white": (1.0, 1.0, 1.0),
    "red": (1.0, 0.0, 0.0),
    "lime": (0.0, 1.0, 0.0),
    "green": (0.0, 128 / 255, 0.0),
    "blue": (0.0, 0.0, 1.0),
    "yellow": (1.0, 1.0, 0.0),
    "cyan": (0.0, 1.0, 1.0),
    "aqua": (0.0, 1.0, 1.0),
    "magenta": (1.0, 0.0, 1.0),
    "fuchsia": (1.0, 0.0, 1.0),
    "gray": (128 / 255, 128 / 255, 128 / 255),
    "grey": (128 / 255, 128 / 255, 128 / 255),
    "silver": (192 / 255, 192 / 255, 192 / 255),
    "maroon": (128 / 255, 0.0, 0.0),
    "olive": (128 / 255, 128 / 255, 0.0),
    "navy": (0.0, 0.0, 128 / 255),
    "purple": (128 / 255, 0.0, 128 / 255),
    "teal": (0.0, 128 / 255, 128 / 255),
    "orange": (1.0, 165 / 255, 0.0),
}


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    """Keep ``value`` inside ``low..high``."""
    return max(low, min(high, float(value)))


def _srgb_to_linear(value: float) -> float:
    value = clamp(value)
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(value: float) -> float:
    value = clamp(value)
    return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def srgb_to_lab(rgb) -> tuple[float, float, float]:
    """CIELAB (D65) for an sRGB colour.  L* is 0 for black, 100 for white."""
    r, g, b = (_srgb_to_linear(v) for v in rgb[:3])
    x = _RGB_TO_XYZ[0][0] * r + _RGB_TO_XYZ[0][1] * g + _RGB_TO_XYZ[0][2] * b
    y = _RGB_TO_XYZ[1][0] * r + _RGB_TO_XYZ[1][1] * g + _RGB_TO_XYZ[1][2] * b
    z = _RGB_TO_XYZ[2][0] * r + _RGB_TO_XYZ[2][1] * g + _RGB_TO_XYZ[2][2] * b
    x /= _WHITE_X
    z /= _WHITE_Z

    def f(t: float) -> float:
        return t ** (1 / 3) if t > _EPSILON else (_KAPPA * t + 16) / 116

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def lab_to_srgb(lab) -> tuple[float, float, float]:
    """sRGB (0..1) for a CIELAB (D65) colour."""
    lightness, a, b = (float(v) for v in lab[:3])
    fy = (lightness + 16) / 116
    fx = fy + a / 500
    fz = fy - b / 200

    def f_inv(t: float) -> float:
        cube = t ** 3
        return cube if cube > _EPSILON else (116 * t - 16) / _KAPPA

    x = _WHITE_X * f_inv(fx)
    y = f_inv(fy)
    z = _WHITE_Z * f_inv(fz)
    linear = (
        _XYZ_TO_RGB[0][0] * x + _XYZ_TO_RGB[0][1] * y + _XYZ_TO_RGB[0][2] * z,
        _XYZ_TO_RGB[1][0] * x + _XYZ_TO_RGB[1][1] * y + _XYZ_TO_RGB[1][2] * z,
        _XYZ_TO_RGB[2][0] * x + _XYZ_TO_RGB[2][1] * y + _XYZ_TO_RGB[2][2] * z,
    )
    return tuple(_linear_to_srgb(v) for v in linear)


def lightness(rgb) -> float:
    """Perceived brightness, CIE L* (0 = black, 100 = white)."""
    return srgb_to_lab(rgb)[0]


def delta_e(a, b) -> float:
    """CIE76 colour difference (Euclidean distance in Lab)."""
    la, aa, ba = srgb_to_lab(a)
    lb, ab, bb = srgb_to_lab(b)
    return math.sqrt((la - lb) ** 2 + (aa - ab) ** 2 + (ba - bb) ** 2)


def luminance(rgb) -> float:
    """Relative luminance as defined by WCAG 2.x."""
    r, g, b = (_srgb_to_linear(v) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    """WCAG contrast ratio between two colours (1..21)."""
    la, lb = luminance(a), luminance(b)
    high, low = max(la, lb), min(la, lb)
    return (high + 0.05) / (low + 0.05)


def wcag_grade(ratio: float, large: bool = False) -> str:
    """WCAG grade for a contrast ratio: ``AAA``, ``AA`` or ``fail``."""
    if ratio >= (4.5 if large else 7.0):
        return "AAA"
    if ratio >= (3.0 if large else 4.5):
        return "AA"
    return "fail"


def to_hex(rgb, alpha: float | None = None) -> str:
    """``#rrggbb``, or ``#rrggbbaa`` when alpha is below 1."""
    channels = [int(round(clamp(float(v)) * 255)) for v in rgb[:3]]
    text = "#" + "".join(f"{v:02x}" for v in channels)
    if alpha is None and len(rgb) > 3:
        alpha = rgb[3]
    if alpha is not None and alpha < 0.999:
        text += f"{int(round(clamp(float(alpha)) * 255)):02x}"
    return text


def from_hex(text: str) -> tuple[float, float, float, float]:
    """Parse ``#rgb``, ``#rrggbb`` or ``#rrggbbaa`` into RGBA floats."""
    match = _HEX.match(str(text).strip())
    if not match:
        raise ValueError(
            f"'{text}' is not a hex colour. Use a value like #3366cc."
        )
    value = match.group(1)
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    r, g, b = (int(value[i : i + 2], 16) / 255 for i in (0, 2, 4))
    a = int(value[6:8], 16) / 255 if len(value) == 8 else 1.0
    return r, g, b, a


def _component(text: str) -> float:
    text = text.strip()
    if text.endswith("%"):
        return clamp(float(text[:-1]) / 100)
    return clamp(float(text) / 255)


def parse_colour(value) -> tuple[float, float, float, float]:
    """Parse a colour from a tuple, hex string, ``rgb()`` or a CSS name.

    Raises ``ValueError`` with an English message when the value is not a
    colour, so callers can show it without a traceback.
    """
    if isinstance(value, (tuple, list)):
        numbers = [float(v) for v in value]
        if len(numbers) < 3:
            raise ValueError("A colour needs red, green and blue values.")
        if any(v > 1 for v in numbers[:3]):
            numbers = [v / 255 for v in numbers]
        return (
            clamp(numbers[0]),
            clamp(numbers[1]),
            clamp(numbers[2]),
            clamp(numbers[3]) if len(numbers) > 3 else 1.0,
        )

    text = str(value).strip()
    if not text:
        raise ValueError("A colour cannot be empty.")

    match = _HEX.match(text)
    if match:
        return from_hex(text)

    match = _RGB.match(text)
    if match:
        r, g, b = (_component(part) for part in match.groups()[:3])
        alpha_text = match.group(4)
        alpha = _component(alpha_text) if alpha_text else 1.0
        return r, g, b, alpha

    named = _NAMED.get(text.lower())
    if named:
        return named[0], named[1], named[2], 1.0

    # Let inkex resolve the full CSS colour list when it is available.
    try:
        from inkex import Color as _InkColor  # type: ignore

        colour = _InkColor(text)
        r, g, b = colour.to_rgb()
        return clamp(r / 255), clamp(g / 255), clamp(b / 255), 1.0
    except Exception:
        pass

    raise ValueError(
        f"'{text}' is not a colour. Use a hex value like #3366cc or a CSS colour name."
    )


def round_rgb(rgb) -> tuple[int, int, int]:
    """The 0..255 integers used to compare and deduplicate colours."""
    return tuple(int(round(clamp(float(v)) * 255)) for v in rgb[:3])


def hue(rgb) -> float:
    """Hue in degrees (0..360); greys return 0."""
    return colorsys.rgb_to_hls(*[clamp(float(v)) for v in rgb[:3]])[0] * 360


def hsl(rgb) -> tuple[float, float, float]:
    """(hue degrees, lightness 0..1, saturation 0..1) for a colour."""
    h, l, s = colorsys.rgb_to_hls(*[clamp(float(v)) for v in rgb[:3]])
    return h * 360, l, s


def from_hsl(h: float, l: float, s: float) -> tuple[float, float, float, float]:
    """RGBA floats from hue degrees, lightness and saturation."""
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360, clamp(l), clamp(s))
    return r, g, b, 1.0


def blend(a, b, amount: float) -> tuple[float, float, float, float]:
    """Linear blend from ``a`` to ``b``; ``amount`` 0 keeps ``a``, 1 gives ``b``."""
    amount = clamp(amount)
    return tuple(
        clamp(float(a[i]) * (1 - amount) + float(b[i]) * amount)
        for i in range(3)
    ) + (1.0,)


def sort_by_lightness(colours) -> list:
    """A new list, darkest first."""
    return sorted(colours, key=lightness)
