import argparse
import importlib.machinery
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CLI_DIR = PROJECT_ROOT / "cli"
sys.path.insert(0, str(CLI_DIR))

loader = importlib.machinery.SourceFileLoader(
    "predatorsense_cli_for_tests", str(CLI_DIR / "predatorsense")
)
spec = importlib.util.spec_from_loader(loader.name, loader)
cli = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = cli
loader.exec_module(cli)


class DeviceAwareCliTests(unittest.TestCase):
    def test_solid_frame_uses_the_detected_cell_count(self):
        frame = cli.frame_from_solid(1, 2, 3, 2)

        self.assertEqual(frame, bytes((1, 2, 3, 1, 2, 3)))

    def test_hex_frame_requires_the_detected_size(self):
        frame = cli.frame_from_hex("010203040506", 2)

        self.assertEqual(frame, bytes((1, 2, 3, 4, 5, 6)))
        with self.assertRaises(SystemExit):
            cli.frame_from_hex("010203", 2)

    def test_rgb_static_runs_without_profile_state(self):
        args = argparse.Namespace(color="#123456", brightness=None, timeout=0)
        device = Path("/sys/class/predatorsense/keyboard0")

        with (
            patch.object(cli, "stop_background") as stop_background,
            patch.object(cli, "find_device", return_value=device),
            patch.object(cli, "write_text_attr") as write_text_attr,
            patch.object(cli, "commit") as commit,
            patch.object(cli, "save_default") as save_default,
            patch.object(cli, "start_keepalive") as start_keepalive,
        ):
            cli.cmd_rgb_static(args)

        stop_background.assert_called_once_with()
        self.assertEqual(write_text_attr.call_args_list[0].args, (device, "mode", "static"))
        self.assertEqual(write_text_attr.call_args_list[1].args, (device, "color", "#123456"))
        commit.assert_called_once_with(device)
        save_default.assert_called_once_with(device, timeout=0)
        start_keepalive.assert_called_once_with(0)


if __name__ == "__main__":
    unittest.main()