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
from batocera_launch import precalibrate_reicast_guns
from batocera_launch_libretro import DisableAnalogModeMixin, RACore

if TYPE_CHECKING:
    from batocera_launch import Controller, Gun, LibretroConfig


# The values ParaLLEl DC takes for its options, from what ES and older
# configs give: RetroArch drops a value its option does not list and the
# core gets the default.
_TEXUPSCALE: Final = {'1': 'disabled', '2': '2x', '4': '4x', '6': '6x'}
_RESOLUTION_SCALES: Final = (8, 4, 2, 1)


def _internal_resolution(value: str, /) -> str:
    """'2x', or a legacy width x height: the largest of 1x/2x/4x/8x that is no larger."""
    if value in ('1x', '2x', '4x', '8x'):
        return value
    try:
        width = int(value.split('x', 1)[0])
    except ValueError:
        return '1x'
    return next((f'{scale}x' for scale in _RESOLUTION_SCALES if 640 * scale <= width), '1x')


@cached_dataclass
class FlycastVL(DisableAnalogModeMixin, RACore):
    gun_mapping: ClassVar = {'default': {'device': 4, 'p1': 0, 'p2': 1, 'p3': 2, 'p4': 3}}

    def precalibrate_guns(self) -> None:
        precalibrate_reicast_guns(
            self.system, self.rom, self.emulator.gun_precalibration_dir, self.emulator.saves_dir / 'reicast'
        )

    def set_config(self, custom_config: LibretroConfig, /) -> None:
        super().set_config(custom_config)

        if self.system != 'dreamcast':
            custom_config.set('input_player1_select', 'num5')


