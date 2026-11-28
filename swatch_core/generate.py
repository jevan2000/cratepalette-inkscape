"""Palette generation: CrateNode's harmonies, families and styles, in pure Python.

Ported from ``cratenode-comfy/cratenode_comfy/palettegen.py`` and
``randcolor.py`` with the names kept identical so the two projects can be
compared.  The only deliberate changes are:

* ``count`` is a parameter (3-10 in the UI) instead of the fixed ``COUNT``;
  a harmony's five hue offsets are cycled when ``count`` is not five.
* ``STYLE_BRIGHTNESS`` is applied to harmony palettes as well as random ones.
  CrateNode's original harmony path used HSL lightness only, so a "dark"
  yellow could come out at L* 77.  The same clamp was added to CrateNode.
"""

from __future__ import annotations

import colorsys
import random

from . import lab

COUNT = 5
MIN_COUNT = 3
MAX_COUNT = 10

# hue offsets (degrees) from the base hue, one per colour
HARMONIES = {
    "random": None,
    "analogous": (0, -30, 30, -15, 15),
    "complementary": (0, 180, 0, 180, 0),
    "split complementary": (0, 150, 210, 0, 180),
    "triadic": (0, 120, 240, 0, 120),
    "tetradic": (0, 90, 180, 270, 0),
    "monochromatic": (0, 0, 0, 0, 0),
    "warm and cool": (0, 180, 30, 210, 0),
}

# hue ranges in degrees (start, end), going round the wheel; None = any hue
FAMILIES = {
    "any": None,
    "red": (345, 15),
    "orange": (15, 40),
    "yellow": (42, 64),
    "green": (75, 155),
    "teal": (160, 195),
    "blue": (195, 240),
    "purple": (250, 290),
    "pink": (290, 345),
    "warm": (330, 65),
    "cool": (160, 290),
    "brown": (15, 45),
    "earth": (20, 100),
    "neutral": None,
}
# (saturation range, lightness range) in HSL, 0..1
STYLES = {
    "any": ((0.15, 1.0), (0.15, 0.88)),
    "vivid": ((0.75, 1.0), (0.42, 0.6)),
    "pastel": ((0.45, 0.85), (0.78, 0.9)),
    "muted": ((0.12, 0.38), (0.32, 0.66)),
    "dark": ((0.45, 0.9), (0.1, 0.28)),
    "light": ((0.3, 0.7), (0.72, 0.9)),
    "neon": ((0.95, 1.0), (0.5, 0.6)),
    "jewel": ((0.6, 0.9), (0.24, 0.4)),
}
# styles that also limit perceived brightness (CIE L*), since HSL lightness alone lets a
# "dark" yellow look bright; combined with the user's range where the two overlap
STYLE_BRIGHTNESS = {
    "dark": (8.0, 34.0),
    "pastel": (78.0, 93.0),
    "light": (72.0, 92.0),
    "jewel": (22.0, 50.0),
}
# families that also set saturation / lightness, whatever the style says
_FAMILY_SL = {
    "brown": ((0.3, 0.65), (0.15, 0.42)),
    "earth": ((0.18, 0.5), (0.2, 0.55)),
    "neutral": ((0.0, 0.08), (0.05, 0.95)),
}


def lightness(rgb) -> float:
    """Perceived brightness, CIE L* (0 = black, 100 = white)."""
    return lab.lightness(rgb)


def _lab(rgb) -> tuple[float, float, float]:
    return lab.srgb_to_lab(rgb)


def _hue(rng: random.Random, family: str) -> float:
    span = FAMILIES.get(family)
    if span is None:
        return rng.uniform(0, 360)
    a, b = span
    width = (b - a) % 360 or 360
    return (a + rng.uniform(0, width)) % 360


def _ranges(family: str, style: str):
    s, l = STYLES[style]
    if family in _FAMILY_SL:
        fs, fl = _FAMILY_SL[family]
        # keep the family's own range, narrowed by the style where they overlap
        s = (max(s[0], fs[0]), min(s[1], fs[1])) if max(s[0], fs[0]) <= min(s[1], fs[1]) else fs
        l = (max(l[0], fl[0]), min(l[1], fl[1])) if max(l[0], fl[0]) <= min(l[1], fl[1]) else fl
    return s, l


def _candidate(rng: random.Random, family: str, style: str):
    (s0, s1), (l0, l1) = _ranges(family, style)
    h = _hue(rng, family)
    r, g, b = colorsys.hls_to_rgb(h / 360, rng.uniform(l0, l1), rng.uniform(s0, s1))
    return (r, g, b, 1.0)


def _fit_brightness(c, lo: float, hi: float, rng: random.Random, lrange=(0.0, 1.0)):
    """The same hue and saturation with HSL lightness moved towards a random L* in lo..hi,
    without leaving the style's lightness range (so a pastel stays a pastel)."""
    h, l, s = colorsys.rgb_to_hls(*c[:3])
    target = rng.uniform(lo, hi)
    a, b = lrange
    for _ in range(30):  # L* rises with HSL lightness: bisect
        m = (a + b) / 2
        if lightness(colorsys.hls_to_rgb(h, m, s)) < target:
            a = m
        else:
            b = m
    r, g, bb = colorsys.hls_to_rgb(h, (a + b) / 2, s)
    return (r, g, bb, 1.0)


