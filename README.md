# Swatch Kit for Inkscape

**Save, generate and reapply colour palettes without leaving Inkscape.** Swatch
Kit reads the colours already in your document, writes them as GIMP `.gpl`
palettes (so they appear in Inkscape's own swatch bar), generates harmonies with
CrateNode's tested palette logic, and applies palettes back to objects with four
presets.

![The live Generate tab with locked swatches and a custom hex](screenshots/live-generate.png)

There are **two front-ends**, sharing one core:

| Front-end | Menu item | What it is |
|---|---|---|
| Standard dialog | **Extensions → Crate → Swatch Kit** | Three-tab `.inx` form. The safe baseline. |
| Live window | **Extensions → Crate → Swatch Kit (live window)** | A real GTK window with clickable swatches, a Generate button and previews. Experimental; try both and pick your favourite. |

The four presets are separate menu items under **Extensions → Crate**:
**Apply Palette Sequentially**, **Swap Fills and Strokes**, **Recolour by
Lightness**, and **Replace One Colour**.

![License](https://img.shields.io/badge/license-GPL--3.0-blue)
![Inkscape](https://img.shields.io/badge/Inkscape-1.4%2B-black)
![Python](https://img.shields.io/badge/Python-3.12-3776AB)

---

## Install

```powershell
cd M:\creative-workspace\swatch-kit
.\install.ps1
```

The script copies the extension into `M:\Inkscape\share\inkscape\extensions`
(or `C:\Program Files\Inkscape\...` if that is where Inkscape lives). It never
edits a shipped `.inx`. **Restart Inkscape** afterwards; there is no hot reload.

If Inkscape is somewhere else:

```powershell
.\install.ps1 -InkscapeRoot "D:\Apps\Inkscape"
```

## Screenshots

### Live window

The **Generate** tab, with two locked swatches and a custom hex driving the base:

![The live Generate tab](screenshots/live-generate.png)

The **Swatches** tab, showing a saved palette and the linked-document-swatch load options:

![The live Swatches tab](screenshots/live-swatches.png)

The **Recent** tab, with Swatch Kit's own list and the harmonise before/after preview:

![The live Recent tab](screenshots/live-recent.png)

These are rendered from the actual GTK widgets, not mockups.

### Standard dialog

The real standard dialog is drawn inside Inkscape's own process. These are
**layout renders from `swatch_kit.inx`** — the same tabs, labels, fields,
defaults and order — not screenshots of the running dialog.

![The standard Swatches tab](screenshots/standard-swatches.png)

![The standard Generate tab](screenshots/standard-generate.png)

![The standard Recent tab](screenshots/standard-recent.png)

### Preset dialogs

The four preset dialogs, rendered from their `.inx` manifests:

![The four preset dialogs](screenshots/preset-dialogs.png)

### Inkscape integration

The demo document after **Load** with linked document swatches. Editing a
document swatch in Inkscape updates every square that uses it:

![The demo document with linked document swatches](screenshots/linked-swatches.png)

Regenerate the live-window images with `tools/capture_readme.py`, the standard
and preset layouts with `tools/capture_manifests.py`, and the linked example
with `tools/make_examples.py`.

## The standard dialog

**Extensions → Crate → Swatch Kit** opens three tabs.

### Swatches

- **Save the selection** or **save the whole document** as a named palette.
  Colours are counted, deduplicated by rounded RGB, ordered by use count then
  hue, and named with their CSS name where one exists.
- **Load a palette** onto the selected objects, either sequentially or by
  lightness. Loading creates **linked document swatches** by default, so the
  Swatches dialog shows the palette and editing a swatch updates every object
  that uses it.
- Palettes are written as GIMP `.gpl` files in
  `%APPDATA%\inkscape\palettes` (the folder Inkscape reads at startup). A
  sidecar JSON in `%APPDATA%\inkscape\swatch_kit\palettes` carries the metadata
  the `.gpl` cannot: harmony, family, style, seed and date.
- Shipped palette names are refused. A user palette with the same name is only
  replaced when you tick **Replace an existing palette**.

> **Restart Inkscape** to see a newly saved palette in the bottom swatch bar.
> The Swatches dialog can load the `.gpl` file immediately without a restart.

### Generate

- Harmony (8), colour family (13) and style (8), the same vocabulary as
  CrateNode's Palette Generator.
- Seed and colour count (3–10). The same seed and options always give the same
  palette. Tick **Use a new random seed each time** to get a fresh set; the seed
  is reported so you can reproduce it.
- Apply the set to the selection (sequentially or by lightness), save it as a
  palette, or **draw a labelled swatch strip on the canvas**. A standard `.inx`
  dialog cannot show live swatches; the strip is the honest equivalent.

#### Locks

- **Live window:** every generated swatch has a **Lock** checkbox. Locked
  swatches keep their exact colour when you press Generate; the first locked
  swatch supplies the harmony's base hue. A custom hex entry with **Add as
  locked** puts a colour in the first unlocked slot (or appends when the count is
  below 10); **Unlock all** clears the locks.
- **Standard dialog:** **Locked colours** (hex, comma-separated), **Locked
  slots** (e.g. `1,3`) and **Add this hex as a locked colour** do the same.
- A locked colour overrides the family's hue, but the family still shapes the
  generated colours' saturation and lightness.
- With no locks, generation is unchanged, so the CrateNode parity still holds.

### Recent

Inkscape 1.4 does **not** record recently used colours. Its palette bar has
pinned colours, document swatches and the per-document "Auto" palette, but no
recents store. Swatch Kit therefore shows two honest sources:

- **Colours Swatch Kit applied or saved** — the extension's own list, capped by
  one constant (`RECENT_LIMIT = 10`).
- **Colours in this document** — read live from the current document, the same
  data as Inkscape's Auto palette.

Pick colours by number (`all`, `1,3,5`, `2-4`), then pull them into an existing
palette (duplicates are skipped and counted), apply them, draw them, or save
them as a new palette. An optional **harmonise** pass snaps the pulled colours
onto the nearest hue in a chosen harmony, reports `before → after`, and is off by
default.

## The live window

**Extensions → Crate → Swatch Kit (live window)** opens a separate GTK window:

- dynamic palette list, clickable swatches, hex copy to the clipboard;
- a real **Generate** button that refreshes the swatches in place;
- recent multi-select with checkboxes and a before/after harmonise preview;
- the same save/load/apply/pull actions as the standard dialog;
- an **On top** toggle and remembered size/position, so it behaves like a
  palette utility window;
- it opens directly, without Inkscape's extra parameter dialog.

The window is live; **Inkscape's canvas updates when the window closes**, because
an extension runs in its own process and cannot repaint the canvas. The window
is experimental: the standard dialog is the safe version. Neither is deleted
until you decide which you prefer.

**Not dockable.** Inkscape's dock is an in-process C++/GDL container; a Python
extension cannot register a panel there. The truly dockable part is Inkscape's
own **Swatches** dialog, which reads the saved `.gpl` palettes. The live window is
the closest companion: a floating utility with an on-top toggle. A real dock tab
would require a custom Inkscape build.

## The four presets

1. **Apply Palette Sequentially** — palette colours onto the selected objects in
   document order, cycling if there are more objects than colours.
2. **Swap Fills and Strokes** — swap the paint on each selected object, keeping
   the colours themselves.
3. **Recolour by Lightness** — sort objects and palette by CIE L\*, then pair
   them, so a light-to-dark ramp lands in order whatever the original colours
   were.
4. **Replace One Colour** — replace one colour everywhere in the document,
   including gradient stops. This does not need a selection.

## Examples

![Four generated palettes](screenshots/palette-examples.png)

| Palette | Options | Colours |
|---|---|---|
| [Teal Triadic](examples/teal-triadic.gpl) | seed 42 · triadic · teal · vivid | `#4fe9e0` `#c40ac7` `#e9f509` `#0c919c` `#f16fed` |
| [Pastel Analogous](examples/pastel-analogous.gpl) | seed 3 · analogous · any · pastel | `#d7f2a8` `#f1edb8` `#8cf181` `#eaeecb` `#8ddd74` |
| [Locked Blue](examples/locked-blue.gpl) | seed 5 · triadic · any · vivid · lock 1 `#1f6feb` | `#1f6feb` `#fc2f7a` `#acf56b` `#0e6adf` `#971546` |
| [Jewel Complementary](examples/jewel-complementary.gpl) | seed 9 · complementary · warm · jewel | `#8e3d1e` `#0b7eb5` `#5c2313` `#0e3a41` `#d2480b` |

The `.gpl` files are in [`examples/`](examples/README.md). The gallery is rendered
by Inkscape from the extension's own `draw_strip`; `tools/make_examples.py`
regenerates it. The Locked Blue row shows the lock feature: slot 1 stays
`#1f6feb` and the other four are generated around it.

## Under the hood

- `swatch_core/lab.py` — pure-Python sRGB ↔ CIELAB (D65), WCAG contrast, hex and
  colour parsing. No numpy.
- `swatch_core/generate.py` — CrateNode's harmonies, families, styles and
  rejection sampling, ported with the same names. The port is **bit-for-bit
  identical**: `tools/parity_cratenode.py` compares 2,688 palettes and reports
  2,688/2,688 exact matches.
- `swatch_core/palettes.py` — `.gpl` read/write, atomic writes, sidecar JSON,
  slugify, dedupe, shipped-name protection.
- `swatch_core/document.py` — read document colours, create linked document
  swatches, draw preview strips.
- `swatch_core/apply.py` — the four presets.
- `swatch_core/recent.py` — the own recent list, pull and harmonise.
- `swatch_core/ui_model.py` — one action API both front-ends call.
- `swatch_kit.py` / `swatch_kit.inx` — the standard dialog.
- `swatch_kit_gui.py` / `swatch_gui.py` — the live window.
- `swatch_apply.py` + four `.inx`/entry scripts — the presets.

### A deliberate CrateNode change

CrateNode's harmony path used HSL lightness only, so a "dark" yellow could come
out at L\* 77. Swatch Kit applies `STYLE_BRIGHTNESS` after generating a harmony,
and the same clamp was added to
`cratenode-comfy/cratenode_comfy/{randcolor,palettegen}.py` with tests, so the
two projects stay comparable.

## Tests

```powershell
$env:PYTHONPATH = "M:\InkScape\share\inkscape\extensions"
M:\InkScape\bin\python.exe -m unittest discover -s M:\creative-workspace\swatch-kit -p "test_*.py" -v
```

The **74-test** suite covers Lab values and round-trips, harmony geometry, style
bounds (including the dark-yellow regression), determinism with a fixed expected
palette, per-slot locks and custom-hex placement, `.gpl` round-trips and
malformed files, dedupe and shipped-name refusal, linked swatches, the
sequential/lightness/swap/replace presets, recent ordering and pull, both
front-ends' manifests, and real extension runs through `inkex.tester`.

## Known limits

- A written `.gpl` appears in the bottom swatch bar only after an Inkscape
  restart. The save message says so.
- A standard `.inx` dialog cannot show live swatches, a live Generate button or
  a dynamic palette dropdown. The live window exists for that.
- The live window cannot repaint the canvas until it closes, and it cannot be
  docked into Inkscape's dock; Inkscape's extension API has no panel support.
  The built-in Swatches dialog is the dockable palette display.
- Inkscape 1.4 has no recent-colour store; the Recent tab says exactly what it
  is showing.
- Document swatches are ordinary SVG, so they survive save/reopen. The
  round-trip is checked once in the GUI; the sample file is
  `sample/swatch-demo.svg`.

## Licence

GPL-3.0. See `LICENSE`.
