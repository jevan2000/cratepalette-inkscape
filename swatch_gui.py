"""The live GTK window front-end for Swatch Kit.

This is the experimental companion to the standard ``.inx`` dialog.  It runs in
the extension process: the window is live (swatch grids, a real Generate button,
before/after previews), and the document is updated when the window closes.
Inkscape's canvas cannot be repainted from a separate extension process, so the
canvas catches up at that point.
"""

from __future__ import annotations

import random

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from swatch_core import generate, lab, palettes, recent, ui_model  # noqa: E402


def _label(text, **kwargs):
    label = Gtk.Label(label=text, xalign=0)
    label.set_line_wrap(True)
    for key, value in kwargs.items():
        getattr(label, f"set_{key}")(value)
    return label


def _combo(options, active=None):
    """``options`` is [(value, label)] or a list of values."""
    combo = Gtk.ComboBoxText()
    for option in options:
        if isinstance(option, (tuple, list)):
            combo.append(str(option[0]), str(option[1]))
        else:
            combo.append(str(option), str(option))
    if active is not None:
        combo.set_active_id(str(active))
    elif options:
        first = options[0]
        combo.set_active_id(str(first[0] if isinstance(first, (tuple, list)) else first))
    return combo


def _title(text):
    label = Gtk.Label(label=text, xalign=0)
    label.get_style_context().add_class("title")
    return label


def _swatch_grid():
    grid = Gtk.FlowBox()
    grid.set_selection_mode(Gtk.SelectionMode.NONE)
    grid.set_max_children_per_line(8)
    grid.set_row_spacing(6)
    grid.set_column_spacing(6)
    grid.set_margin_start(2)
    grid.set_margin_end(2)
    return grid


def _clear(container):
    for child in container.get_children():
        container.remove(child)


def _ink_for(colour):
    white = (1.0, 1.0, 1.0, 1.0)
    black = (0.0, 0.0, 0.0, 1.0)
    return "#ffffff" if lab.contrast(colour, white) >= lab.contrast(colour, black) else "#000000"


