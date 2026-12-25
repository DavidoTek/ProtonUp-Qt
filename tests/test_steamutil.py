import pytest

import os
import pathlib

import vdf

from pyfakefs.fake_filesystem import FakeFilesystem

from pupgui2.steamutil import calc_shortcut_app_id, is_valid_steam_install, _iter_steam_appinfo, update_steamapp_info, steam_update_ctool, steam_update_ctools
from pupgui2.constants import HOME_DIR, POSSIBLE_INSTALL_LOCATIONS
from pupgui2.datastructures import SteamApp, RuntimeType, SteamDeckCompatEnum


KNOWN_STEAM_INSTALL_LOCATIONS: list[dict[str, str]] = [install_location for install_location in POSSIBLE_INSTALL_LOCATIONS if install_location['launcher'] == 'steam']

# Dummy Steam installations in fixtures/steamutil, each with the same apps (APPINFO_APPS) in a different appinfo cache format
APPINFO_FIXTURES_DIR: str = os.path.join(os.path.dirname(__file__), 'fixtures', 'steamutil')

APPINFO_FORMATS: list = [
    pytest.param('appinfo_v39', id = 'v39 (appinfo.vdf)'),
    pytest.param('appinfo_v40', id = 'v40 (appinfo.vdf, binary VDF SHA-1)'),
    pytest.param('appinfo_v41', id = 'v41 (appinfo.vdf, key table)'),
    pytest.param('appinfo_v42', id = 'v42 (appinfo/appinfo_XX.vdf shards)'),
]

APPINFO_APPS: dict[int, dict] = {
    480: {'appinfo': {
        'appid': 480,
        'common': {
            'name': 'Spacewar', 'type': 'Game', 'oslist': 'windows,linux', 'ReleaseState': 'released',
            'name_localized': {'japanese': 'スペースウォー'},
            'steam_deck_compatibility': {'category': 3, 'configuration': {'recommended_runtime': 'proton-stable'}},
        },
        'extended': {
            'developer': 'Valve',
            'additional_dependencies': {'0': {'src_os': 'windows', 'dest_os': 'linux', 'appid': 1826330, 'comment': 'EAC runtime'}},
        },
    }},
    558: {'appinfo': {
        'appid': 558,
        'common': {'name': 'Spacewar Soundtrack', 'type': 'DLC', 'parent': 480, 'ReleaseState': 'released'},
        'extended': {'dlcforappid': 480, 'additionalcontentforapps': {'480': 1}},
    }},
    739: {'appinfo': {
        'appid': 739,
        'common': {'name': 'Spacewar Dedicated Server', 'type': 'Tool', 'oslist': 'windows,linux', 'ReleaseState': 'released'},
    }},
    891390: {'appinfo': {
        'appid': 891390,
        'common': {'name': 'SteamPlay 2.0 Manifests', 'type': 'Config', 'ReleaseState': 'released'},
        'extended': {'compat_tools': {
            'proton_9': {'appid': 2805730, 'display_name': 'Proton 9.0-4', 'from_oslist': 'windows', 'to_oslist': 'linux'},
        }},
    }},
    1391110: {'appinfo': {
        'appid': 1391110,
        'common': {'name': 'Steam Linux Runtime 2.0 (soldier)', 'type': 'Tool', 'oslist': 'linux', 'ReleaseState': 'released'},
    }},
    1826330: {'appinfo': {
        'appid': 1826330,
        'common': {'name': 'Proton EasyAntiCheat Runtime', 'type': 'Tool', 'oslist': 'linux', 'ReleaseState': 'released'},
    }},
    2805730: {'appinfo': {
        'appid': 2805730,
        'common': {'name': 'Proton 9.0', 'type': 'Tool', 'oslist': 'linux', 'ReleaseState': 'released'},
    }},
}


