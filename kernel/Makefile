# SPDX-License-Identifier: GPL-2.0-only
#
# Out-of-tree build for predatorsense.

obj-m += predatorsense.o
predatorsense-y := predatorsense-main.o predatorsense-battery.o \
                    predatorsense-gaming.o

PS_SRC_DIR := $(if $(src),$(src),$(CURDIR))
PS_VERSION := $(strip $(shell \
	if [ -f "$(PS_SRC_DIR)/../VERSION" ]; then \
		cat "$(PS_SRC_DIR)/../VERSION"; \
	elif [ -f "$(PS_SRC_DIR)/dkms.conf" ]; then \
		sed -n 's/^PACKAGE_VERSION="\([^"]*\)"/\1/p' "$(PS_SRC_DIR)/dkms.conf"; \
	else \
		echo 0.2.0; \
	fi))
ccflags-y += -DPREDATORSENSE_VERSION=\"$(PS_VERSION)\"

KDIR ?= /lib/modules/$(shell uname -r)/build
PWD  := $(CURDIR)

# Auto-detect a Clang/LLVM-built kernel (Arch, CachyOS, and others).
# Building an out-of-tree module with GCC against such a kernel fails:
# kbuild replays the kernel's own clang-only flags (-mllvm,
# -mretpoline-external-thunk, -mstack-alignment=8,
# -fexperimental-late-parse-attributes, -fsplit-lto-unit, ...) which GCC
# rejects outright. When the kernel config says CONFIG_CC_IS_CLANG=y we
# switch the whole build to LLVM=1 so the module is compiled with the
# same toolchain. Override explicitly with `make LLVM=0` (or LLVM=1).
LLVM ?= $(if $(shell grep -sx 'CONFIG_CC_IS_CLANG=y' $(KDIR)/.config 2>/dev/null),1,)
KBUILD_LLVM := $(if $(filter-out 0,$(LLVM)),LLVM=$(LLVM),)

all:
	$(MAKE) -C $(KDIR) M=$(PWD) $(KBUILD_LLVM) modules

clean:
	$(MAKE) -C $(KDIR) M=$(PWD) $(KBUILD_LLVM) clean

install: all
	$(MAKE) -C $(KDIR) M=$(PWD) $(KBUILD_LLVM) modules_install
	depmod -a

# Quick reload during development (already built; requires root).
reload:
	-sudo rmmod predatorsense 2>/dev/null || true
	sudo insmod predatorsense.ko
	@echo "Loaded. Watch:  sudo dmesg -w | grep predatorsense"

.PHONY: all clean install reload
