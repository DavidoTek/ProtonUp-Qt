import builtins
import io
import os
import pathlib
import tarfile
import zipfile
from subprocess import CompletedProcess
from pytest_mock.plugin import MockType

import pytest
import pytest_responses

from responses import BaseResponse, RequestsMock

from pyfakefs.fake_filesystem import FakeFilesystem
from pyfakefs.fake_file import FakeFile, FakeFileWrapper

from pytest_mock import MockerFixture

from pupgui2.util import *
from pupgui2.constants import APP_THEMES, HOME_DIR, POSSIBLE_INSTALL_LOCATIONS, AWACY_GAME_LIST_URL
from pupgui2.constants import LOCAL_AWACY_GAME_LIST, GITLAB_API, GITHUB_API, PROTONUPQT_GITHUB_URL
from pupgui2.datastructures import SteamApp, LutrisGame, HeroicGame, Launcher, SteamUser


github_api_ratelimit_url: str = 'https://api.github.com/rate_limit/'


@pytest.fixture(scope='function')
def awacy_game_list(fs: FakeFilesystem):

    """
    Game List JSON for AreWeAntiCheatYet
    """

    awacy_game_list_fixture_path: str = f'{pathlib.Path(__file__).parent}/fixtures/util/awacy_game_list.json'

    fs.add_real_file(awacy_game_list_fixture_path)

    with open(awacy_game_list_fixture_path, 'r') as awacy_games_list:
        yield awacy_games_list


@pytest.mark.parametrize(
    'token_type, token_prefix', [
        pytest.param('github', 'token', id = 'GitHub Token Type'),
        pytest.param('gitlab', 'Bearer', id = 'GitLab Token Type'),
    ]
)
def test_build_headers_with_authorization(token_type: str, token_prefix: str) -> None:

    """
    Test that build_headers_with_authorization returns headers populated with the expected token for the given token_type.
    """

    user_agent = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/51.0.2704.103 Safari/537.36'

    # Simulate existing headers with old Authentiation to be replaced, and a User-Agent that should remain untouched
    request_headers: dict[str, Any] = {
        'Authorization': 'ABC123',
        'User-Agent': user_agent
    }

    # Simulate auth tokens that would normally come from the environment or config file
    authorization_tokens: dict[str, str] = {
        'github': 'gha_abc123daf456',
        'gitlab': 'glpat-zyx987wvu654',
    }

    result: dict[str, Any] = build_headers_with_authorization(request_headers, authorization_tokens, token_type)

    assert result.get('Authorization', '') == f'{token_prefix} {authorization_tokens[token_type]}'
    assert result.get('User-Agent', '') == user_agent


def test_build_headers_with_authorization_no_tokens() -> None:

    """
    Test that build_heaers_with_authorization returns a headers dict without authorization if no token dictionary was provided.
    """

    user_agent = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/51.0.2704.103 Safari/537.36'

    # Simulate existing headers with old Authentiation to be replaced, and a User-Agent that should remain untouched
    request_headers: dict[str, Any] = {
        'Authorization': 'ABC123',
        'User-Agent': user_agent
    }

    result: dict[str, Any] = build_headers_with_authorization(request_headers, {}, 'github')

    assert result.get('Authorization', '') == ''


def test_build_headers_with_authorization_no_token_type() -> None:

    """
    Test that build_headers_with_authorization returns a headers dict without authorization if no token dictionary was provided,
    even if tokens themselves are provided.
    """

    user_agent = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/51.0.2704.103 Safari/537.36'

    # Simulate existing headers with old Authentiation to be replaced, and a User-Agent that should remain untouched
    request_headers: dict[str, Any] = {
        'Authorization': 'ABC123',
        'User-Agent': user_agent
    }

    # Simulate auth tokens that would normally come from the environment or config file
    authorization_tokens: dict[str, str] = {
        'github': 'gha_abc123daf456',
        'gitlab': 'glpat-zyx987wvu654',
    }

    result: dict[str, Any] = build_headers_with_authorization(request_headers, authorization_tokens, '')

    assert result.get('Authorization', '') == ''

@pytest.mark.parametrize(
    'test_dict, expected_type', [
        pytest.param(
            { 'steam': 'Steam', 'lutris': 'Lutris' },
            str,
            id = 'Get string launcher keys from dict'
        ),
        pytest.param(
            { 2: 'two', 4: 'four' },
            int,
            id = 'Get integer keys from string value'
        ),
        pytest.param(
            { Launcher.WINEZGUI: True, Launcher.HEROIC: False },
            Launcher,
            id = 'Get Enum (Launcher) keys from boolean value'
        ),
    ],
)
def test_get_dict_key_from_value(test_dict: dict[str | int | Launcher, str | str | bool], expected_type: str | int | Launcher) -> None:

    """
    Test whether get_dict_key_from_value can retrieve the expected key of an expected type from a given dictionary,
    where the key-value pair can be of any type.
    """

    for key, value in test_dict.items():

        retrieved_key: str | int | Launcher = get_dict_key_from_value(test_dict, value)

        assert retrieved_key == key
        assert type(retrieved_key) is expected_type