@pytest.mark.parametrize(
    'shortcut_dict, expected_appid', [
        pytest.param({ 'name': 'Half-Life 3', 'exe': 'hl3.exe' }, -758629442, id = 'Half-Life 3 (-758629442)'),
        pytest.param({ 'name': 'Twenty One', 'exe': '21.exe' }, -416959852, id = 'Twenty One (-416959852)'),
        pytest.param({ 'name': 'ProtonUp-Qt', 'exe': 'pupgui2' }, -1763982845, id = 'ProtonUp-Qt (-1763982845)')
    ]
)
def test_calc_shortcut_app_id(shortcut_dict: dict[str, str], expected_appid: int) -> None:

    result: int = calc_shortcut_app_id(shortcut_dict.get('name', ''), shortcut_dict.get('exe', ''))

    assert result == expected_appid


@pytest.mark.parametrize(
    'steam_path', [
        pytest.param(
            os.path.expanduser(install_location['install_dir']),
            id = f'{install_location["install_dir"]}'
        ) for install_location in KNOWN_STEAM_INSTALL_LOCATIONS
    ]
)
def test_is_valid_steam_install_happy_path(fs: FakeFilesystem, steam_path: str) -> None:

    """
    Given a path to a possible Steam installation,
    When the folder exists as a known Steam path with the config.vdf and libraryfolders.vdf files inside,
    Then it should return True.
    """

    config_dir: str = os.path.join(steam_path, 'config')

    config_vdf_path: str = os.path.join(config_dir, 'config.vdf')
    libraryfolders_vdf_path = os.path.join(config_dir, 'libraryfolders.vdf')

    fs.create_dir(steam_path)

    fs.create_file(config_vdf_path, create_missing_dirs = True)
    fs.create_file(libraryfolders_vdf_path, create_missing_dirs = True)

    result: bool = is_valid_steam_install(steam_path)

    assert result


@pytest.mark.parametrize(
  'symlink_path, real_path', [
    pytest.param(
        os.path.join(HOME_DIR, '.steam/steam'),
        os.path.join(HOME_DIR, '.local/share/Steam'),
        id = '~/.steam/steam -> ~/.local/share/Steam'
    ),
    pytest.param(
        os.path.join(HOME_DIR, '.steam/root'),
        os.path.join(HOME_DIR, '.local/share/Steam'),
        id = '~/.steam/root -> ~/.local/share/Steam'
    )
  ]
)
def test_is_valid_steam_install_symlink(fs: FakeFilesystem, symlink_path: str, real_path: str):

    """
    Given a symlink path to a Steam installation,
    When the pointed path is a valid Steam installation,
    Then it should return True.
    """

    config_dir = os.path.join(real_path, 'config')

    config_vdf_path: str = os.path.join(config_dir, 'config.vdf')
    libraryfolders_vdf_path = os.path.join(config_dir, 'libraryfolders.vdf')

    fs.create_dir(real_path)

    fs.create_file(config_vdf_path, create_missing_dirs = True)
    fs.create_file(libraryfolders_vdf_path, create_missing_dirs = True)

    fs.create_symlink(symlink_path, real_path)

    result: bool = is_valid_steam_install(symlink_path)

    assert result


@pytest.mark.parametrize(
    'path, should_folder_exist', [
        *[
            pytest.param(
                os.path.expanduser(install_location['install_dir']),
                True,
                id = f'Steam Path - {install_location["install_dir"]}'
            ) for install_location in KNOWN_STEAM_INSTALL_LOCATIONS
        ],

        *[
            pytest.param(
                os.path.expanduser(install_location['install_dir']),
                True,
                id = f'Non-Steam Path - {install_location["install_dir"]}'
            ) for install_location in POSSIBLE_INSTALL_LOCATIONS if install_location['launcher'] != 'steam'
        ],

        *[
            pytest.param(
                '/not/a/path',
                False,
                id = 'Invalid Path - Nested'
            ),
            pytest.param(
                'not-a-path',
                False,
                id = 'Invalid Path - Single'
            ),
        ]
    ]
)
def test_is_valid_steam_install_no_vdfs(fs: FakeFilesystem, path: str, should_folder_exist: bool) -> None:

    """
    Given a path to a possible Steam installation,
    When the folder does not exist
    Or the folder exists but without the config.vdf and libraryfolders.vdf files inside,
    Then it should return False.
    """

    if should_folder_exist:
        fs.create_dir(path)

    result: bool = is_valid_steam_install(path)

    assert not result


