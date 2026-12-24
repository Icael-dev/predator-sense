# SPDX-License-Identifier: GPL-2.0-only
"""System Info page: PC identity, loaded kernel modules, services, and
RW / RO / MISSING feature readiness matrix inspired by predator-sense1."""
from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from app.data import read_app_version
from app.widgets import FacetedCard, make_card, make_label, make_pill, set_pill


def _read_text(path: Path) -> str | None:
    try:
        txt = path.read_text(encoding="utf-8", errors="replace").strip()
        return txt or None
    except OSError:
        return None


def _is_writable(path: Path) -> bool:
    try:
        return path.exists() and os.access(path, os.W_OK)
    except OSError:
        return False


def _loaded_modules() -> set[str]:
    mods: set[str] = set()
    try:
        for line in Path("/proc/modules").read_text(encoding="utf-8", errors="replace").splitlines():
            name = line.split(" ", 1)[0].strip()
            if name:
                mods.add(name)
    except OSError:
        pass
    return mods


def _read_os_pretty_name() -> str:
    os_rel = Path("/etc/os-release")
    try:
        for line in os_rel.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return platform.system()


class SystemInfoPage(Gtk.ScrolledWindow):
    def __init__(self, on_refresh: Callable[[], None]):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("ps-page")
        self._accent = "#00b0c8"
        self._last_snap: dict[str, Any] = {}
        self._last_caps: dict[str, Any] = {}
        self._last_doctor: dict[str, Any] = {}
        self._last_btn: dict[str, Any] = {}

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(20)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hleft = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        hleft.set_hexpand(True)
        hleft.append(make_label("SYSTEM INFO", "ps-eyebrow"))
        hleft.append(make_label("Hardware Identity & Compatibility", "ps-hero-title"))
        hrow.append(hleft)
        refresh_btn = Gtk.Button(label="Refresh Info")
        refresh_btn.add_css_class("ps-btn-primary")
        refresh_btn.set_valign(Gtk.Align.CENTER)
        refresh_btn.connect("clicked", lambda _b: on_refresh())
        hrow.append(refresh_btn)
        root.append(hrow)

        # ---- 1. PC & Platform Identity hero card
        self.identity_card = FacetedCard("DEVICE & PLATFORM", accent=self._accent, spacing=12)
        hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.model_title = make_label("Detecting hardware…", "ps-big-readout")
        self.model_title.set_hexpand(True)
        self.compat_pill = make_pill("CHECKING", "muted")
        hdr_row.append(self.model_title)
        hdr_row.append(self.compat_pill)
        self.identity_card.content.append(hdr_row)

        id_grid = Gtk.Grid(column_spacing=26, row_spacing=10)
        id_grid.set_column_homogeneous(True)
        self._id_labels: dict[str, Gtk.Label] = {}
        fields = (
            ("vendor", "VENDOR", 0, 0),
            ("bios", "BIOS / UEFI", 1, 0),
            ("os", "OPERATING SYSTEM", 2, 0),
            ("kernel", "KERNEL", 0, 1),
            ("cpu", "PROCESSOR", 1, 1),
            ("gpus", "GRAPHICS", 2, 1),
            ("memory", "MEMORY", 0, 2),
            ("storage", "STORAGE (/)", 1, 2),
            ("version", "PREDATORSENSE", 2, 2),
        )
        for key, label, col, row in fields:
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            cell.append(make_label(label, "ps-kv-label"))
            val = make_label("—", "ps-kv-value", wrap=True)
            cell.append(val)
            id_grid.attach(cell, col, row, 1, 1)
            self._id_labels[key] = val
        self.identity_card.content.append(id_grid)
        root.append(self.identity_card)

        # ---- 2. Kernel modules & systemd services
        ms_grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        ms_grid.set_column_homogeneous(True)

        mod_card = make_card("ps-card-flat", spacing=10)
        mod_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        mod_title = make_label("KERNEL MODULES", "ps-section-title")
        mod_title.set_hexpand(True)
        self.mod_pill = make_pill("CHECKING", "muted")
        mod_hdr.append(mod_title)
        mod_hdr.append(self.mod_pill)
        mod_card.append(mod_hdr)
        self.modules_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        mod_card.append(self.modules_box)
        ms_grid.attach(mod_card, 0, 0, 1, 1)

        svc_card = make_card("ps-card-flat", spacing=10)
        svc_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        svc_title = make_label("SYSTEM & USER SERVICES", "ps-section-title")
        svc_title.set_hexpand(True)
        self.svc_pill = make_pill("CHECKING", "muted")
        svc_hdr.append(svc_title)
        svc_hdr.append(self.svc_pill)
        svc_card.append(svc_hdr)
        self.services_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        svc_card.append(self.services_box)
        ms_grid.attach(svc_card, 1, 0, 1, 1)
        root.append(ms_grid)

        # ---- 3. Feature & Capability Matrix (RW / RO / MISSING)
        cap_card = make_card("ps-card-flat", spacing=10)
        cap_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cap_title = make_label("FEATURE & HARDWARE MATRIX (RW / RO / MISSING)", "ps-section-title")
        cap_title.set_hexpand(True)
        self.cap_summary_pill = make_pill("—", "muted")
        cap_hdr.append(cap_title)
        cap_hdr.append(self.cap_summary_pill)
        cap_card.append(cap_hdr)
        cap_card.append(make_label(
            "Live status of every subsystem on this machine: RW (read-write control), "
            "RO (read-only telemetry), or MISSING (not exposed / unloaded).",
            "ps-muted", wrap=True,
        ))
        self.matrix_grid = Gtk.Grid(column_spacing=18, row_spacing=8)
        self.matrix_grid.set_column_homogeneous(True)
        cap_card.append(self.matrix_grid)
        root.append(cap_card)

        self._rebuild()

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.identity_card.set_accent(hex_color)

    def update_snapshot(self, snap: dict[str, Any]) -> None:
        self._last_snap = snap or {}
        # Refresh both identity and feature matrix (GPU / fan counts come from snap).
        self._rebuild()

    def update_report(
        self,
        doctor: dict[str, Any],
        caps: dict[str, Any],
        btn_status: dict[str, Any] | None,
    ) -> None:
        self._last_doctor = doctor or {}
        self._last_caps = caps or {}
        self._last_btn = btn_status or {}
        self._rebuild()

    def _rebuild_identity(self) -> None:
        dmi = Path("/sys/class/dmi/id")
        vendor = _read_text(dmi / "sys_vendor") or "Unknown"
        product = _read_text(dmi / "product_name") or "Unknown Laptop"
        prod_ver = _read_text(dmi / "product_version")
        bios_ver = _read_text(dmi / "bios_version") or "—"
        bios_date = _read_text(dmi / "bios_date")
        bios_txt = f"{bios_ver} ({bios_date})" if bios_date else bios_ver

        self.model_title.set_text(f"{vendor} {product}" + (f" · {prod_ver}" if prod_ver else ""))
        self._id_labels["vendor"].set_text(vendor)
        self._id_labels["bios"].set_text(bios_txt)
        self._id_labels["os"].set_text(_read_os_pretty_name())
        self._id_labels["kernel"].set_text(platform.release())
        self._id_labels["version"].set_text(f"v{read_app_version()}")

        snap = self._last_snap
        if snap:
            cpu_detail = snap.get("cpu_detail") or {}
            cpu_name = cpu_detail.get("model_name") or (snap.get("metrics") or {}).get("cpu", {}).get("model") or "—"
            pcores = cpu_detail.get("physical_cores")
            lcpus = cpu_detail.get("logical_cpus")
            if pcores and lcpus:
                cpu_name = f"{cpu_name} ({pcores}c/{lcpus}t)"
            self._id_labels["cpu"].set_text(str(cpu_name))
            gpus = snap.get("gpus_detail") or []
            if gpus:
                gtxt = " · ".join(
                    str(g.get("name") or f"{g.get('vendor', '?')} ({g.get('driver', '?')})")
                    for g in gpus
                )
            else:
                gtxt = "—"
            self._id_labels["gpus"].set_text(gtxt)
            mem = snap.get("mem_detail") or {}
            if mem.get("total_bytes"):
                tot_g = float(mem["total_bytes"]) / (1024 ** 3)
                swap_g = float(mem.get("swap_total_bytes") or 0) / (1024 ** 3)
                self._id_labels["memory"].set_text(
                    f"{tot_g:.1f} GiB RAM" + (f" · {swap_g:.1f} GiB Swap" if swap_g > 0 else "")
                )
            st = snap.get("storage_detail") or {}
            mounts = st.get("mounts") or []
            disks = st.get("disks") or []
            if mounts:
                root_s = next((s for s in mounts if s.get("mount") == "/"), mounts[0])
                tot_s = float(root_s.get("total_bytes") or 0) / (1024 ** 3)
                used_p = root_s.get("used_percent")
                if tot_s > 0:
                    self._id_labels["storage"].set_text(
                        f"{tot_s:.0f} GiB" + (f" ({used_p:.0f}% used)" if used_p is not None else "")
                    )
            elif disks:
                tot_s = float(disks[0].get("size_bytes") or 0) / (1024 ** 3)
                if tot_s > 0:
                    self._id_labels["storage"].set_text(f"{tot_s:.0f} GiB ({disks[0].get('model') or disks[0].get('name')})")

        compat = (self._last_caps.get("compatibility") or {})
        c_status = str(compat.get("status") or "").lower()
        if c_status == "tested":
            set_pill(self.compat_pill, "TESTED HARDWARE", "green")
        elif c_status in ("compatible", "untested", "generic"):
            set_pill(self.compat_pill, c_status.upper(), "cyan")
        else:
            set_pill(self.compat_pill, "DETECTED", "amber")

    def _clear_box(self, box: Gtk.Box) -> None:
        while (child := box.get_first_child()) is not None:
            box.remove(child)

    def _add_status_row(self, box: Gtk.Box, name: str, status: str, variant: str, detail: str = "") -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        pill = make_pill(status, variant)
        pill.add_css_class("ps-pill-fixed")
        pill.set_xalign(0.5)
        row.append(pill)
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        tbox.set_hexpand(True)
        tbox.append(make_label(name, "ps-kv-value"))
        if detail:
            tbox.append(make_label(detail, "ps-muted", wrap=True))
        row.append(tbox)
        box.append(row)

    def _rebuild(self) -> None:
        self._rebuild_identity()

        # ---- Kernel modules
        self._clear_box(self.modules_box)
        loaded = _loaded_modules()
        mod_specs = (
            ("predatorsense", "Keyboard RGB, lightbar, battery & WMBH fan control"),
            ("acer_wmi", "Acer WMI platform_profile (power modes)"),
            ("i915", "Intel iGPU telemetry (rc6 residency)"),
            ("nvidia", "NVIDIA dGPU driver (nvidia-smi telemetry)"),
        )
        loaded_count = 0
        for mod, desc in mod_specs:
            ok = mod in loaded
            if ok:
                loaded_count += 1
            self._add_status_row(
                self.modules_box, mod, "LOADED" if ok else "UNLOADED",
                "green" if ok else "amber", desc,
            )
        set_pill(
            self.mod_pill,
            f"{loaded_count}/{len(mod_specs)} LOADED",
            "green" if "predatorsense" in loaded else "amber",
        )

        # ---- Services & checks from doctor
        self._clear_box(self.services_box)
        checks = self._last_doctor.get("checks") or []
        pass_cnt = 0
        svc_cnt = 0
        for chk in checks:
            name = str(chk.get("name") or "")
            if not name.startswith("service:"):
                continue
            svc_cnt += 1
            st = str(chk.get("status") or "warn").lower()
            if st == "pass":
                pass_cnt += 1
            variant = "green" if st == "pass" else "red" if st == "fail" else "amber"
            short = name.split("service:", 1)[1]
            self._add_status_row(self.services_box, short, st.upper(), variant, str(chk.get("details") or ""))
        if svc_cnt == 0:
            self._add_status_row(self.services_box, "predatorsense services", "WAIT", "muted", "Collecting doctor status…")
            set_pill(self.svc_pill, "CHECKING", "muted")
        else:
            set_pill(
                self.svc_pill,
                f"{pass_cnt}/{svc_cnt} PASS",
                "green" if pass_cnt == svc_cnt else "amber",
            )

        # ---- Feature & Hardware Matrix (RW / RO / MISSING)
        while (child := self.matrix_grid.get_first_child()) is not None:
            self.matrix_grid.remove(child)

        ps_root = Path("/sys/class/predatorsense")
        kb_dir = next(iter(sorted(ps_root.glob("keyboard*"))), None)
        lb_dir = ps_root / "lightbar0"
        gm_dir = ps_root / "gaming0"
        bat_dir = next(iter(sorted(Path("/sys/class/power_supply").glob("BAT*"))), None)
        bl_dir = next(iter(sorted(Path("/sys/class/backlight").iterdir())), None) if Path("/sys/class/backlight").is_dir() else None
        pp_path = Path("/sys/firmware/acpi/platform_profile")
        fan_ctrl = self._last_snap.get("fan_control") or {}
        fans = self._last_snap.get("fans") or {}
        gpus = self._last_snap.get("gpus_detail") or []
        bs = self._last_btn

        def _rw_state(path: Path | None, writable_attr: str | None = None) -> tuple[str, str]:
            if path is None or not path.exists():
                return ("MISSING", "red")
            target = path / writable_attr if writable_attr else path
            return ("RW", "green") if _is_writable(target) else ("RO", "amber")

        features: list[tuple[str, str, str, str]] = [
            ("Keyboard RGB", *_rw_state(kb_dir, "apply"), str(kb_dir) if kb_dir else "No keyboard* sysfs"),
            ("Rear Lightbar", *_rw_state(lb_dir if lb_dir.exists() else None, "apply"), str(lb_dir) if lb_dir.exists() else "No lightbar0 sysfs"),
            ("Power Profiles", *_rw_state(pp_path if pp_path.exists() else None), "platform_profile (acer_wmi)"),
            ("Fan Tachometers", *(("RO", "cyan") if fans else ("MISSING", "red")), f"{len(fans)} sensor(s)" if fans else "No fan* hwmon"),
            ("Fan PWM Control", *(("RW", "green") if fan_ctrl.get("available") else ("RO", "amber")), str(fan_ctrl.get("backend") or "read-only")),
            ("Battery Telemetry", *(("RO", "cyan") if bat_dir else ("MISSING", "red")), str(bat_dir.name) if bat_dir else "No BAT*"),
            ("80% Charge Limit", *_rw_state(ps_root / "battery0" / "health_mode" if (ps_root / "battery0" / "health_mode").exists() else None), "battery0/health_mode"),
            ("Battery Calibration", *_rw_state(ps_root / "battery0" / "calibration_mode" if (ps_root / "battery0" / "calibration_mode").exists() else None), "battery0/calibration_mode"),
            ("LCD Overdrive", *_rw_state(gm_dir / "lcd_overdrive" if (gm_dir / "lcd_overdrive").exists() else None), "gaming0/lcd_overdrive"),
            (
                "Predator Button",
                "RW" if bs.get("state") == "ready" else "RO" if bs.get("state") == "permission_denied" else "MISSING",
                "green" if bs.get("state") == "ready" else "amber" if bs.get("state") == "permission_denied" else "red",
                str(bs.get("device") or "04f2:0117 interface 02"),
            ),
            ("GPU Telemetry", *(("RO", "cyan") if gpus else ("MISSING", "red")), f"{len(gpus)} GPU(s)" if gpus else "No GPU detected"),
            ("Display Backlight", *_rw_state(bl_dir, "brightness"), str(bl_dir.name) if bl_dir else "No backlight sysfs"),
        ]

        rw_cnt = sum(1 for _n, st, _v, _d in features if st == "RW")
        ro_cnt = sum(1 for _n, st, _v, _d in features if st == "RO")
        miss_cnt = sum(1 for _n, st, _v, _d in features if st == "MISSING")
        set_pill(
            self.cap_summary_pill,
            f"{rw_cnt} RW · {ro_cnt} RO · {miss_cnt} MISSING",
            "green" if miss_cnt == 0 else "cyan" if rw_cnt > 0 else "amber",
        )

        for idx, (name, st, variant, detail) in enumerate(features):
            cell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            pill = make_pill(st, variant)
            pill.add_css_class("ps-pill-fixed")
            pill.set_xalign(0.5)
            cell.append(pill)
            tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            tbox.set_hexpand(True)
            tbox.append(make_label(name, "ps-kv-value"))
            tbox.append(make_label(detail, "ps-muted", wrap=True))
            cell.append(tbox)
            self.matrix_grid.attach(cell, idx % 2, idx // 2, 1, 1)
