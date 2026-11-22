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

import logging
import xml.etree.ElementTree as ET
from collections import ChainMap
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, ClassVar, Final, Literal, Self, cast, overload

from batocera_common.dataclasses import cached_dataclass, cached_property
from batocera_common.key_value_config import KeyValueConfig
from batocera_common.options_tree import (
    SELECTION_KEYS,
    UNSET_VALUES,
    OptionsTree,
    Selection,
    exact_section,
    game_settings_name,
    split_enabled,
)
from batocera_common.paths import BATOCERA_CONF

from ..exceptions import MissingEmulator
from ..paths import BATOCERA_SHADERS, SYSTEM_ES_DIR, USER_ES_DIR, USER_SHADERS
from .defaults import load_defaults, load_system_defaults
from .es_settings import ESSettings

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Iterator, KeysView, Mapping, MutableMapping, ValuesView
    from pathlib import Path

    from ..cli.arguments import Arguments

_logger: Final = logging.getLogger(__name__)


def _settings_sections(system: str, rom: Path, /) -> Iterator[str]:
    # sanitize rule by EmulationStation
    # see FileData::getConfigurationName() on batocera-emulationstation
    settings_name = rom.name.replace('=', '').replace('#', '')

    yield f'{system}["{settings_name}"]'  # game-specific
    yield f'{system}.folder["{rom.parent}"]'  # folder-specific
    yield system


def _system_emulator_cores(system: str, /) -> dict[str, list[tuple[str, bool]]] | None:
    # the emulators es offers for the system with their (core, default) in order, the last es_systems*.cfg
    # naming it winning; None: no file names it
    emulators: dict[str, list[tuple[str, bool]]] | None = None
    for es_dir in (SYSTEM_ES_DIR, USER_ES_DIR):
        for path in sorted(es_dir.glob('es_systems*.cfg')):
            try:
                root = ET.parse(path).getroot()
            except ET.ParseError, OSError:
                continue
            for element in root.iter('system'):
                if element.findtext('name') == system and (found := element.find('emulators')) is not None:
                    emulators = {
                        emulator.get('name', ''): [
                            ((core.text or '').strip(), core.get('default') == 'true') for core in emulator.iter('core')
                        ]
                        for emulator in found.iter('emulator')
                    }
    return emulators


def _system_emulators(system: str, /) -> set[str] | None:
    # the emulators es offers for the system, the last es_systems*.cfg naming it winning; None: no file names it
    if (emulators := _system_emulator_cores(system)) is None:
        return None
    return set(emulators)


def _default_core(cores: list[tuple[str, bool]], /) -> str:
    # as es SystemData::getDefaultCore(): the default="true" core, else the first one
    for core, default in cores:
        if default:
            return core
    return cores[0][0] if cores else ''


def _available(
    selection: Selection,
    offered: Mapping[str, list[tuple[str, bool]]] | None,
    system_defaults: Mapping[str, Any],
    /,
) -> Selection | None:
    """The selection with its core filled in when this image can run it, as es checks it (FileData::getCore())."""
    if offered is None:
        # no es_systems*.cfg names the system, nothing to check against
        core = selection.core
        if not core and selection.emulator == system_defaults.get('emulator'):
            core = system_defaults.get('core') or ''
        return Selection(selection.emulator, core)

    if (cores := offered.get(selection.emulator)) is None:
        return None

    if not selection.core:
        return Selection(selection.emulator, _default_core(cores))

    if cores and selection.core not in {core for core, _ in cores}:
        return None

    return selection


@dataclass(frozen=True, slots=True)
class ResolvedSelection:
    emulator: str
    core: str
    emulator_forced: bool
    core_forced: bool
    source: str


def _local_pin(settings: Mapping[str, str], default_emulator: str, /) -> Selection | None:
    emulator = settings.get('emulator', '')
    core = settings.get('core', '')
    emulator = '' if emulator in UNSET_VALUES else emulator
    core = '' if core in UNSET_VALUES else core

    if not emulator:
        if not core:
            return None
        # a core alone goes with the image's default emulator, as in the flat scheme
        emulator = default_emulator

    return Selection.parse(f'{emulator}/{core}' if core else emulator)


