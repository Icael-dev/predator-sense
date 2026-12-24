import argparse
import importlib.machinery
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CLI_PATH = PROJECT_ROOT / "cli" / "predatorsense"
loader = importlib.machinery.SourceFileLoader("predatorsense_cli_core", str(CLI_PATH))
spec = importlib.util.spec_from_loader(loader.name, loader)
cli = importlib.util.module_from_spec(spec)
loader.exec_module(cli)


class CliParsingTests(unittest.TestCase):
    def test_parse_brightness_bounds(self):
        self.assertEqual(cli.parse_brightness("0"), 0)
        self.assertEqual(cli.parse_brightness("255"), 255)
        for bad in ("-1", "256", "abc"):
            with self.assertRaises(argparse.ArgumentTypeError):
                cli.parse_brightness(bad)

    def test_parse_timeout_nonneg(self):
        self.assertEqual(cli.parse_timeout_nonneg("0"), 0)
        self.assertEqual(cli.parse_timeout_nonneg("120"), 120)
        for bad in ("-1", "xyz"):
            with self.assertRaises(argparse.ArgumentTypeError):
                cli.parse_timeout_nonneg(bad)

    def test_parse_lb_hex_rgb_and_payload(self):
        self.assertEqual(cli._parse_lb_hex_rgb("#00ccff"), (0x00, 0xCC, 0xFF))
        self.assertEqual(cli._parse_lb_hex_rgb("bad"), (0xFF, 0x00, 0x00))
        payload = cli._lb_dict_to_set_payload(
            {"mode": "static", "brightness": 300, "speed": -5, "color": "#112233"}
        )
        self.assertEqual(payload, "255 255 0 17 34 51")
        self.assertIsNone(cli._lb_dict_to_set_payload({"mode": "bogus"}))

    def test_hex_to_rgb_delegates_to_parse_rgb(self):
        self.assertEqual(cli._hex_to_rgb("#ff8800"), (255, 136, 0))
        with self.assertRaises(SystemExit):
            cli._hex_to_rgb("not-a-color")