@pytest.mark.parametrize(
    'launcher_paths, expected_launcher', [
        pytest.param(
            [ install_location['install_dir'] for install_location in POSSIBLE_INSTALL_LOCATIONS if install_location['launcher'] == 'steam' ],
            Launcher.STEAM,
            id='Steam Launcher'
        ),
        pytest.param(
            [ install_location['install_dir'] for install_location in POSSIBLE_INSTALL_LOCATIONS if install_location['launcher'] == 'lutris' ],
            Launcher.LUTRIS,
            id='Lutris Launcher'
        ),
        pytest.param(
            [ install_location['install_dir'] for install_location in POSSIBLE_INSTALL_LOCATIONS if install_location['launcher'] in ('heroicwine', 'heroicproton') ],
            Launcher.HEROIC,
            id='Heroic Wine / Heroic Proton Launcher'
        ),
        pytest.param(
            [ install_location['install_dir'] for install_location in POSSIBLE_INSTALL_LOCATIONS if install_location['launcher'] == 'bottles' ],
            Launcher.BOTTLES,
            id='Bottles Launcher'
        ),
        pytest.param(
            [ install_location['install_dir'] for install_location in POSSIBLE_INSTALL_LOCATIONS if install_location['launcher'] == 'winezgui' ],
            Launcher.WINEZGUI,
            id='WineZGUI Launcher'
        ),
    ]
)
def test_get_launcher_from_installdir(launcher_paths: list[str], expected_launcher: Launcher) -> None:

    """
    Test whether get_laucher_from_installdir returns the correct Launcher type Enum from the installdir path.
    """

    launcher_from_installdir: list[Launcher] = [ get_launcher_from_installdir(launcher_path) for launcher_path in launcher_paths ]

    assert all(launcher == expected_launcher for launcher in launcher_from_installdir)


@pytest.mark.parametrize(
    'game_list, game_name_attr', [
        pytest.param([SteamApp() for _ in range(3)], 'game_name', id = 'Steam Games'),
        pytest.param([LutrisGame() for _ in range(3)], 'name', id = 'Lutris Games'),
        pytest.param([HeroicGame() for _ in range(3)], 'title', id = 'Heroic Games'),
    ]
)
def test_get_random_game_name(game_list: list[SteamApp] | list[LutrisGame] | list[HeroicGame], game_name_attr: str) -> None:

    """ Test whether get_random_game_name returns a valid game name for each launcher game type. """

    names: list[str] = ["game", "A super cool game", "A game with a very long name that is very long", "0123456789"]
    bad_names: list[str] = list("Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor".split(','))

    for i, game in enumerate(game_list):
        setattr(game, game_name_attr, names[i])

    for i in range(len(names) * 2):
        result: str = get_random_game_name(game_list)

        assert isinstance(result, str)

        assert result in names
        assert result not in bad_names


@pytest.mark.parametrize(
    'game_list, game_name_attr', [
        pytest.param([SteamApp() for _ in range(4)], 'game_name', id = 'Steam Games'),
        pytest.param([LutrisGame() for _ in range(4)], 'name', id = 'Lutris Games'),
        pytest.param([HeroicGame() for _ in range(4)], 'title', id = 'Heroic Games'),
    ]
)
def test_get_random_game_name_returns_str(game_list: list[SteamApp] | list[LutrisGame] | list[HeroicGame], game_name_attr: str) -> None:

    """ Test that get_random_game_name will always return a string. """

    names: list[int | float] = [12, 3.14, [1, 734, 12112121][0], -85, 99999999999]
    str_names: list[str] = [str(name) for name in names]

    for i, game in enumerate(game_list):
        setattr(game, game_name_attr, names[i])

    for i in range(len(names) * 2):

        result: str = get_random_game_name(game_list)

        assert isinstance(result, str)
        assert result in str_names


@pytest.mark.parametrize(
    'game_list', [
        pytest.param([], id = 'Empty List'),
        pytest.param((), id = 'Empty Tuple'),
        pytest.param([[], []], id = 'Empty List of Lists'),
        pytest.param([(), ()], id = 'Empty List of Tuples'),
        pytest.param([SteamUser(), SteamUser()], id = 'Empty List of SteamUser object')
    ]
)
def test_get_random_game_name_unknown(game_list) -> None:
    """ Test that get_random_game_name returns an empty string when given a list that does not have a known game type. """
    assert get_random_game_name(game_list) == ''


def test_is_online(responses: RequestsMock) -> None:

    """
    Test that is_online will succeed when sending a GET request to the provided host returns success response.
    """

    timeout: int = 5

    get_mock: BaseResponse = responses.get(
        github_api_ratelimit_url,
        status = 200,
    )

    result: bool = is_online(host = github_api_ratelimit_url, timeout = timeout)

    assert result

    assert get_mock.call_count == 1
    assert get_mock.method == 'GET'
    assert get_mock.url == github_api_ratelimit_url
    assert get_mock.status == 200


@pytest.mark.parametrize('expected_error', [
    pytest.param(
        requests.ConnectionError('Connection Error'), id='ConnectionError'
    ),
    pytest.param(
        requests.Timeout('Timeout Error'), id='Timeout'
    )
])
def test_is_online_errors(responses: RequestsMock, expected_error: requests.ConnectionError | requests.Timeout):

    """ Test that is_online will return False when an expected error is caught. """

    get_mock: BaseResponse = responses.get(
        github_api_ratelimit_url,
        body=expected_error
    )

    result = is_online(host = github_api_ratelimit_url)

    assert result == False

    assert get_mock.call_count == 1
    assert get_mock.body == expected_error