class SwatchKitWindow:
    """The whole live window.  One instance per extension run."""

    def __init__(self, model: ui_model.SwatchKitModel):
        self.model = model
        self.locked = {}
        self.generated = []
        self.closed = False
        self.window = Gtk.Window(title="Swatch Kit")
        self.window.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.window.set_skip_taskbar_hint(False)
        self.window.set_resizable(True)
        self.window.set_decorated(True)

        saved = dict(self.model.state.get("window", {}) or {})
        try:
            width = max(640, int(saved.get("width") or 1040))
            height = max(480, int(saved.get("height") or 720))
        except (TypeError, ValueError):
            width, height = 1040, 720
        self.window.set_default_size(width, height)
        try:
            if saved.get("x") is not None and saved.get("y") is not None:
                self.window.move(int(saved["x"]), int(saved["y"]))
        except (TypeError, ValueError):
            pass
        self.keep_above = bool(saved.get("keep_above", True))
        self.window.set_keep_above(self.keep_above)
        self._last_position = None
        try:
            if saved.get("x") is not None and saved.get("y") is not None:
                self._last_position = (int(saved["x"]), int(saved["y"]))
                self.window.move(*self._last_position)
        except (TypeError, ValueError):
            pass
        self.window.connect("configure-event", self._on_configure)
        self.window.connect("destroy", self._on_destroy)

        header = Gtk.HeaderBar()
        header.set_title("Swatch Kit")
        header.set_subtitle("Changes apply to the document when this window closes")
        self.on_top = Gtk.CheckButton(label="On top")
        self.on_top.set_active(self.keep_above)
        self.on_top.set_tooltip_text("Keep this palette window above Inkscape")
        self.on_top.connect("toggled", self._on_top_toggled)
        header.pack_start(self.on_top)
        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda *_: self.window.destroy())
        header.pack_end(close)
        self.window.set_titlebar(header)

        self.notebook = Gtk.Notebook()
        self.notebook.append_page(self._swatches_page(), Gtk.Label(label="Swatches"))
        self.notebook.append_page(self._generate_page(), Gtk.Label(label="Generate"))
        self.notebook.append_page(self._recent_page(), Gtk.Label(label="Recent"))

        self.status = _label("Ready. Click a swatch to copy its hex.")
        self.status.set_margin_start(12)
        self.status.set_margin_end(12)
        self.status.set_margin_bottom(8)
        self.status.set_margin_top(6)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.pack_start(self.notebook, True, True, 0)
        outer.pack_end(self.status, False, False, 0)
        self.window.add(outer)

        self.refresh_palettes()
        self.generate()
        self.refresh_recent()

    # -- lifecycle --------------------------------------------------------- #

    def run(self):
        self.window.show_all()
        self.window.set_keep_above(self.keep_above)
        self.window.present()
        Gtk.main()

    def _on_destroy(self, *_):
        self.closed = True
        self._save_window_state()
        if Gtk.main_level() > 0:
            Gtk.main_quit()

    def _on_top_toggled(self, button):
        self.keep_above = bool(button.get_active())
        self.window.set_keep_above(self.keep_above)
        self._save_window_state()

    def _on_configure(self, _widget, event):
        self._last_position = (int(event.x), int(event.y))
        return False

    def _save_window_state(self):
        """Remember size, position and the on-top choice for next time."""
        default_width, default_height = self.window.get_default_size()
        try:
            width, height = self.window.get_size()
        except Exception:
            width, height = 0, 0
        data = dict(self.model.state.get("window", {}) or {})
        data["width"] = int(width or default_width or 1040)
        data["height"] = int(height or default_height or 720)
        data["keep_above"] = bool(self.keep_above)
        if self._last_position is not None:
            data["x"], data["y"] = self._last_position
        elif self.window.get_realized():
            try:
                x, y = self.window.get_position()
                data["x"] = int(x)
                data["y"] = int(y)
            except Exception:
                pass
        self.model.state.set("window", data)

    def set_status(self, message: str, error: bool = False):
        text = GLib.markup_escape_text(str(message))
        if error:
            text = f"<span foreground='#b00020'>{text}</span>"
        self.status.set_markup(text)

    def copy_hex(self, text: str):
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, -1)
        clipboard.store()
        self.set_status(f"Copied {text} to the clipboard.")

    def _run(self, action):
        try:
            result = action()
        except Exception as error:  # noqa: BLE001 - show the message, never a traceback
            self.set_status(str(error), True)
            return None
        if isinstance(result, ui_model.Report):
            self.set_status(result.message)
        elif result:
            self.set_status(str(result))
        self.refresh_palettes()
        self.refresh_recent()
        return result

    # -- swatch widgets ---------------------------------------------------- #

    def _swatch_button(self, colour, name="", on_click=None, locked=False):
        hex_text = lab.to_hex(colour)
        label = f"{name}\n{hex_text}" if name else hex_text
        button = Gtk.Button(label=label)
        button.set_size_request(116, 74)
        tip = f"{name + ' — ' if name else ''}{hex_text} (click to copy)"
        if locked:
            tip += " — locked"
        button.set_tooltip_text(tip)
        border = "3px solid #111" if locked else "1px solid #444"
        provider = Gtk.CssProvider()
        provider.load_from_data(
            (
                "button { background-image: none; background-color: %s; color: %s; "
                "font-weight: bold; border: %s; }"
                % (hex_text, _ink_for(colour), border)
            ).encode("utf-8")
        )
        button.get_style_context().add_provider(
            provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        button.connect("clicked", lambda *_: (on_click or self.copy_hex)(hex_text))
        return button

    def _add_swatch(self, grid, colour, name="", on_click=None):
        child = Gtk.FlowBoxChild()
        child.add(self._swatch_button(colour, name, on_click))
        grid.add(child)

    def _fill_grid(self, grid, colours, names=None, on_click=None):
        _clear(grid)
        for index, colour in enumerate(colours):
            name = names[index] if names and index < len(names) else ""
            self._add_swatch(grid, colour, name, on_click)
        grid.show_all()

    def _add_generate_swatch(self, grid, index, colour):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.pack_start(
            self._swatch_button(
                colour, f"Colour {index + 1}", locked=index in self.locked
            ),
            False,
            False,
            0,
        )
        lock = Gtk.CheckButton(label="Lock")
        lock.set_active(index in self.locked)
        lock.set_tooltip_text("Keep this colour when you generate again")
        lock.connect("toggled", self._on_lock_toggled, index)
        box.pack_start(lock, False, False, 0)
        child = Gtk.FlowBoxChild()
        child.add(box)
        grid.add(child)

    def _fill_generate_grid(self):
        if self.closed:
            return False
        _clear(self.generate_grid)
        for index, colour in enumerate(self.generated):
            self._add_generate_swatch(self.generate_grid, index, colour)
        self.generate_grid.show_all()
        return False

    def _on_lock_toggled(self, button, index):
        if button.get_active():
            if 0 <= index < len(self.generated):
                self.locked[index] = self.generated[index]
                self.set_status(
                    f"Locked swatch {index + 1} ({lab.to_hex(self.generated[index])})."
                )
        else:
            self.locked.pop(index, None)
            self.set_status(f"Unlocked swatch {index + 1}.")
        GLib.idle_add(self._fill_generate_grid)

    # -- Swatches page ----------------------------------------------------- #

    def _swatches_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.set_margin_start(12)
        page.set_margin_end(12)
        page.set_margin_top(10)
        page.set_margin_bottom(10)

        page.pack_start(_title("Saved palettes"), False, False, 0)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.palette_combo = Gtk.ComboBoxText()
        self.palette_combo.connect("changed", lambda *_: self.show_palette())
        row.pack_start(self.palette_combo, True, True, 0)
        reload_button = Gtk.Button(label="Reload list")
        reload_button.connect("clicked", lambda *_: self.refresh_palettes())
        row.pack_start(reload_button, False, False, 0)
        page.pack_start(row, False, False, 0)

        self.palette_grid = _swatch_grid()
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(230)
        scroller.add(self.palette_grid)
        page.pack_start(scroller, True, True, 0)

        controls = Gtk.Grid(column_spacing=8, row_spacing=6)
        controls.attach(_label("Name"), 0, 0, 1, 1)
        self.swatch_name = Gtk.Entry()
        self.swatch_name.set_text("My palette")
        self.swatch_name.set_hexpand(True)
        controls.attach(self.swatch_name, 1, 0, 1, 1)
        self.include_strokes = Gtk.CheckButton(label="Include stroke colours")
        self.include_strokes.set_active(True)
        controls.attach(self.include_strokes, 2, 0, 1, 1)
        self.replace_existing = Gtk.CheckButton(label="Replace an existing palette")
        controls.attach(self.replace_existing, 3, 0, 1, 1)
        page.pack_start(controls, False, False, 0)

        apply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.load_method = _combo(
            [("sequential", "Sequentially"), ("lightness", "By lightness")], "sequential"
        )
        self.load_target = _combo([("fill", "Fill"), ("stroke", "Stroke")], "fill")
        self.load_linked = Gtk.CheckButton(label="Linked document swatches")
        self.load_linked.set_active(True)
        apply_row.pack_start(_label("Apply"), False, False, 0)
        apply_row.pack_start(self.load_method, False, False, 0)
        apply_row.pack_start(_label("to"), False, False, 0)
        apply_row.pack_start(self.load_target, False, False, 0)
        apply_row.pack_start(self.load_linked, False, False, 0)
        page.pack_start(apply_row, False, False, 0)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for text, handler in (
            ("Apply palette to selection", self.apply_palette),
            ("Draw this palette", self.draw_palette),
            ("Save selection as palette", lambda: self.save_document("selection")),
            ("Save document as palette", lambda: self.save_document("document")),
        ):
            button = Gtk.Button(label=text)
            button.connect("clicked", lambda _button, call=handler: self._run(call))
            buttons.pack_start(button, False, False, 0)
        page.pack_start(buttons, False, False, 0)

        page.pack_start(
            _label(
                "Saved palettes are GIMP .gpl files in your Inkscape palettes folder. "
                "Restart Inkscape to see a new one in the swatch bar."
            ),
            False,
            False,
            0,
        )
        return page

    def _palette_info(self):
        index = self.palette_combo.get_active()
        infos = self.model.palette_infos()
        if index is None or not 0 <= index < len(infos):
            return None
        return infos[index]

    def refresh_palettes(self):
        current = self._palette_info()
        self.palette_combo.remove_all()
        infos = self.model.palette_infos()
        for info in infos:
            suffix = " (saved)" if info.source == "user" else " (shipped)"
            self.palette_combo.append_text(info.name + suffix)
        if infos:
            wanted = 0
            if current is not None:
                for index, info in enumerate(infos):
                    if info.path == current.path:
                        wanted = index
                        break
            self.palette_combo.set_active(wanted)
        else:
            self.set_status("No palettes found. Save one from the selection first.")
        self.show_palette()

    def show_palette(self):
        info = self._palette_info()
        _clear(self.palette_grid)
        if info is None:
            self.palette_grid.show_all()
            return
        try:
            palette = self.model.store.load(info.path)
        except palettes.PaletteError as error:
            self.set_status(str(error), True)
            return
        self._fill_grid(
            self.palette_grid,
            [colour for _, colour in palette.colours],
            [name for name, _ in palette.colours],
        )
        self.swatch_name.set_text(palette.name)

    def apply_palette(self):
        info = self._palette_info()
        if info is None:
            raise ValueError("Choose a palette first.")
        return self.model.apply_palette(
            info.path,
            self.load_method.get_active_id() or "sequential",
            self.load_target.get_active_id() or "fill",
            self.load_linked.get_active(),
        )

    def draw_palette(self):
        info = self._palette_info()
        if info is None:
            raise ValueError("Choose a palette first.")
        palette = self.model.store.load(info.path)
        self.model.draw_strip([colour for _, colour in palette.colours], palette.name)
        return f"Drew '{palette.name}' on the canvas."

    def save_document(self, source):
        return self.model.save_document_palette(
            self.swatch_name.get_text(),
            source,
            self.include_strokes.get_active(),
            self.replace_existing.get_active(),
        )

    # -- Generate page ----------------------------------------------------- #

    def _generate_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.set_margin_start(12)
        page.set_margin_end(12)
        page.set_margin_top(10)
        page.set_margin_bottom(10)

        page.pack_start(_title("Generate a palette"), False, False, 0)
        controls = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.harmony = _combo([(name, name.title()) for name in generate.HARMONIES], "random")
        self.family = _combo([(name, name.title()) for name in generate.FAMILIES], "any")
        self.style = _combo([(name, name.title()) for name in generate.STYLES], "any")
        self.seed = Gtk.SpinButton.new_with_range(0, 2147483647, 1)
        self.seed.set_value(0)
        self.count = Gtk.SpinButton.new_with_range(3, 10, 1)
        self.count.set_value(5)
        self.random_seed = Gtk.CheckButton(label="New random seed each time")
        for column, (text, widget) in enumerate(
            (
                ("Harmony", self.harmony),
                ("Family", self.family),
                ("Style", self.style),
                ("Seed", self.seed),
                ("Colours", self.count),
            )
        ):
            controls.attach(_label(text), column * 2, 0, 1, 1)
            controls.attach(widget, column * 2 + 1, 0, 1, 1)
        controls.attach(self.random_seed, 0, 1, 3, 1)
        page.pack_start(controls, False, False, 0)

        generate_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        generate_button = Gtk.Button(label="Generate")
        generate_button.connect("clicked", lambda *_: self._run(self.generate))
        generate_row.pack_start(generate_button, False, False, 0)
        self.generated_title = _label("")
        generate_row.pack_start(self.generated_title, True, True, 0)
        page.pack_start(generate_row, False, False, 0)

        lock_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.custom_hex = Gtk.Entry()
        self.custom_hex.set_placeholder_text("#3366cc")
        self.custom_hex.set_width_chars(12)
        add_lock = Gtk.Button(label="Add as locked")
        add_lock.connect("clicked", lambda *_: self._run(self.add_custom_hex))
        unlock_all = Gtk.Button(label="Unlock all")
        unlock_all.connect("clicked", lambda *_: self._run(self.unlock_all))
        lock_row.pack_start(_label("Custom hex"), False, False, 0)
        lock_row.pack_start(self.custom_hex, False, False, 0)
        lock_row.pack_start(add_lock, False, False, 0)
        lock_row.pack_start(unlock_all, False, False, 0)
        page.pack_start(lock_row, False, False, 0)

        self.generate_grid = _swatch_grid()
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(230)
        scroller.add(self.generate_grid)
        page.pack_start(scroller, True, True, 0)

        apply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.generate_method = _combo(
            [("sequential", "Sequentially"), ("lightness", "By lightness")], "sequential"
        )
        self.generate_target = _combo([("fill", "Fill"), ("stroke", "Stroke")], "fill")
        self.generate_linked = Gtk.CheckButton(label="Linked document swatches")
        self.generate_name = Gtk.Entry()
        self.generate_name.set_text("Generated palette")
        self.generate_name.set_hexpand(True)
        self.replace_generated = Gtk.CheckButton(label="Replace an existing palette")
        apply_row.pack_start(self.generate_method, False, False, 0)
        apply_row.pack_start(self.generate_target, False, False, 0)
        apply_row.pack_start(self.generate_linked, False, False, 0)
        apply_row.pack_start(self.generate_name, True, True, 0)
        apply_row.pack_start(self.replace_generated, False, False, 0)
        page.pack_start(apply_row, False, False, 0)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for text, handler in (
            ("Apply to selection", self.apply_generated),
            ("Save as palette", self.save_generated),
            ("Draw swatch strip", self.draw_generated),
        ):
            button = Gtk.Button(label=text)
            button.connect("clicked", lambda _button, call=handler: self._run(call))
            buttons.pack_start(button, False, False, 0)
        page.pack_start(buttons, False, False, 0)
        page.pack_start(
            _label(
                "Same seed and options give the same palette. Generate again for a new set; "
                "the seed is shown beside the swatches."
            ),
            False,
            False,
            0,
        )
        return page

    def generate(self):
        seed = int(self.seed.get_value())
        if self.random_seed.get_active():
            seed = random.randrange(0, 2**31)
            self.seed.set_value(seed)
        harmony = self.harmony.get_active_id() or "random"
        family = self.family.get_active_id() or "any"
        style = self.style.get_active_id() or "any"
        count = int(self.count.get_value())
        dropped = [index for index in self.locked if index >= count]
        self.locked = ui_model.trim_locks(self.locked, count)
        self.generated = self.model.generate(
            harmony, family, style, seed, count, locked=self.locked
        )
        self.generated_seed = seed
        self.generated_title.set_text(
            f"{harmony} / {family} / {style} / seed {seed}"
        )
        self._fill_generate_grid()
        message = f"Generated {len(self.generated)} colours (seed {seed})."
        if dropped:
            message += f" Dropped {len(dropped)} lock(s) beyond the new count."
        if self.locked:
            first = min(self.locked)
            message += (
                f" Base hue from locked swatch {first + 1} "
                f"({lab.to_hex(self.locked[first])})."
            )
            if len(self.locked) == len(self.generated):
                message += " All swatches are locked."
        self.set_status(message)

    def add_custom_hex(self):
        text = self.custom_hex.get_text().strip()
        if not text:
            raise ValueError("Type a hex colour first, for example #3366cc.")
        count = int(self.count.get_value())
        locked, new_count = ui_model.place_locked_colour(self.locked, count, text)
        self.locked = locked
        if new_count != count:
            self.count.set_value(new_count)
        self.custom_hex.set_text("")
        self.generate()
        return None

    def unlock_all(self):
        self.locked.clear()
        self._fill_generate_grid()
        return "All swatches unlocked."

    def apply_generated(self):
        if not getattr(self, "generated", None):
            raise ValueError("Generate a palette first.")
        return self.model.apply_colours(
            self.generated,
            self.generate_method.get_active_id() or "sequential",
            self.generate_target.get_active_id() or "fill",
            self.generate_linked.get_active(),
        )

    def save_generated(self):
        if not getattr(self, "generated", None):
            raise ValueError("Generate a palette first.")
        harmony = self.harmony.get_active_id() or "random"
        family = self.family.get_active_id() or "any"
        style = self.style.get_active_id() or "any"
        return self.model.save_generated_palette(
            self.generate_name.get_text(),
            self.generated,
            harmony,
            family,
            style,
            self.generated_seed,
            len(self.generated),
            self.replace_generated.get_active(),
            locked=self.locked,
        )

    def draw_generated(self):
        if not getattr(self, "generated", None):
            raise ValueError("Generate a palette first.")
        self.model.draw_strip(self.generated, self.generated_title.get_text())
        return f"Drew {len(self.generated)} swatches on the canvas."

    # -- Recent page ------------------------------------------------------- #

    def _recent_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.set_margin_start(12)
        page.set_margin_end(12)
        page.set_margin_top(10)
        page.set_margin_bottom(10)

        page.pack_start(_title("Recently used colours"), False, False, 0)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.recent_source = _combo(
            [("own", "Swatch Kit applied or saved"), ("document", "Colours in this document")],
            "own",
        )
        self.recent_source.connect("changed", lambda *_: self.refresh_recent())
        row.pack_start(_label("Show"), False, False, 0)
        row.pack_start(self.recent_source, False, False, 0)
        page.pack_start(row, False, False, 0)

        self.recent_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(240)
        scroller.add(self.recent_box)
        page.pack_start(scroller, True, True, 0)
        self.recent_checks = []

        options = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.recent_palette = Gtk.Entry()
        self.recent_palette.set_hexpand(True)
        self.recent_harmonise = Gtk.CheckButton(label="Harmonise before pulling")
        self.recent_harmony = _combo(
            [(name, name.title()) for name in generate.HARMONIES if name != "random"],
            "analogous",
        )
        options.attach(_label("Palette to pull into"), 0, 0, 1, 1)
        options.attach(self.recent_palette, 1, 0, 1, 1)
        options.attach(self.recent_harmonise, 2, 0, 1, 1)
        options.attach(self.recent_harmony, 3, 0, 1, 1)
        page.pack_start(options, False, False, 0)

        preview_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        preview_button = Gtk.Button(label="Preview harmonise")
        preview_button.connect("clicked", lambda *_: self._run(self.preview_recent_harmony))
        preview_row.pack_start(preview_button, False, False, 0)
        preview_row.pack_start(
            _label("Uses the first ticked colour as the base hue."), True, True, 0
        )
        page.pack_start(preview_row, False, False, 0)
        self.recent_before = _swatch_grid()
        self.recent_after = _swatch_grid()
        preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        preview_box.pack_start(_label("Before"), False, False, 0)
        preview_box.pack_start(self.recent_before, False, False, 0)
        preview_box.pack_start(_label("After (harmonised)"), False, False, 0)
        preview_box.pack_start(self.recent_after, False, False, 0)
        page.pack_start(preview_box, False, False, 0)

        apply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.recent_method = _combo(
            [("sequential", "Sequentially"), ("lightness", "By lightness")], "sequential"
        )
        self.recent_target = _combo([("fill", "Fill"), ("stroke", "Stroke")], "fill")
        self.recent_linked = Gtk.CheckButton(label="Linked document swatches")
        self.recent_name = Gtk.Entry()
        self.recent_name.set_text("Recent colours")
        self.recent_name.set_hexpand(True)
        self.replace_recent = Gtk.CheckButton(label="Replace an existing palette")
        apply_row.pack_start(self.recent_method, False, False, 0)
        apply_row.pack_start(self.recent_target, False, False, 0)
        apply_row.pack_start(self.recent_linked, False, False, 0)
        apply_row.pack_start(self.recent_name, True, True, 0)
        apply_row.pack_start(self.replace_recent, False, False, 0)
        page.pack_start(apply_row, False, False, 0)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for text, handler in (
            ("Pull into palette", self.pull_recents),
            ("Apply to selection", self.apply_recents),
            ("Save as new palette", self.save_recents),
            ("Draw swatch strip", self.draw_recents),
        ):
            button = Gtk.Button(label=text)
            button.connect("clicked", lambda _button, call=handler: self._run(call))
            buttons.pack_start(button, False, False, 0)
        page.pack_start(buttons, False, False, 0)
        page.pack_start(
            _label(
                "Inkscape 1.4 does not record recently used colours. The first list is kept by "
                "Swatch Kit; the second is read from the current document."
            ),
            False,
            False,
            0,
        )
        return page

    def _recent_items(self):
        if self.recent_source.get_active_id() == "document":
            return self.model.document_colour_items()
        return self.model.recent_items()

    def refresh_recent(self):
        _clear(self.recent_box)
        self.recent_checks = []
        items = self._recent_items()
        if not items:
            self.recent_box.pack_start(
                _label("No colours yet. Apply or save a palette, or switch to the document list."),
                False,
                False,
                0,
            )
            self.recent_box.show_all()
            return
        for index, item in enumerate(items, 1):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            check = Gtk.CheckButton()
            check.set_active(True)
            row.pack_start(check, False, False, 0)
            button = Gtk.Button(label=item.hex)
            button.set_size_request(96, 34)
            provider = Gtk.CssProvider()
            provider.load_from_data(
                (
                    "button { background-image: none; background-color: %s; color: %s; "
                    "font-weight: bold; border: 1px solid #444; }"
                    % (item.hex, _ink_for(item.colour))
                ).encode("utf-8")
            )
            button.get_style_context().add_provider(
                provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            button.connect("clicked", lambda _button, text=item.hex: self.copy_hex(text))
            row.pack_start(button, False, False, 0)
            detail = f"{index}. {item.hex}"
            if item.source and item.source != "apply":
                detail += f"  ({item.source})"
            row.pack_start(_label(detail), True, True, 0)
            self.recent_box.pack_start(row, False, False, 0)
            self.recent_checks.append((check, item))
        self.recent_box.show_all()

    def _selected_recent(self):
        selected = [(index, check, item) for index, (check, item) in enumerate(self.recent_checks, 1) if check.get_active()]
        if not selected:
            raise ValueError("Tick at least one colour first.")
        return selected

    def preview_recent_harmony(self):
        selected = self._selected_recent()
        base_hue = lab.hue(selected[0][2].colour)
        harmony = self.recent_harmony.get_active_id() or "analogous"
        before = [item.colour for _, _, item in selected]
        after = [recent.harmonise(colour, base_hue, harmony) for colour in before]
        self._fill_grid(self.recent_before, before)
        self._fill_grid(self.recent_after, after)
        return "Preview updated: before and after."

    def pull_recents(self):
        selected = self._selected_recent()
        palette = self.recent_palette.get_text().strip() or self.model.last_palette()
        if not palette:
            raise ValueError("Choose a palette to pull into first.")
        return self.model.pull_recents(
            palette,
            [index for index, _, _ in selected],
            self.recent_harmonise.get_active(),
            self.recent_harmony.get_active_id() or "analogous",
            self.recent_source.get_active_id() or "own",
        )

    def apply_recents(self):
        selected = self._selected_recent()
        return self.model.apply_colours(
            [item.colour for _, _, item in selected],
            self.recent_method.get_active_id() or "sequential",
            self.recent_target.get_active_id() or "fill",
            self.recent_linked.get_active(),
        )

    def save_recents(self):
        selected = self._selected_recent()
        return self.model.save_palette(
            self.recent_name.get_text(),
            [item.colour for _, _, item in selected],
            {"source": "recent", "from": self.recent_source.get_active_id() or "own"},
            self.replace_recent.get_active(),
        )

    def draw_recents(self):
        selected = self._selected_recent()
        self.model.draw_strip([item.colour for _, _, item in selected], "Recent colours")
        return f"Drew {len(selected)} recent colours on the canvas."


def run_window(svg):
    """Open the live window and block until it closes."""
    ok, _ = Gtk.init_check()
    if not ok:
        raise RuntimeError("Swatch Kit needs a desktop session with GTK 3.")
    model = ui_model.SwatchKitModel(svg)
    window = SwatchKitWindow(model)
    window.run()