class CliCommandTests(unittest.TestCase):
    def test_profile_load_if_exists_returns_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(cli, "PROFILE_DIR", Path(tmp)):
                cli.cmd_profile_load(argparse.Namespace(name="missing", if_exists=True))
                with self.assertRaises(SystemExit):
                    cli.cmd_profile_load(argparse.Namespace(name="missing", if_exists=False))

    def test_profile_load_rejects_corrupt_and_non_dict_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp)
            (pdir / "bad.json").write_text("{broken")
            (pdir / "list.json").write_text("[]")
            with mock.patch.object(cli, "PROFILE_DIR", pdir):
                for name in ("bad", "list"):
                    with self.assertRaises(SystemExit):
                        cli.cmd_profile_load(argparse.Namespace(name=name, if_exists=False))

    def test_power_policy_set_rejects_unknown_and_unsafe_battery(self):
        with tempfile.TemporaryDirectory() as tmp:
            pol_path = Path(tmp) / "power-policy.json"
            with mock.patch.object(cli, "POWER_POLICY_PATH", pol_path), \
                 mock.patch.object(cli, "_profile_choices", return_value=["low-power", "quiet", "balanced", "performance"]):
                with self.assertRaises(SystemExit):
                    cli.cmd_power_policy_set(argparse.Namespace(slot="ac", profile="nonexistent", advanced=False))
                with self.assertRaises(SystemExit):
                    cli.cmd_power_policy_set(argparse.Namespace(slot="battery", profile="turbo", advanced=False))
                cli.cmd_power_policy_set(argparse.Namespace(slot="ac", profile="turbo", advanced=False))
                saved = json.loads(pol_path.read_text())
                self.assertEqual(saved["ac"], "performance")

    def test_cmd_power_does_not_overwrite_power_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            pol_path = Path(tmp) / "power-policy.json"
            prof_path = Path(tmp) / "platform_profile"
            pol_path.write_text(json.dumps({"ac": "balanced", "battery": "quiet"}))
            prof_path.write_text("balanced\n")
            with mock.patch.object(cli, "POWER_POLICY_PATH", pol_path), \
                 mock.patch.object(cli, "PLATFORM_PROFILE", prof_path), \
                 mock.patch.object(cli, "_profile_choices", return_value=["quiet", "balanced", "performance"]), \
                 mock.patch.object(cli, "_active_power_managers", return_value=[]), \
                 mock.patch.object(cli, "_maybe_apply_power_rgb"), \
                 mock.patch.object(cli, "_on_ac_power", return_value=True):
                cli.cmd_power(argparse.Namespace(name="performance", detach_ppd=False, attach_ppd=False))
            self.assertEqual(prof_path.read_text().strip(), "performance")
            saved = json.loads(pol_path.read_text())
            self.assertEqual(saved, {"ac": "balanced", "battery": "quiet"})

    def test_power_rgb_set_resolves_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            rgb_path = Path(tmp) / "power-rgb.json"
            with mock.patch.object(cli, "POWER_RGB_PATH", rgb_path), \
                 mock.patch.object(cli, "_profile_choices", return_value=["balanced", "performance"]):
                cli.cmd_power_rgb_set(argparse.Namespace(profile="turbo", color="#00ff88"))
                saved = json.loads(rgb_path.read_text())
                self.assertTrue(saved["enabled"])
                self.assertEqual(saved["mappings"]["performance"], "#00ff88")

    def test_unified_save_does_not_double_hash_colors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dev = root / "keyboard0"
            dev.mkdir()
            (dev / "mode").write_text("static\n")
            (dev / "color").write_text("#00aaff\n")
            (dev / "brightness").write_text("150\n")
            fake_home = root / "home"
            fake_home.mkdir()
            with mock.patch.object(cli, "find_device", return_value=dev), \
                 mock.patch.object(cli, "_real_home", return_value=fake_home), \
                 mock.patch.object(
                     cli, "_snapshot_lightbar",
                     return_value={"mode": "static", "color": "#ff0055", "brightness": "80", "speed": "3"},
                 ), \
                 redirect_stdout(io.StringIO()):
                cli.cmd_unified_save(argparse.Namespace(name="scene1", description="test"))
            saved = json.loads((fake_home / ".config/predatorsense/designs/unified/scene1.json").read_text())
            self.assertEqual(saved["keyboard"]["color"], "#00aaff")
            self.assertEqual(saved["lightbar"]["color"], "#ff0055")
            self.assertEqual(saved["keyboard"]["brightness"], 150)

    def test_lightbar_set_handles_hash_prefixed_sysfs_color(self):
        with tempfile.TemporaryDirectory() as tmp:
            lb_dir = Path(tmp) / "lightbar0"
            lb_dir.mkdir()
            (lb_dir / "mode").write_text("static\n")
            (lb_dir / "brightness").write_text("120\n")
            (lb_dir / "speed").write_text("4\n")
            (lb_dir / "color").write_text("#0a141e\n")
            (lb_dir / "set").write_text("")
            with mock.patch.object(cli, "PREDATORSENSE_LIGHTBAR_DIR", lb_dir), \
                 mock.patch.object(cli, "_autosave_lightbar"), \
                 redirect_stdout(io.StringIO()):
                cli.cmd_lightbar_set(argparse.Namespace(mode="static", color=None, brightness=None, speed=None))
            self.assertEqual((lb_dir / "set").read_text(), "255 120 4 10 20 30")

    def test_acer_hwmon_channels_skips_empty_unreadable_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            hwm = Path(tmp)
            (hwm / "fan1_input").write_text("3200\n")
            (hwm / "fan1_label").write_text("CPU\n")
            (hwm / "fan2_input").write_text("")
            rows = list(cli._acer_hwmon_channels(hwm, "fan"))
            self.assertEqual(rows, [(1, "CPU", "3200")])

    def test_pid_matches_worker_rejects_non_worker(self):
        with mock.patch.object(Path, "read_bytes", return_value=b"/usr/bin/sleep\x0010\x00"):
            self.assertFalse(cli._pid_matches_worker(12345))
        with mock.patch.object(
            Path, "read_bytes",
            return_value=b"/usr/bin/python3\x00/usr/local/bin/predatorsense\x00_run-loop\x00",
        ):
            self.assertTrue(cli._pid_matches_worker(12345))

    def test_rgb_static_validates_color_before_stopping_background(self):
        with mock.patch.object(cli, "stop_background") as stop_mock, \
             redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                cli.cmd_rgb_static(argparse.Namespace(color="invalid", brightness=None, timeout=0))
        stop_mock.assert_not_called()

    def test_bg_status_stop_and_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            pid_file = rdir / "background.pid"
            log_file = rdir / "background.log"
            with mock.patch.object(cli, "RUNTIME_DIR", rdir), \
                 mock.patch.object(cli, "BG_PID_FILE", pid_file), \
                 mock.patch.object(cli, "BG_LOG_FILE", log_file):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    cli.cmd_bg_status(argparse.Namespace())
                self.assertIn("not running", buf.getvalue())

                pid_file.write_text("999999")
                buf = io.StringIO()
                with redirect_stdout(buf):
                    cli.cmd_bg_status(argparse.Namespace())
                self.assertIn("stale", buf.getvalue())

                log_file.write_text("line1\nline2\nline3\n")
                buf = io.StringIO()
                with redirect_stdout(buf):
                    cli.cmd_bg_logs(argparse.Namespace(lines=2))
                self.assertEqual(buf.getvalue().splitlines(), ["line2", "line3"])

                bad_log = rdir / "bad.log"
                bad_log.symlink_to(log_file)
                with mock.patch.object(cli, "BG_LOG_FILE", bad_log):
                    with self.assertRaises(SystemExit):
                        cli.cmd_bg_logs(argparse.Namespace(lines=5))

    def test_warn_if_input_unavailable_prints_hint(self):
        err = io.StringIO()
        with mock.patch.object(cli, "_open_keyboard_event_devices", return_value=[]), \
             redirect_stderr(err):
            cli._warn_if_input_unavailable()
        self.assertIn("input", err.getvalue())

    def test_cmd_rgb_animate_applies_first_frame_synchronously(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = Path(tmp) / "keyboard0"
            dev.mkdir()
            (dev / "frame").write_bytes(b"\x00" * 12)
            (dev / "mode").write_text("static")
            (dev / "brightness").write_text("100")
            (dev / "apply").write_text("0")
            fake_anim = Path(tmp) / "demo.py"
            fake_anim.write_text(
                "def render(t, num_cells, keymap):\n"
                "    return bytes([1, 2, 3]) * num_cells\n"
            )
            args = argparse.Namespace(list=False, name=str(fake_anim), brightness=180, timeout=0)
            with mock.patch.object(cli, "find_device", return_value=dev), \
                 mock.patch.object(cli, "keyboard_num_cells", return_value=4), \
                 mock.patch.object(cli, "load_keymap", return_value={"keys": {}}), \
                 mock.patch.object(cli, "stop_background") as m_stop, \
                 mock.patch.object(cli, "save_default") as m_save, \
                 mock.patch.object(cli, "start_animator") as m_start:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    cli.cmd_rgb_animate(args)
            m_stop.assert_called_once()
            m_save.assert_called_once()
            m_start.assert_called_once()
            self.assertEqual((dev / "frame").read_bytes(), bytes([1, 2, 3]) * 4)
            self.assertEqual((dev / "mode").read_text(), "perkey")
            self.assertEqual((dev / "brightness").read_text(), "180")
            self.assertEqual((dev / "apply").read_text(), "1")

    def test_cmd_rgb_animate_rejects_bad_render_before_stopping(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = Path(tmp) / "keyboard0"
            dev.mkdir()
            fake_anim = Path(tmp) / "bad.py"
            fake_anim.write_text("def render(t, num_cells, keymap):\n    return b'short'\n")
            args = argparse.Namespace(list=False, name=str(fake_anim), brightness=None, timeout=0)
            with mock.patch.object(cli, "find_device", return_value=dev), \
                 mock.patch.object(cli, "keyboard_num_cells", return_value=4), \
                 mock.patch.object(cli, "load_keymap", return_value={"keys": {}}), \
                 mock.patch.object(cli, "stop_background") as m_stop, \
                 mock.patch.object(cli, "start_animator") as m_start:
                with self.assertRaises(SystemExit):
                    cli.cmd_rgb_animate(args)
            m_stop.assert_not_called()
            m_start.assert_not_called()

    def test_matrix_rain_and_gradient_animations(self):
        import importlib.util

        mr_path = Path(__file__).resolve().parents[1] / "cli/animations/matrix_rain.py"
        spec = importlib.util.spec_from_file_location("mr_test", mr_path)
        mr = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mr)
        km = {"keys": {"Ctrl": 0, "LShift": 1, "CapsLock": 2, "Tab": 3, "Esc": 5}}
        cols, rows = mr._column_layout(128, km)
        self.assertEqual(rows, 6)
        self.assertEqual(cols[0][5], 0)
        self.assertEqual(cols[0][0], 5)
        f0 = mr.render(0.0, 128, km)
        self.assertEqual(len(f0), 384)
        self.assertTrue(any(f0))

        gr_path = Path(__file__).resolve().parents[1] / "cli/animations/gradient.py"
        gspec = importlib.util.spec_from_file_location("gr_test", gr_path)
        gr = importlib.util.module_from_spec(gspec)
        gspec.loader.exec_module(gr)
        self.assertNotEqual(gr.render(0.0, 128, km), gr.render(0.5, 128, km))

    def test_start_keepalive_spawns_worker_for_timeout_zero(self):
        with mock.patch.object(cli, "stop_background") as m_stop, \
             mock.patch.object(cli, "_spawn_background") as m_spawn:
            cli.start_keepalive(0)
        m_stop.assert_called_once()
        m_spawn.assert_called_once()
        args = m_spawn.call_args.args[0]
        self.assertIn("--keepalive", args)
        self.assertIn("0", args)

    def test_start_keepalive_ignores_negative_timeout(self):
        with mock.patch.object(cli, "stop_background") as m_stop, \
             mock.patch.object(cli, "_spawn_background") as m_spawn:
            cli.start_keepalive(-1)
        m_stop.assert_called_once()
        m_spawn.assert_not_called()

    def test_kb_illum_event_paths_parses_bitmask(self):
        # Word 3 covers bits 192..255; bit 229 = (1 << 37), bit 230 = (1 << 38)
        mask_down = f"{1 << (229 - 192):x} 0 0 0"
        sample = (
            "I: Bus=0003\n"
            "N: Name=\"Plain Kbd\"\n"
            "H: Handlers=sysrq kbd event4\n"
            "B: KEY=10000 0\n\n"
            "I: Bus=0003\n"
            "N: Name=\"Consumer Control\"\n"
            "H: Handlers=kbd event13\n"
            f"B: KEY={mask_down}\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "devices"
            p.write_text(sample)
            self.assertEqual(cli._kb_illum_event_paths(p), ["/dev/input/event13"])

    def test_cmd_rgb_timeout_never_off_uses_profile_dir_and_starts_keepalive(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof_dir = Path(tmp)
            dev = prof_dir / "keyboard0"
            dev.mkdir()
            (dev / "mode").write_text("static\n")
            (dev / "color").write_text("00ff88\n")
            (dev / "brightness").write_text("200\n")
            (dev / "effect_id").write_text("1\n")
            args = mock.Mock(seconds=0)
            with mock.patch.object(cli, "PROFILE_DIR", prof_dir), \
                 mock.patch.object(cli, "find_device", return_value=dev), \
                 mock.patch.object(cli, "start_keepalive") as m_ka:
                cli.cmd_rgb_timeout(args)
            m_ka.assert_called_once_with(0)
            saved = json.loads((prof_dir / "default.json").read_text())
            self.assertEqual(saved["timeout"], 0)
            self.assertEqual(saved["mode"], "static")

    def test_cmd_rgb_timeout_never_off_wakes_asleep_keyboard_without_clobbering_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof_dir = Path(tmp)
            dev = prof_dir / "keyboard0"
            dev.mkdir()
            (dev / "mode").write_text("off\n")
            (dev / "brightness").write_text("200\n")
            (prof_dir / "default.json").write_text(json.dumps({
                "mode": "static",
                "color": "00ff88",
                "brightness": "200",
                "timeout": 15,
            }))
            args = mock.Mock(seconds=0)
            with mock.patch.object(cli, "PROFILE_DIR", prof_dir), \
                 mock.patch.object(cli, "find_device", return_value=dev), \
                 mock.patch.object(cli, "_restore_static_default") as m_restore, \
                 mock.patch.object(cli, "start_keepalive") as m_ka:
                cli.cmd_rgb_timeout(args)
            m_restore.assert_called_once_with(dev)
            m_ka.assert_called_once_with(0)
            saved = json.loads((prof_dir / "default.json").read_text())
            self.assertEqual(saved["timeout"], 0)
            self.assertEqual(saved["mode"], "static")


if __name__ == "__main__":
    unittest.main()