@pytest.mark.parametrize(
    'url, is_gitlab_api', [
        *[pytest.param(api, True, id = api) for api in GITLAB_API],
        pytest.param(GITHUB_API, False, id = GITHUB_API)
    ]
)
def test_is_gitlab_instance(url: str, is_gitlab_api: bool) -> None:

    """
    Test that a given GitLab API URL is detected successfully.
    """

    result: bool = is_gitlab_instance(url)

    assert result == is_gitlab_api


def test_download_awacy_gamelist(responses: RequestsMock, fs: FakeFilesystem, mocker: MockerFixture, awacy_game_list: FakeFileWrapper) -> None:

    """
    Test that the AreWeAntiCheatYet game list JSON can be downloaded and written
    to the expected location successfully.
    """

    is_online_mock = mocker.patch('pupgui2.util.is_online')
    is_online_mock.return_value = True

    get_mock_body = awacy_game_list.read()
    get_mock: BaseResponse = responses.get(
        AWACY_GAME_LIST_URL,
        body=get_mock_body
    )

    fs.create_dir(TEMP_DIR)

    download_awacy_gamelist()

    # ensure the thread to write the gamelist to the file has finished
    for thread in threading.enumerate():
        if thread.name == '_download_awacy_gamelist':
            thread.join()

    file_content: str = ''
    with open(LOCAL_AWACY_GAME_LIST, 'r') as awacy_file:
        file_content = awacy_file.read()

    assert os.path.exists(LOCAL_AWACY_GAME_LIST)
    assert file_content == get_mock.body
    assert is_online_mock.call_count == 1


def test_download_awacy_gamelist_offline(mocker: MockerFixture) -> None:

    is_online_mock = mocker.patch('pupgui2.util.is_online')
    is_online_mock.return_value = False

    download_awacy_gamelist()

    assert not os.path.exists(LOCAL_AWACY_GAME_LIST)

    assert is_online_mock.call_count == 1
    assert is_online_mock.return_value == False


@pytest.mark.parametrize(
    'compat_tool_name, ctobjs, expected', [
        pytest.param(
            'GE-Proton9-27',
            [
                { 'name': 'Luxtorpeda' },
                { 'name': 'GE-Proton8-16' },
                { 'name': 'GE-Proton9-27' },
                { 'name': 'Proton-GE-5-2' },
                { 'name': 'Proton-tkg.10.6.a34b12f' }
            ],
            True,
            id = 'GE-Proton9-27 should be found'
        ),
        pytest.param(
            'Wine-tkg',
            [
                { 'name': 'Luxtorpeda' },
                { 'name': 'GE-Proton8-16' },
                { 'name': 'GE-Proton9-27' },
                { 'name': 'Proton-GE-5-2' },
                { 'name': 'Proton-tkg.10.6.a34b12f' }
            ],
            False,
            id = 'Wine-tkg should not be found'
        ),
        pytest.param(
            'GE-Proton9-2',
            [
                { 'name': 'Luxtorpeda' },
                { 'name': 'GE-Proton8-16' },
                { 'name': 'GE-Proton9-27' },
                { 'name': 'Proton-GE-5-2' },
                { 'name': 'Proton-tkg.10.6.a34b12f' }
            ],
            False,
            id = 'GE-Proton9-2 should not be found'
        ),
        
    ]
)
def test_compat_tool_available(compat_tool_name: str, ctobjs: list[dict[str, str]], expected: bool) -> None:

    """
    Given a list of dictionaries containing compatibility tools,
    When the name of the compatibility tool is in the list of dictionaries,
    Then it should return whether the given compatibility tool name is in the list of dictionaries
    """

    result: bool = compat_tool_available(compat_tool_name, ctobjs)

    assert result == expected


@pytest.mark.parametrize(
    'unsorted, expected', [
        pytest.param(
            ['GE-Proton9-27', 'Luxtorpeda', 'Proton-6.3-GE-1', 'GE-Proton8-32', 'Boxtron'],
            ['Boxtron', 'Luxtorpeda', 'Proton-6.3-GE-1', 'GE-Proton8-32', 'GE-Proton9-27'],
            id = 'Mixed compatibility tools'
        ),
        pytest.param(
            ['Proton-6.21-GE-2', 'Proton-6.21-GE-1'],
            ['Proton-6.21-GE-1', 'Proton-6.21-GE-2'],
            id = 'Same Proton version'
        ),
        pytest.param(
            ['Proton-6.1-GE-2', 'Proton-5.11-GE-1'],
            ['Proton-5.11-GE-1', 'Proton-6.1-GE-2'],
            id = 'Different Proton versions with the same sort key'
        ),
    ]
)
def test_sort_compatibility_tool_names(unsorted: list[str], expected: list[str]) -> None:

    """
    Given a list of compatibility tool names,
    When the names are sorted,
    Then every name should be kept, sorted by Proton version
    """

    assert sort_compatibility_tool_names(unsorted) == expected
    assert sort_compatibility_tool_names(unsorted, reverse=True) == expected[::-1]


