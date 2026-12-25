import json

from pathlib import Path

from PySide6.QtWidgets import QApplication

from pytest_mock import MockerFixture

from pupgui2.pupgui2gamelistdialog import PupguiGameListDialog


def test_heroic_game_list_runner(tmp_path: Path, mocker: MockerFixture) -> None:

    """
    Test that the Heroic Game List opens when a runner has no name, and that each runner opens its own folder.
    """

    existing_app = QApplication.instance()
    app = existing_app or QApplication([])

    # Amazon games have no runner combobox, so their runner can be double-clicked
    games = {
        'NoName': { 'bin': '/runners/GE-Proton10-3/proton', 'name': '', 'type': 'proton' },
        'Prefixed': { 'bin': '/runners/GE-Proton10-15/proton', 'name': 'Proton - GE-Proton10-15', 'type': 'proton' },
        'Wine': { 'bin': '/runners/wine-ge-8-26/bin/wine', 'name': 'wine-ge-8-26', 'type': 'wine' },
    }

    install_dir = tmp_path / 'tools' / 'proton'
    install_dir.mkdir(parents=True)
    (tmp_path / 'GamesConfig').mkdir()
    (tmp_path / 'store_cache').mkdir()
    for app_name, wine_version in games.items():
        (tmp_path / 'GamesConfig' / f'{app_name}.json').write_text(json.dumps({ app_name: { 'wineVersion': wine_version } }))
    (tmp_path / 'store_cache' / 'nile_library.json').write_text(json.dumps({ 'library': [
        { 'runner': 'nile', 'app_name': app_name, 'title': app_name, 'is_installed': True, 'install': { 'platform': 'Windows', 'install_path': '/games' } }
        for app_name in games
    ] }))

    mocker.patch('pupgui2.pupgui2gamelistdialog.get_install_location_from_directory_name', return_value={ 'launcher': 'heroicproton', 'install_dir': str(install_dir) })
    popen_mock = mocker.patch('pupgui2.pupgui2gamelistdialog.subprocess.Popen')

    dialog = PupguiGameListDialog(str(install_dir))

    try:
        table = dialog.ui.tableGames
        assert table.rowCount() == len(games)

        opened = {}
        for row in range(table.rowCount()):
            dialog.item_doubleclick_action(table.item(row, 1))
            opened[table.item(row, 0).text()] = popen_mock.call_args.args[0]

        assert opened == {
            'NoName': ['xdg-open', '/runners/GE-Proton10-3'],
            'Prefixed': ['xdg-open', '/runners/GE-Proton10-15'],
            'Wine': ['xdg-open', '/runners/wine-ge-8-26'],
        }
    finally:
        dialog.ui.close()
        if existing_app is None:
            QApplication.shutdown(app)
