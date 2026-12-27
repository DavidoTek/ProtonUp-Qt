from types import SimpleNamespace

import pytest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QTableWidgetItem

from pupgui2.pupgui2gamelistdialog import PupguiGameListDialog
from pupgui2.util import read_update_config_value


GAMES = [('Zulu', 'Tool A'), ('Alpha', 'Tool Z'), ('Middle', 'Tool M')]


@pytest.fixture
def dialog_factory(mocker, tmp_path):
    """Load the real dialog offscreen, without reading installed games or touching a real config."""
    existing_app = QApplication.instance()
    app = existing_app or QApplication([])
    config_file = str(tmp_path / 'config.ini')
    dialogs = []

    def config_for_test(launcher, sorting=None):
        from pupgui2.util import config_gamelist_sort
        return config_gamelist_sort(launcher, sorting, config_file=config_file)

    mocker.patch('pupgui2.pupgui2gamelistdialog.config_gamelist_sort', side_effect=config_for_test)
    mocker.patch('pupgui2.pupgui2gamelistdialog.is_steam_running', return_value=False)
    mocker.patch('pupgui2.pupgui2gamelistdialog.get_random_game_name', return_value=None)

    def fill_games(dialog, cached=True):
        dialog.games = [SimpleNamespace(game_name=name) for name, _ in GAMES]
        table = dialog.ui.tableGames
        table.setRowCount(len(GAMES))
        for row, (name, tool) in enumerate(GAMES):
            table.setItem(row, 0, QTableWidgetItem(name))
            table.setItem(row, 1, QTableWidgetItem(tool))
            combo = QComboBox()
            combo.addItems([tool, f'{tool} alt'])
            table.setCellWidget(row, 1, combo)

    mocker.patch.object(PupguiGameListDialog, 'update_game_list_steam', new=fill_games)
    mocker.patch.object(PupguiGameListDialog, 'update_game_list_lutris', new=fill_games)

    def make(launcher='steam'):
        mocker.patch('pupgui2.pupgui2gamelistdialog.get_install_location_from_directory_name',
                     return_value={'launcher': launcher, 'install_dir': '/unused'})
        dialog = PupguiGameListDialog('/unused')
        dialogs.append(dialog)
        app.processEvents()
        return dialog

    try:
        yield make, config_file
    finally:
        for dialog in dialogs:
            dialog.ui.close()
        app.processEvents()
        if existing_app is None:
            QApplication.shutdown(app)


def game_names(dialog):
    table = dialog.ui.tableGames
    return [table.item(row, 0).text() for row in range(table.rowCount())]


def test_gamelist_remembers_sort_order_after_reopening(dialog_factory):
    make, _ = dialog_factory
    dialog = make()
    table = dialog.ui.tableGames
    table.horizontalHeader().setSortIndicator(1, Qt.DescendingOrder)
    assert game_names(dialog) == ['Alpha', 'Middle', 'Zulu']
    dialog.ui.close()

    reopened = make()
    assert reopened.ui.tableGames.horizontalHeader().sortIndicatorSection() == 1
    assert reopened.ui.tableGames.horizontalHeader().sortIndicatorOrder() == Qt.DescendingOrder
    assert game_names(reopened) == ['Alpha', 'Middle', 'Zulu']


