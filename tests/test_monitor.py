import json
import tempfile
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import patch

from predatorsense_monitor import (
    SystemMonitor, ThermalAlert, assess_model, collect_capabilities,
    collect_diagnostics, collect_doctor, format_bytes, format_diagnostics,
    format_doctor, sparkline,
)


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
        hwmon = device / "hwmon/hwmon0"
        hwmon.mkdir(parents=True)
        (hwmon / "freq1_input").write_text("1500000000\n")
        (hwmon / "power1_average").write_text("125000000\n")

        metrics = SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                                root_path=self.root).snapshot()

        self.assertEqual(metrics["gpus"], [{
            "card": "card0",
            "vendor": "0x10de",
            "device": "0x28e0",
            "driver": None,
            "runtime_status": None,
            "utilization_percent": 37,
            "vram_used_bytes": 1_073_741_824,
            "vram_total_bytes": 8_589_934_592,
            "frequency_mhz": 1500.0,
            "power_watts": 125.0,
        }])

    def test_gpu_frequency_and_power_are_optional_and_validated(self):
        device = self.sys / "class/drm/card0/device"
        device.mkdir(parents=True)
        (device / "vendor").write_text("0x1002\n")
        (device / "gt_cur_freq_mhz").write_text("1800\n")
        hwmon = device / "hwmon/hwmon0"
        hwmon.mkdir(parents=True)
        (hwmon / "power1_input").write_text("210000000\n")

        gpu = SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                            root_path=self.root)._gpus()[0]

        self.assertEqual(gpu["frequency_mhz"], 1800.0)
        self.assertEqual(gpu["power_watts"], 210.0)

        (device / "gt_cur_freq_mhz").write_text("-1\n")
        (hwmon / "power1_input").write_text("invalid\n")
        gpu = SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                            root_path=self.root)._gpus()[0]
        self.assertIsNone(gpu["frequency_mhz"])
        self.assertIsNone(gpu["power_watts"])

    def test_network_rates_ignore_loopback_traffic(self):
        net = self.proc / "net"
        net.mkdir()
        net_dev = net / "dev"
        monitor = SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                                root_path=self.root)
        with patch("predatorsense_monitor.time.monotonic", side_effect=[10.0, 12.0]):
            net_dev.write_text(
                "Inter-| Receive | Transmit\n"
                " face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n"
                " lo: 9000 0 0 0 0 0 0 0 9000 0 0 0 0 0 0 0\n"
                "eth0: 100 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0\n"
            )
            self.assertIsNone(monitor._network()["rx_bytes_per_second"])
            net_dev.write_text(
                "Inter-| Receive | Transmit\n"
                " face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n"
                " lo: 19000 0 0 0 0 0 0 0 19000 0 0 0 0 0 0 0\n"
                "eth0: 200 0 0 0 0 0 0 0 250 0 0 0 0 0 0 0\n"
            )
            self.assertEqual(monitor._network(), {
                "rx_bytes_per_second": 50.0,
                "tx_bytes_per_second": 25.0,
            })

    def test_malformed_sources_and_missing_disk_are_unavailable(self):
        (self.proc / "stat").write_text("not cpu data\n")
        (self.proc / "meminfo").write_text("MemTotal: invalid kB\n")
        (self.proc / "uptime").write_text("unknown\n")
        monitor = SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                                root_path=self.root / "missing")

        metrics = monitor.snapshot()

        self.assertIsNone(metrics["cpu_percent"])
        self.assertIsNone(metrics["memory"]["used_percent"])
        self.assertIsNone(metrics["uptime_seconds"])
        self.assertIsNone(metrics["disk"]["used_percent"])
        self.assertIsNone(metrics["network"]["rx_bytes_per_second"])

    def test_gpu_ignores_connector_nodes_and_invalid_counters(self):
        device = self.sys / "class/drm/card0/device"
        device.mkdir(parents=True)
        (device / "vendor").write_text("0x1002\n")
        (device / "gpu_busy_percent").write_text("101\n")
        (device / "mem_info_vram_used").write_text("bad\n")
        connector = self.sys / "class/drm/card0-HDMI-A-1"
        connector.mkdir(parents=True)

        gpus = SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                             root_path=self.root)._gpus()

        self.assertEqual(len(gpus), 1)
        self.assertIsNone(gpus[0]["utilization_percent"])
        self.assertIsNone(gpus[0]["vram_used_bytes"])

    def test_process_count_counts_only_numeric_proc_directories(self):
        (self.proc / "123").mkdir()
        (self.proc / "456").mkdir()
        (self.proc / "cpuinfo").write_text("processor\n")

        self.assertEqual(
            SystemMonitor(proc_root=self.proc, sys_root=self.sys,
                          root_path=self.root)._process_count(),
            2,
        )

    def test_capabilities_only_report_interfaces_that_exist(self):
        ps = self.sys / "class/predatorsense"
        (ps / "keyboard0").mkdir(parents=True)
        (ps / "battery0").mkdir()

        diagnostics = collect_diagnostics(
            proc_root=self.proc, sys_root=self.sys, root_path=self.root,
        )

        predator = diagnostics["sources"]["predatorsense"]
        self.assertEqual(predator["status"], "detected")
        self.assertEqual(predator["validation"], "not_assessed")
        self.assertEqual(
            predator["components"],
            {"keyboard": "detected", "battery": "detected",
             "gaming": "not_detected", "lightbar": "not_detected"},
        )
        json.dumps(diagnostics)
        human_report = format_diagnostics(diagnostics)
        self.assertIn("hardware validation not assessed", human_report)
        self.assertIn("Memory:", human_report)
        self.assertIn("Root filesystem:", human_report)

    def test_model_assessment_is_informational_and_never_gates_controls(self):
        detected = assess_model("Acer Predator Example")
        missing = assess_model(None)

        self.assertEqual(detected["status"], "detected")
        self.assertEqual(detected["product_name"], "Acer Predator Example")
        self.assertEqual(detected["validation"], "not_assessed")
        self.assertNotIn("probe_allowed", detected)
        self.assertEqual(missing["status"], "unknown")
        self.assertEqual(missing["validation"], "not_assessed")

    def test_diagnostics_report_model_without_probe_policy(self):
        dmi = self.sys / "class/dmi/id"
        dmi.mkdir(parents=True)
        (dmi / "product_name").write_text("Acer Predator Example\n")

        report = collect_diagnostics(
            proc_root=self.proc, sys_root=self.sys, root_path=self.root,
        )

        self.assertEqual(report["compatibility"]["status"], "detected")
        self.assertEqual(report["compatibility"]["product_name"], "Acer Predator Example")
        self.assertIn("Model: Acer Predator Example", format_diagnostics(report))
        self.assertNotIn("probe blocked", format_diagnostics(report))

    def test_doctor_does_not_gate_by_model_name(self):
        dmi = self.sys / "class/dmi/id"
        dmi.mkdir(parents=True)
        (dmi / "product_name").write_text("Acer Predator Example\n")
        (self.sys / "module/predatorsense").mkdir(parents=True)
        apply = self.sys / "class/predatorsense/keyboard0/apply"
        apply.parent.mkdir(parents=True)
        apply.write_text("0\n")

        report = collect_doctor(
            proc_root=self.proc, sys_root=self.sys,
            systemd_query=lambda _unit, _user: "active",
        )
        checks = {check["name"]: check for check in report["checks"]}

        self.assertTrue(report["ok"])
        self.assertEqual(checks["model"]["status"], "pass")
        self.assertIn("not gated by model name", checks["model"]["details"])
        self.assertEqual(checks["module"]["status"], "pass")
        self.assertEqual(checks["sysfs"]["status"], "pass")
        self.assertEqual(checks["permissions"]["status"], "pass")
        self.assertEqual(checks["service:predatorsense-restore.service"]["status"], "pass")
        self.assertIn("Acer Predator Example", format_doctor(report))

    def test_doctor_warns_when_dmi_model_is_unavailable_without_blocking(self):
        dmi = self.sys / "class/dmi/id"
        dmi.mkdir(parents=True)
        (self.sys / "module/predatorsense").mkdir(parents=True)
        (self.sys / "class/predatorsense/keyboard0").mkdir(parents=True)

        report = collect_doctor(
            proc_root=self.proc, sys_root=self.sys,
            systemd_query=lambda _unit, _user: "active",
        )
        model_check = next(check for check in report["checks"] if check["name"] == "model")

        self.assertTrue(report["ok"])
        self.assertEqual(model_check["status"], "warn")
        self.assertIn("not gated by model name", model_check["details"])
        self.assertNotIn("FAIL", format_doctor(report))

    def test_diagnostics_can_sample_cpu_for_one_shot_reports(self):
        stat = self.proc / "stat"
        stat.write_text("cpu 100 0 50 850 0 0 0 0\n")

        def advance_cpu_sample(_interval):
            stat.write_text("cpu 150 0 70 870 0 5 5 0\n")

        with patch("predatorsense_monitor.time.sleep", side_effect=advance_cpu_sample):
            diagnostics = collect_diagnostics(
                proc_root=self.proc, sys_root=self.sys, root_path=self.root,
                sample_interval=0.1,
            )

        self.assertEqual(diagnostics["metrics"]["cpu_percent"], 80.0)

    def test_collect_capabilities_is_lightweight(self):
        (self.sys / "class/predatorsense/keyboard0").mkdir(parents=True)
        (self.proc / "stat").write_text("cpu  1 0 1 1 0 0 0 0 0 0\n")
        caps = collect_capabilities(proc_root=self.proc, sys_root=self.sys)
        self.assertNotIn("metrics", caps)
        self.assertEqual(caps["sources"]["cpu"], "detected")
        self.assertEqual(caps["sources"]["predatorsense"]["components"]["keyboard"], "detected")
        self.assertEqual(caps["sources"]["predatorsense"]["components"]["lightbar"], "not_detected")

    def test_doctor_reports_failed_and_unknown_services(self):
        states = {
            "predatorsense-perms.service": "active",
            "predatorsense-restore.service": "failed",
            "predatorsense-powerwatch.service": "unknown",
            "predatorsense-button.service": "active",
            "predatorsense-gamesync.service": "inactive",
        }
        report = collect_doctor(
            proc_root=self.proc, sys_root=self.sys,
            systemd_query=lambda unit, _user: states[unit],
        )
        by_name = {c["name"]: c for c in report["checks"]}
        self.assertEqual(by_name["service:predatorsense-perms.service"]["status"], "pass")
        self.assertEqual(by_name["service:predatorsense-restore.service"]["status"], "warn")
        self.assertIn("failed", by_name["service:predatorsense-restore.service"]["details"])
        self.assertEqual(by_name["service:predatorsense-powerwatch.service"]["status"], "warn")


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

    def test_rejects_invalid_thresholds(self):
        with self.assertRaises(ValueError):
            ThermalAlert(threshold_c=0)
        with self.assertRaises(ValueError):
            ThermalAlert(threshold_c=80, hysteresis_c=80)


class MonitorFormattingTests(unittest.TestCase):
    def test_formats_bytes_and_sparklines(self):
        self.assertEqual(format_bytes(None), "unavailable")
        self.assertEqual(format_bytes(1024), "1.0 KiB")
        self.assertEqual(sparkline(deque()), "—")
        line = sparkline(deque([0.0, 5.0, 10.0]))
        self.assertEqual(len(line), 3)
        self.assertEqual(line[0], "▁")
        self.assertEqual(line[-1], "█")


if __name__ == "__main__":
    unittest.main()