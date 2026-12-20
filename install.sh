#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
#
# predatorsense kernel-module installer (Arch Linux / derivatives).
#
# Supports two methods:
#   --dkms    (default when `dkms` is installed)
#             Stages sources into /usr/src/predatorsense-<version>/ and registers
#             the module with DKMS so pacman kernel upgrades rebuild it
#             automatically.
#   --manual  One-shot build against the running kernel (auto LLVM=1 when the
#             kernel is clang-built), optional Secure Boot signing (sbctl or
#             explicit --mok-priv/--mok-cert), installs to
#             /lib/modules/$(uname -r)/extra/, runs depmod, and loads the module.

set -euo pipefail

# ---------------- colour helpers --------------------------------------------

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    C_GREEN=$'\033[0;32m'
    C_YELLOW=$'\033[1;33m'
    C_RED=$'\033[0;31m'
    C_BOLD=$'\033[1m'
    C_DIM=$'\033[2m'
    C_RESET=$'\033[0m'
else
    C_GREEN=''; C_YELLOW=''; C_RED=''; C_BOLD=''; C_DIM=''; C_RESET=''
fi

step() { printf '%s==>%s %s\n'   "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf '%s!! %s%s\n'    "$C_YELLOW" "$*" "$C_RESET" >&2; }
fail() { printf '%sxx %s%s\n'    "$C_RED"   "$*" "$C_RESET" >&2; exit 1; }
info() { printf '   %s%s%s\n'    "$C_DIM"   "$*" "$C_RESET"; }

usage() {
    cat <<'EOF'
predatorsense kernel module installer (Arch Linux)

Usage: install.sh [METHOD] [SIGNING] [-h]

Methods:
  --dkms     (auto)     Install via DKMS (/usr/src/predatorsense-<version>/) so
                        pacman kernel upgrades rebuild the module automatically.
                        Used by default when `dkms` is available.
  --manual              One-shot build for the current kernel (auto LLVM=1 when
                        the kernel is clang-built), optional signing, install to
                        /lib/modules/$(uname -r)/extra/, modules-load.d +
                        modprobe. Re-run after each kernel upgrade.

Secure Boot (signing is OFF by default):
  --secureboot          Sign the module for Secure Boot using the sbctl key at
                        /var/lib/sbctl/keys/db/db.{key,pem} (or explicit
                        --mok-priv/--mok-cert paths).
  --mok-priv PATH       Explicit signing private key (.priv/.key); implies
                        --secureboot.
  --mok-cert PATH       Explicit signing cert (.der/.cer/.crt/.pem); implies
                        --secureboot.
  --no-sign             Explicitly disable signing (this is the default).

Other:
  --uninstall           Remove the kernel module + everything this script
                        installs: loaded module,
                        /lib/modules/*/extra/predatorsense, modules-load.d /
                        modprobe.d entries, the udev rule, and the predatorsense
                        group. (Run `make uninstall` for the userspace CLI.)
  --skip-group          Don't create the predatorsense group / set udev perms
  -h, --help            Show this help and exit.

Examples:
  sudo ./install.sh                            # build for current kernel, no signing
  sudo ./install.sh --secureboot               # build + sign with sbctl key
  sudo ./install.sh --manual                   # build for current kernel, unsigned
  sudo ./install.sh --mok-priv ~/MOK.priv \
                    --mok-cert ~/MOK.der       # sign with explicit keys
  sudo ./install.sh --uninstall                # remove everything
EOF
}

METHOD=auto
MOK_PRIV=""
MOK_CERT=""
DO_SIGN=no            # default: non-SecureBoot (don't sign). --secureboot flips it.
DO_GROUP=1

while [ $# -gt 0 ]; do
    case "$1" in
        --auto)       METHOD=auto ;;
        --dkms)       METHOD=dkms ;;
        --manual)     METHOD=manual ;;
        --uninstall)  METHOD=uninstall ;;
        --secureboot) DO_SIGN=yes ;;
        --mok-priv)
            [ $# -ge 2 ] || fail "--mok-priv requires a path argument"
            MOK_PRIV="$2"; DO_SIGN=yes; shift ;;
        --mok-cert)
            [ $# -ge 2 ] || fail "--mok-cert requires a path argument"
            MOK_CERT="$2"; DO_SIGN=yes; shift ;;
        --no-sign)    DO_SIGN=no ;;
        --skip-group) DO_GROUP=0 ;;
        -h|--help)    usage; exit 0 ;;
        *) fail "Unknown arg: $1" ;;
    esac
    shift
done

[ "$(id -u)" -eq 0 ] || fail "Run as root (sudo $0 ...)"

VERSION=""
PKG_NAME=predatorsense
KVER=$(uname -r)

# install.sh lives at the repo root, so REPO_ROOT is just its own dir.
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT="$SCRIPT_DIR"
KERNEL_SRC="$REPO_ROOT/kernel"
[ -r "$REPO_ROOT/VERSION" ] || fail "Missing VERSION file at $REPO_ROOT/VERSION"
VERSION=$(tr -d '[:space:]' < "$REPO_ROOT/VERSION")
[ -n "$VERSION" ] || fail "VERSION file at $REPO_ROOT/VERSION is empty"

# Uninstall needs neither kernel sources nor headers — skip that check.
if [ "$METHOD" != uninstall ]; then
    [ -f "$KERNEL_SRC/predatorsense-main.c" ] || \
        fail "Can't find kernel sources at $KERNEL_SRC/. Run install.sh from a clone of the repo."
fi

INVOKER=${SUDO_USER:-}     # the actual user who ran sudo, if any

# ---------- kernel-headers precondition --------------------------------------

# Print the Arch package-install command that gets kernel headers + a C
# toolchain. This is GUIDANCE ONLY — the installer never runs pacman itself.
headers_hint() {
    echo "sudo pacman -S --needed base-devel linux-headers   # or linux-cachyos-headers"
}

# The module build needs /lib/modules/$KVER/build (the kernel headers / build
# tree for the running kernel). Fail with an Arch install hint if it's missing.
require_headers() {
    [ -d "/lib/modules/${KVER}/build" ] && return 0
    warn "Missing kernel headers / build tree for the running kernel (${KVER})."
    info "Install them, for example:"
    info "    $(headers_hint)"
    info "Full dependency list: see the 'Requirements' section in the README."
    fail "Kernel headers are required to build the module."
}

# ---------- signing key resolution -------------------------------------------

# True (0) only if SecureBoot is verifiably ON. Anything else — disabled,
# BIOS/legacy boot, or undeterminable — returns non-zero so we don't force
# signing on systems that don't need it (e.g. CachyOS with SB off, where
# mokutil isn't even installed).
secureboot_enabled() {
    if command -v mokutil >/dev/null 2>&1; then
        mokutil --sb-state 2>/dev/null | grep -qi 'enabled'
        return
    fi
    # No mokutil: read the EFI SecureBoot variable directly. Its value is
    # a 5-byte blob whose last byte is 1 when SecureBoot is enabled.
    local var
    var=$(find /sys/firmware/efi/efivars -maxdepth 1 -name 'SecureBoot-*' 2>/dev/null | head -1)
    [ -n "$var" ] || return 1
    [ "$(od -An -tu1 "$var" 2>/dev/null | tr -s ' ' | sed 's/ $//' | awk '{print $NF}')" = "1" ]
}

resolve_signing_keys() {
    if [ -n "$MOK_PRIV" ] && [ -n "$MOK_CERT" ]; then
        [ -f "$MOK_PRIV" ] && [ -f "$MOK_CERT" ] || \
            fail "MOK files not found: $MOK_PRIV / $MOK_CERT"
        return
    fi
    # sbctl (Arch / CachyOS). sbctl signs EFI binaries with its `db`
    # keypair; we reuse that same key/cert to sign the module via
    # sign-file.
    if [ -f /var/lib/sbctl/keys/db/db.key ] && [ -f /var/lib/sbctl/keys/db/db.pem ]; then
        MOK_PRIV=/var/lib/sbctl/keys/db/db.key
        MOK_CERT=/var/lib/sbctl/keys/db/db.pem
        return
    fi
    return 1
}

# ---------- predatorsense group + udev -------------------------------------------

setup_group_and_udev() {
    [ "$DO_GROUP" -eq 1 ] || return 0

    if getent group predatorsense >/dev/null 2>&1; then
        step "Group 'predatorsense' already exists (gid $(getent group predatorsense | cut -d: -f3))"
    else
        step "Creating 'predatorsense' group"
        groupadd -r predatorsense
    fi

    if [ -n "$INVOKER" ] && [ "$INVOKER" != "root" ]; then
        local added=0
        if id -nG "$INVOKER" 2>/dev/null | tr ' ' '\n' | grep -qx predatorsense; then
            step "$INVOKER is already in the 'predatorsense' group (no change)"
        else
            step "Adding $INVOKER to 'predatorsense' group"
            usermod -aG predatorsense "$INVOKER"; added=1
        fi
        # The background worker reads /dev/input/by-path/*-event-kbd to
        # implement wake-on-keypress for our custom designs / animations.
        # Input event devices are root:input 660, so the user needs
        # 'input' group membership for non-sudo invocations to work.
        if ! id -nG "$INVOKER" 2>/dev/null | tr ' ' '\n' | grep -qx input; then
            step "Adding $INVOKER to 'input' group (for keypress detection via /dev/input/event*)"
            usermod -aG input "$INVOKER"; added=1
        fi
        if [ "$added" -eq 1 ]; then
            warn "$INVOKER needs to log out + back in (or 'newgrp predatorsense && newgrp input') for the new groups to take effect."
        fi
    else
        warn "No SUDO_USER set. Add yourself manually:"
        warn "  sudo usermod -aG predatorsense,input <yourname>"
    fi

    step "Reloading udev rules"
    udevadm control --reload

    # `make install` may have started predatorsense-perms.service before the
    # `predatorsense` group existed; re-run it now so chgrp succeeds.
    if command -v systemctl >/dev/null 2>&1 && \
       [ -f /etc/systemd/system/predatorsense-perms.service ]; then
        step "Applying power/battery sysfs permissions"
        systemctl restart predatorsense-perms.service 2>/dev/null || true
    fi

    if [ -d /sys/class/predatorsense ]; then
        # The rule matches ACTION=="add". `udevadm trigger` defaults to the
        # "change" action, which would NOT match — so we must force "add"
        # (-c add), otherwise the chgrp/chmod never runs and the sysfs attrs
        # stay root:root (permission denied for the group).
        step "Triggering udev (add) for predatorsense subsystem"
        udevadm trigger -s predatorsense -c add
        udevadm trigger --subsystem-match=hidraw 2>/dev/null || true
        udevadm settle 2>/dev/null || sleep 0.3
        local mode_grp
        mode_grp=$(stat -c '%G' /sys/class/predatorsense/keyboard0/mode 2>/dev/null || true)
        if [ "$mode_grp" = predatorsense ]; then
            info "sysfs perms applied: /sys/class/predatorsense/keyboard0/mode -> group predatorsense (664)"
        else
            warn "udev rule didn't apply (mode is group '$mode_grp', want 'predatorsense')."
            warn "Try: sudo udevadm control --reload && sudo udevadm trigger -s predatorsense -c add"
            warn "Or reload the module: sudo modprobe -r predatorsense && sudo modprobe predatorsense"
        fi
    fi
}

# ---------- manual install ---------------------------------------------------

install_manual() {
    step "Building module against /lib/modules/${KVER}/build"
    make -C "$KERNEL_SRC" clean >/dev/null
    make -C "$KERNEL_SRC"

    # Signing is OFF by default (non-SecureBoot). --secureboot (or explicit
    # --mok-* keys) sets DO_SIGN=yes; only then do we resolve a key and sign.
    if [ "$DO_SIGN" = yes ]; then
        if ! resolve_signing_keys; then
            cat >&2 <<EOF
${C_RED}xx --secureboot was requested but no signing key was found.${C_RESET}
   Options:
     - pass --mok-priv PATH --mok-cert PATH
     - Arch/CachyOS: set up sbctl and create keys (sbctl create-keys),
               then re-run; we'll sign with /var/lib/sbctl/keys/db/
EOF
            exit 1
        fi
        step "Signing with $MOK_PRIV"
        info "(cert: $MOK_CERT)"
        local sign_file="/lib/modules/${KVER}/build/scripts/sign-file"
        [ -x "$sign_file" ] || \
            fail "sign-file not found under /lib/modules/${KVER}/build/scripts/. Install matching kernel headers."
        "$sign_file" sha256 \
            "$MOK_PRIV" "$MOK_CERT" "$KERNEL_SRC/predatorsense.ko"
    elif secureboot_enabled; then
        warn "SecureBoot is ON but signing is disabled (default)."
        warn "The module will likely be rejected at load. Re-run with --secureboot."
    else
        info "Signing disabled (non-SecureBoot mode)."
    fi

    step "Installing to /lib/modules/${KVER}/extra/${PKG_NAME}/"
    # Wipe out any prior install in BOTH extra/ and updates/ so depmod
    # picks our fresh one and modprobe doesn't shadow it with the old
    # extra-installation that's still on disk.
    rm -f "/lib/modules/${KVER}/extra/${PKG_NAME}/predatorsense.ko" \
          "/lib/modules/${KVER}/updates/predatorsense.ko"
    install -Dm644 "$KERNEL_SRC/predatorsense.ko" \
        "/lib/modules/${KVER}/extra/${PKG_NAME}/predatorsense.ko"
    depmod -a "${KVER}"

    install -Dm644 "$REPO_ROOT/modules-load.d/predatorsense.conf" \
        /etc/modules-load.d/predatorsense.conf
    install -Dm644 "$REPO_ROOT/modprobe.d/predatorsense-blacklist.conf" \
        /etc/modprobe.d/predatorsense-blacklist.conf

    # wmbh-probe holds the same WMBH GUID our gaming/lightbar half binds.
    # If it's currently loaded the predatorsense bind silently skips.
    if grep -sq '^wmbh_probe ' /proc/modules; then
        step "Unloading wmbh_probe (it grabs the WMBH GUID first)"
        rmmod wmbh_probe || true
    fi

    if grep -sq '^predatorsense ' /proc/modules; then
        step "Module already loaded; reload (or reboot) to use the newly built version"
    else
        modprobe predatorsense
        step "Module loaded"
    fi
}

# ---------- DKMS install -----------------------------------------------------

DKMS_SRC_DIR="/usr/src/${PKG_NAME}-${VERSION}"

install_dkms() {
    command -v dkms >/dev/null 2>&1 || \
        fail "dkms not found. Install it with: sudo pacman -S dkms (or pass --manual)."

    if [ "$DO_SIGN" = yes ]; then
        warn "DKMS signing uses DKMS's own mok_signing_key / sign_file configuration in /etc/dkms/framework.conf."
        warn "See https://wiki.archlinux.org/title/Dynamic_Kernel_Module_Support#Secure_Boot"
    fi

    # Remove any previous registration for this exact version first.
    if dkms status "${PKG_NAME}/${VERSION}" 2>/dev/null | grep -q "${PKG_NAME}"; then
        step "Removing existing DKMS registration ${PKG_NAME}/${VERSION}"
        dkms remove "${PKG_NAME}/${VERSION}" --all || true
    fi

    step "Staging kernel sources to ${DKMS_SRC_DIR}/"
    rm -rf "${DKMS_SRC_DIR}"
    install -d -m755 "${DKMS_SRC_DIR}"
    install -m644 \
        "$KERNEL_SRC/predatorsense-main.c" \
        "$KERNEL_SRC/predatorsense-battery.c" \
        "$KERNEL_SRC/predatorsense-gaming.c" \
        "$KERNEL_SRC/predatorsense.h" \
        "$KERNEL_SRC/Makefile" \
        "$KERNEL_SRC/dkms.conf" \
        "$REPO_ROOT/VERSION" \
        "${DKMS_SRC_DIR}/"
    sed -i '/^_ps_dir=/,/^fi$/c\PACKAGE_VERSION="'"${VERSION}"'"' "${DKMS_SRC_DIR}/dkms.conf"

    # Drop any stale manual build under extra/ so DKMS's updates/ module is used cleanly.
    rm -f "/lib/modules/${KVER}/extra/${PKG_NAME}/predatorsense.ko"

    step "Registering and building ${PKG_NAME}/${VERSION} with DKMS for kernel ${KVER}"
    dkms add -m "${PKG_NAME}" -v "${VERSION}"
    dkms build -m "${PKG_NAME}" -v "${VERSION}" -k "${KVER}"
    dkms install -m "${PKG_NAME}" -v "${VERSION}" -k "${KVER}"

    install -Dm644 "$REPO_ROOT/modules-load.d/predatorsense.conf" \
        /etc/modules-load.d/predatorsense.conf
    install -Dm644 "$REPO_ROOT/modprobe.d/predatorsense-blacklist.conf" \
        /etc/modprobe.d/predatorsense-blacklist.conf

    if grep -sq '^wmbh_probe ' /proc/modules; then
        step "Unloading wmbh_probe (it grabs the WMBH GUID first)"
        rmmod wmbh_probe || true
    fi

    if grep -sq '^predatorsense ' /proc/modules; then
        step "Module already loaded; reload (or reboot) to use the newly built version"
    else
        modprobe predatorsense
        step "Module loaded"
    fi
}

# ---------- uninstall --------------------------------------------------------

# Tear down everything: the userspace half (CLI, share/, systemd units, udev
# rule) via `make uninstall`, plus the kernel-module + group bits below that
# `make uninstall` doesn't cover.
uninstall_all() {
    step "Uninstalling predatorsense"

    # Userspace: CLI, assets, udev rule, systemd units, modules-load.d, and any
    # installed .ko — all handled by the top-level Makefile.
    # (PREDATORSENSE_SKIP_USERSPACE=1 opts out.)
    if [ "${PREDATORSENSE_SKIP_USERSPACE:-0}" != 1 ] && command -v make >/dev/null 2>&1; then
        step "Removing userspace (CLI, udev rule, systemd units) via make uninstall"
        make -C "$REPO_ROOT" uninstall || warn "make uninstall failed; some userspace files may remain"
    fi

    if grep -sq '^predatorsense ' /proc/modules; then
        step "Unloading module"
        rmmod predatorsense 2>/dev/null || true
    fi

    # Remove DKMS registration and staged sources if present.
    if command -v dkms >/dev/null 2>&1 && \
       dkms status "${PKG_NAME}/${VERSION}" 2>/dev/null | grep -q "${PKG_NAME}"; then
        step "Removing DKMS module ${PKG_NAME}/${VERSION}"
        dkms remove "${PKG_NAME}/${VERSION}" --all 2>/dev/null || true
    fi
    if [ -d "${DKMS_SRC_DIR}" ]; then
        step "Removing ${DKMS_SRC_DIR}"
        rm -rf "${DKMS_SRC_DIR}"
    fi

    # Installed module(s) under every kernel's extra/ + updates/.
    step "Removing installed modules under /lib/modules/*/"
    find /lib/modules -maxdepth 3 -type d -path '*/extra/predatorsense' \
        -exec rm -rf {} + 2>/dev/null || true
    find /lib/modules -type f -name 'predatorsense.ko*' \
        -exec rm -f {} + 2>/dev/null || true

    # Boot-time load + blacklist config.
    rm -f /etc/modules-load.d/predatorsense.conf \
          /etc/modprobe.d/predatorsense-blacklist.conf

    step "Running depmod"
    depmod -a "${KVER}" 2>/dev/null || depmod -a 2>/dev/null || true

    # udev rule (installed by `make install`, but we set up the perms, so
    # tear it down here too) + reload.
    if [ -e /etc/udev/rules.d/70-predatorsense.rules ]; then
        step "Removing udev rule"
        rm -f /etc/udev/rules.d/70-predatorsense.rules
        udevadm control --reload 2>/dev/null || true
    fi

    # The predatorsense group (created by setup_group_and_udev). Leave the user's
    # membership cleanup to them; just drop the group itself.
    if getent group predatorsense >/dev/null 2>&1; then
        step "Removing 'predatorsense' group"
        groupdel predatorsense 2>/dev/null || \
            warn "Couldn't remove 'predatorsense' group (still referenced?). Remove manually: sudo groupdel predatorsense"
    fi

    cat <<EOF

${C_BOLD}Uninstalled.${C_RESET}

Left in place (shared / user-owned):
  - signing keys at /var/lib/sbctl/
  - per-user config under ~/.config/predatorsense/
EOF
}

# ---------- run -------------------------------------------------------------

if [ "$METHOD" = uninstall ]; then
    uninstall_all
    exit 0
fi

if [ "$METHOD" = auto ]; then
    if command -v dkms >/dev/null 2>&1; then
        METHOD=dkms
        step "DKMS detected -> using 'dkms' method (auto-rebuild on kernel upgrades)"
    else
        METHOD=manual
        step "DKMS not found -> using 'manual' one-shot method"
    fi
fi

# Kernel headers must be present to build the module.
require_headers

# Userspace install (CLI, assets, udev rule, systemd units, modules-load.d,
# keymap seed). This is `make install`. Running install.sh standalone should
# set up EVERYTHING, so we drive it from here — but skip when invoked via the
# Makefile's *-install targets, which already ran `make install` as a
# prerequisite (they export PREDATORSENSE_SKIP_USERSPACE=1 to avoid a double run).
# Must run BEFORE setup_group_and_udev so the udev rule file is on disk when
# we reload + trigger udev (otherwise sysfs perms never get applied).
install_userspace() {
    [ "${PREDATORSENSE_SKIP_USERSPACE:-0}" = 1 ] && return 0
    command -v make >/dev/null 2>&1 || { warn "make not found; skipping userspace install (CLI/units/udev rule)"; return 0; }
    step "Installing userspace (CLI, udev rule, systemd units) via make install"
    # PREDATORSENSE_FROM_INSTALLER silences make install's "run sudo make
    # module-install" footer — install.sh prints its own final summary.
    PREDATORSENSE_FROM_INSTALLER=1 make -C "$REPO_ROOT" install || warn "make install failed; CLI/units may be missing"
}
install_userspace

case "$METHOD" in
    dkms)   install_dkms ;;
    manual) install_manual ;;
    *) usage; exit 2 ;;
