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

import os
from pathlib import Path

import pytest

from batocera_common.key_value_config import KeyValueConfig
from batocera_common.options_tree import (
    OPTIONS_DIR,
    OptionsTree,
    Selection,
    core_file_name,
    exact_section,
    format_order,
    game_dir,
    parse_order,
    read_options_file,
    split_enabled,
    system_dir,
    write_options_file,
)

pytestmark = pytest.mark.usefixtures('fake_fs')


class TestSwitch:
    @pytest.mark.parametrize(
        ('value', 'enabled'), [('1', True), ('true', True), (' On ', True), ('0', False), ('', False)]
    )
    def test_values(self, value: str, enabled: bool) -> None:
        config = KeyValueConfig()
        config['system.options.split'] = value
        assert split_enabled(config) is enabled

    def test_missing_is_off(self) -> None:
        assert split_enabled(KeyValueConfig()) is False


class TestNames:
    def test_paths(self) -> None:
        assert system_dir('ps2') == OPTIONS_DIR / 'systems' / 'ps2'
        assert game_dir('ps2', 'Time Crisis 2 (USA).iso') == OPTIONS_DIR / 'games' / 'ps2' / 'Time Crisis 2 (USA).iso'
        assert core_file_name('xemu-chihiro', 'xemu') == 'xemu-chihiro.xemu.conf'

    def test_es_sanitising_of_game_names(self) -> None:
        assert game_dir('fbneo', 'a=b#c.zip') == OPTIONS_DIR / 'games' / 'fbneo' / 'abc.zip'

    @pytest.mark.parametrize('name', ['', '.', '..', 'a/b', 'a\0b'])
    def test_unsafe_names_give_no_path(self, name: str) -> None:
        assert system_dir(name) is None
        assert game_dir('ps2', name) is None
        assert core_file_name(name, 'core') is None
        assert core_file_name('emu', name) is None


class TestRead:
    def test_missing(self) -> None:
        assert read_options_file(Path('/nope.conf')) == {}
        assert read_options_file(None) == {}

    def test_lines(self) -> None:
        path = Path('/o.conf')
        path.write_text('# comment\n; comment\n\n a = 1 \nb=x=y\nbroken\n=v\nc d=1\nb=last\nempty=\n')
        assert read_options_file(path) == {'a': '1', 'b': 'last', 'empty': ''}

    def test_undecodable_bytes(self) -> None:
        path = Path('/o.conf')
        path.write_bytes(b'name=\xe9\xff\n')
        assert read_options_file(path) == {'name': '\xe9\xff'}

    def test_directory(self) -> None:
        Path('/d.conf').mkdir()
        assert read_options_file(Path('/d.conf')) == {}


class TestWrite:
    def test_atomic_write_leaves_no_temp_file(self) -> None:
        path = Path('/opts/systems/ps2/_any.conf')
        assert write_options_file(path, {'a': '1', 'b': '2'}) is True
        assert path.read_text() == 'a=1\nb=2\n'
        assert sorted(p.name for p in path.parent.iterdir()) == ['_any.conf']

    def test_unchanged_content_is_not_rewritten(self) -> None:
        path = Path('/o.conf')
        write_options_file(path, {'a': '1'})
        os.utime(path, (1, 1))
        assert write_options_file(path, {'a': '1'}) is False
        assert path.stat().st_mtime == 1

    def test_empty_deletes(self) -> None:
        path = Path('/o.conf')
        write_options_file(path, {'a': '1'})
        assert write_options_file(path, {}) is True
        assert not path.exists()
        assert write_options_file(path, {}) is False

    def test_roundtrip(self) -> None:
        path = Path('/o.conf')
        values = {'ratio': '4/3', 'name': 'caf\xe9', 'x': 'a=b'}
        write_options_file(path, values)
        assert read_options_file(path) == values


class TestSelection:
    def test_parse(self) -> None:
        assert Selection.parse('libretro/pcsx2') == Selection('libretro', 'pcsx2')
        assert Selection.parse('pcsx2') == Selection('pcsx2', '')
        assert Selection.parse('auto') is None
        assert Selection.parse('') is None
        assert Selection.parse('../x') is None
        assert Selection.parse('a/b/c') is None

    def test_order_roundtrip(self) -> None:
        entries = parse_order('libretro/pcsx2  pcsx2/pcsx2 auto xemu')
        assert entries == [Selection('libretro', 'pcsx2'), Selection('pcsx2', 'pcsx2'), None, Selection('xemu', '')]
        assert format_order(entries) == 'libretro/pcsx2 pcsx2/pcsx2 auto xemu'

    def test_bad_entries_are_dropped(self) -> None:
        assert parse_order('a/b/c libretro/x') == [Selection('libretro', 'x')]
        assert parse_order(None) == []


class TestTree:
    def test_layers_and_selection(self) -> None:
        root = Path('/o')
        tree = OptionsTree('ps2', 'g.iso', root=root)
        (root / 'systems/ps2').mkdir(parents=True)
        (root / 'games/ps2/g.iso').mkdir(parents=True)
        (root / 'systems/ps2/_any.conf').write_text('a=1\nemulator=x\nb=auto\n')
        (root / 'systems/ps2/libretro.pcsx2.conf').write_text('c=1\n')
        (root / 'systems/ps2/_selection.conf').write_text('order=pcsx2/pcsx2 auto\n')
        (root / 'games/ps2/g.iso/_selection.conf').write_text('emulator=libretro/pcsx2\n')
        (root / 'games/ps2/g.iso/_any.conf').write_text('d=1\n')

        assert tree.system_layers('libretro', 'pcsx2') == ({'c': '1'}, {'a': '1'})
        assert tree.game_layers('libretro', 'pcsx2') == ({}, {'d': '1'})
        assert tree.system_order() == [Selection('pcsx2', 'pcsx2'), None]
        assert tree.game_choice() == Selection('libretro', 'pcsx2')

    def test_no_game(self) -> None:
        tree = OptionsTree('ps2', None, root=Path('/o'))
        assert tree.game_layers('libretro', 'pcsx2') == ({}, {})
        assert tree.game_choice() is None


def test_exact_section() -> None:
    config = KeyValueConfig()
    config['snes["Game (USA).zip"].ratio'] = '4/3'
    config['snes["Game [USA].zip"].ratio'] = '16/9'
    config['snes.ratio'] = 'full'
    assert exact_section(config, 'snes["Game (USA).zip"]') == {'ratio': '4/3'}
    assert exact_section(config, 'snes["Game [USA].zip"]') == {'ratio': '16/9'}


def test_deleting_the_last_file_removes_the_game_dir() -> None:
    game = Path('/o/games/ps2/g.iso')
    write_options_file(game / '_any.conf', {'a': '1'})
    write_options_file(game / '_selection.conf', {'emulator': 'pcsx2/pcsx2'})

    write_options_file(game / '_any.conf', {})
    assert game.is_dir()

    write_options_file(game / '_selection.conf', {})
    assert not game.exists()
    assert Path('/o/games/ps2').is_dir()


def test_colon_delimiter_is_opt_in() -> None:
    path = Path('/b.conf')
    path.write_text('ps3["RE: UC.psn"].tdp=50\n')
    assert exact_section(KeyValueConfig(path), 'ps3["RE: UC.psn"]') == {}
    assert exact_section(KeyValueConfig(path, delimiters=('=',)), 'ps3["RE: UC.psn"]') == {'tdp': '50'}
