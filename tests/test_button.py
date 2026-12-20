import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import button


class PredatorButtonTests(unittest.TestCase):
    def test_state_machine_press_release_repeat_debounce_and_malformed(self):
        clock = {"t": 10.0}
        sm = button.PredatorButtonStateMachine(debounce_seconds=0.25, clock=lambda: clock["t"])

        # Stray release / malformed ignored
        self.assertIsNone(sm.feed(button.RELEASE_REPORT))
        self.assertIsNone(sm.feed(b""))
        self.assertIsNone(sm.feed(b"\x01\x02\x03"))

        # First press emits 'pressed'; held repeat ignored
        self.assertEqual(sm.feed(button.PRESS_REPORT), "pressed")
        self.assertTrue(sm.pressed)
        self.assertIsNone(sm.feed(button.PRESS_REPORT))

        # Release emits 'released'; second release ignored
        self.assertEqual(sm.feed(button.RELEASE_REPORT), "released")
        self.assertFalse(sm.pressed)
        self.assertIsNone(sm.feed(button.RELEASE_REPORT))

        # Debounced press within 0.25s ignored
        clock["t"] = 10.10
        self.assertIsNone(sm.feed(button.PRESS_REPORT))

        # After debounce window, press succeeds again
        clock["t"] = 10.30
        self.assertEqual(sm.feed(button.PRESS_REPORT), "pressed")
        sm.reset()
        self.assertFalse(sm.pressed)

    def test_find_predator_button_device_matches_only_if02(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sys_h = root / "sys/class/hidraw"
            sys_h.mkdir(parents=True)
            dev_root = root / "dev"
            dev_root.mkdir()

            def make_hidraw(name: str, vid: str, pid: str, iface: str) -> None:
                usb = root / "pci" / f"{vid}_{pid}_{iface}"
                ifc = usb / f"if_{iface}"
                hid = ifc / "0003:HID"
                hid.mkdir(parents=True)
                (usb / "idVendor").write_text(f"{vid}\n")
                (usb / "idProduct").write_text(f"{pid}\n")
                (ifc / "bInterfaceNumber").write_text(f"{iface}\n")
                node = sys_h / name
                node.mkdir()
                (node / "device").symlink_to(hid)
                (dev_root / name).write_text("")

            make_hidraw("hidraw0", "04f2", "0117", "00")
            make_hidraw("hidraw1", "04f2", "0117", "01")
            make_hidraw("hidraw2", "04f2", "0117", "02")
            make_hidraw("hidraw3", "04f2", "0117", "03")
            make_hidraw("hidraw4", "1ea7", "0066", "02")

            found = button.find_predator_button_device(sys_hidraw=sys_h, dev_root=dev_root)
            self.assertEqual(found, dev_root / "hidraw2")

            with mock.patch("os.access", return_value=True):
                st = button.probe_button_status(sys_hidraw=sys_h, dev_root=dev_root)
            self.assertEqual(st["state"], "ready")
            self.assertEqual(st["device"], str(dev_root / "hidraw2"))

    def test_monitor_emits_callback_on_press_and_closes_fd(self):
        events = []
        closed = []
        reports = iter([button.PRESS_REPORT, button.RELEASE_REPORT, b""])
        fake_node = Path("/dev/hidraw2")

        mon = button.PredatorButtonMonitor(
            on_press=lambda node: events.append(node),
            debounce_seconds=0.0,
            poll_timeout=0.05,
            reconnect_initial=0.05,
            find_fn=lambda: fake_node,
            open_fn=lambda _p: 42,
            poll_fn=lambda _fd, _t: True,
            read_fn=lambda _fd, _n: next(reports, b""),
            close_fn=lambda fd: (closed.append(fd), mon.stop()),
        )
        mon._read_loop(42, fake_node)
        self.assertEqual(events, [fake_node])

    def test_build_gui_env_imports_from_systemd_user(self):
        base = {"PATH": "/usr/bin", "XDG_RUNTIME_DIR": "/run/user/1000"}
        fake_out = (
            "PATH=/usr/local/bin:/usr/bin\n"
            "DISPLAY=:1\n"
            "WAYLAND_DISPLAY=wayland-1\n"
            "XDG_CURRENT_DESKTOP=Hyprland\n"
            "UNRELATED=ignored\n"
        )
        env = button._build_gui_env(base, query_fn=lambda: fake_out, runtime_dir=Path("/nonexistent"))
        self.assertEqual(env["DISPLAY"], ":1")
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-1")
        self.assertEqual(env["XDG_CURRENT_DESKTOP"], "Hyprland")
        self.assertNotIn("UNRELATED", env)

        # Already set env is preserved untouched without calling query_fn
        called = {"n": 0}
        def _fail_query():
            called["n"] += 1
            return ""
        env2 = button._build_gui_env(
            {"WAYLAND_DISPLAY": "wayland-0"}, query_fn=_fail_query
        )
        self.assertEqual(env2["WAYLAND_DISPLAY"], "wayland-0")
        self.assertEqual(called["n"], 0)


if __name__ == "__main__":
    unittest.main()
