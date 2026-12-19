import pytest

import os

from pyfakefs.fake_filesystem import FakeFilesystem

from pupgui2.steamutil import calc_shortcut_app_id, is_valid_steam_install, _iter_steam_appinfo, update_steamapp_info
from pupgui2.steamutil import update_steamapp_awacystatus, get_awacy_game_url
from pupgui2.constants import HOME_DIR, POSSIBLE_INSTALL_LOCATIONS, AWACY_WEB_URL, AWACY_GAME_PAGE_URL
from pupgui2.datastructures import SteamApp, RuntimeType, SteamDeckCompatEnum, AWACYStatus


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


AWACY_GAME_LIST_FIXTURE: str = os.path.join(os.path.dirname(__file__), 'fixtures', 'util', 'awacy_game_list.json')


def _steam_app(game_name: str) -> SteamApp:
    app = SteamApp()
    app.game_name = game_name
    return app


def test_update_steamapp_awacystatus_extracts_slug(monkeypatch: pytest.MonkeyPatch) -> None:

    """
    Given a local AreWeAntiCheatYet game list with slug fields,
    When Steam apps are updated from that list,
    Then matching games should receive both the AWACY status and the game slug.
    """

    monkeypatch.setattr('pupgui2.steamutil.LOCAL_AWACY_GAME_LIST', AWACY_GAME_LIST_FIXTURE)

    steamapps: list[SteamApp] = [
        _steam_app('Halo: The Master Chief Collection'),
        _steam_app('Apex Legends'),
        _steam_app('PUBG: Battlegrounds'),
        _steam_app('Paladins'),
        _steam_app('Unknown Game'),
    ]

    result: dict[str, SteamApp] = {app.game_name: app for app in update_steamapp_awacystatus(steamapps)}

    assert result['Halo: The Master Chief Collection'].awacy_status == AWACYStatus.ASUPPORTED
    assert result['Halo: The Master Chief Collection'].awacy_slug == 'halo-the-master-chief-collection'

    assert result['Apex Legends'].awacy_status == AWACYStatus.DENIED
    assert result['Apex Legends'].awacy_slug == 'apex-legends'

    assert result['PUBG: Battlegrounds'].awacy_status == AWACYStatus.BROKEN
    assert result['PUBG: Battlegrounds'].awacy_slug == 'pubg-battlegrounds'

    assert result['Paladins'].awacy_status == AWACYStatus.RUNNING
    assert result['Paladins'].awacy_slug == 'paladins'

    assert result['Unknown Game'].awacy_status == AWACYStatus.UNKNOWN
    assert result['Unknown Game'].awacy_slug == ''


def test_update_steamapp_awacystatus_missing_list(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:

    """
    Given that the local AreWeAntiCheatYet game list is missing,
    When Steam apps are updated,
    Then the original list should be returned unchanged.
    """

    monkeypatch.setattr('pupgui2.steamutil.LOCAL_AWACY_GAME_LIST', str(tmp_path / 'missing_awacy_games.json'))

    steamapps: list[SteamApp] = [_steam_app('Halo: The Master Chief Collection')]
    result: list[SteamApp] = update_steamapp_awacystatus(steamapps)

    assert result is steamapps
    assert result[0].awacy_status == AWACYStatus.UNKNOWN
    assert result[0].awacy_slug == ''


def test_update_steamapp_awacystatus_missing_slug(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:

    """
    Given an AreWeAntiCheatYet entry that has a status but no slug,
    When Steam apps are updated from that list,
    Then the status should still be set and the slug should remain empty.
    """

    awacy_list_path = tmp_path / 'awacy_games.json'
    awacy_list_path.write_text('[{"name": "Slugless Game", "status": "Supported"}]', encoding='utf-8')
    monkeypatch.setattr('pupgui2.steamutil.LOCAL_AWACY_GAME_LIST', str(awacy_list_path))

    result: list[SteamApp] = update_steamapp_awacystatus([_steam_app('Slugless Game')])

    assert result[0].awacy_status == AWACYStatus.ASUPPORTED
    assert result[0].awacy_slug == ''


@pytest.mark.parametrize(
    'game_name, awacy_status, awacy_slug, expected_url', [
        pytest.param(
            'Halo: The Master Chief Collection',
            AWACYStatus.ASUPPORTED,
            'halo-the-master-chief-collection',
            f'{AWACY_GAME_PAGE_URL}halo-the-master-chief-collection',
            id='known slug uses dedicated game page',
        ),
        pytest.param(
            'Apex Legends',
            AWACYStatus.DENIED,
            '',
            AWACY_WEB_URL.format(GAMENAME='Apex Legends'),
            id='known status without slug falls back to search URL',
        ),
        pytest.param(
            'Unknown Game',
            AWACYStatus.UNKNOWN,
            '',
            AWACY_WEB_URL.format(GAMENAME=''),
            id='unknown status without slug falls back to empty search URL',
        ),
        pytest.param(
            'Unknown Game',
            AWACYStatus.UNKNOWN,
            'unknown-game',
            f'{AWACY_GAME_PAGE_URL}unknown-game',
            id='slug is preferred even if status is unknown',
        ),
    ]
)
def test_get_awacy_game_url(game_name: str, awacy_status: AWACYStatus, awacy_slug: str, expected_url: str) -> None:

    """
    Given a Steam app with AWACY status and optional slug,
    When the AreWeAntiCheatYet URL is generated,
    Then a dedicated game page should be used when a slug is present,
    otherwise the existing search URL fallback should be used.
    """

    game = _steam_app(game_name)
    game.awacy_status = awacy_status
    game.awacy_slug = awacy_slug

    assert get_awacy_game_url(game) == expected_url


def test_awacy_slug_and_url_from_fixture(monkeypatch: pytest.MonkeyPatch) -> None:

    """
    Given Steam apps updated from the AreWeAntiCheatYet fixture,
    When the game URL is generated,
    Then known games should link to their dedicated AWACY pages
    and unknown games should keep the search URL fallback.
    """

    monkeypatch.setattr('pupgui2.steamutil.LOCAL_AWACY_GAME_LIST', AWACY_GAME_LIST_FIXTURE)

    known_game = _steam_app('Halo Infinite')
    unknown_game = _steam_app('Spacewar')
    update_steamapp_awacystatus([known_game, unknown_game])

    assert get_awacy_game_url(known_game) == f'{AWACY_GAME_PAGE_URL}halo-infinite'
    assert get_awacy_game_url(unknown_game) == AWACY_WEB_URL.format(GAMENAME='')