@pytest.mark.parametrize(
    'combobox_values, value, expected_index', [
        pytest.param(['a', 'b', 'c', 'd', 'e'], 'c', 2, id = 'Simple list'),
        pytest.param(['Steam', 'Lutris',' Heroic'], 'Lutris', 1, id = 'List of Launcher Names'),
        pytest.param(['GE-Proton', 'Proton-tkg', 'SteamTinkerLaunch'], 'SteamTinkerLaunch', 2, id = 'List of Compatibility Tool names'),
    ]
)
def test_get_combobox_index_by_value(combobox_values: list[str], value: str, expected_index: int) -> None:

    app = QApplication()

    combobox: QComboBox = QComboBox()

    combobox.addItems(combobox_values)

    result: int = get_combobox_index_by_value(combobox, value)

    assert combobox_values[result] == value
    assert result == expected_index

    QApplication.shutdown(app)


def test_create_compatibilitytools_folder(fs: FakeFilesystem, mocker: MockerFixture) -> None:

    """
    Given a list of launcher install locations and compatibility tool folders,
    When the parent directory for a given launcher's compatibility tool folder exists,
    Then it should create the compatibility tool directory for that launcher.
    """

    for loc in POSSIBLE_INSTALL_LOCATIONS:
        parent_dir = os.path.abspath(os.path.join(os.path.expanduser(loc['install_dir']), os.pardir))

        fs.makedirs(parent_dir, exist_ok = True)

    os_mkdir_spy = mocker.spy(os, 'mkdir')

    create_compatibilitytools_folder()

    assert os_mkdir_spy.call_count == len(POSSIBLE_INSTALL_LOCATIONS)
    assert all(os.path.isdir(os.path.expanduser(loc['install_dir'])) for loc in POSSIBLE_INSTALL_LOCATIONS)


def test_create_compatibilitytools_folder_no_parent_directory(fs: FakeFilesystem, mocker: MockerFixture) -> None:

    """
    Given a list of launcher install locations and compatibility tool folders,
    When the parent directroy for a given launcher's compatibility tool folder does not exist,
    Then it should not create the compatibility tool directory for that launcher.
    """

    os_mkdir_spy = mocker.spy(os, 'mkdir')

    create_compatibilitytools_folder()

    assert os_mkdir_spy.call_count == 0
    assert all(not os.path.isdir(os.path.expanduser(loc['install_dir'])) for loc in POSSIBLE_INSTALL_LOCATIONS)


STEAM_SNAP_INSTALL_LOCATIONS: list[dict[str, str]] = [
    install_loc for install_loc in POSSIBLE_INSTALL_LOCATIONS if install_loc.get('type') == 'snap'
]
CLASSIC_STEAM_SNAP_INSTALL_DIR: str = os.path.expanduser('~/snap/steam/common/.steam/root/compatibilitytools.d/')
HIDDEN_STEAM_SNAP_INSTALL_DIR: str = os.path.expanduser('~/.snap/data/steam/common/.local/share/Steam/compatibilitytools.d/')


def _steam_snap_location(install_dir: str) -> dict[str, str]:

    """
    Return the Steam Snap install location whose install_dir matches the given path.
    """

    expanded_install_dir: str = os.path.expanduser(install_dir)
    for install_loc in STEAM_SNAP_INSTALL_LOCATIONS:
        if os.path.expanduser(install_loc['install_dir']) == expanded_install_dir:
            return install_loc

    raise AssertionError(f'No Steam Snap install location found for {install_dir}')


def _create_steam_vdf_files(fs: FakeFilesystem, vdf_dir: str) -> None:

    """
    Create the config.vdf and libraryfolders.vdf files that mark a Steam installation as valid.
    """

    vdf_dir = os.path.expanduser(vdf_dir)
    fs.create_file(os.path.join(vdf_dir, 'config.vdf'), create_missing_dirs = True)
    fs.create_file(os.path.join(vdf_dir, 'libraryfolders.vdf'), create_missing_dirs = True)


def _steam_snap_available_dirs() -> list[str]:

    """
    Return available install directories that belong to a Steam Snap location.
    """

    steam_snap_dirs: set[str] = { os.path.expanduser(install_loc['install_dir']) for install_loc in STEAM_SNAP_INSTALL_LOCATIONS }
    return [ install_dir for install_dir in available_install_directories() if install_dir in steam_snap_dirs ]


def test_steam_snap_install_locations_include_hidden_directory() -> None:

    """
    Given the known Steam Snap install locations,
    When reading POSSIBLE_INSTALL_LOCATIONS,
    Then both the classic ~/snap/steam path and the hidden ~/.snap/data/steam path should be present.
    """

    classic_loc: dict[str, str] = _steam_snap_location(CLASSIC_STEAM_SNAP_INSTALL_DIR)
    hidden_loc: dict[str, str] = _steam_snap_location(HIDDEN_STEAM_SNAP_INSTALL_DIR)

    assert classic_loc['display_name'] == 'Steam Snap'
    assert classic_loc['launcher'] == 'steam'
    assert classic_loc['type'] == 'snap'
    assert classic_loc['icon'] == 'steam'
    assert os.path.expanduser(classic_loc['vdf_dir']) == os.path.expanduser('~/snap/steam/common/.steam/root/config')

    assert hidden_loc['display_name'] == 'Steam Snap'
    assert hidden_loc['launcher'] == 'steam'
    assert hidden_loc['type'] == 'snap'
    assert hidden_loc['icon'] == 'steam'
    assert os.path.expanduser(hidden_loc['vdf_dir']) == os.path.expanduser('~/.snap/data/steam/common/.local/share/Steam/config')


