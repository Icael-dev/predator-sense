import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import data as app_data


class AppDataTests(unittest.TestCase):
    def test_read_app_version_matches_version_file(self):
        expected = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(app_data.read_app_version(), expected)

    def test_format_battery_capacity_energy_and_charge(self):
        cur, des, pct = app_data.format_battery_capacity(
            {"energy_full": "72000000", "energy_full_design": "90000000"}
        )
        self.assertEqual(cur, "72.0 Wh")
        self.assertEqual(des, "90.0 Wh")
        self.assertAlmostEqual(pct, 80.0)

        cur, des, pct = app_data.format_battery_capacity(
            {"charge_full": "4000000", "charge_full_design": "5000000"}
        )
        self.assertEqual(cur, "4000 mAh")
        self.assertEqual(des, "5000 mAh")
        self.assertAlmostEqual(pct, 80.0)

        self.assertEqual(app_data.format_battery_capacity({}), ("Unavailable", "Unavailable", None))

    def test_read_gaming_misc_and_bg_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gdir = root / "gaming0"
            gdir.mkdir()
            (gdir / "lcd_overdrive").write_text("1\n")
            (gdir / "boot_sound").write_text("0\n")
            log_file = root / "background.log"
            log_file.write_text("a\nb\nc\n")
            link = root / "link.log"
            link.symlink_to(log_file)

            with mock.patch.object(app_data, "GAMING_SYSFS", gdir):
                self.assertEqual(app_data.read_gaming_misc(), {"lcd_overdrive": 1, "boot_sound": 0})
            with mock.patch.object(app_data, "BG_LOG_PATH", log_file):
                self.assertEqual(app_data.read_bg_log(lines=2), "b\nc")
            with mock.patch.object(app_data, "BG_LOG_PATH", link):
                self.assertIn("no background worker logs", app_data.read_bg_log())

    def test_collect_snapshot_monitoring_only_without_client(self):
        monitor = app_data.SystemMonitor()
        with mock.patch.object(app_data, "read_gaming_misc", return_value={}):
            snap = app_data.collect_snapshot(None, monitor)
        self.assertIn("metrics", snap)
        self.assertEqual(snap["temps"], {})
        self.assertEqual(snap["choices"], [])
        self.assertFalse(snap["lightbar_present"])
        self.assertIn("backlight", snap)
        self.assertEqual(snap["cpu_detail"], {})

    def test_parse_cpu_list(self):
        self.assertEqual(app_data.parse_cpu_list("0-3,5,7-8"), (0, 1, 2, 3, 5, 7, 8))
        self.assertEqual(app_data.parse_cpu_list(""), ())
        self.assertEqual(app_data.parse_cpu_list("invalid"), ())

    def test_cpu_telemetry_tracker_hybrid_and_epp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = root / "proc"
            sysr = root / "sys"
            proc.mkdir()
            (sysr / "devices/cpu_core").mkdir(parents=True)
            (sysr / "devices/cpu_atom").mkdir(parents=True)
            (sysr / "devices/cpu_core/cpus").write_text("0-1\n")
            (sysr / "devices/cpu_atom/cpus").write_text("2\n")
            (proc / "cpuinfo").write_text("model name\t: Test Hybrid CPU\n")
            for idx in (0, 1, 2):
                cdir = sysr / f"devices/system/cpu/cpu{idx}"
                (cdir / "topology").mkdir(parents=True)
                (cdir / "cpufreq").mkdir(parents=True)
                (cdir / "topology/physical_package_id").write_text("0\n")
                (cdir / "topology/core_id").write_text(f"{idx}\n")
                (cdir / "cpufreq/scaling_cur_freq").write_text("2400000\n")
            p0 = sysr / "devices/system/cpu/cpufreq/policy0"
            p0.mkdir(parents=True)
            (p0 / "scaling_driver").write_text("intel_pstate\n")
            (p0 / "scaling_governor").write_text("powersave\n")
            (p0 / "energy_performance_preference").write_text("balance_performance\n")
            (p0 / "energy_performance_available_preferences").write_text("performance balance_performance power\n")

            (proc / "stat").write_text(
                "cpu  100 0 100 800 0 0 0 0\n"
                "cpu0 50 0 50 400 0 0 0 0\n"
                "cpu1 25 0 25 450 0 0 0 0\n"
                "cpu2 10 0 10 480 0 0 0 0\n"
            )
            tracker = app_data.CpuTelemetryTracker(proc_root=proc, sys_root=sysr)
            first = tracker.read()
            self.assertEqual(first["model_name"], "Test Hybrid CPU")
            self.assertTrue(first["is_hybrid"])
            self.assertEqual(first["p_cores"], (0, 1))
            self.assertEqual(first["e_cores"], (2,))
            self.assertEqual(first["epp"], "balance_performance")
            self.assertEqual(first["per_core_usage"], ())

            (proc / "stat").write_text(
                "cpu  200 0 200 1000 0 0 0 0\n"
                "cpu0 100 0 100 400 0 0 0 0\n"
                "cpu1 50 0 50 500 0 0 0 0\n"
                "cpu2 20 0 20 560 0 0 0 0\n"
            )
            second = tracker.read()
            self.assertEqual(len(second["per_core_usage"]), 3)
            self.assertAlmostEqual(second["per_core_usage"][0], 100.0)
            self.assertEqual(second["avg_freq_mhz"], 2400.0)

    def test_read_and_set_backlight(self):
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "intel_backlight"
            fw = root / "nvidia_wmi_ec_backlight"
            raw.mkdir()
            fw.mkdir()
            (raw / "type").write_text("raw\n")
            (raw / "max_brightness").write_text("100\n")
            (raw / "brightness").write_text("50\n")
            (fw / "type").write_text("firmware\n")
            (fw / "max_brightness").write_text("200\n")
            (fw / "actual_brightness").write_text("100\n")

            info = app_data.read_backlight_info(root)
            self.assertEqual(info["name"], "nvidia_wmi_ec_backlight")
            self.assertEqual(info["percent"], 50)

            bad = app_data.set_backlight_percent("../escape", 50, sys_root=root)
            self.assertNotEqual(bad.returncode, 0)

            called = {}
            def fake_run(cmd, **_kw):
                called["cmd"] = cmd
                return subprocess.CompletedProcess(cmd, 0, "", "")

            with mock.patch("shutil.which", return_value="/usr/bin/busctl"):
                res = app_data.set_backlight_percent("nvidia_wmi_ec_backlight", 75, sys_root=root, runner=fake_run)
            self.assertEqual(res.returncode, 0)
            self.assertEqual(called["cmd"][-1], "150")

    def test_detect_power_managers_fail_closed(self):
        states = {
            "power-profiles-daemon.service": "active",
            "tuned.service": "inactive",
            "auto-cpufreq.service": "not-found",
            "system76-power.service": "failed",
            "tlp.service": "",
        }
        pms = app_data.detect_power_managers(state_query=lambda u: states.get(u, "unknown"))
        by_name = {p["name"]: p for p in pms}
        self.assertTrue(by_name["power-profiles-daemon"]["active"])
        self.assertFalse(by_name["tuned"]["active"])
        self.assertFalse(by_name["tuned"]["unknown"])
        self.assertTrue(by_name["system76-power"]["unknown"])
        self.assertTrue(by_name["tlp"]["unknown"])

    def test_read_battery_extras(self):
        with tempfile.TemporaryDirectory() as tmp:
            bat = Path(tmp) / "BAT1"
            bat.mkdir()
            (bat / "cycle_count").write_text("42\n")
            (bat / "temp").write_text("315\n")
            (bat / "charge_control_start_threshold").write_text("40\n")
            (bat / "charge_behaviour").write_text("[auto] inhibit-charge\n")
            extras = app_data.read_battery_extras(str(bat))
            self.assertEqual(extras["cycle_count"], 42)
            self.assertAlmostEqual(extras["temp_c"], 31.5)
            self.assertEqual(extras["charge_start_threshold"], 40)
            self.assertIn("auto", extras["charge_behaviour"])

    def test_read_bg_status_detects_error_and_ignores_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pid_file = root / "background.pid"
            log_file = root / "background.log"
            pid_file.write_text("999999\n")
            log_file.write_text("[2026-12-20 17:40:00] started animation 'comet'\n[2026-12-20 17:40:01] hardware commit failed for 'comet': EIO\n")
            with mock.patch.object(app_data, "BG_PID_PATH", pid_file), \
                 mock.patch.object(app_data, "BG_LOG_PATH", log_file):
                st = app_data.read_bg_status()
            self.assertFalse(st["running"])
            self.assertIn("hardware commit failed", st["last_error"])

            link = root / "link.log"
            link.symlink_to(log_file)
            with mock.patch.object(app_data, "BG_PID_PATH", pid_file), \
                 mock.patch.object(app_data, "BG_LOG_PATH", link):
                st2 = app_data.read_bg_status()
            self.assertIsNone(st2["last_error"])

    def test_read_memory_details_and_zram(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = root / "proc"
            sysr = root / "sys"
            proc.mkdir()
            (sysr / "block/zram0").mkdir(parents=True)
            (proc / "meminfo").write_text(
                "MemTotal:       16000000 kB\n"
                "MemAvailable:    4000000 kB\n"
                "Cached:          3000000 kB\n"
                "Buffers:          500000 kB\n"
                "Shmem:           1000000 kB\n"
                "SReclaimable:     300000 kB\n"
                "Dirty:              4096 kB\n"
                "Committed_AS:   20000000 kB\n"
                "SwapTotal:       8000000 kB\n"
                "SwapFree:        6000000 kB\n"
            )
            (proc / "swaps").write_text(
                "Filename\tType\tSize\tUsed\tPriority\n"
                "/dev/zram0\tpartition\t8000000\t2000000\t100\n"
            )
            (sysr / "block/zram0/comp_algorithm").write_text("lzo [zstd] lz4\n")
            (sysr / "block/zram0/mm_stat").write_text("4000000 1000000 1200000 0 0 0 0\n")

            d = app_data.read_memory_details(proc_root=proc, sys_root=sysr)
            self.assertAlmostEqual(d["used_percent"], 75.0)
            self.assertAlmostEqual(d["swap_percent"], 25.0)
            self.assertEqual(d["zram"]["algorithm"], "zstd")
            self.assertAlmostEqual(d["zram"]["ratio"], 4.0)
            self.assertEqual(len(d["swaps"]), 1)

    def test_read_all_gpus_skips_nvidia_smi_when_suspended(self):
        with tempfile.TemporaryDirectory() as tmp:
            sysr = Path(tmp) / "sys"
            for name, vid, rt in (("card0", "0x10de", "suspended"), ("card1", "0x8086", "active")):
                dev = sysr / f"class/drm/{name}/device"
                dev.mkdir(parents=True)
                (dev / "vendor").write_text(f"{vid}\n")
                (dev / "power").mkdir()
                (dev / "power/runtime_status").write_text(f"{rt}\n")
                drv = sysr / f"drivers/{'nvidia' if vid == '0x10de' else 'i915'}"
                drv.mkdir(parents=True, exist_ok=True)
                (dev / "driver").symlink_to(drv)
            with mock.patch.object(app_data, "_query_nvidia_smi") as m_nv:
                gpus = app_data.read_all_gpus(sys_root=sysr)
            m_nv.assert_not_called()
            self.assertEqual(len(gpus), 2)
            self.assertEqual(gpus[0]["runtime_status"], "suspended")

    def test_read_loadavg_and_hwmon_temps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = root / "proc"
            sysr = root / "sys"
            proc.mkdir()
            (proc / "loadavg").write_text("1.25 0.90 0.75 2/500 1234\n")
            la = app_data.read_loadavg(proc)
            self.assertAlmostEqual(la["load_1m"], 1.25)
            self.assertEqual(la["tasks"], 500)

            h = sysr / "class/hwmon/hwmon0"
            h.mkdir(parents=True)
            (h / "name").write_text("coretemp\n")
            (h / "temp1_input").write_text("55000\n")
            (h / "temp1_label").write_text("Package id 0\n")
            (h / "temp2_input").write_text("52000\n")
            (h / "temp2_label").write_text("Core 0\n")
            (h / "temp3_input").write_text("60000\n")
            (h / "temp3_label").write_text("Core 1\n")
            temps = app_data.read_all_hwmon_temps(sysr)
            labels = {t["label"]: t["temp_c"] for t in temps}
            self.assertEqual(labels["Package id 0"], 55.0)
            self.assertEqual(labels["Peak Core (2 cores)"], 60.0)

    def test_read_keymap_and_kb_live_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            km = root / "keymap.json"
            km.write_text('{"keys": {"Ctrl": 0, "LShift": 1, "RShift": 85, "Num0": 108, "A": 20}}')
            parsed = app_data.read_keymap(km)
            self.assertEqual(parsed["lshift"], 1)
            self.assertEqual(parsed["rshift"], 85)
            self.assertEqual(parsed["num0"], 108)

            kb = root / "keyboard0"
            kb.mkdir()
            (kb / "mode").write_text("perkey\n")
            (kb / "color").write_text("#00b0c8\n")
            (kb / "brightness").write_text("200\n")
            (kb / "frame").write_bytes(bytes([10, 20, 30]) * 128)
            live = app_data.read_kb_live_state(kb)
            self.assertEqual(live["mode"], "perkey")
            self.assertEqual(live["brightness"], 200)
            self.assertEqual(len(live["frame"]), 384)

    def test_storage_tracker_hotplug_usb_and_unescape(self):
        import shutil
        from collections import namedtuple

        Usage = namedtuple("Usage", ["total", "used", "free"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = root / "proc"
            sysr = root / "sys"
            proc.mkdir()
            # Internal NVMe
            nv = sysr / "block/nvme0n1"
            (nv / "device").mkdir(parents=True)
            (nv / "size").write_text("2000000\n")
            (nv / "removable").write_text("0\n")
            (nv / "device/model").write_text("NVMe SSD\n")
            # Hot-plugged USB stick
            usb = sysr / "block/sda"
            (usb / "device").mkdir(parents=True)
            (usb / "size").write_text("100000\n")
            (usb / "removable").write_text("1\n")
            (usb / "device/vendor").write_text("SanDisk\n")
            (usb / "device/model").write_text("Cruzer\n")
            # Empty card reader (size 0 -> skipped)
            empty = sysr / "block/sdb"
            empty.mkdir(parents=True)
            (empty / "size").write_text("0\n")
            (empty / "removable").write_text("1\n")

            (proc / "diskstats").write_text(
                "259 0 nvme0n1 10 0 100 0 20 0 200 0 0 0 0\n"
                "8 0 sda 5 0 50 0 2 0 10 0 0 0 0\n"
            )
            (proc / "mounts").write_text(
                "/dev/nvme0n1p2 / ext4 rw 0 0\n"
                "/dev/sda1 /run/media/user/MY\\040USB exfat rw 0 0\n"
                "/dev/nvme0n1p1 /boot/efi vfat rw 0 0\n"
            )
            tracker = app_data.StorageTracker(proc_root=proc, sys_root=sysr)
            with mock.patch.object(shutil, "disk_usage", return_value=Usage(1000, 400, 600)):
                snap = tracker.read()

            disk_names = [d["name"] for d in snap["disks"]]
            self.assertEqual(disk_names, ["nvme0n1", "sda"])
            self.assertFalse(snap["disks"][0]["removable"])
            self.assertTrue(snap["disks"][1]["removable"])
            self.assertEqual(snap["disks"][1]["model"], "SanDisk Cruzer")

            mounts = {m["mount"]: m for m in snap["mounts"]}
            self.assertIn("/", mounts)
            self.assertIn("/run/media/user/MY USB", mounts)
            self.assertNotIn("/boot/efi", mounts)
            self.assertFalse(mounts["/"]["removable"])
            self.assertTrue(mounts["/run/media/user/MY USB"]["removable"])

    def test_detect_and_set_fan_control_backends(self):
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. No PWM -> honest readonly
            ro_hw = root / "ro/class/hwmon/hwmon0"
            ro_hw.mkdir(parents=True)
            (ro_hw / "name").write_text("acer\n")
            (ro_hw / "fan1_input").write_text("2000\n")
            no_gm = root / "no_gaming"
            info_ro = app_data.detect_fan_control(sys_root=root / "ro", gaming_sysfs=no_gm, linuwu_paths=())
            self.assertFalse(info_ro["available"])
            self.assertEqual(info_ro["mode"], "readonly")
            self.assertNotEqual(app_data.set_fan_control_mode("max", info_ro).returncode, 0)

            # 1b. predatorsense-wmbh backend (gaming0/fan_mode + fan_speed)
            gm = root / "gaming0"
            gm.mkdir()
            (gm / "fan_mode").write_text("auto\n")
            (gm / "fan_speed").write_text("0,0\n")
            info_wmbh = app_data.detect_fan_control(sys_root=root / "ro", gaming_sysfs=gm, linuwu_paths=())
            self.assertTrue(info_wmbh["available"])
            self.assertEqual(info_wmbh["backend"], "predatorsense-wmbh")
            self.assertEqual(info_wmbh["mode"], "auto")
            self.assertEqual(app_data.set_fan_control_mode("max", info_wmbh).returncode, 0)
            self.assertEqual((gm / "fan_mode").read_text().strip(), "max")
            self.assertEqual(app_data.set_fan_control_mode("manual", info_wmbh, cpu_pct=55, gpu_pct=75).returncode, 0)
            self.assertEqual((gm / "fan_speed").read_text().strip(), "55,75")

            # 2. hwmon PWM backend
            rw_hw = root / "rw/class/hwmon/hwmon0"
            rw_hw.mkdir(parents=True)
            (rw_hw / "name").write_text("acer\n")
            (rw_hw / "pwm1_enable").write_text("2\n")
            (rw_hw / "pwm1").write_text("128\n")
            (rw_hw / "pwm2_enable").write_text("2\n")
            (rw_hw / "pwm2").write_text("128\n")
            info_pwm = app_data.detect_fan_control(sys_root=root / "rw", gaming_sysfs=no_gm, linuwu_paths=())
            self.assertTrue(info_pwm["available"])
            self.assertEqual(info_pwm["backend"], "hwmon-pwm")
            self.assertEqual(info_pwm["mode"], "auto")

            res = app_data.set_fan_control_mode("manual", info_pwm, cpu_pct=80, gpu_pct=50)
            self.assertEqual(res.returncode, 0)
            self.assertEqual((rw_hw / "pwm1_enable").read_text().strip(), "1")
            self.assertEqual((rw_hw / "pwm1").read_text().strip(), "204")
            self.assertEqual((rw_hw / "pwm2").read_text().strip(), "128")

            # 3. linuwu-sense backend
            lin = root / "fan_speed"
            lin.write_text("0,0\n")
            info_lin = app_data.detect_fan_control(sys_root=root / "ro", gaming_sysfs=no_gm, linuwu_paths=(lin,))
            self.assertTrue(info_lin["available"])
            self.assertEqual(info_lin["backend"], "linuwu-sense")
            self.assertEqual(info_lin["mode"], "auto")
            res2 = app_data.set_fan_control_mode("manual", info_lin, cpu_pct=70, gpu_pct=65)
            self.assertEqual(res2.returncode, 0)
            self.assertEqual(lin.read_text().strip(), "70,65")
            res3 = app_data.set_fan_control_mode("max", info_lin)
            self.assertEqual(res3.returncode, 0)
            self.assertEqual(lin.read_text().strip(), "100,100")

    def test_read_and_write_anim_speed_clamped_and_symlink_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / "anim_speed"
            self.assertEqual(app_data.read_anim_speed(p), 1.0)
            self.assertEqual(app_data.write_anim_speed(2.25, p), 2.25)
            self.assertEqual(app_data.read_anim_speed(p), 2.25)
            self.assertEqual(app_data.write_anim_speed(99.9, p), 10.0)
            self.assertEqual(app_data.read_anim_speed(p), 3.0)
            self.assertEqual(app_data.write_anim_speed(0.01, p), 0.25)
            self.assertEqual(app_data.read_anim_speed(p), 0.25)

            link = root / "link_speed"
            link.symlink_to(p)
            self.assertEqual(app_data.read_anim_speed(link), 1.0)

    def test_anim_color_and_supports_color_ast(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / "anim_color"
            self.assertIsNone(app_data.read_anim_color(p))
            self.assertEqual(app_data.write_anim_color("#00B0C8", p), "#00b0c8")
            self.assertEqual(app_data.read_anim_color(p), "#00b0c8")
            self.assertIsNone(app_data.write_anim_color("not-a-color", p))

            link = root / "link_color"
            link.symlink_to(p)
            self.assertIsNone(app_data.read_anim_color(link))
            self.assertIsNone(app_data.write_anim_color("#ff0000", link))

            yes_py = root / "yes.py"
            yes_py.write_text("SUPPORTS_COLOR = True\ndef render(t, n, k): return b''\n")
            no_py = root / "no.py"
            no_py.write_text("SUPPORTS_COLOR = False\ndef render(t, n, k): return b''\n")
            self.assertTrue(app_data.animation_supports_color(yes_py))
            self.assertFalse(app_data.animation_supports_color(no_py))


if __name__ == "__main__":
    unittest.main()
