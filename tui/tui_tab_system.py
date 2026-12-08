# SPDX-License-Identifier: GPL-2.0-only
"""Read-only system dashboard and thermal alerts."""
from __future__ import annotations

from collections import deque

from textual.app import ComposeResult
from textual.containers import Grid
from textual.widgets import Static

from client import ThermalAlert
from predatorsense_monitor import format_bytes, sparkline


class SystemTabMixin:
    """Compose and refresh a read-only system monitoring tab."""

    def _compose_system(self) -> ComposeResult:
        yield Static(
            "System telemetry uses Linux /proc, /sys and DRM interfaces. "
            "Missing sources are shown as unavailable.",
            classes="small",
        )
        with Grid(id="system_cards"):
            yield Static("", id="system_cpu", classes="neon-card system-card")
            yield Static("", id="system_memory", classes="neon-card system-card")
            yield Static("", id="system_gpu", classes="neon-card system-card")
            yield Static("", id="system_storage", classes="neon-card system-card")
            yield Static("", id="system_network", classes="neon-card system-card")
            yield Static("", id="system_host", classes="neon-card system-card")
            yield Static("", id="system_capabilities", classes="neon-card system-card")
        yield Static("", id="system_alert", classes="system-alert")
        yield Static("", id="system_history", classes="panel panel-cyan")

    def _refresh_system(self) -> None:
        try:
            metrics = self.client.get_system_metrics()
            temperatures = self.client.get_temps()
            diagnostics = self.client.get_diagnostics()
        except Exception as error:
            self.query_one("#system_cpu", Static).update(f"[red]Unable to read metrics:[/] {error}")
            return

        if not hasattr(self, "_system_cpu_history"):
            self._system_cpu_history = deque(maxlen=30)
            self._system_temp_history = deque(maxlen=30)
            self._system_thermal_alert = ThermalAlert()

        cpu = metrics.get("cpu_percent")
        if cpu is not None:
            self._system_cpu_history.append(cpu)
        relevant_temps = [temperatures[key] for key in ("cpu_pkg", "cpu", "gpu")
                          if isinstance(temperatures.get(key), (int, float))
                          and temperatures[key] > 0]
        hottest = max(relevant_temps, default=None)
        if hottest is not None:
            self._system_temp_history.append(hottest)
        alert_active = self._system_thermal_alert.update(hottest)

        memory = metrics.get("memory", {})
        mem_total = memory.get("total_bytes")
        mem_available = memory.get("available_bytes")
        mem_used = (mem_total - mem_available
                    if mem_total is not None and mem_available is not None else None)
        temps_text = ", ".join(
            f"{key.replace('_', ' ')} {value}°C"
            for key, value in temperatures.items()
            if key in ("cpu_pkg", "cpu", "gpu") and value
        ) or "temperature unavailable"

        self.query_one("#system_cpu", Static).border_title = "CPU"
        self.query_one("#system_cpu", Static).update(
            f"Usage: {cpu:.1f}%\n{temps_text}" if cpu is not None
            else f"Usage: unavailable\n{temps_text}"
        )
        mem_pct = memory.get("used_percent")
        self.query_one("#system_memory", Static).border_title = "MEMORY"
        self.query_one("#system_memory", Static).update(
            f"Used: {format_bytes(mem_used)} / {format_bytes(mem_total)}\n"
            f"Load: {mem_pct:.1f}%" if mem_pct is not None
            else f"Used: {format_bytes(mem_used)} / {format_bytes(mem_total)}\nLoad: unavailable"
        )

        gpu_lines = []
        for gpu in metrics.get("gpus", []):
            utilization = gpu.get("utilization_percent")
            used = gpu.get("vram_used_bytes")
            total = gpu.get("vram_total_bytes")
            utilization_text = f"{utilization}%" if utilization is not None else "usage n/a"
            vram_text = (f"VRAM {format_bytes(used)} / {format_bytes(total)}"
                         if used is not None and total is not None else "VRAM n/a")
            frequency = gpu.get("frequency_mhz")
            power = gpu.get("power_watts")
            driver = gpu.get("driver")
            telemetry = []
            if frequency is not None:
                telemetry.append(f"{frequency:g} MHz")
            if power is not None:
                telemetry.append(f"{power:.1f} W")
            if driver:
                telemetry.append(str(driver))
            detail = f" · {' · '.join(telemetry)}" if telemetry else ""
            gpu_lines.append(
                f"{gpu['card']} ({gpu['vendor']}): {utilization_text}{detail}\n{vram_text}"
            )
        self.query_one("#system_gpu", Static).border_title = "GPU"
        self.query_one("#system_gpu", Static).update("\n".join(gpu_lines) or "No DRM GPU detected")

        disk = metrics.get("disk", {})
        disk_pct = disk.get("used_percent")
        disk_line = (f"Root filesystem: {disk_pct:.1f}% used\n"
                     f"{format_bytes(disk.get('used_bytes'))} / "
                     f"{format_bytes(disk.get('total_bytes'))}"
                     if disk_pct is not None else "Root filesystem: unavailable")
        self.query_one("#system_storage", Static).border_title = "STORAGE"
        self.query_one("#system_storage", Static).update(disk_line)

        network = metrics.get("network", {})
        rx = network.get("rx_bytes_per_second")
        tx = network.get("tx_bytes_per_second")
        self.query_one("#system_network", Static).border_title = "NETWORK"
        self.query_one("#system_network", Static).update(
            f"RX: {format_bytes(int(rx))}/s\nTX: {format_bytes(int(tx))}/s"
            if rx is not None and tx is not None else "Throughput: collecting sample…"
        )

        uptime = metrics.get("uptime_seconds")
        process_count = metrics.get("process_count")
        self.query_one("#system_host", Static).border_title = "HOST"
        self.query_one("#system_host", Static).update(
            f"Uptime: {uptime / 3600:.1f} h\nProcesses: {process_count if process_count is not None else 'n/a'}"
            if uptime is not None else
            f"Uptime: unavailable\nProcesses: {process_count if process_count is not None else 'n/a'}"
        )

        ps = diagnostics["sources"]["predatorsense"]
        compatibility = diagnostics.get("compatibility", {})
        component_lines = [
            f"Model policy: {compatibility.get('status', 'unknown')}",
            f"Probe eligible: {'yes' if compatibility.get('probe_allowed') else 'no'}",
            f"Feature validation: {compatibility.get('validation', 'not_assessed')}",
            f"Interfaces: {ps['status']}",
        ]
        component_lines.extend(f"{name}: {status}"
                               for name, status in ps["components"].items())
        self.query_one("#system_capabilities", Static).border_title = "PREDATORSENSE"
        self.query_one("#system_capabilities", Static).update("\n".join(component_lines))

        alert = self.query_one("#system_alert", Static)
        if alert_active:
            alert.update(f"[bold red]THERMAL WARNING[/]: sensor reached {hottest}°C; "
                         "warning clears at or below 80°C. No automatic hardware action is taken.")
        else:
            alert.update("[green]Thermal status normal[/] — warning threshold 85°C, "
                         "clears at or below 80°C; no automatic hardware action.")

        self.query_one("#system_history", Static).border_title = "RECENT HISTORY · 30 SAMPLES"
        self.query_one("#system_history", Static).update(
            f"CPU   {sparkline(self._system_cpu_history)}\n"
            f"TEMP  {sparkline(self._system_temp_history)}"
        )