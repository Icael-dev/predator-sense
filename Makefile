# SPDX-License-Identifier: GPL-2.0-only
#
# Top-level make for the userspace half of predatorsense.
# The kernel module has its own Makefile under kernel/; the Arch Linux
# kernel-module installer lives in ./install.sh (repo root).
#
# Targets:
#   make install         install CLI + udev rule + systemd unit + modules-load
#   make uninstall       reverse the above
#   make module-install  build/sign/install the kernel module for the current kernel
#   make manual-install  alias for module-install
#   make help            show this
#
# Install root knobs (defaults match /usr/local hierarchy):
#   PREFIX=/usr/local           (--> $PREFIX/bin, $PREFIX/share/predatorsense)
#   DESTDIR=                    (for staged installs; packaging)
#   UDEVDIR=/etc/udev/rules.d
#   SYSTEMD_USER_DIR=/etc/systemd/user
#   MODULES_LOAD_DIR=/etc/modules-load.d

VERSION          := $(strip $(file < VERSION))
PREFIX           ?= /usr/local
DESTDIR          ?=
BINDIR           := $(PREFIX)/bin
SHAREDIR         := $(PREFIX)/share/predatorsense
UDEVDIR          ?= /etc/udev/rules.d
SYSTEMD_USER_DIR   ?= /etc/systemd/user
SYSTEMD_SYSTEM_DIR ?= /etc/systemd/system
SYSTEMD_SLEEP_DIR  ?= /usr/lib/systemd/system-sleep
MODULES_LOAD_DIR ?= /etc/modules-load.d

CLI_SRC          := cli/predatorsense
ASSET_DIRS       := animations designs keymaps
UDEV_RULE        := udev/70-predatorsense.rules
SYSTEMD_UNIT     := systemd/predatorsense-restore.service
SYSTEMD_WATCH_UNIT := systemd/predatorsense-powerwatch.service
SYSTEMD_BUTTON_UNIT := systemd/predatorsense-button.service
SYSTEMD_GAMESYNC_UNIT := systemd/predatorsense-gamesync.service
SYSTEMD_PERMS_UNIT := systemd/predatorsense-perms.service
SYSTEMD_SLEEP_HOOK := systemd/predatorsense-resume
MODULES_LOAD_CONF := modules-load.d/predatorsense.conf

# Shared Python client library used by the GTK 4 desktop app.
TUI_DIR          := tui

