# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for custom fan curve interpolation and persistence."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.data import (
    DEFAULT_FAN_CURVE,
    FAN_CURVE_CRITICAL_TEMP_C,
    interpolate_fan_curve,
    load_fan_curve,
    save_fan_curve,
)


class FanCurveTests(unittest.TestCase):
    def test_interpolate_clamps_bounds(self):
        pts = [[40, 25], [55, 40], [70, 65], [85, 100]]
        self.assertEqual(interpolate_fan_curve(pts, 20), 25)
        self.assertEqual(interpolate_fan_curve(pts, 40), 25)
        self.assertEqual(interpolate_fan_curve(pts, 85), 100)

    def test_interpolate_midpoint(self):
        pts = [[40, 20], [60, 60]]
        self.assertEqual(interpolate_fan_curve(pts, 50), 40)

    def test_critical_temp_forces_100(self):
        pts = [[40, 10], [85, 30]]
        self.assertEqual(interpolate_fan_curve(pts, FAN_CURVE_CRITICAL_TEMP_C), 100)
        self.assertEqual(interpolate_fan_curve(pts, 98), 100)

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fan-curve.json"
            curve = {
                "enabled": True,
                "cpu": [[40, 30], [55, 50], [70, 75], [85, 100]],
                "gpu": [[40, 20], [55, 45], [70, 70], [85, 100]],
            }
            save_fan_curve(curve, path)
            loaded = load_fan_curve(path)
            self.assertEqual(loaded, curve)

    def test_load_corrupt_falls_back_to_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fan-curve.json"
            path.write_text("{not valid json")
            self.assertEqual(load_fan_curve(path), DEFAULT_FAN_CURVE)


if __name__ == "__main__":
    unittest.main()
