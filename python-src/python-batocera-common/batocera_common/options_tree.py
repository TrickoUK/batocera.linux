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

"""The split options tree: per-system and per-game options in their own files.

Opt-in with ``system.options.split=1`` in batocera.conf. Layout::

    /userdata/system/options/
        systems/<system>/_any.conf               options for whatever emulator/core runs
        systems/<system>/<emulator>.<core>.conf  options only for that emulator/core
        systems/<system>/_selection.conf         order=<emulator>/<core> ... auto
        games/<system>/<rom file name>/...       the same three files for one game;
                                                 its _selection.conf holds emulator=<emulator>/<core>

The folder is meant to be shared between machines by some file-sync tool, so only the exact
file names above are ever opened (no globbing: temp and conflict copies are never read), a
missing, empty or malformed file is tolerated, and writes are atomic and skipped when nothing
changed.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from .paths import HOME

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping
    from pathlib import Path

    from .key_value_config import KeyValueConfig

_logger: Final = logging.getLogger(__name__)

OPTIONS_DIR: Final = HOME / 'options'
SPLIT_SWITCH: Final = 'system.options.split'

ANY_FILE: Final = '_any.conf'
SELECTION_FILE: Final = '_selection.conf'
AUTO: Final = 'auto'

# never stored in an options file: the emulator/core has to be known before picking the core file
SELECTION_KEYS: Final = frozenset({'emulator', 'core'})
# values that mean "not set", as KeyValueConfig.section_items() drops them
UNSET_VALUES: Final = frozenset({'', 'default', 'auto'})

_ENCODING: Final = 'latin1'  # byte-transparent, the same as the launcher reads batocera.conf
_TRUE_VALUES: Final = frozenset({'1', 'true', 'on', 'enabled'})


def split_enabled(user_config: KeyValueConfig, /) -> bool:
    return (user_config.get(SPLIT_SWITCH) or '').strip().lower() in _TRUE_VALUES


def _valid_name(name: str, /) -> bool:
    return bool(name) and name not in {'.', '..'} and '/' not in name and '\0' not in name


def game_settings_name(rom_name: str, /) -> str:
    """The name ES gives a game in its settings (FileData::getConfigurationName())."""
    return rom_name.replace('=', '').replace('#', '')


def core_file_name(emulator: str, core: str, /) -> str | None:
    if not _valid_name(emulator) or not _valid_name(core):
        return None

    return f'{emulator}.{core}.conf'


def system_dir(system: str, /, *, root: Path | None = None) -> Path | None:
    if not _valid_name(system):
        return None

    return (OPTIONS_DIR if root is None else root) / 'systems' / system


def game_dir(system: str, rom_name: str, /, *, root: Path | None = None) -> Path | None:
    name = game_settings_name(rom_name)

    if not _valid_name(system) or not _valid_name(name):
        return None

    return (OPTIONS_DIR if root is None else root) / 'games' / system / name


def read_options_file(path: Path | None, /) -> dict[str, str]:
    """Read one options file; anything missing or unreadable gives an empty mapping."""
    if path is None:
        return {}

    try:
        text = path.read_text(encoding=_ENCODING)
    except FileNotFoundError:
        return {}
    except OSError:
        _logger.warning('cannot read %s, ignoring it', path, exc_info=True)
        return {}

    values: dict[str, str] = {}

    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()

        if not line or line.startswith(('#', ';')):
            continue

        key, sep, value = line.partition('=')
        key = key.strip()

        if not sep or not key or any(c.isspace() for c in key):
            _logger.warning('%s:%d: malformed line ignored: %r', path, number, raw_line)
            continue

        values[key] = value.strip()

    return values


def _format(values: Mapping[str, str], /) -> str:
    # sorted, as ES and batocera-options-split write them: no writer churns another's file
    return ''.join(f'{key}={values[key]}\n' for key in sorted(values))


def write_options_file(path: Path, values: Mapping[str, str], /) -> bool:
    """Write an options file atomically; an empty mapping deletes the file.

    Deleting the last file of a directory removes the directory too, so an orphan check that
    looks for games/<system>/<rom>/ only finds games that still have settings.
    Returns whether anything on disk changed. Nothing is written when the content is the same.
    """
    if not values:
        try:
            path.unlink()
        except FileNotFoundError:
            return False

        _logger.info('removed %s', path)

        try:
            path.parent.rmdir()
        except OSError:
            pass  # not empty (or gone): leave it

        return True

    content = _format(values)

    try:
        if path.read_text(encoding=_ENCODING) == content:
            return False
    except OSError:
        pass

    path.parent.mkdir(parents=True, exist_ok=True)
    # a dotfile in the same directory, so the rename is atomic and readers/sync tools skip it
    tmp = path.with_name(f'.{path.name}.tmp-{os.getpid()}')

    try:
        with tmp.open('w', encoding=_ENCODING) as fp:
            fp.write(content)
            fp.flush()
            os.fsync(fp.fileno())
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise

    return True


def strip_unset(values: Mapping[str, str], /, *, source: object = None) -> dict[str, str]:
    """Drop unset values and the emulator/core selection keys from an options layer."""
    result: dict[str, str] = {}

    for key, value in values.items():
        if key in SELECTION_KEYS:
            _logger.warning('%s: %s= belongs in %s, ignored here', source, key, SELECTION_FILE)
            continue

        if value in UNSET_VALUES:
            continue

        result[key] = value

    return result


def exact_section(user_config: KeyValueConfig, section: str, /) -> dict[str, str]:
    """``<section>.<key>`` settings matched on the exact section name.

    KeyValueConfig.section() sanitises names before matching, so ``snes["Game (USA).zip"]`` and
    ``snes["Game [USA].zip"]`` share their settings there.
    """
    prefix = f'{section}.'
    return {key[len(prefix) :]: value for key, value in user_config.items() if key.startswith(prefix)}


@dataclass(frozen=True, slots=True)
class Selection:
    """An ``<emulator>/<core>`` entry; ``core`` empty means the emulator's default core."""

    emulator: str
    core: str = ''

    @classmethod
    def parse(cls, entry: str, /) -> Selection | None:
        entry = entry.strip()

        if not entry or entry == AUTO:
            return None

        emulator, _, core = entry.partition('/')
        emulator, core = emulator.strip(), core.strip()

        if not _valid_name(emulator) or (core and not _valid_name(core)):
            return None

        return cls(emulator, core)

    def __str__(self) -> str:
        return f'{self.emulator}/{self.core}' if self.core else self.emulator