# ANSI colour escapes for printf'd help / status output. Single-quoted
# in recipes so $(VAR) expands at make-time and printf interprets the
# escape itself. Set NO_COLOR=1 to suppress (see https://no-color.org).
ifeq ($(NO_COLOR),)
G  := \033[0;32m
Y  := \033[1;33m
R  := \033[0;31m
B  := \033[1m
D  := \033[2m
N  := \033[0m
endif

.PHONY: all install uninstall purge help module-install dkms-install manual-install

all: help

help:
	@printf '$(B)predatorsense -- install targets$(N)\n\n'
	@printf '$(B)Install:$(N)\n'
	@printf '  $(G)sudo make module-install$(N)   [recommended] install via DKMS when available\n'
	@printf '                            (auto-rebuild on Arch kernel upgrades), else manual.\n'
	@printf '  $(G)sudo make dkms-install$(N)     Install via DKMS (/usr/src/predatorsense-$(VERSION)/).\n'
	@printf '  $(G)sudo make manual-install$(N)   One-shot build for the current kernel only.\n'
	@printf '                            Re-run after each kernel upgrade.\n'
	@printf '  $(D)... add $(B)SECUREBOOT=1$(N)$(D) to any of the above to sign the module for\n'
	@printf '      Secure Boot (auto-detects an sbctl key, or pass explicit keys to install.sh).$(N)\n'
	@printf '  $(G)sudo make install$(N)          Userspace only (CLI / assets / udev / systemd /\n'
	@printf '                            modules-load.d). Doesn'\''t build the kernel module.\n'
	@printf '                            All *-install targets above include this.\n\n'
	@printf '$(B)Uninstall:$(N)\n'
	@printf '  $(G)sudo make uninstall$(N)        Remove EVERYTHING (kmod, userspace,\n'
	@printf '                            modules-load.d, systemd unit + its enable). Leaves\n'
	@printf '                            per-user data under ~/.config/predatorsense/ alone.\n'
	@printf '  $(G)sudo make purge$(N)            Like uninstall + nuke ~/.config/predatorsense/\n'
	@printf '                            and ~/.cache/predatorsense/ for the invoking user.\n\n'
	@printf '$(B)Install paths:$(N)\n'
	@printf '  PREFIX            = $(PREFIX)\n'
	@printf '  DESTDIR           = $(DESTDIR)\n'
	@printf '  BINDIR            = $(DESTDIR)$(BINDIR)\n'
	@printf '  SHAREDIR          = $(DESTDIR)$(SHAREDIR)\n'
	@printf '  UDEVDIR           = $(DESTDIR)$(UDEVDIR)\n'
	@printf '  SYSTEMD_USER_DIR  = $(DESTDIR)$(SYSTEMD_USER_DIR)\n'
	@printf '  MODULES_LOAD_DIR  = $(DESTDIR)$(MODULES_LOAD_DIR)\n'

install:
	@printf '$(G)==>$(N) Installing CLI to $(DESTDIR)$(BINDIR)/predatorsense\n'
	@install -Dm755 $(CLI_SRC) $(DESTDIR)$(BINDIR)/predatorsense
	@install -Dm644 cli/predatorsense_monitor.py $(DESTDIR)$(SHAREDIR)/predatorsense_monitor.py
	@install -Dm644 cli/predatorsense_devices.py $(DESTDIR)$(SHAREDIR)/predatorsense_devices.py
	@install -Dm644 VERSION $(DESTDIR)$(SHAREDIR)/VERSION
	@for d in $(ASSET_DIRS); do \
	    if [ -d cli/$$d ]; then \
	        printf '$(G)==>$(N) Installing %s/ to %s/\n' "$$d" "$(DESTDIR)$(SHAREDIR)/$$d"; \
	        find cli/$$d -type f \( -name '*.py' -o -name '*.json' -o -name '*.md' \) \
	            -printf '%P\n' \
	            | while IFS= read -r rel; do \
	                install -Dm644 cli/$$d/$$rel $(DESTDIR)$(SHAREDIR)/$$d/$$rel; \
	            done; \
	    fi; \
	done
	@printf '$(G)==>$(N) Installing udev rule to $(DESTDIR)$(UDEVDIR)/$(notdir $(UDEV_RULE))\n'
	@install -Dm644 $(UDEV_RULE) $(DESTDIR)$(UDEVDIR)/$(notdir $(UDEV_RULE))
	@printf '$(G)==>$(N) Installing systemd unit to $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_UNIT))\n'
	@sed 's|@PREDATORSENSE_BIN@|$(BINDIR)|g' $(SYSTEMD_UNIT) \
	    | install -Dm644 /dev/stdin $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_UNIT))
	@printf '$(G)==>$(N) Installing systemd unit to $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_WATCH_UNIT))\n'
	@sed 's|@PREDATORSENSE_BIN@|$(BINDIR)|g' $(SYSTEMD_WATCH_UNIT) \
	    | install -Dm644 /dev/stdin $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_WATCH_UNIT))
	@printf '$(G)==>$(N) Installing systemd unit to $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_BUTTON_UNIT))\n'
	@sed 's|@PREDATORSENSE_BIN@|$(BINDIR)|g' $(SYSTEMD_BUTTON_UNIT) \
	    | install -Dm644 /dev/stdin $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_BUTTON_UNIT))
	@printf '$(G)==>$(N) Installing systemd unit to $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_GAMESYNC_UNIT))\n'
	@sed 's|@PREDATORSENSE_SHARE@|$(SHAREDIR)|g' $(SYSTEMD_GAMESYNC_UNIT) \
	    | install -Dm644 /dev/stdin $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_GAMESYNC_UNIT))
	@printf '$(G)==>$(N) Installing systemd perms unit to $(DESTDIR)$(SYSTEMD_SYSTEM_DIR)/$(notdir $(SYSTEMD_PERMS_UNIT))\n'
	@install -Dm644 $(SYSTEMD_PERMS_UNIT) $(DESTDIR)$(SYSTEMD_SYSTEM_DIR)/$(notdir $(SYSTEMD_PERMS_UNIT))
	@printf '$(G)==>$(N) Installing systemd-sleep resume hook to $(DESTDIR)$(SYSTEMD_SLEEP_DIR)/$(notdir $(SYSTEMD_SLEEP_HOOK))\n'
	@install -Dm755 $(SYSTEMD_SLEEP_HOOK) $(DESTDIR)$(SYSTEMD_SLEEP_DIR)/$(notdir $(SYSTEMD_SLEEP_HOOK))
	@# Enable the system-wide perms unit so platform_profile + battery
	@# threshold writes don't need sudo for users in the predatorsense group.
	@if [ -z "$(DESTDIR)" ] && command -v systemctl >/dev/null 2>&1; then \
	    systemctl daemon-reload 2>/dev/null || true; \
	    systemctl enable --now predatorsense-perms.service 2>/dev/null || \
	        printf '$(Y)note:$(N) `systemctl enable --now predatorsense-perms.service` failed; run it manually if you want passwordless `power` / `battery limit`.\n'; \
	fi
	@printf '$(G)==>$(N) Installing modules-load.d entry to $(DESTDIR)$(MODULES_LOAD_DIR)/$(notdir $(MODULES_LOAD_CONF))\n'
	@install -Dm644 $(MODULES_LOAD_CONF) $(DESTDIR)$(MODULES_LOAD_DIR)/$(notdir $(MODULES_LOAD_CONF))
	@# Shared client library (client.py + tui_common.py) used by the GTK 4 app.
	@if [ -d $(TUI_DIR) ]; then \
	    printf '$(G)==>$(N) Installing shared client library to %s/tui/\n' "$(DESTDIR)$(SHAREDIR)"; \
	    mkdir -p $(DESTDIR)$(SHAREDIR)/tui; \
	    install -m644 $(TUI_DIR)/client.py $(TUI_DIR)/tui_common.py "$(DESTDIR)$(SHAREDIR)/tui/"; \
	fi
	@# Clean up obsolete TUI files and standalone launcher from previous installs.
	@rm -f $(DESTDIR)$(BINDIR)/predatorsense-tui
	@rm -f $(DESTDIR)$(SHAREDIR)/tui/desktop.py \
	       $(DESTDIR)$(SHAREDIR)/tui/tui.py \
	       $(DESTDIR)$(SHAREDIR)/tui/tui.tcss \
	       $(DESTDIR)$(SHAREDIR)/tui/tui_widgets.py \
	       $(DESTDIR)$(SHAREDIR)/tui/tui_tab_*.py \
	       $(DESTDIR)$(SHAREDIR)/tui/README.md
	@# Native GTK 4 + libadwaita desktop application.
	@if [ -d app ]; then \
	    printf '$(G)==>$(N) Installing desktop app to %s/app/\n' "$(DESTDIR)$(SHAREDIR)"; \
	    find app -type f -name '*.py' -printf '%P\n' \
	        | while IFS= read -r rel; do \
	            install -Dm644 "app/$$rel" "$(DESTDIR)$(SHAREDIR)/app/$$rel"; \
	        done; \
	    printf '#!/bin/sh\nexec python3 "$(SHAREDIR)/app/main.py" "$$@"\n' \
	        | install -Dm755 /dev/stdin "$(DESTDIR)$(BINDIR)/predatorsense-app"; \
	    printf '#!/bin/sh\nexec python3 "$(SHAREDIR)/app/button.py" "$$@"\n' \
	        | install -Dm755 /dev/stdin "$(DESTDIR)$(BINDIR)/predatorsense-buttond"; \
	    install -Dm644 assets/predatorsense.desktop \
	        "$(DESTDIR)$(PREFIX)/share/applications/predatorsense.desktop"; \
	    install -Dm644 assets/predatorsense.png \
	        "$(DESTDIR)$(PREFIX)/share/icons/hicolor/256x256/apps/predatorsense.png"; \
	    install -Dm644 assets/predatorsense.png \
	        "$(DESTDIR)$(SHAREDIR)/assets/predatorsense.png"; \
	    install -Dm644 assets/predatorsense-logo.png \
	        "$(DESTDIR)$(SHAREDIR)/assets/predatorsense-logo.png"; \
	    install -Dm644 assets/predator-emblem.png \
	        "$(DESTDIR)$(SHAREDIR)/assets/predator-emblem.png"; \
	    rm -f "$(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/predatorsense.svg"; \
	fi
	@# Reload udev rules (hidraw for the Predator button) and enable the
	@# user button listener automatically on real installs (skipped for DESTDIR).
	@if [ -z "$(DESTDIR)" ] && command -v udevadm >/dev/null 2>&1; then \
	    udevadm control --reload 2>/dev/null || true; \
	    udevadm trigger --subsystem-match=hidraw 2>/dev/null || true; \
	fi
	@if [ -z "$(DESTDIR)" ] && [ -n "$$SUDO_USER" ] && command -v systemctl >/dev/null 2>&1; then \
	    UID_=$$(id -u "$$SUDO_USER" 2>/dev/null); \
	    if [ -n "$$UID_" ] && [ -S "/run/user/$$UID_/bus" ]; then \
	        sudo -u "$$SUDO_USER" XDG_RUNTIME_DIR="/run/user/$$UID_" \
	            DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$$UID_/bus" \
	            sh -c 'systemctl --user daemon-reload && systemctl --user enable --now predatorsense-button.service && systemctl --user restart predatorsense-button.service' 2>/dev/null || \
	            printf '$(Y)note:$(N) enable button listener manually: systemctl --user enable --now predatorsense-button\n'; \
	    fi; \
	fi
	@# Brief; the comprehensive "Done -- here's what to do next" summary
	@# is printed by ./install.sh at the very end so the
	@# *-install targets give the user a single block of instructions at
	@# the bottom of their terminal. Running `make install` alone is
	@# supported but uncommon; tell them what to do — but stay quiet when
	@# ./install.sh drove this (it prints its own final summary).
	@if [ -z "$$PREDATORSENSE_FROM_INSTALLER" ]; then \
	    printf '\n$(B)Userspace installed.$(N) '; \
	    printf 'For the kernel module + group setup, run:\n'; \
	    printf '  $(G)sudo make module-install$(N)\n'; \
	fi

