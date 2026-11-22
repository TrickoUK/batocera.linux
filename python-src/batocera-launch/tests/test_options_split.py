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

"""system.options.split: the options tree in SystemConfig.load()."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from batocera_common.key_value_config import KeyValueConfig
from batocera_common.options_tree import OPTIONS_DIR
from batocera_common.paths import BATOCERA_CONF
from batocera_launch.cli.arguments import Arguments
from batocera_launch.config.config import SystemConfig
from batocera_launch.paths import SYSTEM_ES_DIR

if TYPE_CHECKING:
    from pyfakefs.fake_filesystem import FakeFilesystem
    from pytest_mock import MockerFixture

pytestmark = pytest.mark.usefixtures('fake_fs')

ROM = Path('/userdata/roms/ps2/guns/Time Crisis 2 (USA).iso')
GAME = 'Time Crisis 2 (USA).iso'

# this image: libretro/pcsx2 (default) and standalone pcsx2; no libretro/play
_ES_SYSTEMS = """\
<systemList>
  <system>
    <name>ps2</name>
    <emulators>
      <emulator name="libretro"><cores><core default="true">pcsx2</core><core>other</core></cores></emulator>
      <emulator name="pcsx2"><cores><core>pcsx2</core></cores></emulator>
    </emulators>
  </system>