def resolve_selection(
    system: str,
    candidates: Iterable[tuple[str, Selection | None]],
    offered: Mapping[str, list[tuple[str, bool]]] | None,
    system_defaults: Mapping[str, Any],
    /,
    *,
    unavailable: Collection[tuple[str, str]] = (),
) -> ResolvedSelection:
    """Pick the emulator/core that runs (system.options.split=1). ES must implement the same steps.

    1. Candidates, in this order (see _split_candidates()):
       a. batocera.conf ``<sys>["<rom>"].emulator`` / ``.core`` (local game pin)
       b. ``games/<sys>/<rom>/_selection.conf`` ``emulator=<emu>/<core>`` (synced game choice;
          ``auto``, empty or unparsable means "no choice")
       c. batocera.conf ``<sys>.folder["<rom dir>"].emulator`` / ``.core`` (local folder pin)
       d. batocera.conf ``<sys>.emulator`` / ``.core`` (local system pin)
       e. ``systems/<sys>/_selection.conf`` ``order=``: space-separated ``<emu>/<core>``, ``<emu>``
          or ``auto`` entries, in order; unparsable entries are dropped
       For a pin, ``''``/``auto``/``default`` count as unset; a core with no emulator pairs with the
       image's default emulator; an emulator with no core means "its default core".
    2. Take the candidates in order. An ``auto`` entry of the list stops the search (go to 4).
    3. A candidate is available when:
       - no es_systems*.cfg names the system: always (nothing to check against); an emulator with
         no core then gets the image default core if it is the image default emulator, else '';
       - otherwise its emulator is offered for the system (the last es_systems*.cfg naming the
         system wins) and, if it names a core and the emulator lists cores, that core is listed.
         No core named: the emulator's ``default="true"`` core, else its first core, else ''.
       The first available candidate wins: emulator_forced, and core_forced if it named a core.
       Unavailable ones are skipped and logged; nothing is written.
    4. Nothing available (or ``auto`` reached): the image default (config.yml), not forced.
    5. Then (in _load_split): ``-emulator`` replaces the emulator (forced) and, if it differs, the
       core becomes that emulator's default core (not forced); ``-core`` replaces the core (forced).
    """
    for source, candidate in candidates:
        if candidate is None:
            break

        if (resolved := _available(candidate, offered, system_defaults)) is None or (
            resolved.emulator,
            resolved.core,
        ) in unavailable:
            _logger.warning('%s: %s (%s) is not available here, skipping it', system, candidate, source)
            continue

        return ResolvedSelection(resolved.emulator, resolved.core, True, bool(candidate.core), source)

    return ResolvedSelection(
        system_defaults['emulator'], system_defaults.get('core') or '', False, False, 'image default'
    )


def _split_candidates(
    game_local: Mapping[str, str],
    folder_local: Mapping[str, str],
    system_local: Mapping[str, str],
    tree: OptionsTree,
    default_emulator: str,
    /,
) -> Iterator[tuple[str, Selection | None]]:
    # batocera.conf game > synced game choice > batocera.conf folder rule > batocera.conf system
    # > synced system list > image default (when the list runs out or reaches auto)
    if (pin := _local_pin(game_local, default_emulator)) is not None:
        yield 'batocera.conf game setting', pin

    if (choice := tree.game_choice()) is not None:
        yield 'game _selection.conf', choice

    if (pin := _local_pin(folder_local, default_emulator)) is not None:
        yield 'batocera.conf folder rule', pin

    if (pin := _local_pin(system_local, default_emulator)) is not None:
        yield 'batocera.conf system setting', pin

    for entry in tree.system_order():
        yield 'system _selection.conf', entry


def _local_layer(settings: Mapping[str, str], /) -> dict[str, str]:
    # batocera.conf layers in the split chain; emulator/core there only take part in the selection
    return {key: value for key, value in settings.items() if value not in UNSET_VALUES and key not in SELECTION_KEYS}


type UIMode = Literal['Full', 'Kiosk', 'Kid']


