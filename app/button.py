#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only HID listener for the Acer Predator hardware button (04f2:0117, if 02).

Hardware contract (validated on Acer Predator Helios PH16-71 / PH18-71):
  - USB VID: 04f2, PID: 0117, interface: 02 (discovered dynamically via /sys/class/hidraw)
  - Press report:   04 81 ff
  - Release report: 04 00 00

Strictly read-only: opens /dev/hidrawN with O_RDONLY | O_NONBLOCK and never writes.
When pressed, invokes `predatorsense-app --toggle` (single-instance via D-Bus).
"""
from __future__ import annotations

import errno
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

PREDATOR_VID = "04f2"
PREDATOR_PID = "0117"
PREDATOR_INTERFACE = "02"
PRESS_REPORT = bytes.fromhex("04 81 ff")
BRIGHT_DOWN_REPORT = bytes.fromhex("04 7d ff")   # Fn + F11 (confirmed on PH18-71)
BRIGHT_UP_REPORT = bytes.fromhex("04 7c ff")     # Fn + F12 (confirmed on PH18-71)
RELEASE_REPORT = bytes.fromhex("04 00 00")
_HID_READ_SIZE = 64
_SAFE_HIDRAW_RE = re.compile(r"^hidraw\d+$")
_SYSFS_PS_ROOT = Path("/sys/class/predatorsense")
_DEFAULT_PROFILE_PATH = Path.home() / ".config" / "predatorsense" / "profiles" / "default.json"


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip().lower() or None
    except OSError:
        return None


def find_predator_button_device(
    *,
    sys_hidraw: Path = Path("/sys/class/hidraw"),
    dev_root: Path = Path("/dev"),
    vendor_id: str = PREDATOR_VID,
    product_id: str = PREDATOR_PID,
    interface_number: str = PREDATOR_INTERFACE,
) -> Path | None:
    """Dynamically locate the hidraw device node for the Predator button."""
    if not sys_hidraw.is_dir():
        return None
    vid_want = vendor_id.lower()
    pid_want = product_id.lower()
    if_want = interface_number.zfill(2).lower()

    try:
        entries = sorted(sys_hidraw.iterdir(), key=lambda p: p.name)
    except OSError:
        return None

    for entry in entries:
        if not _SAFE_HIDRAW_RE.fullmatch(entry.name):
            continue
        try:
            dev_path = (entry / "device").resolve(strict=True)
        except OSError:
            continue

        cur = dev_path
        found_if: str | None = None
        found_vid: str | None = None
        found_pid: str | None = None
        for _ in range(6):
            if found_if is None:
                found_if = _read_text(cur / "bInterfaceNumber")
            if found_vid is None:
                found_vid = _read_text(cur / "idVendor")
            if found_pid is None:
                found_pid = _read_text(cur / "idProduct")
            if found_if is not None and found_vid is not None and found_pid is not None:
                break
            if cur.parent == cur:
                break
            cur = cur.parent

        if found_vid == vid_want and found_pid == pid_want and found_if == if_want:
            node = dev_root / entry.name
            return node
    return None


def probe_button_status(
    *,
    sys_hidraw: Path = Path("/sys/class/hidraw"),
    dev_root: Path = Path("/dev"),
) -> dict[str, object]:
    """Non-blocking diagnostic status of the Predator button device."""
    node = find_predator_button_device(sys_hidraw=sys_hidraw, dev_root=dev_root)
    if node is None:
        return {"found": False, "device": None, "readable": False, "state": "not_found"}
    readable = os.access(node, os.R_OK)
    return {
        "found": True,
        "device": str(node),
        "readable": readable,
        "state": "ready" if readable else "permission_denied",
    }


class PredatorButtonStateMachine:
    """Filter raw HID reports into debounced 'pressed' / 'released' transitions."""

    def __init__(
        self,
        *,
        debounce_seconds: float = 0.25,
        clock: Callable[[], float] | None = None,
    ):
        self._debounce = max(0.0, float(debounce_seconds))
        self._clock = clock or time.monotonic
        self._pressed = False
        self._last_press_ts: float | None = None

    @property
    def pressed(self) -> bool:
        return self._pressed

    def reset(self) -> None:
        self._pressed = False

    def feed(self, report: bytes) -> str | None:
        if not isinstance(report, (bytes, bytearray)) or not report:
            return None
        raw = bytes(report)
        if raw == PRESS_REPORT:
            if self._pressed:
                return None
            now = float(self._clock())
            if self._debounce > 0.0 and self._last_press_ts is not None:
                if (now - self._last_press_ts) < self._debounce:
                    return None
            self._pressed = True
            self._last_press_ts = now
            return "pressed"
        if raw == BRIGHT_DOWN_REPORT:
            return "bright_down"
        if raw == BRIGHT_UP_REPORT:
            return "bright_up"
        if raw == RELEASE_REPORT:
            if not self._pressed:
                return None
            self._pressed = False
            return "released"
        return None


class PredatorButtonMonitor:
    """Background read-only HID reader with automatic reconnect and backoff."""

    def __init__(
        self,
        on_press: Callable[[Path], None],
        *,
        on_brightness: Callable[[int], None] | None = None,
        debounce_seconds: float = 0.25,
        poll_timeout: float = 0.3,
        reconnect_initial: float = 1.0,
        reconnect_max: float = 5.0,
        find_fn: Callable[[], Path | None] = find_predator_button_device,
        open_fn: Callable[[Path], int] | None = None,
        read_fn: Callable[[int, int], bytes] | None = None,
        close_fn: Callable[[int], None] | None = None,
        poll_fn: Callable[[int, float], bool] | None = None,
    ):
        self._on_press = on_press
        self._on_brightness = on_brightness
        self._sm = PredatorButtonStateMachine(debounce_seconds=debounce_seconds)
        self._poll_timeout = max(0.05, float(poll_timeout))
        self._reconnect_initial = max(0.1, float(reconnect_initial))
        self._reconnect_max = max(self._reconnect_initial, float(reconnect_max))
        self._find_fn = find_fn
        self._open_fn = open_fn or (lambda p: os.open(str(p), os.O_RDONLY | os.O_NONBLOCK))
        self._read_fn = read_fn or os.read
        self._close_fn = close_fn or os.close
        self._poll_fn = poll_fn or (lambda fd, t: bool(select.select([fd], [], [], t)[0]))

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, name="predator-button-hid", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None

    def run_forever(self) -> None:
        self._stop.clear()
        self._run_loop()

    def _run_loop(self) -> None:
        backoff = self._reconnect_initial
        last_warn = ""
        while not self._stop.is_set():
            node = self._find_fn()
            if node is None:
                if last_warn != "not_found":
                    sys.stderr.write("predatorsense-buttond: 04f2:0117 interface 02 not found; retrying\n")
                    last_warn = "not_found"
                self._stop.wait(backoff)
                backoff = min(self._reconnect_max, backoff * 1.5)
                continue

            try:
                fd = self._open_fn(node)
            except PermissionError as exc:
                msg = f"permission denied on {node} (install udev rule / join predatorsense group): {exc}"
                if last_warn != msg:
                    sys.stderr.write(f"predatorsense-buttond: {msg}\n")
                    last_warn = msg
                self._stop.wait(backoff)
                backoff = min(self._reconnect_max, backoff * 1.5)
                continue
            except OSError as exc:
                sys.stderr.write(f"predatorsense-buttond: cannot open {node}: {exc}\n")
                self._stop.wait(backoff)
                backoff = min(self._reconnect_max, backoff * 1.5)
                continue

            backoff = self._reconnect_initial
            last_warn = ""
            self._sm.reset()
            sys.stderr.write(f"predatorsense-buttond: listening read-only on {node}\n")
            try:
                self._read_loop(fd, node)
            finally:
                self._sm.reset()
                try:
                    self._close_fn(fd)
                except OSError:
                    pass

            if not self._stop.is_set():
                self._stop.wait(backoff)
                backoff = min(self._reconnect_max, backoff * 1.5)

    def _read_loop(self, fd: int, node: Path) -> None:
        while not self._stop.is_set():
            try:
                ready = self._poll_fn(fd, self._poll_timeout)
            except OSError as exc:
                if exc.errno == errno.EINTR:
                    continue
                return
            if not ready:
                continue
            try:
                data = self._read_fn(fd, _HID_READ_SIZE)
            except BlockingIOError:
                continue
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR):
                    continue
                return
            if not data:
                return
            ev = self._sm.feed(data)
            if ev == "pressed":
                try:
                    self._on_press(node)
                except Exception as exc:
                    sys.stderr.write(f"predatorsense-buttond: callback error: {exc}\n")
            elif ev in ("bright_down", "bright_up") and self._on_brightness is not None:
                try:
                    self._on_brightness(-1 if ev == "bright_down" else 1)
                except Exception as exc:
                    sys.stderr.write(f"predatorsense-buttond: brightness callback error: {exc}\n")


_GUI_ENV_KEYS = (
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "XAUTHORITY",
    "XDG_CURRENT_DESKTOP",
    "XDG_SESSION_TYPE",
    "DBUS_SESSION_BUS_ADDRESS",
    "HYPRLAND_INSTANCE_SIGNATURE",
)


def _build_gui_env(
    base_env: dict[str, str] | None = None,
    *,
    query_fn: Callable[[], str] | None = None,
    runtime_dir: Path | None = None,
) -> dict[str, str]:
    """Ensure graphical session env vars exist even when started before the WM/DE."""
    env = dict(os.environ if base_env is None else base_env)
    if env.get("WAYLAND_DISPLAY") or env.get("DISPLAY"):
        return env

    raw = ""
    if query_fn is not None:
        raw = query_fn()
    elif shutil.which("systemctl"):
        try:
            res = subprocess.run(
                ["systemctl", "--user", "show-environment"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if res.returncode == 0:
                raw = res.stdout or ""
        except (OSError, subprocess.TimeoutExpired):
            raw = ""

    for line in raw.splitlines():
        key, sep, val = line.partition("=")
        if sep and key in _GUI_ENV_KEYS and val and not env.get(key):
            env[key] = val

    # Fallback: discover an active Wayland socket in XDG_RUNTIME_DIR.
    if not env.get("WAYLAND_DISPLAY"):
        rt = runtime_dir
        if rt is None and env.get("XDG_RUNTIME_DIR"):
            rt = Path(env["XDG_RUNTIME_DIR"])
        if rt is not None and rt.is_dir():
            for cand in sorted(rt.glob("wayland-[0-9]*")):
                if cand.is_socket():
                    env["WAYLAND_DISPLAY"] = cand.name
                    break
    return env


def _toggle_app(_node: Path) -> None:
    app_bin = shutil.which("predatorsense") or shutil.which("predatorsense-app")
    if app_bin:
        cmd = [app_bin, "--toggle"]
    else:
        main_py = Path(__file__).resolve().parent / "main.py"
        cmd = [sys.executable, str(main_py), "--toggle"]
    env = _build_gui_env()
    if not env.get("WAYLAND_DISPLAY") and not env.get("DISPLAY"):
        sys.stderr.write(
            "predatorsense-buttond: no DISPLAY/WAYLAND_DISPLAY available; cannot launch app\n"
        )
        return
    try:
        subprocess.Popen(
            cmd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
        sys.stderr.write("predatorsense-buttond: button pressed -> toggled app\n")
    except OSError as exc:
        sys.stderr.write(f"predatorsense-buttond: failed to launch app: {exc}\n")


def _step_brightness_perceptual(cur_byte: int, delta: int, step_pct: float = 25.0, gamma: float = 1.7) -> int:
    """Step hardware brightness (0..255) on the firmware's 4-step % grid (0, 25, 50, 75, 100)."""
    cur = max(0, min(255, int(cur_byte)))
    if not delta:
        return cur
    pct = 0.0 if cur <= 0 else (100.0 if cur >= 255 else ((cur / 255.0) ** (1.0 / gamma)) * 100.0)
    snapped = round(pct / float(step_pct)) * float(step_pct)
    new_pct = max(0.0, min(100.0, snapped + float(delta) * float(step_pct)))
    if new_pct <= 0.0:
        return 0
    if new_pct >= 100.0:
        return 255
    nxt = max(1, min(255, int(round(((new_pct / 100.0) ** gamma) * 255.0))))
    if nxt == cur:
        nxt = max(0, min(255, cur + (1 if delta > 0 else -1)))
    return nxt