def test_steam_update_ctool_reset(tmp_path: pathlib.Path) -> None:

    """
    Given a config.vdf where only some games have their own compatibility tool,
    When the compatibility tool of a game is reset (None),
    Then the game should have no entry in config.vdf, whether it had one before or not.
    """

    config_vdf_file: pathlib.Path = tmp_path / 'config.vdf'

    def config_vdf(mapping: dict[str, dict[str, str]]) -> dict:
        return {'InstallConfigStore': {'Software': {'Valve': {'Steam': {'CompatToolMapping': mapping}}}}}

    proton_9: dict[str, str] = {'name': 'proton_9', 'config': '', 'priority': '250'}
    config_vdf_file.write_text(vdf.dumps(config_vdf({'480': proton_9, '620': proton_9})))

    game_with_ctool, game_without_ctool = SteamApp(), SteamApp()
    game_with_ctool.app_id = 480
    game_without_ctool.app_id = 730

    assert steam_update_ctool(game_without_ctool, None, str(tmp_path))
    assert vdf.loads(config_vdf_file.read_text()) == config_vdf({'480': proton_9, '620': proton_9})

    assert steam_update_ctools({game_with_ctool: None, game_without_ctool: None}, str(tmp_path))
    assert vdf.loads(config_vdf_file.read_text()) == config_vdf({'620': proton_9})


@pytest.mark.parametrize('appinfo_format', APPINFO_FORMATS)
def test_iter_steam_appinfo(capsys: pytest.CaptureFixture, appinfo_format: str) -> None:

    """
    Given a Steam installation with an appinfo cache in the format v39, v40, v41 (appinfo.vdf) or v42 (shards),
    When the apps are read from the appinfo cache,
    Then it should return every app with its data, without errors.
    """

    steam_config_folder: str = os.path.join(APPINFO_FIXTURES_DIR, appinfo_format, 'config')

    result: list[dict] = list(_iter_steam_appinfo(steam_config_folder))

    assert {app['appid']: app['data'] for app in result} == APPINFO_APPS
    assert len(result) == len(APPINFO_APPS)
    assert capsys.readouterr().out == ''


@pytest.mark.parametrize('appinfo_format', APPINFO_FORMATS)
def test_update_steamapp_info(monkeypatch: pytest.MonkeyPatch, appinfo_format: str) -> None:

    """
    Given installed Steam apps and an appinfo cache in the format v39, v40, v41 (appinfo.vdf) or v42 (shards),
    When the app info is updated from the appinfo cache,
    Then the names, app types, compatibility tool names and anti-cheat runtimes should be set.
    """

    monkeypatch.setattr('pupgui2.steamutil._cached_steam_ctool_id_map', None)

    steam_config_folder: str = os.path.join(APPINFO_FIXTURES_DIR, appinfo_format, 'config')

    steamapps: list[SteamApp] = []
    for app_id in [480, 1391110, 1826330, 2805730]:
        app = SteamApp()
        app.app_id = app_id
        app.anticheat_runtimes = { RuntimeType.EAC: False, RuntimeType.BATTLEYE: False }
        steamapps.append(app)

    result: dict[int, SteamApp] = {app.app_id: app for app in update_steamapp_info(steam_config_folder, steamapps)}

    assert result[480].game_name == 'Spacewar'
    assert result[480].app_type == 'game'
    assert result[480].anticheat_runtimes == { RuntimeType.EAC: True, RuntimeType.BATTLEYE: False }
    assert result[480].get_deck_compat_category() == SteamDeckCompatEnum.VERIFIED
    assert result[480].get_deck_recommended_tool() == 'proton-stable'

    assert result[1391110].game_name == 'Steam Linux Runtime 2.0 (soldier)'
    assert result[1391110].app_type == 'runtime'

    assert result[1826330].game_name == 'Proton EasyAntiCheat Runtime'
    assert result[1826330].app_type == 'acruntime'

    assert result[2805730].game_name == 'Proton 9.0'
    assert result[2805730].ctool_name == 'proton_9'
    assert result[2805730].ctool_from_oslist == 'windows'
