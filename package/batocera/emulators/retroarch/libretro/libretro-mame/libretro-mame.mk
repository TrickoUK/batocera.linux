################################################################################
#
# libretro-mame
#
################################################################################

# 27/09 mamedev sync (mame0289-1168), Voodoo texture supersampling + edge AA options, fork-carried game fixes
LIBRETRO_MAME_VERSION = 924155bb4316cb99ff37a21da077fee09877f56c
LIBRETRO_MAME_SITE = $(call github,TrickoUK,libretro-mame,$(LIBRETRO_MAME_VERSION))
LIBRETRO_MAME_LICENSE = MAME

# Build from the local fork checkout instead of re-downloading a fresh tarball
# per pinned commit - buildroot names the build dir after VERSION, so every
# hash bump otherwise means a from-scratch extract/build with no ccache reuse.
# Comment out to fall back to the tarball-pinned build (e.g. before an
# upstream PR or a clean/CI-style build), bumping LIBRETRO_MAME_VERSION above
# to match.
LIBRETRO_MAME_OVERRIDE_SRCDIR = /var/mnt/work/batocera-build/libretro-mame
LIBRETRO_MAME_OVERRIDE_SRCDIR_RSYNC_EXCLUSIONS = --exclude=.git

LIBRETRO_MAME_DEPENDENCIES = alsa-lib retroarch host-python3 batocera-launch-libretro-mame

$(eval $(call register,mame.libretro.core.yml))
$(eval $(call register-if-kconfig,BR2_PACKAGE_BATOCERA_TARGET_X86_64_ANY,sega-arcade.mame.libretro.core.yml))

# Limit number of jobs not to eat too much RAM....
total_memory_kb := $(shell grep MemTotal /proc/meminfo | awk '{print $$2}')
memory_based_jobs := $(shell echo $$(( $(total_memory_kb) / 1024 / 1024 / 2 + 1)))
cpu_threads := $(shell nproc)
jobs := $(shell echo $$(( $(memory_based_jobs) < $(cpu_threads) ? $(memory_based_jobs) : $(cpu_threads) )))
LIBRETRO_MAME_JOBS := $(jobs)

# Enable the libretro OSD's optional GPU render-target service (dlopen-based
# EGL/GL, opt-in at build time) so the mame_psx_gpu_hle core option actually
# has a GPU path to switch to instead of silently no-opping back to software.
LIBRETRO_MAME_EXTRA_ARGS += HAVE_RETRO_GPU_TARGET=1

# Determine the correct make target based on architecture
# Default to 'linux' for non-x86 architectures to avoid the -m64 flag issue
LIBRETRO_MAME_ARCH = linux

ifeq ($(BR2_x86_64),y)
    LIBRETRO_MAME_EXTRA_ARGS += PTR64=1 LIBRETRO_CPU=x86_64 PLATFORM=x86
    LIBRETRO_MAME_ARCH = linux_x64
else ifeq ($(BR2_i386),y)
    LIBRETRO_MAME_EXTRA_ARGS += PTR64=0 LIBRETRO_CPU=x86 PLATFORM=x86
    LIBRETRO_MAME_ARCH = linux_x86
else ifeq ($(BR2_RISCV_64),y)
    LIBRETRO_MAME_EXTRA_ARGS += PTR64=1 LIBRETRO_CPU=riscv64 PLATFORM=riscv64
else ifeq ($(BR2_riscv),y)
    LIBRETRO_MAME_EXTRA_ARGS += PTR64=0 LIBRETRO_CPU=riscv PLATFORM=riscv
else ifeq ($(BR2_arm),y)
    LIBRETRO_MAME_EXTRA_ARGS += PTR64=0 LIBRETRO_CPU=arm PLATFORM=arm NOASM=1
# the binary outgrows the default short PLT entries
    LIBRETRO_MAME_ARCHOPTS += -Wl,--long-plt
else ifeq ($(BR2_aarch64),y)
    LIBRETRO_MAME_EXTRA_ARGS += PTR64=1 LIBRETRO_CPU=arm64 PLATFORM=arm64
    LIBRETRO_MAME_ARCHOPTS += -D__aarch64__
endif