def _update_default_brightness(brightness: int) -> None:
    """Update only brightness in default.json so keepalive preserves Fn changes."""
    import json

    p = _DEFAULT_PROFILE_PATH
    if p.is_symlink() or not p.is_file():
        return
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data["brightness"] = str(int(brightness))
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
            os.replace(tmp, p)
    except (OSError, json.JSONDecodeError):
        pass


def _step_keyboard_brightness(delta: int) -> None:
    """Sync Fn+F11 (04 7d ff) / Fn+F12 (04 7c ff) to sysfs + default.json."""
    if not _SYSFS_PS_ROOT.is_dir():
        return
    kb = next(iter(sorted(p for p in _SYSFS_PS_ROOT.glob("keyboard*") if p.is_dir())), None)
    if kb is None:
        return
    try:
        cur = int((kb / "brightness").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        cur = 200
    try:
        mode = (kb / "mode").read_text(encoding="utf-8").strip().lower()
    except OSError:
        mode = "static"
    # Per-key mode ignores the EC firmware's 4-step Fn cadence (animations,
    # per-key designs, Custom Keys), so we can use fine 5% steps (20 presses).
    # Standard EC modes stay locked to the firmware's 4 steps (25%).
    step_pct = 5.0 if mode == "perkey" else 25.0
    nxt = _step_brightness_perceptual(cur, delta, step_pct=step_pct, gamma=1.7)
    try:
        (kb / "brightness").write_text(str(nxt), encoding="utf-8")
        if mode != "off":
            (kb / "apply").write_text("1", encoding="utf-8")
        _update_default_brightness(nxt)
    except OSError as exc:
        sys.stderr.write(f"predatorsense-buttond: failed to update brightness: {exc}\n")


def main() -> int:
    monitor = PredatorButtonMonitor(on_press=_toggle_app, on_brightness=_step_keyboard_brightness)

    def _handle_sig(_sig, _frame) -> None:
        monitor.stop()

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)
    monitor.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
