# Install

End-to-end setup for PredatorSense-compatible Acer hardware interfaces on
**Arch Linux** (and Arch-based derivatives such as CachyOS and EndeavourOS).

## 1. Kernel module

Install the build toolchain and headers matching your running kernel, then build
and install the module:

```bash
sudo pacman -S --needed base-devel linux-headers   # or linux-cachyos-headers
sudo make module-install                           # = ./install.sh --manual
# signed:  sudo make module-install SECUREBOOT=1
```

What it does:

1. Builds against `/lib/modules/$(uname -r)/build`. Clang/LLD-built kernels
   (such as CachyOS) are handled automatically: the module Makefile detects
   `CONFIG_CC_IS_CLANG=y` and adds `LLVM=1` (building with GCC against a Clang
   kernel fails on `-mllvm`, `-mretpoline-external-thunk`, etc.).
2. Installs to `/lib/modules/$(uname -r)/extra/predatorsense/`, runs
   `depmod -a`, writes `/etc/modules-load.d/predatorsense.conf`, and loads the
   module with `modprobe`. Unsigned unless `SECUREBOOT=1`.

The module is built **only for the currently running kernel**. Re-run
`sudo make module-install` (or `sudo ./install.sh`) after a kernel upgrade.
DKMS integration for automatic rebuilds is planned.

**Signing is OFF by default** (non-Secure Boot). To sign for Secure Boot,
add `SECUREBOOT=1` (e.g. `sudo make module-install SECUREBOOT=1`) — see
[1a. Secure Boot](#1a-secure-boot-signing).

### 1a. Secure Boot (signing)

Signing is opt-in. Add `SECUREBOOT=1` (or pass `--secureboot` to
`install.sh`). The installer automatically looks for an **sbctl** `db` keypair
at `/var/lib/sbctl/keys/db/db.{key,pem}`, or accepts your own keys via
`--mok-priv PATH --mok-cert PATH`.

It signs the `.ko` via `/lib/modules/$(uname -r)/build/scripts/sign-file`.
(`sbctl sign` itself only handles EFI binaries, not ELF modules — we use its
key with `sign-file`.) If `SECUREBOOT=1` is set and no key is found, the
install aborts rather than producing a module that won't load.

### install.sh flags reference

```
--manual              (default) build + install for the current kernel
--secureboot          sign the module (off by default); uses sbctl or --mok-*
--mok-priv PATH       explicit signing private key (.priv/.key); implies --secureboot
--mok-cert PATH       explicit signing cert (.der/.cer/.crt/.pem); implies --secureboot
--no-sign             explicitly disable signing (the default)
--uninstall           remove the module + everything install.sh installs
--skip-group          don't create the predatorsense group / set udev perms
-h, --help            help
```

## 2. Userspace

```bash
sudo make install
# or:
sudo make install PREFIX=/usr
```

That installs:

| File                                                 | From repo                         |
|------------------------------------------------------|-----------------------------------|
| `$PREFIX/bin/predatorsense`                          | `cli/predatorsense`               |
| `$PREFIX/share/predatorsense/predatorsense_monitor.py` | `cli/predatorsense_monitor.py`  |
| `$PREFIX/share/predatorsense/animations/*`           | `cli/animations/`                 |
| `$PREFIX/share/predatorsense/designs/*`              | `cli/designs/`                    |
| `$PREFIX/share/predatorsense/keymaps/*`              | `cli/keymaps/`                    |
| `/etc/udev/rules.d/70-predatorsense.rules`           | `udev/70-predatorsense.rules`     |
| `/etc/systemd/user/predatorsense-restore.service`    | `systemd/...`                     |

## 3. Drop the sudo

```bash
sudo groupadd -r predatorsense
sudo usermod -aG predatorsense $USER
sudo udevadm control --reload
sudo udevadm trigger -s predatorsense
newgrp predatorsense           # or log out and log back in
```

Verify:

```bash
ls -l /sys/class/predatorsense/keyboard0/mode
# expect: -rw-rw-r-- 1 root predatorsense ...
predatorsense status     # no sudo!
predatorsense rgb static '#ff0000'
```

If the group/mode columns still show `root root` and `-rw-r--r--`, the
udev rule didn't fire. Verify:

```bash
udevadm test /sys/class/predatorsense/keyboard0 2>&1 | grep predatorsense
```

Most common cause: the module was loaded before `udevadm control --reload`.
`sudo modprobe -r predatorsense && sudo modprobe predatorsense` after the
reload forces the rule to run.

## 4. Restore-at-login + live power switching

`make install` copies the service files but does not enable these **user**
services. The full `make module-install` installer attempts to enable them for
the invoking user when a user session is available. You can manage them
explicitly:

```bash
# Restore the last keyboard + lightbar scheme AND the power profile for
# the current power source at login. Every `rgb`/`lightbar` command
# auto-saves the "default" profile, so no manual snapshot is needed.
systemctl --user enable --now predatorsense-restore

# Watch the AC adapter and switch the power profile in real time on
# plug/unplug (per the AC/battery power-policy). Without this the
# policy is only applied at login.
systemctl --user enable --now predatorsense-powerwatch
```

The AC/battery policy itself is configured with `predatorsense
power-policy` (see the README's *Power & thermal* section). First-use
defaults: Balanced on AC, Quiet on battery.

To swap which RGB profile gets restored, edit
`/etc/systemd/user/predatorsense-restore.service` or override per-user
via `~/.config/systemd/user/predatorsense-restore.service`.

## Uninstall

```bash
sudo make uninstall            # everything: kernel module, userspace, units,
                               # modules-load.d

# kernel-module side only (module, modules-load.d, udev rule, predatorsense
# group) without touching the userspace CLI:
sudo ./install.sh --uninstall
```

Per-user state (`~/.config/predatorsense/{profiles,keymap.json,animations,designs}`)
is left alone. Remove it manually if you want a clean wipe.
