import pytest

import os
import subprocess

import vdf

from pyfakefs.fake_filesystem import FakeFilesystem

from pupgui2.steamutil import calc_shortcut_app_id, is_valid_steam_install, _iter_steam_appinfo, update_steamapp_info
from pupgui2.constants import HOME_DIR, POSSIBLE_INSTALL_LOCATIONS
from pupgui2.datastructures import SteamApp, RuntimeType, SteamDeckCompatEnum

from pupgui2.steamutil import get_steam_shortcuts_list, write_steam_shortcuts_list, install_steam_library_shortcut
from pupgui2.constants import APP_ICON_FILE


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


def test_install_steam_library_shortcut_no_executable(fs: FakeFilesystem, monkeypatch: pytest.MonkeyPatch) -> None:

    """
    Given a Steam user with existing shortcuts in shortcuts.vdf,
    When the ProtonUp-Qt shortcut can't be added because the ProtonUp-Qt executable isn't found,
    Then it should return 1 (error) and leave shortcuts.vdf unchanged.
    """

    steam_path: str = os.path.join(HOME_DIR, '.local/share/Steam')
    install_dir: str = os.path.join(steam_path, 'compatibilitytools.d')
    shortcuts_file: str = os.path.join(steam_path, 'userdata/12345678/config/shortcuts.vdf')

    shortcuts_data: bytes = vdf.binary_dumps({'shortcuts': {
        '0': {'appid': -758629442, 'AppName': 'Half-Life 3', 'Exe': '"/games/hl3/hl3.exe"', 'StartDir': '"/games/hl3/"', 'icon': ''},
    }})

    fs.create_dir(install_dir)
    fs.create_file(shortcuts_file, contents = shortcuts_data)
    fs.create_file(APP_ICON_FILE)

    # Not a Flatpak or an AppImage, and 'net.davidotek.pupgui2' is not in PATH (e.g. installed with pip or run with uv)
    monkeypatch.setattr('pupgui2.steamutil.IS_FLATPAK', False)
    monkeypatch.delenv('APPIMAGE', raising = False)
    monkeypatch.setattr('pupgui2.steamutil.subprocess.run', lambda args, **kwargs: subprocess.CompletedProcess(args, 1, stdout = ''))

    result: int = install_steam_library_shortcut(install_dir)

    assert result == 1
    with open(shortcuts_file, 'rb') as f:
        assert f.read() == shortcuts_data


def test_write_steam_shortcuts_list_unwritable_value(fs: FakeFilesystem) -> None:

    """
    Given a shortcuts.vdf with a shortcut that has no 'icon' key,
    When the shortcuts are written back and the missing value (None) can't be written as binary VDF,
    Then shortcuts.vdf should be left unchanged instead of being emptied.
    """

    steam_config_folder: str = os.path.join(HOME_DIR, '.local/share/Steam/config')
    shortcuts_file: str = os.path.join(HOME_DIR, '.local/share/Steam/userdata/12345678/config/shortcuts.vdf')

    shortcuts_data: bytes = vdf.binary_dumps({'shortcuts': {
        '0': {'appid': -758629442, 'AppName': 'Half-Life 3', 'Exe': '"/games/hl3/hl3.exe"', 'StartDir': '"/games/hl3/"'},
        '1': {'appid': -416959852, 'AppName': 'Twenty One', 'Exe': '"/games/21/21.exe"', 'StartDir': '"/games/21/"', 'icon': ''},
    }})

    fs.create_dir(steam_config_folder)
    fs.create_file(shortcuts_file, contents = shortcuts_data)

    shortcuts: list[SteamApp] = get_steam_shortcuts_list(steam_config_folder, compat_tools = {'0': {'name': 'proton_9'}})

    assert [shortcut.game_name for shortcut in shortcuts] == ['Half-Life 3', 'Twenty One']
    assert shortcuts[0].shortcut_icon is None

    write_steam_shortcuts_list(steam_config_folder, shortcuts, [])

    with open(shortcuts_file, 'rb') as f:
        assert f.read() == shortcuts_data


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