@pytest.mark.parametrize(
    'install_dir', [
        pytest.param(CLASSIC_STEAM_SNAP_INSTALL_DIR, id = 'Classic ~/snap/steam'),
        pytest.param(HIDDEN_STEAM_SNAP_INSTALL_DIR, id = 'Hidden ~/.snap/data/steam'),
    ]
)
def test_is_valid_launcher_installation_steam_snap(fs: FakeFilesystem, install_dir: str) -> None:

    """
    Given a Steam Snap install location,
    When config.vdf and libraryfolders.vdf exist in that Snap layout,
    Then the installation should be treated as valid and listed as available.
    """

    install_loc: dict[str, str] = _steam_snap_location(install_dir)
    _create_steam_vdf_files(fs, install_loc['vdf_dir'])
    fs.makedirs(os.path.expanduser(install_loc['install_dir']), exist_ok = True)

    assert is_valid_launcher_installation(install_loc)
    assert os.path.expanduser(install_loc['install_dir']) in available_install_directories()
    assert _steam_snap_available_dirs() == [ os.path.expanduser(install_loc['install_dir']) ]


@pytest.mark.parametrize(
    'install_dir', [
        pytest.param(CLASSIC_STEAM_SNAP_INSTALL_DIR, id = 'Classic leftover ~/snap/steam'),
        pytest.param(HIDDEN_STEAM_SNAP_INSTALL_DIR, id = 'Hidden leftover ~/.snap/data/steam'),
    ]
)
def test_is_valid_launcher_installation_steam_snap_leftover_directory(fs: FakeFilesystem, install_dir: str) -> None:

    """
    Given a leftover Steam Snap directory without config.vdf and libraryfolders.vdf,
    When checking whether the launcher installation is valid,
    Then the empty leftover path should be rejected and omitted from available install directories.
    """

    install_loc: dict[str, str] = _steam_snap_location(install_dir)
    fs.makedirs(os.path.expanduser(install_loc['install_dir']), exist_ok = True)

    assert not is_valid_launcher_installation(install_loc)
    assert os.path.expanduser(install_loc['install_dir']) not in available_install_directories()
    assert _steam_snap_available_dirs() == []


def test_available_install_directories_steam_snap_only_hidden_valid(fs: FakeFilesystem) -> None:

    """
    Given a leftover classic Steam Snap directory and a valid hidden Steam Snap installation,
    When listing available install directories,
    Then only the hidden ~/.snap/data/steam path should be included.
    """

    classic_loc: dict[str, str] = _steam_snap_location(CLASSIC_STEAM_SNAP_INSTALL_DIR)
    hidden_loc: dict[str, str] = _steam_snap_location(HIDDEN_STEAM_SNAP_INSTALL_DIR)

    fs.makedirs(os.path.expanduser(classic_loc['install_dir']), exist_ok = True)
    _create_steam_vdf_files(fs, hidden_loc['vdf_dir'])
    fs.makedirs(os.path.expanduser(hidden_loc['install_dir']), exist_ok = True)

    assert not is_valid_launcher_installation(classic_loc)
    assert is_valid_launcher_installation(hidden_loc)
    assert _steam_snap_available_dirs() == [ HIDDEN_STEAM_SNAP_INSTALL_DIR ]


def test_available_install_directories_steam_snap_only_classic_valid(fs: FakeFilesystem) -> None:

    """
    Given a valid classic Steam Snap installation and a leftover hidden Steam Snap directory,
    When listing available install directories,
    Then only the classic ~/snap/steam path should be included.
    """

    classic_loc: dict[str, str] = _steam_snap_location(CLASSIC_STEAM_SNAP_INSTALL_DIR)
    hidden_loc: dict[str, str] = _steam_snap_location(HIDDEN_STEAM_SNAP_INSTALL_DIR)

    _create_steam_vdf_files(fs, classic_loc['vdf_dir'])
    fs.makedirs(os.path.expanduser(classic_loc['install_dir']), exist_ok = True)
    fs.makedirs(os.path.expanduser(hidden_loc['install_dir']), exist_ok = True)

    assert is_valid_launcher_installation(classic_loc)
    assert not is_valid_launcher_installation(hidden_loc)
    assert _steam_snap_available_dirs() == [ CLASSIC_STEAM_SNAP_INSTALL_DIR ]


def test_available_install_directories_steam_snap_symlink_no_duplicates(fs: FakeFilesystem) -> None:

    """
    Given a valid hidden Steam Snap installation whose classic ~/snap/steam path is a symlink to ~/.snap/data/steam,
    When listing available install directories,
    Then the same Steam Snap target should appear only once.
    """

    classic_loc: dict[str, str] = _steam_snap_location(CLASSIC_STEAM_SNAP_INSTALL_DIR)
    hidden_loc: dict[str, str] = _steam_snap_location(HIDDEN_STEAM_SNAP_INSTALL_DIR)

    hidden_steam_root: str = os.path.expanduser('~/.snap/data/steam/common/.local/share/Steam')
    hidden_steam_compat_dir: str = os.path.join(hidden_steam_root, 'compatibilitytools.d')
    _create_steam_vdf_files(fs, hidden_loc['vdf_dir'])
    fs.makedirs(hidden_steam_compat_dir, exist_ok = True)

    # Hidden Snap stores Steam data in .local/share/Steam; classic Snap looks through .steam/root
    fs.makedirs(os.path.expanduser('~/.snap/data/steam/common/.steam'), exist_ok = True)
    fs.create_symlink(os.path.expanduser('~/.snap/data/steam/common/.steam/root'), hidden_steam_root)

    fs.makedirs(os.path.expanduser('~/snap'), exist_ok = True)
    fs.create_symlink(os.path.expanduser('~/snap/steam'), os.path.expanduser('~/.snap/data/steam'))

    classic_install_dir: str = os.path.expanduser(classic_loc['install_dir'])
    hidden_install_dir: str = os.path.expanduser(hidden_loc['install_dir'])

    assert is_valid_launcher_installation(classic_loc)
    assert is_valid_launcher_installation(hidden_loc)
    assert os.path.realpath(classic_install_dir) == os.path.realpath(hidden_install_dir)

    steam_snap_dirs: list[str] = _steam_snap_available_dirs()
    assert len(steam_snap_dirs) == 1
    assert steam_snap_dirs[0] in (classic_install_dir, hidden_install_dir)