@dataclass(slots=True, frozen=True)
class Config:
    TRUE_VALUES: ClassVar[set[Literal['1', 'true', 'on', 'enabled', True]]] = {'1', 'true', 'on', 'enabled', True}

    data: MutableMapping[str, Any]

    def __len__(self) -> int:
        return len(self.data)

    def __contains__(self, x: object, /) -> bool:
        return x in self.data

    def __getitem__(self, key: str, /) -> Any:
        return self.data[key]

    def __setitem__(self, key: str, value: Any, /) -> None:
        self.data[key] = value

    def __delitem__(self, key: str) -> None:
        del self.data[key]

    def __iter__(self) -> Iterator[Any]:
        return self.data.__iter__()

    @overload
    def get(self, key: str, /) -> Any | None: ...

    @overload
    def get[T](self, key: str, /, default: T) -> Any | T: ...

    def get[T](self, key: str, /, default: T | None = None) -> Any | T | None:
        return self.data.get(key, default)

    @overload
    def get_bool(self, key: str, /, default: bool = False, *, return_values: None = None) -> bool: ...

    @overload
    def get_bool[T, F](self, key: str, /, default: bool = False, *, return_values: tuple[T, F]) -> T | F: ...

    def get_bool[T, F](
        self, key: str, /, default: bool = False, *, return_values: tuple[T, F] | None = None
    ) -> bool | T | F:
        value = self.data.get(key)

        if value is None:
            if return_values is None:
                return default

            return return_values[not default]

        if isinstance(value, str):
            value = value.lower()

        if return_values is None:
            return value in self.TRUE_VALUES

        return return_values[value not in self.TRUE_VALUES]

    def get_str[D: str | None](self, key: str, /, default: D = None) -> str | D:
        value = self.data.get(key)

        if value is None:
            return default

        return str(value)

    def get_int[D: int | None](self, key: str, /, default: D = None) -> int | D:
        value = self.data.get(key)

        if value is None:
            return default

        return int(value)

    def get_float[D: float | None](self, key: str, /, default: D = None) -> float | D:
        value = self.data.get(key)

        if value is None:
            return default

        return float(value)

    def items(self, /, *, starts_with: str | None = None) -> Iterator[tuple[str, Any]]:
        if starts_with is None:
            yield from self.data.items()
        else:
            starts_with_len = len(starts_with)
            for key, value in self.data.items():
                if key.startswith(starts_with):
                    yield key[starts_with_len:], value

    def keys(self) -> KeysView[str]:
        return self.data.keys()

    def values(self) -> ValuesView[Any]:
        return self.data.values()