uninstall:
	@# Stop and disable the systemd user unit for the invoking user.
	@if [ -n "$$SUDO_USER" ]; then \
	    UID_=$$(id -u "$$SUDO_USER" 2>/dev/null); \
	    HOME_=$$(getent passwd "$$SUDO_USER" | cut -d: -f6); \
	    if [ -n "$$UID_" ] && [ -S "/run/user/$$UID_/bus" ]; then \
	        printf '$(G)==>$(N) Stopping + disabling user units for %s\n' "$$SUDO_USER"; \
	        sudo -u "$$SUDO_USER" XDG_RUNTIME_DIR="/run/user/$$UID_" \
	            DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$$UID_/bus" \
	            systemctl --user disable --now predatorsense-restore 2>/dev/null || true; \
	        sudo -u "$$SUDO_USER" XDG_RUNTIME_DIR="/run/user/$$UID_" \
	            DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$$UID_/bus" \
	            systemctl --user disable --now predatorsense-powerwatch 2>/dev/null || true; \
	        sudo -u "$$SUDO_USER" XDG_RUNTIME_DIR="/run/user/$$UID_" \
	            DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$$UID_/bus" \
	            systemctl --user disable --now predatorsense-button 2>/dev/null || true; \
	    fi; \
	    if [ -n "$$HOME_" ]; then \
	        rm -f "$$HOME_/.config/systemd/user/default.target.wants/predatorsense-restore.service"; \
	        rm -f "$$HOME_/.config/systemd/user/default.target.wants/predatorsense-powerwatch.service"; \
	        rm -f "$$HOME_/.config/systemd/user/default.target.wants/predatorsense-button.service"; \
	        PIDFILE="$$HOME_/.cache/predatorsense/background.pid"; \
	        if [ -f "$$PIDFILE" ] && [ ! -L "$$PIDFILE" ]; then \
	            PID=$$(head -n 1 "$$PIDFILE" 2>/dev/null | tr -d '[:space:]'); \
	            case "$$PID" in \
	                ''|*[!0-9]*) ;; \
	                *) \
	                    if [ -r "/proc/$$PID/cmdline" ] && \
	                       tr '\0' ' ' < "/proc/$$PID/cmdline" 2>/dev/null | grep -q '_run-loop'; then \
	                        printf '$(G)==>$(N) Killing background worker\n'; \
	                        sudo -u "$$SUDO_USER" kill "$$PID" 2>/dev/null || true; \
	                    fi ;; \
	            esac; \
	            rm -f "$$PIDFILE"; \
	        fi; \
	    fi; \
	fi
	@# rmmod the kernel module if loaded (skip during DESTDIR staged uninstall).
	@if [ -z "$(DESTDIR)" ] && grep -sq '^predatorsense ' /proc/modules; then \
	    printf '$(G)==>$(N) Removing kernel module\n'; \
	    rmmod predatorsense 2>/dev/null || true; \
	fi
	@# Remove DKMS registration and staged sources (skip during DESTDIR staged uninstall).
	@if [ -z "$(DESTDIR)" ]; then \
	    if command -v dkms >/dev/null 2>&1 && \
	       dkms status predatorsense/$(VERSION) 2>/dev/null | grep -q predatorsense; then \
	        printf '$(G)==>$(N) Removing DKMS module predatorsense/$(VERSION)\n'; \
	        dkms remove predatorsense/$(VERSION) --all 2>/dev/null || true; \
	    fi; \
	    rm -rf /usr/src/predatorsense-$(VERSION) 2>/dev/null || true; \
	fi
	@# Drop installed .ko under /lib/modules/*/extra/predatorsense.
	@if [ -z "$(DESTDIR)" ]; then \
	    find /lib/modules -maxdepth 3 -type d -name predatorsense -path '*/extra/predatorsense' \
	        -exec rm -rf {} + 2>/dev/null || true; \
	fi
	@# Remove userspace files.
	@printf '$(G)==>$(N) Removing $(DESTDIR)$(BINDIR)/predatorsense\n'
	@rm -f  $(DESTDIR)$(BINDIR)/predatorsense
	@printf '$(G)==>$(N) Removing $(DESTDIR)$(SHAREDIR)\n'
	@rm -rf $(DESTDIR)$(SHAREDIR)
	@printf '$(G)==>$(N) Removing $(DESTDIR)$(UDEVDIR)/$(notdir $(UDEV_RULE))\n'
	@rm -f  $(DESTDIR)$(UDEVDIR)/$(notdir $(UDEV_RULE))
	@printf '$(G)==>$(N) Removing $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_UNIT))\n'
	@rm -f  $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_UNIT))
	@printf '$(G)==>$(N) Removing $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_WATCH_UNIT))\n'
	@rm -f  $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_WATCH_UNIT))
	@rm -f  $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_BUTTON_UNIT))
	@rm -f  $(DESTDIR)$(SYSTEMD_USER_DIR)/$(notdir $(SYSTEMD_GAMESYNC_UNIT))
	@if [ -z "$(DESTDIR)" ] && command -v systemctl >/dev/null 2>&1; then \
	    systemctl disable --now predatorsense-perms.service 2>/dev/null || true; \
	fi
	@printf '$(G)==>$(N) Removing $(DESTDIR)$(SYSTEMD_SYSTEM_DIR)/$(notdir $(SYSTEMD_PERMS_UNIT))\n'
	@rm -f  $(DESTDIR)$(SYSTEMD_SYSTEM_DIR)/$(notdir $(SYSTEMD_PERMS_UNIT))
	@printf '$(G)==>$(N) Removing $(DESTDIR)$(SYSTEMD_SLEEP_DIR)/$(notdir $(SYSTEMD_SLEEP_HOOK))\n'
	@rm -f  $(DESTDIR)$(SYSTEMD_SLEEP_DIR)/$(notdir $(SYSTEMD_SLEEP_HOOK))
	@printf '$(G)==>$(N) Removing $(DESTDIR)$(MODULES_LOAD_DIR)/$(notdir $(MODULES_LOAD_CONF))\n'
	@rm -f  $(DESTDIR)$(MODULES_LOAD_DIR)/$(notdir $(MODULES_LOAD_CONF))
	@printf '$(G)==>$(N) Removing TUI launcher + files\n'
	@rm -f  $(DESTDIR)$(BINDIR)/predatorsense-tui
	@rm -rf $(DESTDIR)$(SHAREDIR)/tui
	@printf '$(G)==>$(N) Removing desktop app launcher + assets\n'
	@rm -f  $(DESTDIR)$(BINDIR)/predatorsense-app
	@rm -f  $(DESTDIR)$(BINDIR)/predatorsense-buttond
	@rm -rf $(DESTDIR)$(SHAREDIR)/app
	@rm -f  $(DESTDIR)$(PREFIX)/share/applications/predatorsense.desktop
	@rm -f  $(DESTDIR)$(PREFIX)/share/icons/hicolor/256x256/apps/predatorsense.png
	@rm -f  $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/predatorsense.svg
	@rm -rf $(DESTDIR)$(SHAREDIR)/assets
	@if [ -z "$(DESTDIR)" ]; then \
	    udevadm control --reload 2>/dev/null || true; \
	fi
	@printf '\n$(B)Uninstalled.$(N)\n'
	@printf '  $(D)Per-user data left alone: ~/.config/predatorsense/ (profiles,$(N)\n'
	@printf '  $(D)keymap, custom designs/animations) and ~/.cache/predatorsense/.$(N)\n'
	@printf '  $(D)sbctl signing keys at /var/lib/sbctl/ left in place.$(N)\n'

