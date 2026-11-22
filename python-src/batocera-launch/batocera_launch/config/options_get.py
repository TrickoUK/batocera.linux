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

"""batocera-options-get: a system's or game's user options as the launcher resolves them.

For shell scripts that used ``batocera-settings-get '<sys>["<rom>"].<key>' '<sys>.<key>' 'global.<key>'``,
which can't see the split options tree (system.options.split=1). It prints the same chain
SystemConfig.load() builds (game, folder rule, system, global; batocera.conf and the options
files), without the image defaults, so the result is what batocera-settings-get gave before.

    batocera-options-get --system windows --rom /userdata/roms/windows/Game.wine wine-runner
        prints the value; exit status 1 when it isn't set
    batocera-options-get --system windows --rom /userdata/roms/windows/Game.wine
        prints every set option as key=value, one per line
    batocera-options-get --system windows --no-global wine-runner
        the system level alone, like batocera-settings-get windows.wine-runner
    batocera-options-get --enabled
        exit status 0 when system.options.split is on
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import ChainMap
from pathlib import Path
from typing import TYPE_CHECKING

from batocera_common.key_value_config import KeyValueConfig
from batocera_common.options_tree import split_enabled
from batocera_common.paths import BATOCERA_CONF

from ..cli.arguments import Arguments
from ..exceptions import MissingEmulator
from .config import SystemConfig

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


def _arguments(system: str, rom: Path, /) -> Arguments:
    return Arguments(
        system=system,
        rom=rom,
        emulator=None,
        core=None,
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
        gameinfoxml=Path('/dev/null'),
        lightgun=False,
        wheel=False,
        trackball=False,
        spinner=False,
    )


def user_options(system: str, rom: Path | None, /, *, with_global: bool = True) -> Mapping[str, str]:
    """The user's options for a system (rom None) or a game, emulator/core only when chosen."""
    config = SystemConfig.load(_arguments(system, rom if rom is not None else Path()))

    selection: dict[str, str] = {}
    if config.emulator_forced:
        selection['emulator'] = config.emulator
    if config.core_forced and config.core:
        selection['core'] = config.core

    return ChainMap(selection, dict(config.system_settings), dict(config.global_settings) if with_global else {})


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog='batocera-options-get', description="a system's or game's user options as the launcher resolves them"
    )
    parser.add_argument('--enabled', action='store_true', help='only report whether system.options.split is on')
    parser.add_argument('--system', help='the ES system name')
    parser.add_argument('--rom', type=Path, help='the rom path (omit for the system level)')
    parser.add_argument(
        '--no-global', action='store_true', help='leave out global.* (batocera-settings-get <sys>.<key> alone)'
    )
    parser.add_argument('keys', nargs='*', help='print the first of these that is set')
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.ERROR, stream=sys.stderr)

    if args.enabled:
        sys.exit(0 if split_enabled(KeyValueConfig(BATOCERA_CONF)) else 1)

    if not args.system:
        parser.error('--system is required')

    try:
        options = user_options(args.system, args.rom, with_global=not args.no_global)
    except MissingEmulator:
        sys.exit(2)

    if not args.keys:
        for key in sorted(options):
            print(f'{key}={options[key]}')
        return

    for key in args.keys:
        if value := options.get(key):
            print(value)
            return

    sys.exit(1)
