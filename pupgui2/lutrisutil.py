import json
import os
import sqlite3

import yaml

from pupgui2.datastructures import BasicCompatTool, LutrisGame


LUTRIS_PGA_GAMELIST_QUERY = 'SELECT slug, name, runner, installer_slug, installed_at, directory FROM games'

def get_lutris_game_list(install_loc) -> list[LutrisGame]:
    """
    Returns a list of installed games in Lutris
    Return Type: list[LutrisGame]
    """
    install_dir = os.path.expanduser(install_loc.get('install_dir'))
    lutris_data_dir = os.path.join(install_dir, os.pardir, os.pardir)
    pga_db_file = os.path.join(lutris_data_dir, 'pga.db')
    lgs = []
    try:
        con = sqlite3.connect(pga_db_file)
        cur = con.cursor()
        cur.execute(LUTRIS_PGA_GAMELIST_QUERY)
        res = cur.fetchall()
        for g in res:
            lg = LutrisGame()
            lg.install_loc = install_loc
            lg.slug = g[0]
            lg.name = g[1]
            lg.runner = g[2]
            lg.installer_slug = g[3]
            lg.installed_at = g[4]

            # Lutris database file will only store some fields for games installed via an installer and not if it was manually added
            # If a game doesn't have an install dir (e.g. it was manually added to Lutris), try to use the following for the install dir:
            # - Working directory (may not be specified)
            # - Executable: may not be accurate as the exe could be heavily nested, but a good fallback)
            lutris_install_dir = g[5]
            if not lutris_install_dir:
                lg_config = lg.get_game_config()
                lg_game_config = lg_config.get('game', {})

                working_dir = lg_game_config.get('working_dir')
                exe_dir = lg_game_config.get('exe')

                lutris_install_dir = working_dir or (os.path.dirname(str(exe_dir)) if exe_dir else None)

                # If a LutrisGame config has an 'appid' in its 'game' section in its yml, assume runner is Steam
                if lg_game_config.get('appid', None) is not None:
                    lg.runner = 'steam'

            lg.install_dir = os.path.abspath(lutris_install_dir) if lutris_install_dir else ''
            lgs.append(lg)
    except Exception as e:
        print('Error: Could not get lutris game list:', e)
    return lgs


def is_lutris_game_using_runner(game: LutrisGame, runner: str) -> bool:

    """ Determine if a LutrisGame is using a given runner. """

    is_runner_name_valid = game.runner is not None and len(game.runner) > 0
    is_using_runner = game.runner == runner

    return is_runner_name_valid and is_using_runner


def is_lutris_game_using_wine(game: LutrisGame, wine_version: str = '') -> bool:

    """ Determine if a LutrisGame is using a given wine_version string. """

    is_using_wine = is_lutris_game_using_runner(game, 'wine')

    # Only check wine_version if it is passed
    if len(wine_version) > 0:
        is_using_wine_version = game.get_game_config().get('wine', {}).get('version', '') == wine_version
    else:
        is_using_wine_version = True

    return is_using_wine and is_using_wine_version


def _get_lutris_wine_options(config) -> dict:
    options = config.get('wine') if isinstance(config, dict) else None
    return options if isinstance(options, dict) else {}


def _get_lutris_runner_wine_options(install_loc, data_dir: str) -> dict:
    config_dir = os.path.expanduser(install_loc.get('config_dir', ''))
    if not os.path.isdir(config_dir):
        config_dir = data_dir

    try:
        with open(os.path.join(config_dir, 'runners', 'wine.yml'), encoding='utf-8') as f:
            return _get_lutris_wine_options(yaml.safe_load(f))
    except (OSError, yaml.YAMLError):
        return {}


def _get_lutris_cached_runtime_version(install_loc, runtime: str) -> str:
    cache_dir = install_loc.get('cache_dir') or os.path.join(os.getenv('XDG_CACHE_HOME') or '~/.cache', 'lutris')
    try:
        with open(os.path.join(os.path.expanduser(cache_dir), 'versions.json'), encoding='utf-8') as f:
            return json.load(f)['runtimes'][runtime]['version']
    except (OSError, ValueError, KeyError, TypeError):
        return ''


def get_lutris_games_using_ctool(install_loc, ctool: BasicCompatTool) -> list[LutrisGame]:
    """ Find the games using the selected Wine runner or graphics runtime. """
    games = get_lutris_game_list(install_loc)
    install_dir = os.path.expanduser(install_loc.get('install_dir'))
    data_dir = os.path.abspath(os.path.join(install_dir, '../..'))
    tool_dir = os.path.abspath(os.path.expanduser(ctool.get_install_dir()))
    runtime = os.path.basename(tool_dir)
    if runtime not in ('dxvk', 'vkd3d') or os.path.dirname(tool_dir) != os.path.join(data_dir, 'runtime'):
        return [game for game in games if is_lutris_game_using_wine(game, ctool.displayname)]

    folder = ctool.get_install_folder()
    if not folder or folder == 'manual':
        return []

    runner_options = _get_lutris_runner_wine_options(install_loc, data_dir)
    enable_key = f'enable_{runtime}'
    version_key = f'{runtime}_version'
    runner_enabled = runner_options.get(runtime, runner_options.get(enable_key, True))
    cached_version = _get_lutris_cached_runtime_version(install_loc, runtime)
    runner_version = runner_options.get(version_key)

    matches = []
    for game in games:
        if not is_lutris_game_using_runner(game, 'wine'):
            continue
        try:
            game_options = _get_lutris_wine_options(game.get_game_config())
        except (OSError, yaml.YAMLError):
            continue

        enabled = game_options.get(runtime, game_options.get(enable_key, runner_enabled))
        # Lutris resolves the version as a directory name. Display names can include an added prefix.
        version = game_options.get(version_key, runner_version) or cached_version
        if enabled and str(version) == folder:
            matches.append(game)
    return matches


def get_lutris_game_count_for_ctool(list_game: list[LutrisGame], ct_folder: str) -> int:

    """ Determine the number of Lutris games using a steam compatibility tool"""

    # Tools without an install folder (e.g. Steam anti-cheat runtimes) can't be used by Lutris
    # An empty wine_version would also make is_lutris_game_using_wine match every wine game
    if not ct_folder:
        return 0

    count = 0
    for l in list_game:
        try:
            if l.install_dir and is_lutris_game_using_wine(l, ct_folder):
                count += 1
        except Exception as e:
            print(f'Error: Could not read Lutris game config for {l.name}:', e)
    return count
