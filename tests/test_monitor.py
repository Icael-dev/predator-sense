import json
import tempfile
import unittest
from pathlib import Path

from predatorsense_monitor import SystemMonitor, ThermalAlert, collect_diagnostics


class SystemMonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.proc = self.root / "proc"
        self.sys = self.root / "sys"
        self.proc.mkdir()
        self.sys.mkdir()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_snapshot_reads_memory_uptime_and_cpu_delta(self):
        (self.proc / "meminfo").write_text(
            "MemTotal:       1000 kB\nMemAvailable:    250 kB\n"
        )
        (self.proc / "uptime").write_text("123.50 42.00\n")
        stat = self.proc / "stat"
        stat.write_text("cpu 100 0 50 850 0 0 0 0\n")
        monitor = SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                                root_path=self.root)

        first = monitor.snapshot()
        self.assertIsNone(first["cpu_percent"])
        self.assertEqual(first["memory"]["total_bytes"], 1_024_000)
        self.assertEqual(first["memory"]["used_percent"], 75.0)
        self.assertEqual(first["uptime_seconds"], 123.5)

        stat.write_text("cpu 150 0 70 870 0 5 5 0\n")
        second = monitor.snapshot()
        self.assertEqual(second["cpu_percent"], 80.0)

    def test_snapshot_reports_missing_sources_as_unavailable(self):
        metrics = SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                                root_path=self.root).snapshot()

        self.assertIsNone(metrics["cpu_percent"])
        self.assertIsNone(metrics["memory"]["used_percent"])
        self.assertEqual(metrics["gpus"], [])
        json.dumps(metrics)

    def test_snapshot_reads_gpu_metrics_from_drm_sysfs(self):
        device = self.sys / "class/drm/card0/device"
        device.mkdir(parents=True)
        (device / "vendor").write_text("0x10de\n")
        (device / "device").write_text("0x28e0\n")
        (device / "gpu_busy_percent").write_text("37\n")
        (device / "mem_info_vram_used").write_text("1073741824\n")
        (device / "mem_info_vram_total").write_text("8589934592\n")

        metrics = SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                                root_path=self.root).snapshot()

        self.assertEqual(metrics["gpus"], [{
            "card": "card0",
            "vendor": "0x10de",
            "device": "0x28e0",
            "utilization_percent": 37,
            "vram_used_bytes": 1_073_741_824,
            "vram_total_bytes": 8_589_934_592,
        }])

    def test_capabilities_only_report_interfaces_that_exist(self):
        ps = self.sys / "class/predatorsense"
        (ps / "keyboard0").mkdir(parents=True)
        (ps / "battery0").mkdir()

        diagnostics = collect_diagnostics(
            proc_root=self.proc, sys_root=self.sys, root_path=self.root,
        )

        self.assertEqual(diagnostics["predatorsense"]["status"], "available")
        self.assertEqual(
            diagnostics["predatorsense"]["components"],
            {"keyboard": "available", "battery": "available",
             "gaming": "not_detected", "lightbar": "not_detected"},
        )
        json.dumps(diagnostics)


class ThermalAlertTests(unittest.TestCase):
    def test_alert_uses_hysteresis_to_avoid_flicker(self):
        alert = ThermalAlert(threshold_c=85, hysteresis_c=5)

        self.assertFalse(alert.update(84))
        self.assertTrue(alert.update(85))
        self.assertTrue(alert.update(82))
        self.assertFalse(alert.update(80))

    def test_missing_temperature_does_not_change_alert_state(self):
        alert = ThermalAlert(threshold_c=85, hysteresis_c=5)
        self.assertTrue(alert.update(90))
        self.assertTrue(alert.update(None))


if __name__ == "__main__":
    unittest.main()