################################################################################
#
# libretro-dolphin
#
################################################################################
# ParaLLEl GX1 (libretro/parallel-gx1), the successor of the libretro Dolphin
# core. batocera keeps calling it "dolphin"; the library is
# parallel_gx1_libretro.so (batocera_launch_libretro/cores/dolphin.py).
# Version: Commits on Nov 22, 2026
LIBRETRO_DOLPHIN_VERSION = b7c6fa57a65305700f3cb18da30026ced60d946e
LIBRETRO_DOLPHIN_SITE = $(call github,libretro,parallel-gx1,$(LIBRETRO_DOLPHIN_VERSION))
LIBRETRO_DOLPHIN_LICENSE = GPLv2
LIBRETRO_DOLPHIN_DEPENDENCIES = retroarch
LIBRETRO_DOLPHIN_EMULATOR_INFO = dolphin.libretro.core.yml

# hidapi, libusb, the Vulkan headers and libretro-common are the core's own.
# The build tree sits in batocera's git checkout, so the revision is given
# rather than asked of git. HAVE_HIDAPI=0: no hidraw scanning for real
# Wiimotes, which took the Steam Deck's controller (was 003-remove-hidapi).
LIBRETRO_DOLPHIN_MAKE_OPTS = platform=unix HAVE_HIDAPI=0 \
    SCM_REV=$(LIBRETRO_DOLPHIN_VERSION) \
    SCM_DESC=$(shell echo $(LIBRETRO_DOLPHIN_VERSION) | cut -c 1-10) \
    SCM_BRANCH=master SCM_AHEAD=0

ifeq ($(BR2_x86_64),y)
    LIBRETRO_DOLPHIN_MAKE_OPTS += arch=x86_64
else ifeq ($(BR2_aarch64),y)
    LIBRETRO_DOLPHIN_MAKE_OPTS += arch=arm64
endif

ifeq ($(BR2_PACKAGE_BATOCERA_VULKAN),y)
    LIBRETRO_DOLPHIN_MAKE_OPTS += HAVE_VULKAN=1
else
    LIBRETRO_DOLPHIN_MAKE_OPTS += HAVE_VULKAN=0
endif

define LIBRETRO_DOLPHIN_BUILD_CMDS
	$(TARGET_CONFIGURE_OPTS) $(MAKE) CXX="$(TARGET_CXX)" CC="$(TARGET_CC)" \
		AR="$(TARGET_AR)" -C $(@D) -f Makefile $(LIBRETRO_DOLPHIN_MAKE_OPTS)
endef

define LIBRETRO_DOLPHIN_INSTALL_TARGET_CMDS
	$(INSTALL) -D $(@D)/parallel_gx1_libretro.so \
		$(TARGET_DIR)/usr/lib/libretro/parallel_gx1_libretro.so
endef

define LIBRETRO_DOLPHIN_SYS_FOLDER
	mkdir -p $(TARGET_DIR)/usr/share/batocera/datainit/bios/dolphin-emu/Sys
	cp -r $(@D)/Data/Sys/* $(TARGET_DIR)/usr/share/batocera/datainit/bios/dolphin-emu/Sys
endef

LIBRETRO_DOLPHIN_POST_INSTALL_TARGET_HOOKS += LIBRETRO_DOLPHIN_SYS_FOLDER

$(eval $(generic-package))
$(eval $(emulator-info-package))
