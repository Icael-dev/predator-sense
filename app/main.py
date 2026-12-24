#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Entry point for the PredatorSense GTK 4 + libadwaita desktop application."""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

try:
    import gi

    gi.require_version("Adw", "1")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Adw, Gdk, Gio, Gtk
except (ImportError, ValueError) as error:
    sys.stderr.write(
        f"Missing GTK 4 / libadwaita bindings for PredatorSense app: {error}\n"
        "  Arch: sudo pacman -S gtk4 libadwaita python-gobject python-cairo\n"
    )
    raise SystemExit(1)

from app.window import PredatorSenseWindow


class PredatorSenseApp(Adw.Application):
    def __init__(self):
        super().__init__(
            application_id="io.github.predatorsense.app",
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        # Allow loading the SVG icon directly when running from a source checkout.
        display = Gdk.Display.get_default()
        assets_dir = _PROJECT_ROOT / "assets"
        if display is not None and assets_dir.is_dir():
            theme = Gtk.IconTheme.get_for_display(display)
            theme.add_search_path(str(assets_dir))

    def _ensure_window(self) -> PredatorSenseWindow:
        window = self.props.active_window
        if window is None:
            windows = self.get_windows()
            window = windows[0] if windows else PredatorSenseWindow(self)
        return window

    def do_activate(self) -> None:
        window = self._ensure_window()
        window.set_visible(True)
        window.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        args = command_line.get_arguments()[1:]
        if "--toggle" in args:
            windows = self.get_windows()
            if not windows:
                window = PredatorSenseWindow(self)
                window.present()
            else:
                # Close cleanly instead of hiding via set_visible(False):
                # Wayland compositors (Hyprland, etc.) can lose focus/map state
                # on repeatedly hidden GTK surfaces. Closing lets the next press
                # spawn a fresh, responsive window every single time.
                for window in list(windows):
                    window.close()
            return 0
        self.activate()
        return 0


def main() -> int:
    return PredatorSenseApp().run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
