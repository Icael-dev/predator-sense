# GUI

Frontends for the predatorsense CLI. Both subprocess into
`predatorsense` for mutations and read `/sys/class/predatorsense/keyboard0/`
directly for the live preview, so the CLI stays canonical and the GUIs
don't duplicate its logic.

Currently shipping:

- **`predatorsense app`** (also `predatorsense-app` / application menu launcher) —
  native GTK 4 + libadwaita desktop application with circular Cairo gauges,
  Mission-Center-style live charts, lighting studio (keyboard RGB, lightbar,
  designs, animations, unified scenes), power/cooling controls, battery care,
  and diagnostics. Install dependencies with
  `sudo pacman -S gtk4 libadwaita python-gobject python-cairo` on Arch/CachyOS.
- **`predatorsense tui`** — Textual terminal UI with a live keyboard
  preview, controls, effects, designs, animations, profiles, per-key
  painting, plus system/power/battery/thermal/lightbar/unified tabs. The
  system view is read-only and shows available CPU, memory, GPU, storage,
  network and thermal data. Works over SSH. Invoked as a subcommand of the
  main CLI (no separate binary).

## Install

The TUI is installed by `sudo make module-install` (or `manual-install`)
alongside the CLI. Manual:

```bash
sudo pacman -S python-textual               # Arch / CachyOS
# or: pip install --user textual

cd ~/Workspace/PredatorSense
sudo make module-install
predatorsense tui
```

For the desktop application, see `app/` and launch `predatorsense app` (or
`predatorsense-app` from your application launcher). The Textual TUI and CLI do
not require GTK or libadwaita.

## Module layout

The TUI is split into focused modules (all flat `.py` files in `tui/`
so the install glob picks them up):

```
tui.py             entry + assembly: PredatorSenseApp(mixins…, App),
                   central event dispatch, shared helpers, main()
../app/            native GTK 4 + libadwaita desktop app (Mission Center × PredatorSense)
tui_common.py      colour parsing, theme list, Home taglines
tui.tcss           the App-level CSS (loaded via PredatorSenseApp.CSS_PATH)
tui_widgets.py     ColorPopup, KeyboardView, StatusBar, ButtonGrid, FanSpinner
tui_tab_home.py        HomeTabMixin
tui_tab_system.py      SystemTabMixin  (read-only system monitor + thermal alert)
tui_tab_keyboard.py    KeyboardTabMixin  (preview + effects/designs/anim/profiles/paint)
tui_tab_power.py       PowerTabMixin     (profile + AC/battery policy + fans/temps)
tui_tab_battery.py     BatteryTabMixin
tui_tab_lightbar.py    LightbarTabMixin
tui_tab_unified.py     UnifiedTabMixin
client.py          shared CLI/sysfs library (also used by future frontends)
../cli/predatorsense_monitor.py   shared read-only metrics/capability collector
```

Each tab is a **mixin** carrying its own `_compose_*`, `_refresh_*`, and
`_<tab>_handle_button` methods. `PredatorSenseApp` inherits all of them
plus `App`. Because Textual delivers each message type to a single
App-level handler, the central `on_button_pressed` in `tui.py` fans out
to each tab's `_<tab>_handle_button` in order; `on_input_changed` /
`on_list_view_selected` (keyboard) and `on_checkbox_changed` (power) are
unique to one mixin each, so they resolve directly via the MRO. To add a
tab: write a `FooTabMixin`, add it to the class bases and the `compose`
list, and give it a `_foo_handle_button` if it has buttons.

## Architecture

```
+-------------------------+
|  predatorsense tui     |
|  (Textual, tui.py +     |
|   tui_* tab mixins)     |
+------------+------------+
             |
    +--------v--------+
    |   client.py     |    subprocess + sysfs
    |  (shared lib)   |
    +-----+------+----+
          |      |
sysfs reads      subprocess
    |                 |
/sys/class/      predatorsense
predatorsense/        (the CLI)
keyboard0/             |
                       v
                  /sys + kmod
```

`client.py` lives next to the frontend modules and is imported by
`tui.py` (and the tab mixins) directly when the CLI execs it. The CLI's
`tui` subcommand handles locating `tui.py` under
`/usr/local/share/predatorsense/tui/` (or the source checkout) and
exec'ing python on it.

## Why subprocess and not "GUI writes /sys directly"?

The CLI is doing real work: auto-saving the `default` profile on every
change, spawning + tearing down the detached animator / keepalive
workers (which themselves read `/dev/input/event*-kbd` for wake-on-
keypress), translating mode names to EFF bytes, building per-key frames
with the right `{0x00, R, G, B}` cell padding, etc. The GUI side stays
fast by reading sysfs directly for the *preview* (live, no privilege
issue) and only shelling out for mutations.

Subprocess calls happen in a worker thread so the UI doesn't block.

## TUI keymap

The preview uses the detected controller's reported cell count. If a matching
controller keymap is installed, its geometry and key names are used; otherwise
the TUI displays a generic cell grid without claiming a physical keyboard
layout. Custom key mappings can be saved in
`~/.config/predatorsense/keymap.json`.