# Signing is off by default (non-SecureBoot). Pass SECUREBOOT=1 to sign:
#   sudo make module-install SECUREBOOT=1
SECUREBOOT       ?=
SB_FLAG          := $(if $(filter-out 0,$(SECUREBOOT)),--secureboot,)

module-install: install
	@if [ "$$EUID" -ne 0 ]; then \
	    echo "module-install must be run as root (sudo make module-install)"; \
	    exit 1; \
	fi
	PREDATORSENSE_SKIP_USERSPACE=1 ./install.sh --auto $(SB_FLAG)

dkms-install: install
	@if [ "$$EUID" -ne 0 ]; then \
	    echo "dkms-install must be run as root (sudo make dkms-install)"; \
	    exit 1; \
	fi
	PREDATORSENSE_SKIP_USERSPACE=1 ./install.sh --dkms $(SB_FLAG)

manual-install: install
	@if [ "$$EUID" -ne 0 ]; then \
	    echo "manual-install must be run as root (sudo make manual-install)"; \
	    exit 1; \
	fi
	PREDATORSENSE_SKIP_USERSPACE=1 ./install.sh --manual $(SB_FLAG)

purge: uninstall
	@# uninstall + nuke per-user data. Useful for clean reinstalls.
	@if [ -n "$$SUDO_USER" ]; then \
	    HOME_=$$(getent passwd "$$SUDO_USER" | cut -d: -f6); \
	    if [ -n "$$HOME_" ]; then \
	        printf '$(G)==>$(N) Removing %s/.config/predatorsense and %s/.cache/predatorsense\n' "$$HOME_" "$$HOME_"; \
	        rm -rf "$$HOME_/.config/predatorsense" "$$HOME_/.cache/predatorsense"; \
	    fi; \
	fi