def test_gamelist_initial_and_reset_order(dialog_factory):
    make, config_file = dialog_factory
    dialog = make()
    table = dialog.ui.tableGames
    header = table.horizontalHeader()
    original_names = ['Zulu', 'Alpha', 'Middle']
    assert game_names(dialog) == original_names
    assert header.sortIndicatorSection() == -1
    assert read_update_config_value('steam', section='gamelist_sort', config_file=config_file) is None

    header.setSortIndicator(1, Qt.AscendingOrder)
    assert game_names(dialog) == ['Zulu', 'Middle', 'Alpha']
    # A compatibility choice already queued for a game must survive clearing the sort.
    dialog.queued_changes['Zulu'] = 'Tool A alt'
    combo = table.cellWidget(0, 1)
    combo.setCurrentIndex(1)

    # Qt's clearable header cycles ascending -> descending -> default.
    position = QPoint(header.sectionViewportPosition(1) + header.sectionSize(1) // 2, header.height() // 2)
    QTest.mouseClick(header.viewport(), Qt.LeftButton, pos=position)
    assert header.sortIndicatorOrder() == Qt.DescendingOrder
    QTest.mouseClick(header.viewport(), Qt.LeftButton, pos=position)

    assert header.sortIndicatorSection() == -1
    assert game_names(dialog) == original_names
    assert table.cellWidget(0, 1) is combo
    assert combo.currentText() == 'Tool A alt'
    assert dialog.queued_changes == {'Zulu': 'Tool A alt'}
    dialog.ui.close()

    reopened = make()
    assert reopened.ui.tableGames.horizontalHeader().sortIndicatorSection() == -1
    assert game_names(reopened) == original_names


def test_gamelist_remembers_sort_per_launcher_and_refresh(dialog_factory):
    make, _ = dialog_factory
    steam = make()
    steam.ui.tableGames.horizontalHeader().setSortIndicator(1, Qt.DescendingOrder)
    steam.ui.close()

    lutris = make('lutris')
    assert lutris.ui.tableGames.horizontalHeader().sortIndicatorSection() == -1
    assert game_names(lutris) == ['Zulu', 'Alpha', 'Middle']
    lutris.ui.tableGames.horizontalHeader().setSortIndicator(0, Qt.AscendingOrder)
    lutris.ui.close()

    steam = make()
    steam.btn_refresh_games_clicked()
    assert game_names(steam) == ['Alpha', 'Middle', 'Zulu']
    assert steam.ui.tableGames.horizontalHeader().sortIndicatorSection() == 1
    steam.ui.close()

    lutris = make('lutris')
    assert lutris.ui.tableGames.horizontalHeader().sortIndicatorSection() == 0
    assert game_names(lutris) == ['Alpha', 'Middle', 'Zulu']


@pytest.mark.parametrize('stored', ['garbage', '0,9', '-2,0', '5,0', '99,1', '4,0'])
def test_gamelist_ignores_invalid_or_hidden_sort_column(dialog_factory, stored):
    make, config_file = dialog_factory
    read_update_config_value('lutris', stored, section='gamelist_sort', config_file=config_file)
    dialog = make('lutris')
    assert dialog.ui.tableGames.horizontalHeader().sortIndicatorSection() == -1
    assert game_names(dialog) == ['Zulu', 'Alpha', 'Middle']



def test_gamelist_reset_reapplies_search(dialog_factory):
    make, _ = dialog_factory
    dialog = make()
    table = dialog.ui.tableGames
    header = table.horizontalHeader()
    dialog.ui.searchBox.setVisible(True)
    dialog.ui.searchBox.setText('alpha')
    header.setSortIndicator(1, Qt.DescendingOrder)
    header.setSortIndicator(-1, Qt.AscendingOrder)
    assert game_names(dialog) == ['Zulu', 'Alpha', 'Middle']
    assert [table.item(row, 0).text() for row in range(table.rowCount()) if not table.isRowHidden(row)] == ['Alpha']


def test_gamelist_sort_preserves_other_preferences(tmp_path):
    from pupgui2.util import config_gamelist_sort

    config_file = str(tmp_path / 'config.ini')
    read_update_config_value('theme', 'dark', config_file=config_file)
    assert config_gamelist_sort('steam', config_file=config_file) is None
    assert config_gamelist_sort('steam', (1, 1), config_file=config_file) == (1, 1)
    assert config_gamelist_sort('lutris', (0, 0), config_file=config_file) == (0, 0)
    assert config_gamelist_sort('steam', (-1, 0), config_file=config_file) == (-1, 0)
    assert config_gamelist_sort('lutris', config_file=config_file) == (0, 0)
    assert read_update_config_value('theme', config_file=config_file) == 'dark'