@pytest.mark.parametrize(
    'install_loc', [
        pytest.param(install_loc, id = f'{install_loc["display_name"]} ({install_loc["install_dir"]})') for install_loc in POSSIBLE_INSTALL_LOCATIONS
    ]
)
def test_get_install_location_from_directory_name(install_loc: dict[str, str]) -> None:

    """
    Given an install location string path,
    When the path corresponds to a known `install_dir from `POSSIBLE_INSTALL_LOCATIONS`,
    Then it should return the dictionary from `POSSIBLE_INSTALL_LOCATION`.
    """

    result: dict[str, str] = get_install_location_from_directory_name(install_loc['install_dir'])

    assert result == install_loc


def test_get_install_location_from_directory_name_custom_install_location(mocker: MockerFixture) -> None:

    """
    Given an install location string path,
    When the path corresponds to a custom install location written out to the config file,
    And given the custom install location has a valid launcher associated with it,
    Then it should return the custom install location dictionary.
    """

    path: str = f'${HOME_DIR}/.local/share/custom_Steam'

    config_custom_install_location_mock = mocker.patch('pupgui2.util.config_custom_install_location')
    config_custom_install_location_mock.return_value = { 'install_dir': path, 'display_name': '', 'launcher': 'steam' }

    result: dict[str, str] = get_install_location_from_directory_name(path)

    assert result == config_custom_install_location_mock.return_value


def test_get_install_location_from_directory_name_custom_install_location_no_launcher(mocker: MockerFixture) -> None:

    """
    Given an install location string path,
    When the path corresponds to a custom install location written out to the config file,
    And given the custom install location does not have a valid launcher associated with it,
    Then it should return the default invalid path dictionary.
    """

    path: str = f'${HOME_DIR}/.local/share/custom_Steam'

    config_custom_install_location_mock = mocker.patch('pupgui2.util.config_custom_install_location')
    config_custom_install_location_mock.return_value = { 'install_dir': path, 'display_name': '' }

    unknown_install_location_dict = {'install_dir': path, 'display_name': 'unknown', 'launcher': ''}

    result: dict[str, str] = get_install_location_from_directory_name(path)

    assert config_custom_install_location_mock.call_count == 1
    assert result == unknown_install_location_dict


def test_get_install_location_from_directory_name_unknown() -> None:

    """
    Given an install location string path,
    When the path does not correspond to a known `install_dir` from `POSSIBLE_INSTALL_LOCATIONS` or a custom install location,
    Then it should return the default invalid path dictionary.
    """

    path: str = f'/this/is/not/a/real/path'
    unknown_install_location_dict = {'install_dir': path, 'display_name': 'unknown', 'launcher': ''}
    
    result: dict[str, str] = get_install_location_from_directory_name(path)

    assert result == unknown_install_location_dict


@pytest.mark.parametrize(
    'option, value, section, config_file', [
        pytest.param(
            'theme',
            'dark',
            'pupgui2',
            CONFIG_FILE,

            id = f'Writing "theme = \"dark\" into the "pupgui2" section of {CONFIG_FILE}'
        ),
        pytest.param(
            'foo',
            "",
            'foobar',
            CONFIG_FILE,

            id = f'Writing "" (empty string) into the "foobar" section of ${CONFIG_FILE}'
        ),

        pytest.param(
            'theme',
            'dark',
            'pupgui2',
            '/tmp/config.ini',

            id = f'Writing "theme = \"dark\" into the "pupgui2" section of /tmp/config.ini'
        ),
        pytest.param(
            'foo',
            "",
            'foobar',
            '/tmp/another-config.ini',

            id = f'Writing "" (empty string) into the "foobar" /tmp/another-config.ini'
        ),
    ]
)
def test_read_update_config_value(fs: FakeFilesystem, mocker: MockerFixture, option: str, value: str, section: str, config_file: str) -> None:

    """
    Given a variable to store in a given section of a given config file,
    When attempting to write the value to the config file,
    Then it should update the config file with the expected result.
    """

    configparser_write_spy = mocker.spy(ConfigParser, 'write')

    config_file_exists_before_call = os.path.isfile(config_file)
    write_result = read_update_config_value(option, value, section, config_file)
    
    config_file_exists_after_call = os.path.isfile(config_file)
    read_result = read_update_config_value(option, None, section, config_file)

    assert write_result == read_result

    assert not config_file_exists_before_call
    assert config_file_exists_after_call

    assert configparser_write_spy.call_count == 1