ifeq ($(BR2_ENABLE_DEBUG),y)
    LIBRETRO_MAME_EXTRA_ARGS += SYMBOLS=1 OPTIMIZE=0
endif

# Arcade-only SOURCEFILTER - drops every driver source file that declares
# only CONS()/COMP()/SYST() (console/computer/other) systems, cutting compiled
# driver files and enabled CPU/sound/video/machine/bus cores roughly in half.
# The filter lives in the fork itself (fork-specific/arcade.flt) so it stays in
# step with the driver tree it describes and gets regenerated with each
# upstream MAME sync - see the fork's CLAUDE.md "Arcade-only build filter".

define LIBRETRO_MAME_INSTALL_STAGING_CMDS
    $(INSTALL) -D $(@D)/mame_libretro.so \
        $(STAGING_DIR)/usr/lib/libretro/mame_libretro.so
    mkdir -p $(STAGING_DIR)/usr/share/lr-mame/hash
    cp -R $(@D)/hash $(STAGING_DIR)/usr/share/lr-mame
    mkdir -p $(TARGET_DIR)/usr/share/mame
    cp $(BR2_EXTERNAL_BATOCERA_PATH)/package/batocera/emulators/mame/blank.fmtowns \
        $(TARGET_DIR)/usr/share/mame/blank.fmtowns
endef

define LIBRETRO_MAME_BUILD_CMDS
    $(MAKE) -j$(LIBRETRO_MAME_JOBS) -l$(LIBRETRO_MAME_JOBS) -C $(@D)/ \
        $(LIBRETRO_MAME_ARCH) OPENMP=1 REGENIE=1 VERBOSE=1 NOWERROR=1 \
		PYTHON_EXECUTABLE=python3 CONFIG=libretro LIBRETRO_OS="unix" \
		ARCH="" PROJECT="" ARCHOPTS="$(LIBRETRO_MAME_ARCHOPTS)" \
        OVERRIDE_CC="$(TARGET_CC)" OVERRIDE_CXX="$(TARGET_CXX)" \
        OVERRIDE_LD="$(TARGET_CXX)" RANLIB="$(TARGET_RANLIB)" \
		AR="$(TARGET_AR)" $(LIBRETRO_MAME_EXTRA_ARGS) \
		CROSS_BUILD=1 TARGET="mame" SUBTARGET="mame" RETRO=1 \
		SOURCEFILTER="fork-specific/arcade.flt" \
		OSD="retro" DEBUG=0
endef

define LIBRETRO_MAME_INSTALL_TARGET_CMDS
    $(INSTALL) -D $(@D)/mame_libretro.so \
        $(TARGET_DIR)/usr/lib/libretro/mame_libretro.so
    mkdir -p $(TARGET_DIR)/usr/share/lr-mame/hash
    cp -R $(@D)/hash $(TARGET_DIR)/usr/share/lr-mame

    mkdir -p $(TARGET_DIR)/usr/share/mame
    cp $(BR2_EXTERNAL_BATOCERA_PATH)/package/batocera/emulators/mame/blank.fmtowns \
        $(TARGET_DIR)/usr/share/mame/blank.fmtowns

    # Copy coin drop and coin limit plugins
    mkdir -p $(TARGET_DIR)/usr/bin/mame/
    cp -R -u $(@D)/plugins $(TARGET_DIR)/usr/bin/mame/
    cp -R -u $(BR2_EXTERNAL_BATOCERA_PATH)/package/batocera/emulators/mame/coindrop \
        $(BR2_EXTERNAL_BATOCERA_PATH)/package/batocera/emulators/mame/coinlimit \
        $(TARGET_DIR)/usr/bin/mame/plugins
endef

# batocera-launch reads software lists from /usr/bin/mame/hash, which only the
# standalone mame package installs. Without it, point that path at our own lists.
ifneq ($(BR2_PACKAGE_MAME),y)
define LIBRETRO_MAME_LINK_SOFTWARE_LISTS
    ln -sfn /usr/share/lr-mame/hash $(TARGET_DIR)/usr/bin/mame/hash
endef
LIBRETRO_MAME_POST_INSTALL_TARGET_HOOKS += LIBRETRO_MAME_LINK_SOFTWARE_LISTS
endif

$(eval $(generic-package))
$(eval $(emulator-info-package))