def clamp_brightness(c, lo: float, hi: float, lrange=(0.0, 1.0)):
    """The same hue and saturation, with HSL lightness moved to the nearest edge of
    the perceived-brightness band lo..hi, without leaving ``lrange``.

    Deterministic (no randomness), so seeded palettes stay repeatable.  When the
    band cannot be reached inside ``lrange`` the closest edge is returned; that
    happens for the deliberately dark brown/earth families."""
    L = lightness(c)
    if lo <= L <= hi:
        return c
    h, l, s = colorsys.rgb_to_hls(*c[:3])
    target = lo if L < lo else hi
    a, b = lrange
    for _ in range(40):
        m = (a + b) / 2
        if lightness(colorsys.hls_to_rgb(h, m, s)) < target:
            a = m
        else:
            b = m
    r, g, bb = colorsys.hls_to_rgb(h, (a + b) / 2, s)
    return (r, g, bb, 1.0)


def _spread(rng: random.Random, lo: float, hi: float, n: int) -> list[float]:
    """n lightness values spread from lo to hi (with a little jitter), shuffled."""
    if n == 1:
        return [rng.uniform(lo, hi)]
    step = (hi - lo) / (n - 1)
    vals = [min(hi, max(lo, lo + i * step + rng.uniform(-0.25, 0.25) * step)) for i in range(n)]
    rng.shuffle(vals)
    return vals


def generate_random(seed: int, count: int = 1, family: str = "any", style: str = "any",
                    min_brightness: float = 0.0, max_brightness: float = 100.0,
                    against=None, min_contrast: float = 0.0,
                    min_difference: float = 12.0, avoid=None) -> tuple[list[tuple], list[str]]:
    """(colours, notes) for one seed: ``count`` colours meeting every limit it can.

    ``against`` is an RGBA background; ``min_contrast`` a WCAG ratio (0 = no check).
    ``min_difference`` keeps colours of a palette apart (CIE delta E); ``avoid`` is a
    list of colours the new ones should also stay away from (locked swatches). When the
    limits can't all be met, the closest colour found is used and a note says what was
    missed."""
    if family not in FAMILIES:
        raise ValueError(f"unknown colour family {family!r}; one of {', '.join(FAMILIES)}")
    if style not in STYLES:
        raise ValueError(f"unknown style {style!r}; one of {', '.join(STYLES)}")
    lo, hi = sorted((float(min_brightness), float(max_brightness)))
    if style in STYLE_BRIGHTNESS:
        s_lo, s_hi = STYLE_BRIGHTNESS[style]
        if max(lo, s_lo) <= min(hi, s_hi):  # otherwise the user's range wins
            lo, hi = max(lo, s_lo), min(hi, s_hi)
    rng = random.Random(int(seed))
    lrange = _ranges(family, style)[1]
    labs = [_lab(colour) for colour in (avoid or [])]
    out, notes = [], []
    for k in range(max(1, int(count))):
        best, best_cost = None, None
        for attempt in range(600):
            c = _candidate(rng, family, style)
            L = lightness(c)
            if not lo <= L <= hi and attempt % 3 == 0:
                c = _fit_brightness(c, lo, hi, rng, lrange)  # often the hue and saturation are right
                L = lightness(c)
            cost = max(0.0, lo - L) + max(0.0, L - hi)
            if against is not None and min_contrast > 0:
                cost += max(0.0, min_contrast - lab.contrast(c, against)) * 10
            current = _lab(c)
            near = min((_distance(current, x) for x in labs), default=1e9)
            cost += max(0.0, min_difference - near) * 0.5
            if best_cost is None or cost < best_cost:
                best, best_cost = c, cost
            if cost == 0:
                break
        out.append(best)
        labs.append(_lab(best))
        if best_cost:
            missed = []
            L = lightness(best)
            if not lo - 0.5 <= L <= hi + 0.5:
                missed.append(f"brightness {L:.0f} (wanted {lo:.0f}-{hi:.0f})")
            if against is not None and min_contrast > 0 and lab.contrast(best, against) < min_contrast:
                missed.append(f"contrast {lab.contrast(best, against):.2f}:1 (wanted {min_contrast:g}:1)")
            near = min((_distance(labs[-1], x) for x in labs[:-1]), default=1e9)
            if near < min_difference:
                missed.append("close to another colour")
            if missed:
                notes.append(f"colour {k + 1}: " + ", ".join(missed))
    return out, notes


def _distance(a, b) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def _normalise_locks(locked, count: int) -> dict[int, tuple]:
    """Map slot -> colour, dropping out-of-range slots."""
    if not locked:
        return {}
    items = locked.items() if isinstance(locked, dict) else locked
    out = {}
    for index, colour in items:
        try:
            index = int(index)
        except (TypeError, ValueError):
            continue
        if 0 <= index < count:
            out[index] = lab.parse_colour(colour)
    return out


