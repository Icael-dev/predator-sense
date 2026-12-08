import json
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "tui"))

from client import KeyboardLayout, frame_to_rgb, rgb_to_frame


class KeyboardLayoutTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.device = self.root / "keyboard0"
        info = self.device / "info"
        info.mkdir(parents=True)
        (info / "num_cells").write_text("96\n")
        self.keymap = self.root / "keymap.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_unknown_layout_uses_a_generic_grid_for_detected_cell_count(self):
        self.keymap.write_text(json.dumps({"keys": {}}))

        layout = KeyboardLayout(self.keymap, device=self.device)

        self.assertEqual(layout.num_cells, 96)
        self.assertEqual(layout.cell_order, "row-major")
        self.assertEqual(layout.rows, 8)
        self.assertEqual(layout.cell_of(11, 7), 95)

    def test_matching_keymap_geometry_controls_cell_order(self):
        self.keymap.write_text(json.dumps({
            "num_cells": 128,
            "rows": 6,
            "columns": 22,
            "cell_order": "column-major-bottom-up",
            "keys": {},
        }))

        layout = KeyboardLayout(self.keymap, device=self.device, num_cells=128)

        self.assertEqual(layout.cell_of(0, 0), 5)
        self.assertEqual(layout.cell_of(0, 5), 0)
        self.assertIsNone(layout.cell_of(21, 0))

    def test_rgb_frame_helpers_use_the_requested_cell_count(self):
        rgb = [(1, 2, 3), (4, 5, 6)]

        frame = rgb_to_frame(rgb, 2)

        self.assertEqual(len(frame), 6)
        self.assertEqual(frame_to_rgb(frame, 2), rgb)


if __name__ == "__main__":
    unittest.main()