def parse_order(value: str | None, /) -> list[Selection | None]:
    """The system's ordered preference list; ``None`` is the ``auto`` entry."""
    entries: list[Selection | None] = []

    for word in (value or '').split():
        if word == AUTO:
            entries.append(None)
        elif (selection := Selection.parse(word)) is not None:
            entries.append(selection)
        else:
            _logger.warning('ignoring bad selection entry %r', word)

    return entries


def format_order(entries: Iterable[Selection | None], /) -> str:
    return ' '.join(AUTO if entry is None else str(entry) for entry in entries)


@dataclass(frozen=True, slots=True)
class OptionsTree:
    """The options files for one system and, optionally, one game."""

    system: str
    rom_name: str | None = None
    root: Path | None = None

    @property
    def system_dir(self) -> Path | None:
        return system_dir(self.system, root=self.root)

    @property
    def game_dir(self) -> Path | None:
        if self.rom_name is None:
            return None

        return game_dir(self.system, self.rom_name, root=self.root)

    @staticmethod
    def _file(directory: Path | None, name: str | None, /) -> Path | None:
        if directory is None or name is None:
            return None

        return directory / name

    def system_order(self) -> list[Selection | None]:
        return parse_order(read_options_file(self._file(self.system_dir, SELECTION_FILE)).get('order'))

    def game_choice(self) -> Selection | None:
        return Selection.parse(read_options_file(self._file(self.game_dir, SELECTION_FILE)).get('emulator', ''))

    def _layers(self, directory: Path | None, emulator: str, core: str, /) -> Iterator[dict[str, str]]:
        for name in (core_file_name(emulator, core), ANY_FILE):
            path = self._file(directory, name)
            yield strip_unset(read_options_file(path), source=path)

    def game_layers(self, emulator: str, core: str, /) -> tuple[dict[str, str], dict[str, str]]:
        """(``<emulator>.<core>.conf``, ``_any.conf``) of the game."""
        core_layer, any_layer = self._layers(self.game_dir, emulator, core)
        return core_layer, any_layer

    def system_layers(self, emulator: str, core: str, /) -> tuple[dict[str, str], dict[str, str]]:
        """(``<emulator>.<core>.conf``, ``_any.conf``) of the system."""
        core_layer, any_layer = self._layers(self.system_dir, emulator, core)
        return core_layer, any_layer