@cached_dataclass(frozen=True)
class SystemConfig(Config):
    cli_args: Arguments
    es_settings: ESSettings
    user_config: KeyValueConfig
    system_settings: Mapping[str, str]
    global_settings: Mapping[str, str]
    system_defaults: Mapping[str, Any]
    system: str
    rom: Path
    emulator: str
    emulator_forced: bool
    raw_core: str | None
    core: str
    core_forced: bool
    use_guns: bool = field(init=False)
    use_wheels: bool = field(init=False)
    use_trackballs: bool = field(init=False)
    use_spinners: bool = field(init=False)
    ui_mode: Literal['Full', 'Kiosk', 'Kid']
    show_fps: bool

    def __post_init__(self) -> None:
        object.__setattr__(self, 'use_guns', self.get_bool('use_guns'))
        object.__setattr__(self, 'use_wheels', self.get_bool('use_wheels'))
        object.__setattr__(self, 'use_trackballs', self.get_bool('use_trackballs'))
        object.__setattr__(self, 'use_spinners', self.get_bool('use_spinners'))

    def remove_user_setting(self, key: str, value: str, /) -> None:
        if self.options_split:
            # shared options must not change because this box lacks something; ignore, don't delete
            _logger.info('ignoring %s=%s for %s here, leaving the setting in place', key, value, self.system)
            return

        names = {f'{section}.{key}' for section in _settings_sections(self.system, self.rom)}
        lines = BATOCERA_CONF.read_text(encoding='latin1').splitlines(keepends=True)
        kept = [
            line
            for line in lines
            if not ((parts := line.partition('='))[0].strip() in names and parts[2].strip() == value)
        ]

        if len(kept) != len(lines):
            _logger.info('removing %s=%s from %s', key, value, BATOCERA_CONF)
            BATOCERA_CONF.write_text(''.join(kept), encoding='latin1')

    @property
    def video_mode(self) -> str:
        return self.get_str('videomode') or 'default'

    @cached_property
    def render_config(self) -> Config:
        render_data: dict[str, Any] = {}

        if (shader_set := self.get('shaderset')) is not None:
            if shader_set == 'none':
                rendering_defaults = BATOCERA_SHADERS / 'configs' / 'rendering-defaults.yml'
            else:
                rendering_defaults = USER_SHADERS / 'configs' / shader_set / 'rendering-defaults.yml'
                if not rendering_defaults.exists():
                    rendering_defaults = BATOCERA_SHADERS / 'configs' / shader_set / 'rendering-defaults.yml'

            render_data = load_defaults(
                self.system, rendering_defaults, rendering_defaults.with_name('rendering-defaults-arch.yml')
            )

        return Config(render_data)

    @property
    def options_split(self) -> bool:
        return split_enabled(self.user_config)

    def fall_back_to_core(self, core: str, /) -> Self:
        """This config with another core of the same emulator, for a core that turns out not to be installed."""
        if not self.options_split:
            config = replace(self, core=core)
            config['core'] = core
            return config

        # the options files follow the core that really runs
        _logger.info(
            '%s: using %s/%s with its options files (not the next _selection.conf entry: the emulator is already chosen)',
            self.system,
            self.emulator,
            core,
        )
        return type(self).load(
            self.cli_args,
            _fallback=ResolvedSelection(self.emulator, core, self.emulator_forced, self.core_forced, 'fallback'),
        )

    @classmethod
    def load(cls, args: Arguments, /, *, _fallback: ResolvedSelection | None = None) -> Self:
        # load configuration from batocera.conf
        user_config = KeyValueConfig(BATOCERA_CONF)

        if split_enabled(user_config):
            return cls._load_split(args, user_config, _fallback)

        rom = args.rom

        system_settings = ChainMap(*(user_config.section(section) for section in _settings_sections(args.system, rom)))
        global_settings = user_config.section('global')
        user_settings = ChainMap(system_settings, global_settings)
        system_defaults = load_system_defaults(args.system)

        data = cls._data(user_config, user_settings, system_defaults, {})

        if 'emulator' not in data or not data['emulator']:
            _logger.error('no emulator defined. exiting.')
            raise MissingEmulator

        emulator = data['emulator']
        core = data.get('core', None)
        emulator_forced = 'emulator' in user_settings
        core_forced = 'core' in user_settings

        # as es does: a chosen emulator that no longer runs the system gives way to the default
        if (
            emulator_forced
            and args.emulator is None
            and emulator != system_defaults['emulator']
            and (emulators := _system_emulators(args.system)) is not None
            and emulator not in emulators
        ):
            _logger.warning(
                'emulator %s no longer runs %s, using %s instead', emulator, args.system, system_defaults['emulator']
            )
            emulator, core = system_defaults['emulator'], system_defaults['core']
            data['emulator'], data['core'] = emulator, core
            emulator_forced = core_forced = False

        if args.emulator is not None:
            emulator = args.emulator
            emulator_forced = True

        if args.core is not None:
            core = args.core
            core_forced = True

        return cls._finish(
            args,
            data,
            user_config=user_config,
            system_settings=system_settings,
            global_settings=global_settings,
            system_defaults=system_defaults,
            emulator=emulator,
            emulator_forced=emulator_forced,
            core=core,
            core_forced=core_forced,
        )

    @staticmethod
    def _data(
        user_config: KeyValueConfig,
        user_settings: MutableMapping[str, Any],
        system_defaults: MutableMapping[str, Any],
        top: dict[str, Any],
        /,
    ) -> ChainMap[str, Any]:
        # A few emulators have config options named "language", so "system.language" is chosen
        # in order to prevent conflicts with config options from es_features.yaml
        language = user_config.get('system.language')

        return ChainMap[str, Any](
            top,
            user_settings,
            {'system.language': language} if language is not None else {},
            {f'controllers.{key}': value for key, value in user_config.section_items('controllers')},
            {f'display.{key}': value for key, value in user_config.section_items('display', keep_defaults=True)},
            # read the configuration from the batocera-launch defaults files
            system_defaults,
        )

    @classmethod
    def _load_split(cls, args: Arguments, user_config: KeyValueConfig, fallback: ResolvedSelection | None, /) -> Self:
        # system.options.split=1: per-system/per-game options come from the options tree, batocera.conf
        # entries at the same level win over it (local to this box); see batocera_common.options_tree
        system = args.system
        rom = args.rom
        system_defaults = load_system_defaults(system)
        default_emulator = system_defaults.get('emulator') or ''
        global_settings = user_config.section('global')

        # the batocera.conf layers split on '=' only, as ES does (a rom name may contain ':'), and
        # match the exact name: KeyValueConfig.section() lets differently punctuated names share settings
        local_config = KeyValueConfig(BATOCERA_CONF, delimiters=('=',))
        game_local = exact_section(local_config, f'{system}["{game_settings_name(rom.name)}"]')
        folder_local = exact_section(local_config, f'{system}.folder["{rom.parent}"]')
        system_local = {
            key: value for key, value in exact_section(local_config, system).items() if not key.startswith('folder[')
        }
        tree = OptionsTree(system, rom.name)
        offered = _system_emulator_cores(system)

        # pass 1: which emulator/core runs
        if fallback is not None:
            resolved = fallback
        else:
            if not default_emulator:
                _logger.error('no emulator defined. exiting.')
                raise MissingEmulator

            candidates = _split_candidates(game_local, folder_local, system_local, tree, default_emulator)
            resolved = resolve_selection(system, candidates, offered, system_defaults)

            if args.emulator is not None and args.emulator != resolved.emulator:
                core = ''
                if offered is not None and (cores := offered.get(args.emulator)) is not None:
                    core = _default_core(cores)
                elif args.emulator == default_emulator:
                    core = system_defaults.get('core') or ''
                # that emulator's default core, not forced unless -core names it (below)
                resolved = ResolvedSelection(args.emulator, core, True, False, 'command line')
            elif args.emulator is not None:
                resolved = replace(resolved, emulator_forced=True, source='command line')

            if args.core is not None:
                resolved = replace(resolved, core=args.core, core_forced=True)

        _logger.debug('%s: running %s/%s (%s)', system, resolved.emulator, resolved.core, resolved.source)

        # pass 2: the options chain for that emulator/core, first match wins
        game_core, game_any = tree.game_layers(resolved.emulator, resolved.core)
        system_core, system_any = tree.system_layers(resolved.emulator, resolved.core)
        system_settings = ChainMap(
            _local_layer(game_local),
            game_core,
            game_any,
            _local_layer(folder_local),
            _local_layer(system_local),
            system_core,
            system_any,
        )
        user_settings = ChainMap(system_settings, global_settings)

        data = cls._data(
            user_config, user_settings, system_defaults, {'emulator': resolved.emulator, 'core': resolved.core}
        )

        return cls._finish(
            args,
            data,
            user_config=user_config,
            system_settings=system_settings,
            global_settings=global_settings,
            system_defaults=system_defaults,
            emulator=resolved.emulator,
            emulator_forced=resolved.emulator_forced,
            core=resolved.core or None,
            core_forced=resolved.core_forced,
        )

    @classmethod
    def _finish(
        cls,
        args: Arguments,
        data: ChainMap[str, Any],
        /,
        *,
        user_config: KeyValueConfig,
        system_settings: Mapping[str, str],
        global_settings: Mapping[str, str],
        system_defaults: Mapping[str, Any],
        emulator: str,
        emulator_forced: bool,
        core: str | None,
        core_forced: bool,
    ) -> Self:
        rom = args.rom

        es_settings = ESSettings.load()

        show_fps = es_settings.get_bool('DrawFramerate')

        ui_mode = cast('UIMode', es_settings.get_str('UIMode', 'Full'))
        if ui_mode not in ('Full', 'Kiosk', 'Kid'):
            ui_mode = 'Full'

        if 'use_guns' not in data and args.lightgun:
            data['use_guns'] = True
        elif 'use_guns' in data:
            if args.lightgun:
                _logger.warning(
                    "use_guns manually set to '%s' to flagged game (auto-detection overridden)", data['use_guns']
                )
            else:
                _logger.info("use_guns manually set to '%s' to flagless game", data['use_guns'])

        if 'use_wheels' not in data and args.wheel:
            data['use_wheels'] = True
        elif 'use_wheels' in data:
            if args.wheel:
                _logger.warning(
                    "use_wheels manually set to '%s' to flagged game (auto-detection overridden)",
                    data['use_wheels'],
                )
            else:
                _logger.info("use_wheels manually set to '%s' to flagless game", data['use_wheels'])

        if 'use_trackballs' not in data and args.trackball:
            data['use_trackballs'] = True
        elif 'use_trackballs' in data:
            if args.trackball:
                _logger.warning(
                    "use_trackballs manually set to '%s' to flagged game (auto-detection overridden)",
                    data['use_trackballs'],
                )
            else:
                _logger.info("use_trackballs manually set to '%s' to flagless game", data['use_trackballs'])

        if 'use_spinners' not in data and args.spinner:
            data['use_spinners'] = True
        elif 'use_spinners' in data:
            if args.spinner:
                _logger.warning(
                    "use_spinners manually set to '%s' to flagged game (auto-detection overridden)",
                    data['use_spinners'],
                )
            else:
                _logger.info("use_spinners manually set to '%s' to flagless game", data['use_spinners'])

        data.update(
            (key, value)
            for key, value in (
                ('netplay.mode', args.netplaymode),
                ('netplay.password', args.netplaypass),
                ('netplay.server.ip', args.netplayip),
                ('netplay.server.port', args.netplayport),
                ('netplay.server.session', args.netplaysession),
                ('state_slot', args.state_slot),
                ('autosave', args.autosave),
                ('state_filename', args.state_filename),
            )
            if value is not None
        )

        return cls(
            data,
            cli_args=args,
            es_settings=es_settings,
            user_config=user_config,
            system_settings=system_settings,
            global_settings=global_settings,
            system_defaults=system_defaults,
            system=args.system,
            rom=rom,
            emulator=emulator,
            emulator_forced=emulator_forced,
            raw_core=core,
            core=core or '',
            core_forced=core_forced,
            ui_mode=ui_mode,
            show_fps=show_fps,
        )
