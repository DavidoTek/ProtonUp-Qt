import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

from pupgui2.pupgui2ctinfodialog import PupguiCtInfoDialog
from pupgui2.util import get_installed_ctools


@pytest.fixture
def lutris_install(tmp_path):
    data_dir = tmp_path / 'data' / 'lutris'
    install_dir = data_dir / 'runners' / 'wine'
    install_dir.mkdir(parents=True)
    with sqlite3.connect(data_dir / 'pga.db') as db:
        db.execute('CREATE TABLE games (slug, name, runner, installer_slug, installed_at, directory)')

    def add_game(slug, wine_options, runner='wine'):
        games_dir = (config_dir if config_dir.is_dir() else data_dir) / 'games'
        games_dir.mkdir(parents=True, exist_ok=True)
        (games_dir / f'{slug}-123.yml').write_text(yaml.safe_dump({'wine': wine_options}))
        with sqlite3.connect(data_dir / 'pga.db') as db:
            db.execute('INSERT INTO games VALUES (?, ?, ?, ?, ?, ?)',
                       (slug, slug, runner, slug, 123, str(tmp_path / slug)))

    config_dir = tmp_path / 'config' / 'lutris'
    cache_dir = tmp_path / 'cache' / 'lutris'
    config_dir.mkdir(parents=True)
    install_loc = {'launcher': 'lutris', 'install_dir': str(install_dir),
                   'config_dir': str(config_dir), 'cache_dir': str(cache_dir)}
    return install_loc, data_dir, config_dir, cache_dir, add_game


def games_shown(install_loc, tool_dir, folder, displayname):
    (tool_dir / folder).mkdir(parents=True, exist_ok=True)
    ctool, = get_installed_ctools(str(tool_dir))
    ctool.displayname = displayname
    dialog = SimpleNamespace(install_loc=install_loc, ctool=ctool, ui=Mock(),
                             setup_game_list=Mock(), tr=str)
    PupguiCtInfoDialog.update_game_list_lutris(dialog)
    return [game.slug for game in dialog.games]


@pytest.mark.parametrize('runtime, folder, displayname', [
    ('dxvk', 'v2.3.1', 'dxvk v2.3.1'),
    ('dxvk', 'dxvk-2.3.1', 'dxvk-2.3.1'),
    ('vkd3d', 'v2.12', 'vkd3d v2.12'),
    ('vkd3d', 'vkd3d-proton-2.12', 'vkd3d-proton-2.12'),
])
def test_lutris_runtime_game_listing(lutris_install, runtime, folder, displayname):
    install_loc, data_dir, _, _, add_game = lutris_install
    version_key = f'{runtime}_version'
    add_game('using-runtime', {version_key: folder})
    add_game('disabled-lutris-key', {version_key: folder, runtime: False})
    add_game('disabled-enable-key', {version_key: folder, f'enable_{runtime}': False})
    add_game('different-version', {version_key: 'v9.9'})
    add_game('wine-name-collision', {'version': displayname})
    add_game('native-game', {version_key: folder}, runner='linux')

    assert games_shown(install_loc, data_dir / 'runtime' / runtime, folder, displayname) == ['using-runtime']


@pytest.mark.parametrize('runtime', ['dxvk', 'vkd3d'])
@pytest.mark.parametrize('use_data_dir', [False, True], ids=['legacy-config', 'data-config'])
def test_lutris_runtime_runner_defaults(lutris_install, runtime, use_data_dir):
    install_loc, data_dir, config_dir, _, add_game = lutris_install
    if use_data_dir:
        config_dir.rmdir()
        config_dir = data_dir
    (config_dir / 'runners').mkdir(parents=True, exist_ok=True)
    (config_dir / 'runners' / 'wine.yml').write_text(yaml.safe_dump({
        'wine': {runtime: False, f'{runtime}_version': 'v2.12'},
    }))
    add_game('use-default-version', {f'enable_{runtime}': True})
    add_game('inherit-disabled', {})
    add_game('override-version', {runtime: True, f'{runtime}_version': 'v9.9'})

    assert games_shown(install_loc, data_dir / 'runtime' / runtime, 'v2.12', f'{runtime} v2.12') == ['use-default-version']


@pytest.mark.parametrize('runtime', ['dxvk', 'vkd3d'])
def test_lutris_runtime_cached_default(lutris_install, runtime):
    install_loc, data_dir, _, cache_dir, add_game = lutris_install
    cache_dir.mkdir(parents=True)
    (cache_dir / 'versions.json').write_text(json.dumps({'runtimes': {runtime: {'version': 'v2.12'}}}))
    add_game('use-cached-default', {runtime: True})
    add_game('disabled', {runtime: False})
    add_game('override-default', {f'{runtime}_version': 'v2.11'})

    assert games_shown(install_loc, data_dir / 'runtime' / runtime, 'v2.12', f'{runtime} v2.12') == ['use-cached-default']


def test_lutris_wine_game_listing(lutris_install):
    install_loc, data_dir, _, _, add_game = lutris_install
    add_game('using-wine', {'version': 'dxvk-custom-wine'})
    add_game('runtime-only', {'dxvk_version': 'dxvk-custom-wine'})
    add_game('native-game', {'version': 'dxvk-custom-wine'}, runner='linux')

    assert games_shown(install_loc, data_dir / 'runners' / 'wine',
                       'dxvk-custom-wine', 'dxvk-custom-wine') == ['using-wine']
