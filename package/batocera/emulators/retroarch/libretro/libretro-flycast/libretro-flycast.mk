################################################################################
#
# libretro-flycast
#
################################################################################
# ParaLLEl DC (libretro/parallel-dc), the successor of the libretro Flycast
# core. batocera keeps calling it "flycast"; the library is
# parallel_dc_libretro.so (batocera_launch_libretro/cores/flycast.py).
# Version: Commits on Nov 22, 2026
LIBRETRO_FLYCAST_VERSION = ef4c75545613a608e039b29a2b7efc6bf80547ef
LIBRETRO_FLYCAST_SITE = $(call github,libretro,parallel-dc,$(LIBRETRO_FLYCAST_VERSION))
LIBRETRO_FLYCAST_LICENSE = GPLv2
LIBRETRO_FLYCAST_DEPENDENCIES = retroarch
LIBRETRO_FLYCAST_EMULATOR_INFO = flycast.libretro.core.yml

# The Makefile's unix platform; it picks the recompiler from ARCH. Its own
# CFLAGS/LDFLAGS are set with :=, so they are not passed on the command line.
LIBRETRO_FLYCAST_MAKE_OPTS = platform=unix \
    GIT_VERSION='" $(shell echo $(LIBRETRO_FLYCAST_VERSION) | cut -c 1-7)"'

ifeq ($(BR2_x86_64),y)
    LIBRETRO_FLYCAST_MAKE_OPTS += ARCH=x86_64
else ifeq ($(BR2_aarch64),y)
    LIBRETRO_FLYCAST_MAKE_OPTS += ARCH=aarch64
else ifeq ($(BR2_arm),y)
    LIBRETRO_FLYCAST_MAKE_OPTS += ARCH=arm
else ifeq ($(BR2_RISCV_64),y)
    LIBRETRO_FLYCAST_MAKE_OPTS += ARCH=riscv64
endif

ifeq ($(BR2_PACKAGE_BATOCERA_TARGET_X86_64_ANY),y)
    LIBRETRO_FLYCAST_DEPENDENCIES += libgl
else ifeq ($(BR2_PACKAGE_HAS_LIBGLES),y)
    LIBRETRO_FLYCAST_DEPENDENCIES += libgles
    LIBRETRO_FLYCAST_MAKE_OPTS += FORCE_GLES=1
endif

# the Vulkan headers are the core's own (core/deps/khronos)
ifeq ($(BR2_PACKAGE_BATOCERA_VULKAN),y)
    LIBRETRO_FLYCAST_MAKE_OPTS += HAVE_VULKAN=1
else
    LIBRETRO_FLYCAST_MAKE_OPTS += HAVE_VULKAN=0
endif

define LIBRETRO_FLYCAST_BUILD_CMDS
	$(TARGET_CONFIGURE_OPTS) $(MAKE) CXX="$(TARGET_CXX)" CC="$(TARGET_CC)" \
		AS="$(TARGET_AS)" -C $(@D) -f Makefile $(LIBRETRO_FLYCAST_MAKE_OPTS)
endef

define LIBRETRO_FLYCAST_INSTALL_TARGET_CMDS
	$(INSTALL) -D $(@D)/parallel_dc_libretro.so \
		$(TARGET_DIR)/usr/lib/libretro/parallel_dc_libretro.so
endef

$(eval $(generic-package))
$(eval $(emulator-info-package))