def _generate_locked(seed: int, harmony: str, family: str, style: str, count: int,
                     locked: dict[int, tuple]) -> list[tuple]:
    """Generate around fixed slots.  The first locked slot sets the harmony base."""
    unlocked = [index for index in range(count) if index not in locked]
    if not unlocked:
        return [locked[index] for index in range(count)]
    if harmony == "random":
        generated, _ = generate_random(
            seed,
            len(unlocked),
            family,
            style,
            min_difference=18.0,
            avoid=[locked[index] for index in sorted(locked)],
        )
        out = [None] * count
        for index, colour in locked.items():
            out[index] = colour
        for index, colour in zip(unlocked, generated):
            out[index] = colour
        return out

    rng = random.Random(int(seed))
    base = lab.hue(locked[min(locked)])
    (s0, s1), (l0, l1) = _ranges(family, style)
    if l1 - l0 < 0.3:
        mid = (l0 + l1) / 2
        l0, l1 = max(0.06, mid - 0.18), min(0.94, mid + 0.18)
    if harmony == "monochromatic":
        l0, l1 = max(0.08, l0 - 0.1), min(0.94, l1 + 0.1)
    lights = _spread(rng, l0, l1, len(unlocked))
    offsets = HARMONIES[harmony]
    out = [None] * count
    for index, colour in locked.items():
        out[index] = colour
    for light, index in zip(lights, unlocked):
        hue = (base + offsets[index % len(offsets)] + rng.uniform(-6, 6)) % 360
        sat = rng.uniform(s0, s1)
        r, g, b = colorsys.hls_to_rgb(hue / 360, light, sat)
        out[index] = (r, g, b, 1.0)
    if style in STYLE_BRIGHTNESS:
        lo, hi = STYLE_BRIGHTNESS[style]
        for index in unlocked:
            out[index] = clamp_brightness(out[index], lo, hi, (l0, l1))
    return out


def generate(seed: int, harmony: str = "random", family: str = "any", style: str = "any",
             count: int = COUNT, locked=None) -> list[tuple]:
    """``count`` RGBA colours for one seed (5 by default, CrateNode's palette size).

    ``locked`` maps a slot index to a fixed colour.  Locked slots keep that exact
    colour; the first locked slot supplies the harmony's base hue, and the remaining
    slots are generated around it.  With no locks the output is exactly the CrateNode
    palette for the same seed and options."""
    if harmony not in HARMONIES:
        raise ValueError(f"unknown harmony {harmony!r}; one of {', '.join(HARMONIES)}")
    if family not in FAMILIES:
        raise ValueError(f"unknown colour family {family!r}; one of {', '.join(FAMILIES)}")
    if style not in STYLES:
        raise ValueError(f"unknown style {style!r}; one of {', '.join(STYLES)}")
    count = int(count)
    if count < 1:
        raise ValueError("a palette needs at least one colour")
    locks = _normalise_locks(locked, count)
    if locks:
        return _generate_locked(seed, harmony, family, style, count, locks)
    if harmony == "random":
        colours, _ = generate_random(seed, count, family, style, min_difference=18.0)
        return colours
    rng = random.Random(int(seed))
    base = _hue(rng, family)
    (s0, s1), (l0, l1) = _ranges(family, style)
    # a palette needs some range in lightness even for a narrow style (keep it in bounds)
    if l1 - l0 < 0.3:
        mid = (l0 + l1) / 2
        l0, l1 = max(0.06, mid - 0.18), min(0.94, mid + 0.18)
    if harmony == "monochromatic":
        l0, l1 = max(0.08, l0 - 0.1), min(0.94, l1 + 0.1)
    lights = _spread(rng, l0, l1, count)
    offsets = HARMONIES[harmony]
    out = []
    for i, light in enumerate(lights):
        hue = (base + offsets[i % len(offsets)] + rng.uniform(-6, 6)) % 360
        sat = rng.uniform(s0, s1)
        r, g, b = colorsys.hls_to_rgb(hue / 360, light, sat)
        out.append((r, g, b, 1.0))
    # HSL lightness alone lets a "dark" yellow look bright; harmonies need the same
    # perceived-brightness limit the random generator applies.
    if style in STYLE_BRIGHTNESS:
        lo, hi = STYLE_BRIGHTNESS[style]
        out = [clamp_brightness(c, lo, hi, (l0, l1)) for c in out]
    return out


def to_hex_list(colours) -> list[str]:
    return [lab.to_hex(c) for c in colours]


def describe(c, against=None) -> str:
    h, l, s = colorsys.rgb_to_hls(*c[:3])
    text = f"{lab.to_hex(c)}  hue {h * 360:.0f}, sat {s * 100:.0f}%, brightness {lightness(c):.0f}"
    if against is not None:
        ratio = lab.contrast(c, against)
        text += f", {ratio:.2f}:1 on {lab.to_hex(against)} ({lab.wcag_grade(ratio)})"
    return text