esac

setup_group_and_udev

# Auto-enable the restore service for the invoking user so the last-
# applied keyboard + lightbar scheme comes back at next login without
# the user having to know about systemctl. Idempotent — re-running
# the installer is harmless if it's already enabled.
enable_restore_unit() {
    [ -n "$INVOKER" ] || { warn "No SUDO_USER set; skipping restore unit enable"; return; }
    # The user units live under /etc/systemd/user/ and are installed by the
    # userspace half (`make install`). Running install.sh standalone only
    # does the kernel module, so the units may not be present yet — skip
    # cleanly instead of throwing a "does not exist" failure.
    if ! ls /etc/systemd/user/predatorsense-restore.service >/dev/null 2>&1; then
        info "Userspace not installed yet (predatorsense-restore.service absent)."
        info "Run 'sudo make install' for the CLI + user service files, or"
        info "'sudo make module-install' to do both in one shot."
        return
    fi
    local uid
    uid=$(id -u "$INVOKER" 2>/dev/null) || return
    local rundir="/run/user/$uid"
    if [ ! -d "$rundir" ]; then
        warn "User runtime dir $rundir not present (user not logged in?)"
        warn "Enable manually: systemctl --user enable --now predatorsense-restore"
        return
    fi
    step "Enabling restore + powerwatch + button user services for $INVOKER"
    # `--user` reads from the invoking user's environment; runuser sets
    # XDG_RUNTIME_DIR + DBUS_SESSION_BUS_ADDRESS for us. powerwatch is
    # what makes the power profile switch in real time on plug/unplug.
    runuser -u "$INVOKER" -- bash -c \
        "export XDG_RUNTIME_DIR=$rundir \
                DBUS_SESSION_BUS_ADDRESS=unix:path=$rundir/bus; \
         systemctl --user daemon-reload && \
         systemctl --user enable --now predatorsense-restore.service && \
         systemctl --user enable --now predatorsense-powerwatch.service && \
         systemctl --user enable --now predatorsense-button.service" 2>&1 \
        | sed 's/^/    /' \
        || warn "Couldn't auto-enable user services. Run by hand:
        systemctl --user enable --now predatorsense-restore.service
        systemctl --user enable --now predatorsense-powerwatch.service
        systemctl --user enable --now predatorsense-button.service"
}
enable_restore_unit

cat <<EOF

${C_BOLD}Done.${C_RESET}

Verify:
  lsmod | grep predatorsense
  ls /sys/class/predatorsense/keyboard0/
  ls /sys/class/predatorsense/lightbar0/   # (if the gaming/WMBH half bound)

The 'default' profile auto-snapshots every keyboard + lightbar mutation
and is replayed at login via predatorsense-restore.service (enabled
above for $INVOKER if you ran via sudo).

EOF

if [ "$METHOD" = dkms ]; then
    info "DKMS mode: ${PKG_NAME}/${VERSION} will rebuild automatically on Arch kernel upgrades."
    info "Check status anytime with: dkms status"
else
    info "Manual mode: the module is built only for the CURRENT kernel."
    info "Re-run after a kernel upgrade, or install 'dkms' and run 'sudo make dkms-install'."
fi

if [ "$DO_SIGN" = yes ]; then
    info "Module signed for Secure Boot."
else
    info "Module NOT signed (non-SecureBoot default). If Secure Boot is on,"
    info "re-run with --secureboot (or: make ... SECUREBOOT=1)."
fi