@pytest.mark.parametrize(
    'config_contents, expected_error_parts', [
        pytest.param(None, [], id = 'Missing config file'),
        pytest.param('[pupgui]\ninstalldir = /tmp/\n\n[pupgui2]\ntheme = dark\n', [], id = 'Valid config file'),
        pytest.param('[pupgui]\ngithub_api_token = a\ngithub_api_token = b\n', ["'github_api_token'", "'pupgui'", '/tmp/config.ini'], id = 'Duplicate option'),
        pytest.param('[pupgui2]\ntheme = dark\n[pupgui2]\n', ["'pupgui2'", '/tmp/config.ini'], id = 'Duplicate section'),
        pytest.param('theme = dark\n', ['no section headers'], id = 'Missing section header'),
    ]
)
def test_get_config_file_error(fs: FakeFilesystem, config_contents: str | None, expected_error_parts: list[str]) -> None:

    """
    Given a config file that is missing, valid, or that ConfigParser can't parse,
    When checking it for errors,
    Then it should return '' for a missing or valid file, and otherwise the error naming what is wrong.
    """

    config_file = '/tmp/config.ini'
    if config_contents is not None:
        fs.create_file(config_file, contents=config_contents)

    result = get_config_file_error(config_file)

    if expected_error_parts:
        assert all(part in result for part in expected_error_parts)
    else:
        assert result == ''


@pytest.mark.parametrize(
    'option, value, section, expected_error_message', [
        pytest.param(
            None,
            "foo",
            "foo",
            "option keys must be strings",

            id = '"option" is None'
        ),

        pytest.param(
            "foo",
            "foo",
            None,
            "section names must be strings",

            id = '"section" is None'
        ),

        pytest.param(
            "foo",
            10,
            "foo",
            "option values must be strings",

            id = '"value" is int'
        )
    ]
)
def test_read_update_config_type_error(fs: FakeFilesystem, option: str | None, value: str | None, section: str | None, expected_error_message: str) -> None:

    """
    Given a variable to store in a given section of a given config file,
    When the option, section key, or config file are None,
    Or when the option value we attempt to write is not a string and is not None,
    Then it should throw a TypeError.
    """

    with pytest.raises(TypeError, match=f'{expected_error_message}'):
        result = read_update_config_value(option, value, section)


@pytest.mark.parametrize(
    'theme', [
        pytest.param(theme, id = str(theme).capitalize()) for theme in APP_THEMES if theme is not None
    ] 
)
def test_config_theme(fs: FakeFilesystem, mocker: MockerFixture, theme: str) -> None:

    """
    Given a theme string,
    When attempting to update the theme in the config file,
    Then it should write out the new theme to the config file.
    """

    configparser_write_spy = mocker.spy(ConfigParser, 'write')

    theme_write_value = config_theme(theme)
    theme_read_value: str = str(config_theme())

    assert theme_read_value == theme_write_value
    assert theme_read_value == theme
    assert theme_write_value == theme

    assert configparser_write_spy.call_count == 1


def test_config_window_geometry(fs: FakeFilesystem) -> None:

    """
    Given the size, position and maximized state of a window,
    When writing it to the config file and reading it back,
    Then it should return the same values with their types,
    And other windows and a missing config file should give an empty dict.
    """

    assert config_window_geometry('main') == {}

    geometry: dict[str, int | bool] = {'posx': 120, 'posy': -40, 'width': 900, 'height': 640, 'maximized': True}
    write_result = config_window_geometry('main', geometry)
    read_result = config_window_geometry('main')

    assert write_result == geometry
    assert read_result == geometry
    assert isinstance(read_result['maximized'], bool)

    assert config_window_geometry('gamelist') == {}


def test_config_window_geometry_skips_invalid_values(fs: FakeFilesystem) -> None:

    """
    Given a config file where a window option was edited by hand to an invalid value,
    When reading the window geometry,
    Then it should leave out that option and return the valid ones.
    """

    fs.create_file(CONFIG_FILE, contents='[window_main]\nwidth = wide\nheight = 640\nmaximized = maybe\n')

    assert config_window_geometry('main') == {'height': 640}


@pytest.mark.parametrize(
    'name', [
        pytest.param('yad', id = 'Yad should be found'),
        pytest.param(' git', id = 'Git should be found (spacing on left)'),
        pytest.param('pgrep ', id = 'pgrep should be found (spacing on right)'),
        pytest.param(' unzip ', id = 'unzip should be found (spacing on left and right)'),
    ]
)
def test_host_which(name: str, mocker: MockerFixture) -> None:

    """
    Given the name of an executable on PATH,
    When the executable is found,
    Then it should return the stripped string name of the path to the executable.
    """

    completed_process_args = ['which', name]
    subprocess_run_completed_process = CompletedProcess(
        args = completed_process_args,
        returncode = 0,
        stdout = name
    )

    subprocess_run_mock = mocker.patch('subprocess.run')
    subprocess_run_mock.return_value = subprocess_run_completed_process

    result: str | None = host_which(name)

    assert result == name.strip()
    assert type(result) == str

    subprocess_run_mock.assert_called_once_with(completed_process_args, universal_newlines=True, stdout=subprocess.PIPE)


