# This file is part of The Batocera Linux Distribution (https://batocera.org).
# Copyright (c) 2026 The Batocera Team.
#
# The Batocera Linux Distribution is free software: you can redistribute it
# and/or modify it under the terms of the GNU Lesser General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# The Batocera Linux Distribution is distributed in the hope that it will be
# useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU Lesser
# General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with The Batocera Linux Distribution. If not, see
# <https://www.gnu.org/licenses/>.
#
# YOU MUST RETAIN THE LICENSE AND COPYRIGHT NOTICES ABOVE IN ANY
# REDISTRIBUTED VERSION OF THIS FILE.

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Final

from batocera_common.dataclasses import cached_dataclass, cached_property
from batocera_launch_libretro import Core

if TYPE_CHECKING:
    from batocera_launch import Gun, LibretroConfig

# Dolphin uses Wiimote/Nunchuk via RetroArch joypad, not RETRO_DEVICE_LIGHTGUN
_WIIMOTE_TO_RA: Final = {
    'b': 'b',
    'a': 'a',
    '1': 'start',
    '2': 'select',
    '+': 'r',
    '-': 'l',
    'up': 'up',
    'down': 'down',
    'left': 'left',
    'right': 'right',
    'c': 'x',
    'z': 'y',
    'shake': 'r2',
    'tiltforward': 'l3',
}

# Gun button names to Wiimote buttons (defaults)
_ACTION_TO_WIIMOTE: Final = {
    'trigger': 'b',
    'action': 'a',
    'start': '+',
    'select': '-',
    'sub1': '1',
    'sub2': '2',
    'up': 'up',
    'down': 'down',
    'left': 'left',
    'right': 'right',
}

# Gun button names to virtual light gun mapping in RetroArch
_ACTION_TO_GUN: Final = {
    'trigger': 1,
    'action': 2,
    'start': 3,
    'select': 4,
    'sub1': 5,
    'sub2': 6,
    'up': 8,
    'down': 9,
    'left': 10,
    'right': 11,
}

_GUN_MBTN_KEYS: Final = (
    'gun_trigger',
    'gun_offscreen_shot',
    'gun_aux_a',
    'gun_aux_b',
    'gun_aux_c',
    'gun_start',
    'gun_select',
    'gun_dpad_up',
    'gun_dpad_down',
    'gun_dpad_left',
    'gun_dpad_right',
)


def _ir_value(value: str, /) -> str:
    """A gamesdb calibration as the core lists it: '14.70' is '14.7', '15.0' is '15'."""
    try:
        return f'{float(value):g}'
    except ValueError:
        return value


@cached_dataclass
class Dolphin(Core):
    gun_mapping: ClassVar = {'default': {'device': 769, 'p1': 0, 'p2': 1, 'p3': 2, 'p4': 3}}

    # batocera's "dolphin" core is ParaLLEl GX1 (libretro/parallel-gx1)
    @cached_property
    def library_prefix(self) -> str:
        return 'parallel_gx1'

    @cached_property
    def player1_device_type(self) -> str | None:
        return self.config.get_str('controller1_wii', '1')

    @cached_property
    def player2_device_type(self) -> str | None:
        return self.config.get_str('controller2_wii', '1')

    @cached_property
    def player3_device_type(self) -> str | None:
        return self.config.get_str('controller3_wii', '1')

    @cached_property
    def player4_device_type(self) -> str | None:
        return self.config.get_str('controller4_wii', '1')

    def set_core_options(self, core_options: LibretroConfig, /) -> None:
        # Wii System Languages
        core_options.set_from_config('dolphin_language', 'wii_language', default='1')

        # Wii Resolution Scale
        core_options.set_from_config('dolphin_efb_scale', 'wii_resolution', default='1')

        # Anisotropic Filtering
        core_options.set_from_config('dolphin_max_anisotropy', 'wii_anisotropic', default='0')

        # Anti-aliasing
        core_options.set_from_config('dolphin_anti_aliasing', 'wii_antialiasing', default='0')

        # Wii Tv Mode
        core_options.set_from_config('dolphin_widescreen', 'wii_widescreen', default='enabled')

        # Widescreen Hack
        core_options.set_from_config('dolphin_widescreen_hack', 'wii_widescreen_hack', default='disabled')

        # Shader Compilation Mode (default: the core's Async UberShaders, no stutter)
        core_options.set_from_config('dolphin_shader_compilation_mode', 'wii_shader_mode', default='2')
        core_options.set_from_config('dolphin_wait_for_shaders', 'wii_wait_for_shaders', default='disabled')
        core_options.set_from_config('dolphin_shader_cache', 'wii_shader_cache', default='disabled')

        # CPU / timing (defaults are the core's)
        core_options.set_from_config('dolphin_cpu_clock_rate', 'wii_cpu_clock', default='1.00')
        core_options.set_from_config('dolphin_main_cpu_thread', 'wii_dual_core', default='enabled')
        core_options.set_from_config('dolphin_sync_gpu', 'wii_sync_gpu', default='disabled')
        core_options.set_from_config('dolphin_fast_disc_speed', 'wii_fast_disc', default='disabled')

        # Graphics (defaults are the core's; a game's own settings still win over these)
        core_options.set_from_config('dolphin_texture_cache_accuracy', 'wii_texture_cache', default='128')
        core_options.set_from_config('dolphin_force_texture_filtering_mode', 'wii_texture_filtering', default='0')
        core_options.set_from_config('dolphin_pixel_lighting', 'wii_pixel_lighting', default='disabled')
        core_options.set_from_config('dolphin_vertex_rounding', 'wii_vertex_rounding', default='disabled')
        core_options.set_from_config('dolphin_disable_copy_filter', 'wii_disable_copy_filter', default='enabled')
        core_options.set_from_config('dolphin_bbox_enabled', 'wii_bbox', default='disabled')
        core_options.set_from_config('dolphin_immediate_xfb', 'wii_immediate_xfb', default='disabled')

        # Light gun
        core_options.set('dolphin_ir_mode', '3' if self.config.use_guns and self.guns else '1')

    def set_gun_core_options(self, core_options: LibretroConfig, /) -> None:
        # Dolphin IR calibration from metadata
        # (RetroArch drops a value the core does not list: see 002-lightgun-support)
        core_options.set('dolphin_ir_offset', _ir_value(self.metadata.get('gun_vertical_offset', '10')))
        core_options.set('dolphin_ir_yaw', _ir_value(self.metadata.get('gun_yaw', '25')))
        core_options.set('dolphin_ir_pitch', _ir_value(self.metadata.get('gun_pitch', '20')))

    def set_gun_config_for_player(self, custom_config: LibretroConfig, player_number: int, gun: Gun, /) -> None:
        # Dolphin uses Wiimote via RetroArch joypad, not RETRO_DEVICE_LIGHTGUN

        # Clear all gun-specific mappings
        for gun_key in _GUN_MBTN_KEYS:
            custom_config.set(f'input_player{player_number}_{gun_key}_mbtn', '')

        # Override with game-specific metadata
        action_to_wiimote = dict(_ACTION_TO_WIIMOTE)
        for action in action_to_wiimote:
            if gun_action := self.metadata.get(f'gun_{action}'):
                action_to_wiimote[action] = gun_action

        # Apply mapping to RetroArch config
        for action, wiimote in action_to_wiimote.items():
            ra_button = _WIIMOTE_TO_RA.get(wiimote)
            gun_button = _ACTION_TO_GUN.get(action)
            if ra_button is not None and gun_button is not None:
                custom_config.set(f'input_player{player_number}_{ra_button}_mbtn', gun_button)