@cached_dataclass
class Flycast(FlycastVL):
    # batocera's "flycast" core is ParaLLEl DC (libretro/parallel-dc)
    @cached_property
    def library_prefix(self) -> str:
        return 'parallel_dc'

    def set_button_mappings(self, controller: Controller, button_mappings: dict[str, str], /) -> None:
        # Some input adaptations for some cores...
        # Z is important, in case l2 (z) is not available for this pad, use l1
        if self.system == 'dreamcast' and 'r2' not in controller.inputs:
            button_mappings['pageup'] = 'l2'
            button_mappings['l2'] = 'l'
            button_mappings['pagedown'] = 'r2'
            button_mappings['r2'] = 'r'

        if (
            self.system in ('atomiswave', 'naomi', 'naomi2')
            and self.config.get('reicast_allow_service_buttons') == 'enabled'
        ):
            button_mappings['l3'] = 'r3'
            button_mappings['r3'] = 'l3'

    def set_config(self, custom_config: LibretroConfig, /) -> None:
        super().set_config(custom_config)

        ## Sega Dreamcast controller
        ## Left Analog To Dpad (Forced) is convenient for Arcade Systems (Atomiswave, Naomi 1 and 2)
        for player_number in range(1, 5):
            dc_val = self.config.get(f'controller{player_number}_dc', '1')
            if dc_val == '5':  # "Gamepad using left analog stick"
                custom_config.set(f'input_libretro_device_p{player_number}', '1')
                custom_config.set(f'input_player{player_number}_analog_dpad_mode', '3')
            else:
                custom_config.set(f'input_libretro_device_p{player_number}', dc_val)
                custom_config.set(f'input_player{player_number}_analog_dpad_mode', '0')

        # wheel
        if self.config.use_wheels and self.wheels:
            custom_config.set('input_libretro_device_p1', '2049')  # Race Controller

    def set_core_options(self, core_options: LibretroConfig, /) -> None:
        # force vmu all, to save in saves (otherwise, it saves in game_dir, which is bios)
        core_options.set('reicast_per_content_vmus', 'All VMUs')

        # Threaded Rendering
        core_options.set('reicast_threaded_rendering', 'enabled')

        # Crossbar Colors
        need_crosses = self.emulator.guns_need_crosses
        core_options.set_from_config('reicast_lightgun1_crosshair', default='Red' if need_crosses else 'disabled')
        core_options.set_from_config('reicast_lightgun2_crosshair', default='Blue' if need_crosses else 'disabled')
        core_options.set_from_config('reicast_lightgun3_crosshair', default='Green' if need_crosses else 'disabled')
        core_options.set_from_config('reicast_lightgun4_crosshair', default='White' if need_crosses else 'disabled')

        # Video resolution
        core_options.set(
            'reicast_internal_resolution',
            _internal_resolution(self.config.get_str('reicast_internal_resolution', '1x')),
        )

        # Textures Mip-mapping (blur): off is the core's "Force Texture LOD0"
        core_options.set(
            'reicast_force_texture_lod0',
            'disabled' if self.config.get('reicast_mipmapping') == 'enabled' else 'enabled',
        )

        # Anisotropic Filtering
        anisotropic = self.config.get_str('reicast_anisotropic_filtering', 'disabled')
        core_options.set('reicast_anisotropic_filtering', 'disabled' if anisotropic == 'off' else anisotropic)

        core_options.set_from_config('reicast_alpha_sorting', default='per-triangle (normal)')

        # Texture Upscaling (xBRZ)
        texupscale = self.config.get_str('reicast_texupscale', 'disabled')
        core_options.set('reicast_texupscale', _TEXUPSCALE.get(texupscale, texupscale))

        # Frame Skip
        core_options.set_from_config('reicast_frame_skipping', default='disabled')

        # Rendering (defaults are the core's)
        core_options.set_from_config('reicast_ssaa', default='disabled')
        core_options.set_from_config('reicast_rendering_method', default='rasterizer')
        core_options.set_from_config('reicast_ta_processing', default='cpu')
        core_options.set_from_config('reicast_gpu_texture_decode', default='enabled')
        core_options.set_from_config('reicast_render_to_texture_upscaling', default='1x')
        core_options.set_from_config('reicast_texupscale_max_filtered_texture_size', default='256')
        core_options.set_from_config('reicast_pvr2_scaler', default='disabled')
        core_options.set_from_config('reicast_cable_type', default='TV (Composite)')
        core_options.set_from_config('reicast_broadcast', default='Default')

        # Emulation / performance (defaults are the core's)
        core_options.set_from_config('reicast_sh4_timing', default='legacy')
        core_options.set_from_config('reicast_precompile_fpcb', default='disabled')
        core_options.set_from_config('reicast_div_matching', default='disabled')
        core_options.set_from_config('reicast_gdrom_fast_loading', default='disabled')
        core_options.set_from_config('reicast_arm7_recompiler', default='enabled')
        core_options.set_from_config('reicast_naomi_wheel_ffb', default='disabled')

        # Widescreen Cheat
        if (
            self.config.get('reicast_widescreen_cheats') == 'enabled'
            and self.config.get('ratio') == '16/9'
            and self.config.get('bezel') == 'none'
        ):
            widescreen_cheat = 'enabled'
        else:
            widescreen_cheat = 'disabled'

        core_options.set('reicast_widescreen_cheats', widescreen_cheat)

        # Widescreen Hack (prefer Cheat)
        if (
            self.config.get('reicast_widescreen_hack') == 'enabled'
            and self.config.get('ratio') == '16/9'
            and self.config.get('bezel') == 'none'
            and self.config.get('reicast_widescreen_cheats') != 'enabled'
        ):
            widescreen_hack = 'enabled'
        else:
            widescreen_hack = 'disabled'

        core_options.set('reicast_widescreen_hack', widescreen_hack)

        # Bios
        core_options.set_from_config('reicast_language', default='Default')
        core_options.set_from_config('reicast_region', default='Default')

        ## Atomiswave / Naomi

        # Screen Orientation
        if self.system == 'atomiswave':
            rotation = self.config.get('screen_rotation_atomiswave', 'horizontal')
        elif self.system == 'naomi':
            rotation = self.config.get('screen_rotation_naomi', 'horizontal')
        else:
            rotation = 'horizontal'

        core_options.set('reicast_screen_rotation', rotation)

        core_options.set_from_config('reicast_allow_service_buttons', default='disabled')

        # wheel
        core_options.set(
            'reicast_analog_stick_deadzone', '0%' if self.config.use_wheels and self.wheels else '15%'
        )  # 15% = default value

    def get_pedal_config_name_for_player(self, player_number: int, /) -> str:
        if self.config.get_bool('flycast_offscreen_reload'):
            return super().get_pedal_config_name_for_player(player_number)
        return f'input_player{player_number}_gun_aux_a'

    def set_gun_config_for_player(self, custom_config: LibretroConfig, player_number: int, gun: Gun, /) -> None:
        if self.config.get_bool('flycast_offscreen_reload'):
            custom_config.set(f'input_player{player_number}_gun_start_mbtn', '')
            custom_config.set(f'input_player{player_number}_gun_select_mbtn', '')
            custom_config.set(f'input_player{player_number}_gun_aux_a_mbtn', '')
            custom_config.set(f'input_player{player_number}_gun_aux_a_mbtn', 3)
            custom_config.set(f'input_player{player_number}_gun_start_mbtn', 4)
            custom_config.set(f'input_player{player_number}_gun_select_mbtn', 5)
        else:
            custom_config.set(f'input_player{player_number}_gun_offscreen_shot_mbtn', '')
            custom_config.set(f'input_player{player_number}_gun_aux_a_mbtn', 2)
