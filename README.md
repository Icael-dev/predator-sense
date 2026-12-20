# PredatorSense for Linux

PredatorSense is a Linux userspace controller and out-of-tree kernel module for
selected Acer Predator laptop interfaces. It is an independent community
project and is not affiliated with Acer.

## Features

- Keyboard RGB and per-key lighting through the HID interface.
- Battery health limit, selected Acer gaming settings, and lightbar controls
  through WMI/ACPI where exposed by the firmware.
- Command-line interface and native GTK 4 + libadwaita desktop app.
- Read-only system diagnostics for CPU, memory, storage, network, GPU and
  thermal sources available through standard Linux interfaces.
- User profiles and optional systemd services for login restoration and
  AC/battery power-profile switching.

The kernel module exposes its controls under `/sys/class/predatorsense/`.
The CLI is the canonical path for changes; the user interfaces delegate
hardware writes to it. Monitoring and diagnostics do not write hardware
settings.

## Hardware status and safety

The driver matches hardware interfaces, not DMI model names. The current
keyboard RGB backend implements USB HID `04f2:0117`; WMI and standard Linux
features are exposed only when the corresponding interfaces exist. Detection
is not proof that every operation is compatible or validated. Consult
[the hardware support guide](docs/MODELS.md) and verify each feature before
relying on it. Battery calibration may initiate a full discharge/recharge
cycle. Avoid unvalidated firmware controls and do not use the project as a
substitute for thermal safety mechanisms.

## Requirements

- Linux, systemd/udev, Python 3, a C toolchain, `make`, and kernel headers that
  match the kernel being built for.
- `python-textual` for `predatorsense tui` (optional if only using the CLI).
- `gtk4`, `libadwaita`, `python-gobject`, and `python-cairo` for the native
  `predatorsense app` / `predatorsense-app` desktop application.
- On Arch Linux, install the headers package matching each target kernel; for
  example `linux-headers` for the stock `linux` kernel. Custom kernels use
  their own matching headers package.

## Install from a source checkout

For a manual installation on the current kernel:

```bash
sudo make module-install
```

This builds and installs the kernel module and userspace files. The module
build requires the matching kernel build tree under
`/lib/modules/$(uname -r)/build`. For userspace-only installation, use
`sudo make install`; this does not build the module. See
[`docs/INSTALL.md`](docs/INSTALL.md) for Secure Boot, permissions, service
behavior, and removal details.

The manual installer can enable the login-restore and power-watch user
services when a user session is available. Login restore can write saved
hardware settings. Review the saved profile and enable/disable these units
intentionally; package installation should not silently enable them.

## Usage and documentation

```bash
predatorsense --help
predatorsense app
predatorsense tui
predatorsense diagnostics
predatorsense doctor
```

- [Installation and Secure Boot](docs/INSTALL.md)
- [Model/feature status](docs/MODELS.md)
- [sysfs interface](docs/sysfs.md)
- [Monitoring and diagnostics](docs/MONITORING.md)
- [Terminal and desktop interfaces](tui/README.md)

## Power and thermal

`predatorsense power-policy` shows the per-source profile policy. Use
`predatorsense power-policy ac <profile>` or
`predatorsense power-policy battery <profile>` to configure it; the default is
`balanced` on AC and `quiet` on battery. `predatorsense-powerwatch` can apply
the corresponding profile when the power source changes, but is a separate
optional user service. Available platform profiles depend on the laptop and
kernel. The system monitor is read-only and does not provide manual fan PWM
control.

## Tests and development

Run the unit tests from the project directory:

```bash
PYTHONPATH=cli python -m unittest discover -s tests -v
```

The kernel module is built separately through `kernel/Makefile`; a successful
build does not establish hardware compatibility. Do not run installer or
hardware-write commands as part of package builds.

## Arch User Repository status

An AUR package is not published yet. Before adding a usable `PKGBUILD`, this
project needs a stable public source URL and release/tag policy. The package
should stage files with `DESTDIR`, use DKMS rather than invoking the interactive
manual installer, leave optional services disabled, and declare the Python,
DKMS, and kernel-header requirements. See `packaging/arch/` when the package
recipe is added.

## Maintainer & Credits

Developed and maintained by **@Icael-dev**. Built with contributions from
the Predator-Sense Linux community.

## License

GPL-2.0-only. See the `LICENSE` file.