def test_host_which_not_found(mocker: MockerFixture) -> None:

    """
    Given the name of an executable on PATH,
    When the executable is not found (empty string returned),
    Then it should return None.
    """

    name: str = 'xrandr'

    completed_process_args = ['which', name]
    subprocess_run_completed_process = CompletedProcess(
        args = completed_process_args,
        returncode = 0,
        stdout = ''
    )

    subprocess_run_mock = mocker.patch('subprocess.run')
    subprocess_run_mock.return_value = subprocess_run_completed_process

    result: str | None = host_which(name)

    assert result == None

    subprocess_run_mock.assert_called_once_with(completed_process_args, universal_newlines=True, stdout=subprocess.PIPE)


@pytest.mark.parametrize(
    'url', [
        pytest.param(PROTONUPQT_GITHUB_URL, id = 'Regular URL'),
        pytest.param('', id = 'Blank URL'),
    ]
)
def test_open_webbrowser_thread(mocker: MockerFixture, url: str) -> None:

    """
    Given a string URL,
    When the URL is opened,
    Then it should spawn a thread to open the given URL
    """

    webbrowser_open_mock = mocker.patch('webbrowser.open')

    open_webbrowser_thread(url)

    for thread in threading.enumerate():
        if thread.name == '_webbrowser_open':
            thread.join()

    webbrowser_open_mock.assert_called_once_with(url)


def test_open_webbrowser_thread_failure(mocker: MockerFixture) -> None:

    """
    Given a string URL,
    When the URL cannot be opened due to a failure,
    Then the URL will not be opened,
    And an error message should be printed.
    """

    url = PROTONUPQT_GITHUB_URL
    expected_error_message = f'Could not open webbrowser url {url}'

    webbrowser_open_mock = mocker.patch('webbrowser.open')

    threading_mock = mocker.patch('threading.Thread.start')
    threading_mock.side_effect = RuntimeError

    print_mock = mocker.spy(builtins, 'print')

    open_webbrowser_thread(url)

    threading_mock.assert_called_once()

    assert webbrowser_open_mock.call_count == 0

    print_mock.assert_called_once_with(expected_error_message)


def _create_test_tar(tar_path: str) -> None:

    """
    Create a tar.gz archive at tar_path containing a tool directory with read-only files (mode 444/555),
    similar to the file modes shipped in GE-Proton archives.
    """

    with tarfile.open(tar_path, 'w:gz') as tf:
        for name, content, mode in [
            ('tool/readonly.txt', b'new content', 0o444),
            ('tool/executable.sh', b'#!/bin/sh\n', 0o555),
        ]:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            info.mode = mode
            tf.addfile(info, io.BytesIO(content))


def _create_test_zip(zip_path: str) -> None:

    """
    Create a zip archive at zip_path containing a tool directory.
    """

    with zipfile.ZipFile(zip_path, 'w') as zf:
        zf.writestr('tool/readonly.txt', b'new content')
        zf.writestr('tool/executable.sh', b'#!/bin/sh\n')


def test_remove_existing_archive_entries(fs: FakeFilesystem) -> None:

    """
    Test that remove_existing_archive_entries removes existing top-level archive entries,
    handles './' prefixed names, and skips '.', '..' and '' entries.
    """

    extract_path = '/tmp/compatibilitytools.d'
    fs.create_dir(extract_path)
    fs.create_file(os.path.join(extract_path, 'tool/readonly.txt'), contents=b'old')
    fs.create_file(os.path.join(extract_path, 'other/stuff.txt'), contents=b'old')
    fs.create_file(os.path.join(extract_path, 'keep/file.txt'), contents=b'old')

    remove_existing_archive_entries(['tool/readonly.txt', './other/stuff.txt', '.', '..', ''], extract_path)

    assert not os.path.exists(os.path.join(extract_path, 'tool'))
    assert not os.path.exists(os.path.join(extract_path, 'other'))
    assert os.path.exists(os.path.join(extract_path, 'keep'))


def test_extract_tar_overwrites_readonly_files(fs: FakeFilesystem) -> None:

    """
    Test that extract_tar can re-extract an archive over a previous installation
    whose files were created read-only (mode 444/555).
    """

    tar_path = '/tmp/test_tool.tar.gz'
    extract_path = '/tmp/compatibilitytools.d'
    fs.create_dir(extract_path)

    _create_test_tar(tar_path)

    assert extract_tar(tar_path, extract_path, mode='gz') is True
    assert os.path.isfile(os.path.join(extract_path, 'tool/readonly.txt'))

    assert extract_tar(tar_path, extract_path, mode='gz') is True
    with open(os.path.join(extract_path, 'tool/readonly.txt'), 'rb') as f:
        assert f.read() == b'new content'


def test_extract_zip_overwrites_existing_files(fs: FakeFilesystem) -> None:

    """
    Test that extract_zip can re-extract an archive over existing files.
    """

    zip_path = '/tmp/test_tool.zip'
    extract_path = '/tmp/compatibilitytools.d'
    fs.create_dir(extract_path)

    _create_test_zip(zip_path)

    assert extract_zip(zip_path, extract_path) is True
    assert os.path.isfile(os.path.join(extract_path, 'tool/readonly.txt'))

    assert extract_zip(zip_path, extract_path) is True
    with open(os.path.join(extract_path, 'tool/readonly.txt'), 'rb') as f:
        assert f.read() == b'new content'