</systemList>
"""


@pytest.fixture(autouse=True)
def _image(fake_fs: FakeFilesystem, mocker: MockerFixture) -> None:
    SYSTEM_ES_DIR.mkdir(parents=True)
    (SYSTEM_ES_DIR / 'es_systems.cfg').write_text(_ES_SYSTEMS)
    mocker.patch(
        'batocera_launch.config.config.load_system_defaults',
        return_value={'emulator': 'libretro', 'core': 'pcsx2', 'imagedefault': 'image'},
    )


def _args(*, emulator: str | None = None, core: str | None = None, rom: Path = ROM) -> Arguments:
    return Arguments(
        system='ps2',
        rom=rom,
        emulator=emulator,
        core=core,
        players=(),
        netplaymode=None,
        netplaypass=None,
        netplayip=None,
        netplayport=None,
        netplaysession=None,
        state_slot=None,
        state_filename=None,
        autosave=None,
        systemname=None,
        gameinfoxml=Path('/tmp/game.xml'),
        lightgun=False,
        wheel=False,
        trackball=False,
        spinner=False,
    )


def _conf(*lines: str, split: bool = True) -> None:
    BATOCERA_CONF.parent.mkdir(parents=True, exist_ok=True)
    head = ['system.options.split=1'] if split else []
    BATOCERA_CONF.write_text(''.join(f'{line}\n' for line in (*head, *lines)), encoding='latin1')


def _write(relative: str, *lines: str) -> Path:
    path = OPTIONS_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(f'{line}\n' for line in lines))
    return path


def _snapshot() -> dict[Path, bytes]:
    files = (
        [BATOCERA_CONF, *(p for p in OPTIONS_DIR.rglob('*') if p.is_file())]
        if OPTIONS_DIR.exists()
        else [BATOCERA_CONF]
    )
    return {path: path.read_bytes() for path in files}


class TestSwitchOff:
    def test_options_tree_is_not_read(self) -> None:
        _conf('ps2.emulator=pcsx2', 'ps2.core=pcsx2', 'ps2.opt=flat', split=False)
        _write('systems/ps2/_any.conf', 'opt=tree', 'treeonly=1')
        _write('systems/ps2/_selection.conf', 'order=libretro/other auto')

        config = SystemConfig.load(_args())

        assert (config.emulator, config.core) == ('pcsx2', 'pcsx2')
        assert config['opt'] == 'flat'
        assert 'treeonly' not in config
        assert not config.options_split

    @pytest.mark.parametrize('value', ['0', '', 'off'])
    def test_other_switch_values_are_off(self, value: str) -> None:
        _conf(f'system.options.split={value}', split=False)
        _write('systems/ps2/_any.conf', 'treeonly=1')

        assert 'treeonly' not in SystemConfig.load(_args())

    def test_matches_stock_chain(self) -> None:
        _conf(
            f'ps2["{GAME}"].opt=game',
            'ps2.folder["/userdata/roms/ps2/guns"].folderopt=folder',
            'ps2.opt=system',
            'ps2.sysopt=system',
            'global.opt=global',
            'global.globalopt=global',
            split=False,
        )

        config = SystemConfig.load(_args())

        assert config['opt'] == 'game'
        assert config['folderopt'] == 'folder'
        assert config['sysopt'] == 'system'
        assert config['globalopt'] == 'global'
        assert config['imagedefault'] == 'image'
        assert (config.emulator, config.core, config.emulator_forced, config.core_forced) == (
            'libretro',
            'pcsx2',
            False,
            False,
        )

    def test_remove_user_setting_still_deletes(self) -> None:
        _conf('ps2.core=gone', 'ps2.other=1', split=False)

        SystemConfig.load(_args()).remove_user_setting('core', 'gone')

        assert BATOCERA_CONF.read_text() == 'ps2.other=1\n'


class TestOptionsChain:
    def test_precedence(self) -> None:
        keys = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h']
        # level n sets the first n+1 keys, so key n is first set by level n
        _conf(
            *(f'ps2["{GAME}"].{k}=local-game' for k in keys[:1]),
            *(f'ps2.folder["/userdata/roms/ps2/guns"].{k}=folder' for k in keys[:4]),
            *(f'ps2.{k}=local-system' for k in keys[:5]),
            *(f'global.{k}=global' for k in keys[:8]),
        )
        _write(f'games/ps2/{GAME}/libretro.pcsx2.conf', *(f'{k}=game-core' for k in keys[:2]))
        _write(f'games/ps2/{GAME}/_any.conf', *(f'{k}=game-any' for k in keys[:3]))
        _write('systems/ps2/libretro.pcsx2.conf', *(f'{k}=system-core' for k in keys[:6]))
        _write('systems/ps2/_any.conf', *(f'{k}=system-any' for k in keys[:7]))

        config = SystemConfig.load(_args())

        assert {k: config[k] for k in keys} == {
            'a': 'local-game',
            'b': 'game-core',
            'c': 'game-any',
            'd': 'folder',
            'e': 'local-system',
            'f': 'system-core',
            'g': 'system-any',
            'h': 'global',
        }
        assert config['imagedefault'] == 'image'

    def test_without_local_lines_the_files_apply(self) -> None:
        _conf('global.g=global')
        _write(f'games/ps2/{GAME}/libretro.pcsx2.conf', 'x=game-core')
        _write(f'games/ps2/{GAME}/_any.conf', 'x=game-any', 'y=game-any')
        _write('systems/ps2/libretro.pcsx2.conf', 'y=system-core', 'z=system-core')
        _write('systems/ps2/_any.conf', 'z=system-any', 'w=system-any')

        config = SystemConfig.load(_args())

        assert (config['x'], config['y'], config['z'], config['w'], config['g']) == (
            'game-core',
            'game-any',
            'system-core',
            'system-any',
            'global',
        )
        assert config.system_settings['w'] == 'system-any'
        assert 'g' not in config.system_settings
        assert config.global_settings == {'g': 'global'}

    def test_only_the_running_cores_file_is_read(self) -> None:
        _conf()
        _write('systems/ps2/libretro.pcsx2.conf', 'mine=1')
        _write('systems/ps2/pcsx2.pcsx2.conf', 'theirs=1')
        _write('systems/ps2/libretro.other.conf', 'theirs2=1')

        config = SystemConfig.load(_args())

        assert config['mine'] == '1'
        assert 'theirs' not in config
        assert 'theirs2' not in config

    @pytest.mark.parametrize('value', ['', 'auto', 'default'])
    def test_unset_values_fall_through(self, value: str) -> None:
        _conf()
        _write(f'games/ps2/{GAME}/_any.conf', f'opt={value}')
        _write('systems/ps2/_any.conf', 'opt=system')

        assert SystemConfig.load(_args())['opt'] == 'system'

    def test_selection_keys_in_options_files_are_ignored(self) -> None:
        _conf()
        _write('systems/ps2/_any.conf', 'emulator=pcsx2', 'core=pcsx2')
        _write(f'games/ps2/{GAME}/libretro.pcsx2.conf', 'emulator=pcsx2')

        config = SystemConfig.load(_args())

        assert (config.emulator, config.core) == ('libretro', 'pcsx2')
        assert config['emulator'] == 'libretro'

    def test_missing_empty_and_malformed_files(self) -> None:
        _conf()
        _write('systems/ps2/_any.conf')
        (OPTIONS_DIR / 'systems/ps2/libretro.pcsx2.conf').write_bytes(
            b'good=1\nno equals sign\n=novalue\nbad key=1\n\xff=x\n'
        )

        config = SystemConfig.load(_args())

        assert config['good'] == '1'
        assert 'bad key' not in config
        assert (config.emulator, config.core) == ('libretro', 'pcsx2')

    def test_a_directory_in_place_of_a_file(self) -> None:
        _conf()
        (OPTIONS_DIR / 'systems/ps2/_any.conf').mkdir(parents=True)

        assert SystemConfig.load(_args())['imagedefault'] == 'image'

    @pytest.mark.parametrize(
        'name',
        [
            '_any.sync-conflict-20261122-101010-ABCDEFG.conf',
            '.syncthing._any.conf.tmp',
            '._any.conf.tmp-1234',
            '_any.conf~',
            '_any.conf.orig',
            '_any.conf.bak',
            'libretro.pcsx2.sync-conflict-20261122-101010-ABCDEFG.conf',
            '~syncthing~libretro.pcsx2.conf.tmp',
            'ANY.conf',
            '_ANY.conf',
            'libretro.conf',
            'pcsx2.conf',
        ],
    )
    def test_sync_leftovers_are_never_read(self, name: str) -> None:
        _conf()
        _write('systems/ps2/_any.conf', 'opt=real')
        _write(f'systems/ps2/{name}', 'opt=leftover', 'leftover=1', 'order=pcsx2/pcsx2', 'emulator=pcsx2/pcsx2')
        _write(f'games/ps2/{GAME}/{name}', 'opt=leftover', 'leftover=1', 'emulator=pcsx2/pcsx2')

        config = SystemConfig.load(_args())

        assert config['opt'] == 'real'
        assert 'leftover' not in config
        assert (config.emulator, config.core) == ('libretro', 'pcsx2')

    def test_sync_conflict_copy_of_selection_is_ignored(self) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=pcsx2/pcsx2 auto')
        _write('systems/ps2/_selection.sync-conflict-20261122-101010-ABCDEFG.conf', 'order=libretro/other auto')

        assert SystemConfig.load(_args()).emulator == 'pcsx2'


class TestSectionNames:
    """Doc §1.6: KeyValueConfig.section() matches sanitised names."""

    LINES = (
        'snes["Game (USA).zip"].ratio=4/3',
        'snes["Game [USA].zip"].ratio=16/9',
        'snes["Game_USA_.zip"].other=1',
    )

    def test_stock_section_lets_differently_punctuated_names_share_settings(self) -> None:
        # confirmed: all three names sanitise to snes_Game_USA_.zip_, the last line wins
        _conf(*self.LINES, split=False)
        config = KeyValueConfig(BATOCERA_CONF)

        assert config.section('snes["Game (USA).zip"]') == {'ratio': '16/9', 'other': '1'}
        assert config.section('snes["Game [USA].zip"]') == {'ratio': '16/9', 'other': '1'}

    def test_stock_dot_in_a_rom_name_is_a_regex_wildcard(self) -> None:
        _conf('snes["GameXzip"].ratio=wrong', split=False)

        assert KeyValueConfig(BATOCERA_CONF).section('snes["Game.zip"]') == {'ratio': 'wrong'}

    def test_split_mode_reads_the_exact_game(self, mocker: MockerFixture) -> None:
        mocker.patch(
            'batocera_launch.config.config.load_system_defaults',
            return_value={'emulator': 'libretro', 'core': 'snes9x'},
        )
        _conf(*self.LINES)

        def load(name: str) -> SystemConfig:
            args = _args(rom=Path(f'/userdata/roms/snes/{name}'))
            return SystemConfig.load(replace(args, system='snes'))

        assert load('Game (USA).zip').get('ratio') == '4/3'
        assert load('Game [USA].zip').get('ratio') == '16/9'
        assert 'other' not in load('Game (USA).zip')
        assert load('Game_USA_.zip').get('ratio') is None


class TestSelection:
    def test_image_default_without_any_choice(self) -> None:
        _conf()

        config = SystemConfig.load(_args())

        assert (config.emulator, config.core, config.emulator_forced, config.core_forced) == (
            'libretro',
            'pcsx2',
            False,
            False,
        )

    def test_first_available_list_entry(self) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=libretro/play pcsx2/pcsx2 auto')
        before = _snapshot()

        config = SystemConfig.load(_args())

        assert (config.emulator, config.core, config.emulator_forced, config.core_forced) == (
            'pcsx2',
            'pcsx2',
            True,
            True,
        )
        assert _snapshot() == before

    def test_unknown_emulator_is_skipped(self) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=play/play libretro/other')

        assert (SystemConfig.load(_args()).emulator, SystemConfig.load(_args()).core) == ('libretro', 'other')

    def test_auto_stops_the_list(self) -> None:
        # doc §4.5.2: `A auto B` on a box without A runs the default, not B
        _conf()
        _write('systems/ps2/_selection.conf', 'order=libretro/play auto pcsx2/pcsx2')

        config = SystemConfig.load(_args())

        assert (config.emulator, config.core, config.emulator_forced) == ('libretro', 'pcsx2', False)

    def test_list_runs_out_to_the_default(self) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=libretro/play')

        assert SystemConfig.load(_args()).emulator_forced is False

    def test_emulator_without_core_gets_its_default_core(self) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=pcsx2')

        config = SystemConfig.load(_args())

        assert (config.emulator, config.core, config.emulator_forced, config.core_forced) == (
            'pcsx2',
            'pcsx2',
            True,
            False,
        )

    def test_options_follow_the_resolved_core(self) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=libretro/play pcsx2/pcsx2')
        _write('systems/ps2/libretro.play.conf', 'opt=play')
        _write('systems/ps2/pcsx2.pcsx2.conf', 'opt=pcsx2')

        assert SystemConfig.load(_args())['opt'] == 'pcsx2'

    def test_game_choice_wins_over_the_system(self) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=pcsx2/pcsx2')
        _write(f'games/ps2/{GAME}/_selection.conf', 'emulator=libretro/other')

        config = SystemConfig.load(_args())

        assert (config.emulator, config.core, config.emulator_forced) == ('libretro', 'other', True)

    def test_unavailable_game_choice_follows_the_system(self) -> None:
        # doc §4.5.1: the game falls back to what the system resolves to, not to the image default
        _conf()
        _write('systems/ps2/_selection.conf', 'order=pcsx2/pcsx2')
        _write(f'games/ps2/{GAME}/_selection.conf', 'emulator=libretro/play')
        before = _snapshot()

        config = SystemConfig.load(_args())

        assert (config.emulator, config.core) == ('pcsx2', 'pcsx2')
        assert _snapshot() == before

    @pytest.mark.parametrize('value', ['auto', '', 'not/a/valid/entry/../x'])
    def test_game_choice_auto_or_bad_follows_the_system(self, value: str) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=pcsx2/pcsx2')
        _write(f'games/ps2/{GAME}/_selection.conf', f'emulator={value}')

        assert SystemConfig.load(_args()).emulator == 'pcsx2'

    def test_local_system_pin_wins_over_the_list(self) -> None:
        _conf('ps2.emulator=libretro', 'ps2.core=other')
        _write('systems/ps2/_selection.conf', 'order=pcsx2/pcsx2')

        assert SystemConfig.load(_args()).core == 'other'

    def test_local_core_only_pin_uses_the_default_emulator(self) -> None:
        _conf('ps2.core=other')

        config = SystemConfig.load(_args())

        assert (config.emulator, config.core, config.core_forced) == ('libretro', 'other', True)

    def test_unavailable_local_pin_is_skipped_not_deleted(self) -> None:
        _conf('ps2.emulator=libretro', 'ps2.core=play')
        _write('systems/ps2/_selection.conf', 'order=pcsx2/pcsx2')
        before = _snapshot()

        assert SystemConfig.load(_args()).emulator == 'pcsx2'
        assert _snapshot() == before

    def test_local_game_pin_wins_over_the_game_choice(self) -> None:
        _conf(f'ps2["{GAME}"].emulator=pcsx2', f'ps2["{GAME}"].core=pcsx2')
        _write(f'games/ps2/{GAME}/_selection.conf', 'emulator=libretro/other')

        assert SystemConfig.load(_args()).emulator == 'pcsx2'

    def test_game_choice_wins_over_a_local_system_pin(self) -> None:
        _conf('ps2.emulator=pcsx2', 'ps2.core=pcsx2')
        _write(f'games/ps2/{GAME}/_selection.conf', 'emulator=libretro/other')

        assert SystemConfig.load(_args()).core == 'other'

    def test_folder_rule_sits_between_game_and_system(self) -> None:
        _conf('ps2.folder["/userdata/roms/ps2/guns"].emulator=pcsx2', 'ps2.emulator=libretro', 'ps2.core=other')
        _write('systems/ps2/_selection.conf', 'order=libretro/other')

        assert SystemConfig.load(_args()).emulator == 'pcsx2'

        _write(f'games/ps2/{GAME}/_selection.conf', 'emulator=libretro/other')

        assert SystemConfig.load(_args()).emulator == 'libretro'

    def test_command_line_wins(self) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=libretro/other')
        _write('systems/ps2/pcsx2.pcsx2.conf', 'opt=pcsx2')

        config = SystemConfig.load(_args(emulator='pcsx2'))

        assert (config.emulator, config.core, config.emulator_forced) == ('pcsx2', 'pcsx2', True)
        assert config['opt'] == 'pcsx2'

        config = SystemConfig.load(_args(core='pcsx2'))

        assert (config.emulator, config.core, config.core_forced) == ('libretro', 'pcsx2', True)

    def test_system_without_es_systems_entry_is_not_checked(self, mocker: MockerFixture) -> None:
        mocker.patch(
            'batocera_launch.config.config.load_system_defaults',
            return_value={'emulator': 'libretro', 'core': 'snes9x'},
        )
        _conf()
        _write('systems/snes/_selection.conf', 'order=libretro/bsnes')
        args = _args(rom=Path('/userdata/roms/snes/x.sfc'))

        config = SystemConfig.load(replace(args, system='snes'))

        assert (config.emulator, config.core) == ('libretro', 'bsnes')


class TestFallback:
    def test_remove_user_setting_only_logs(self) -> None:
        _conf('ps2.core=gone')
        before = _snapshot()

        SystemConfig.load(_args()).remove_user_setting('core', 'gone')

        assert _snapshot() == before

    def test_fall_back_to_core_switches_the_core_file(self) -> None:
        _conf()
        _write('systems/ps2/_selection.conf', 'order=libretro/other')
        _write('systems/ps2/libretro.other.conf', 'opt=other')
        _write('systems/ps2/libretro.pcsx2.conf', 'opt=pcsx2')
        _write('systems/ps2/_any.conf', 'shared=1')
        before = _snapshot()

        config = SystemConfig.load(_args())
        assert config['opt'] == 'other'

        config = config.fall_back_to_core('pcsx2')

        assert (config.emulator, config.core, config.raw_core) == ('libretro', 'pcsx2', 'pcsx2')
        assert config['opt'] == 'pcsx2'
        assert config['shared'] == '1'
        assert _snapshot() == before

    def test_fall_back_to_core_switch_off_is_stock(self) -> None:
        _conf('ps2.core=other', split=False)

        config = SystemConfig.load(_args()).fall_back_to_core('pcsx2')

        assert (config.core, config['core'], config.raw_core) == ('pcsx2', 'pcsx2', 'other')


class TestLocalLayerParsing:
    def test_colon_in_a_rom_name(self) -> None:
        # configparser also splits on ':' by default; ES splits on the first '=' only
        name = 'Resident Evil: The Umbrella Chronicles.iso'
        _conf(f'ps2["{name}"].tdp=50', f'ps2["{name}"].emulator=pcsx2', 'ps2.folder["/userdata/roms/ps2/a:b"].f=1')

        config = SystemConfig.load(_args(rom=Path(f'/userdata/roms/ps2/{name}')))

        assert config['tdp'] == '50'
        assert config.emulator == 'pcsx2'
        assert SystemConfig.load(_args(rom=Path('/userdata/roms/ps2/a:b/x.iso')))['f'] == '1'

    def test_folder_rules_stay_out_of_the_system_layer(self) -> None:
        _conf('ps2.folder["/elsewhere"].opt=folder')

        assert 'opt' not in SystemConfig.load(_args())
        assert not any(key.startswith('folder[') for key in SystemConfig.load(_args()).system_settings)

    def test_command_line_emulator_gets_an_unforced_default_core(self) -> None:
        _conf('ps2.emulator=libretro', 'ps2.core=other')

        config = SystemConfig.load(_args(emulator='pcsx2'))

        assert (config.emulator, config.core, config.emulator_forced, config.core_forced) == (
            'pcsx2',
            'pcsx2',
            True,
            False,
        )


# Test vectors for the ES port (FileData/SystemData resolution must give the same results).
# Image (es_systems): libretro [pcsx2 (default), other], pcsx2 [pcsx2]; config.yml default libretro/pcsx2.
# Columns: batocera.conf lines, game _selection.conf emulator= (None: no file),
#          system _selection.conf order= (None: no file), expected (emulator, core, emulator_forced, core_forced)
_G = f'ps2["{GAME}"]'
_F = 'ps2.folder["/userdata/roms/ps2/guns"]'
RESOLUTION_VECTORS: list[tuple[str, list[str], str | None, str | None, tuple[str, str, bool, bool]]] = [
    ('01 nothing set', [], None, None, ('libretro', 'pcsx2', False, False)),
    ('02 list first entry', [], None, 'pcsx2/pcsx2 auto', ('pcsx2', 'pcsx2', True, True)),
    ('03 list skips unavailable', [], None, 'libretro/play pcsx2/pcsx2', ('pcsx2', 'pcsx2', True, True)),
    ('04 list unknown emulator', [], None, 'play/play libretro/other', ('libretro', 'other', True, True)),
    ('05 auto stops the list', [], None, 'libretro/play auto pcsx2/pcsx2', ('libretro', 'pcsx2', False, False)),
    ('06 list runs out', [], None, 'libretro/play', ('libretro', 'pcsx2', False, False)),
    ('07 emulator only entry', [], None, 'pcsx2', ('pcsx2', 'pcsx2', True, False)),
    ('08 emulator only, default core', [], None, 'libretro', ('libretro', 'pcsx2', True, False)),
    ('09 game choice', [], 'libretro/other', 'pcsx2/pcsx2', ('libretro', 'other', True, True)),
    ('10 game choice unavailable', [], 'libretro/play', 'pcsx2/pcsx2', ('pcsx2', 'pcsx2', True, True)),
    ('11 game choice auto', [], 'auto', 'pcsx2/pcsx2', ('pcsx2', 'pcsx2', True, True)),
    ('12 game choice, no list', [], 'pcsx2/pcsx2', None, ('pcsx2', 'pcsx2', True, True)),
    (
        '13 system pin beats list',
        ['ps2.emulator=libretro', 'ps2.core=other'],
        None,
        'pcsx2/pcsx2',
        ('libretro', 'other', True, True),
    ),
    ('14 core-only system pin', ['ps2.core=other'], None, 'pcsx2/pcsx2', ('libretro', 'other', True, True)),
    ('15 emulator-only system pin', ['ps2.emulator=pcsx2'], None, None, ('pcsx2', 'pcsx2', True, False)),
    (
        '16 pin set to auto is unset',
        ['ps2.emulator=auto', 'ps2.core=auto'],
        None,
        'pcsx2/pcsx2',
        ('pcsx2', 'pcsx2', True, True),
    ),
    (
        '17 unavailable pin skipped',
        ['ps2.emulator=libretro', 'ps2.core=play'],
        None,
        'pcsx2/pcsx2',
        ('pcsx2', 'pcsx2', True, True),
    ),
    (
        '18 game choice beats system pin',
        ['ps2.emulator=pcsx2'],
        'libretro/other',
        None,
        ('libretro', 'other', True, True),
    ),
    (
        '19 game pin beats game choice',
        [f'{_G}.emulator=pcsx2', f'{_G}.core=pcsx2'],
        'libretro/other',
        None,
        ('pcsx2', 'pcsx2', True, True),
    ),
    (
        '20 folder beats system pin',
        [f'{_F}.emulator=pcsx2', 'ps2.emulator=libretro', 'ps2.core=other'],
        None,
        None,
        ('pcsx2', 'pcsx2', True, False),
    ),
    (
        '21 game choice beats folder',
        [f'{_F}.emulator=pcsx2'],
        'libretro/other',
        None,
        ('libretro', 'other', True, True),
    ),
    ('22 bad list entries dropped', [], None, 'a/b/c ../x pcsx2/pcsx2', ('pcsx2', 'pcsx2', True, True)),
]


@pytest.mark.parametrize(
    ('lines', 'game', 'order', 'expected'),
    [pytest.param(lines, game, order, expected, id=name) for name, lines, game, order, expected in RESOLUTION_VECTORS],
)
def test_resolution_vectors(
    lines: list[str], game: str | None, order: str | None, expected: tuple[str, str, bool, bool]
) -> None:
    _conf(*lines)
    if game is not None:
        _write(f'games/ps2/{GAME}/_selection.conf', f'emulator={game}')
    if order is not None:
        _write('systems/ps2/_selection.conf', f'order={order}')

    config = SystemConfig.load(_args())

    assert (config.emulator, config.core, config.emulator_forced, config.core_forced) == expected


class TestOptionsGet:
    """batocera-options-get, the shell scripts' view (batocera-wine, wine.toolbox)."""

    def test_switch(self) -> None:
        from batocera_launch.config.options_get import main

        _conf(split=False)
        with pytest.raises(SystemExit) as exit_info:
            main(['--enabled'])
        assert exit_info.value.code == 1

        _conf()
        with pytest.raises(SystemExit) as exit_info:
            main(['--enabled'])
        assert exit_info.value.code == 0

    def test_game_chain_without_image_defaults(self) -> None:
        from batocera_launch.config.options_get import user_options

        _conf(f'{_G}.local=game', 'global.g=global')
        _write(f'games/ps2/{GAME}/libretro.pcsx2.conf', 'runner=game-core')
        _write('systems/ps2/_any.conf', 'runner=system', 'sys=1')

        options = user_options('ps2', ROM)

        assert dict(options) == {'local': 'game', 'runner': 'game-core', 'sys': '1', 'g': 'global'}
        assert 'imagedefault' not in options

    def test_system_level_has_no_game_layers(self) -> None:
        from batocera_launch.config.options_get import user_options

        _conf()
        _write(f'games/ps2/{GAME}/_any.conf', 'runner=game')
        _write('systems/ps2/_any.conf', 'runner=system')

        assert user_options('ps2', None)['runner'] == 'system'

    def test_selection_only_when_chosen(self) -> None:
        from batocera_launch.config.options_get import user_options

        _conf()
        assert 'emulator' not in user_options('ps2', ROM)
        assert 'core' not in user_options('ps2', ROM)

        _write('systems/ps2/_selection.conf', 'order=pcsx2/pcsx2')
        options = user_options('ps2', ROM)
        assert (options['emulator'], options['core']) == ('pcsx2', 'pcsx2')

    def test_switch_off_matches_batocera_settings_get(self) -> None:
        from batocera_launch.config.options_get import user_options

        _conf(f'{_G}.runner=game', 'ps2.runner=system', 'ps2.other=1', 'ps2.core=other', split=False)
        _write('systems/ps2/_any.conf', 'tree=1')

        options = user_options('ps2', ROM)

        assert (options['runner'], options['other'], options['core']) == ('game', '1', 'other')
        assert 'tree' not in options

    def test_keys_and_exit_codes(self, capsys: pytest.CaptureFixture[str]) -> None:
        from batocera_launch.config.options_get import main

        _conf()
        _write('systems/ps2/_any.conf', 'runner=wine-tkg', 'empty=')

        main(['--system', 'ps2', '--rom', str(ROM), 'missing', 'runner'])
        assert capsys.readouterr().out == 'wine-tkg\n'

        for keys in (['missing'], ['empty']):
            with pytest.raises(SystemExit) as exit_info:
                main(['--system', 'ps2', *keys])
            assert exit_info.value.code == 1

        main(['--system', 'ps2'])
        assert capsys.readouterr().out == 'runner=wine-tkg\n'

    def test_no_global_is_the_system_level_alone(self, capsys: pytest.CaptureFixture[str]) -> None:
        from batocera_launch.config.options_get import main

        _conf('global.runner=global-value')

        main(['--system', 'ps2', 'runner'])
        assert capsys.readouterr().out == 'global-value\n'

        with pytest.raises(SystemExit) as exit_info:
            main(['--system', 'ps2', '--no-global', 'runner'])
        assert exit_info.value.code == 1

        _write('systems/ps2/_any.conf', 'runner=system-value')
        main(['--system', 'ps2', '--no-global', 'runner'])
        assert capsys.readouterr().out == 'system-value\n'
