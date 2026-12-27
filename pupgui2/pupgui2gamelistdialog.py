import os
import pkgutil
import subprocess

from typing import Callable
from datetime import datetime
from contextlib import contextmanager

from PySide6.QtCore import QObject, Signal, Slot, QDataStream, QByteArray, Qt
from PySide6.QtGui import QPixmap, QBrush, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import QLabel, QComboBox, QPushButton, QTableWidgetItem, QMessageBox
from PySide6.QtUiTools import QUiLoader

from pupgui2.constants import PROTONDB_COLORS, STEAM_APP_PAGE_URL, AWACY_WEB_URL, PROTONDB_APP_PAGE_URL, LUTRIS_WEB_URL, IS_FLATPAK
from pupgui2.datastructures import AWACYStatus, SteamApp, SteamDeckCompatEnum, LutrisGame, HeroicGame, EpicGame
from pupgui2.lutrisutil import get_lutris_game_list, is_lutris_game_using_runner
from pupgui2.pupgui2shortcutdialog import PupguiShortcutDialog
from pupgui2.steamutil import steam_update_ctools, get_steam_game_list
from pupgui2.steamutil import is_steam_running, get_steam_ctool_list
from pupgui2.steamutil import get_protondb_status
from pupgui2.heroicutil import get_heroic_game_list, get_heroic_ctool_list, is_heroic_launcher, heroic_update_ctool
from pupgui2.epicutil import get_epic_game_list, is_epic_launcher, get_epic_dir_from_install_dir
from pupgui2.util import list_installed_ctools, sort_compatibility_tool_names, open_webbrowser_thread
from pupgui2.util import get_install_location_from_directory_name, get_random_game_name, config_gamelist_sort


class PupguiGameListDialog(QObject):

    game_property_changed = Signal(bool)
    protondb_status_fetched = Signal(SteamApp)

    def __init__(self, install_dir, parent=None):
        super(PupguiGameListDialog, self).__init__(parent)
        self.install_dir = install_dir
        self.parent = parent
        self.queued_changes = {}
        self.games: list[SteamApp | LutrisGame | HeroicGame | EpicGame] = []
        self.protondb_items: dict[SteamApp, QTableWidgetItem] = {}  # ProtonDB cell of each game in the current list

        self.install_loc = get_install_location_from_directory_name(install_dir)
        self.launcher = self.install_loc.get('launcher', '')
        self.should_show_steam_warning = (is_steam_running() or IS_FLATPAK) and self.launcher == 'steam'

        self.load_ui()
        self.setup_ui()
        self.ui.show()        

    def load_ui(self):
        data = pkgutil.get_data(__name__, 'resources/ui/pupgui2_gamelistdialog.ui')
        ui_file = QDataStream(QByteArray(data))
        self.ui = QUiLoader().load(ui_file.device())

    def setup_ui(self):
        # Preserve the launcher's original row order so the clearable header
        # can restore it without refetching game data or replacing cell widgets.
        table = self.ui.tableGames
        header = table.horizontalHeader()
        self._original_order_column = table.columnCount()
        header.setSortIndicator(-1, Qt.AscendingOrder)
        table.setColumnCount(self._original_order_column + 1)
        table.setColumnHidden(self._original_order_column, True)
        header.setSortIndicatorClearable(True)

        with self.gamelist_sorting_suspended():
            if self.launcher == 'steam':
                self.setup_steam_list_ui()
            elif self.launcher == 'lutris':
                self.setup_lutris_list_ui()
            elif is_heroic_launcher(self.launcher):
                self.setup_heroic_list_ui()
            elif is_epic_launcher(self.launcher):
                self.setup_epic_list_ui()

        # The same column index can mean different things for different launchers.
        sorting = config_gamelist_sort(self.launcher) if self.launcher else None
        if sorting is not None:
            column, order = sorting
            if self.is_gamelist_sort_column(column):
                header.setSortIndicator(column, Qt.AscendingOrder if order == 0 else Qt.DescendingOrder)
        header.sortIndicatorChanged.connect(self.gamelist_sort_changed)

        self.ui.btnShortcutEditor.setVisible(self.launcher == 'steam')

        self.ui.btnSearch.setVisible(False)
        self.ui.searchBox.setVisible(False)  # Hide searchbox by default

        self.set_apply_btn_text()
        launcher_name = self.launcher.capitalize()
        if is_heroic_launcher(self.launcher):
            launcher_name = 'Heroic'
        elif is_epic_launcher(self.launcher):
            launcher_name = 'Epic Games'
        self.ui.setWindowTitle(self.tr('Game List for {LAUNCHER}').format(LAUNCHER=launcher_name))

        self.ui.lblSteamRunningWarning.setVisible(self.should_show_steam_warning)  # Only show warning if Steam is running, and make it grey if we're running in Flatpak
        self.ui.tableGames.horizontalHeaderItem(0).setToolTip(self.tr('Installed games: {NO_INSTALLED}').format(NO_INSTALLED=str(len(self.games))))

        self.ui.tableGames.itemDoubleClicked.connect(self.item_doubleclick_action)
        self.ui.btnApply.clicked.connect(self.btn_apply_clicked)
        self.ui.btnSearch.clicked.connect(self.btn_search_clicked)
        self.ui.btnRefreshGames.clicked.connect(self.btn_refresh_games_clicked)
        self.ui.btnShortcutEditor.clicked.connect(self.btn_shortcut_editor_clicked)
        self.ui.searchBox.textChanged.connect(self.search_gamelist_games)

        # Hide Search button and disable shortcut if no games
        if len(self.games) > 0:
            self.ui.btnSearch.setVisible(True)
            QShortcut(QKeySequence.Find, self.ui).activated.connect(self.btn_search_clicked)

    def setup_steam_list_ui(self):
        self.ui.tableGames.setHorizontalHeaderLabels([self.tr('Game'), self.tr('Compatibility Tool'), self.tr('Deck Compatibility'), self.tr('Anticheat'), 'ProtonDB'])
        self.ui.tableGames.horizontalHeaderItem(3).setToolTip('https://areweanticheatyet.com')
        self.ui.lblSteamRunningWarning.setStyleSheet('QLabel { color: grey; }' if IS_FLATPAK else self.ui.lblSteamRunningWarning.styleSheet())

        self.update_game_list_steam()
        self.protondb_status_fetched.connect(self.update_protondb_status)

        self.ui.tableGames.setColumnWidth(0, 300)
        self.ui.tableGames.setColumnWidth(3, 70)
        self.ui.tableGames.setColumnWidth(4, 70)
    
    def setup_lutris_list_ui(self):
        self.ui.tableGames.setHorizontalHeaderLabels([self.tr('Game'), self.tr('Runner'), self.tr('Install Location'), self.tr('Installed Date'), ''])
        self.update_game_list_lutris()

        self.ui.tableGames.setColumnWidth(0, 300)
        self.ui.tableGames.setColumnWidth(1, 70)
        self.ui.tableGames.setColumnWidth(2, 280)
        self.ui.tableGames.setColumnWidth(3, 30)
        self.ui.tableGames.setColumnHidden(4, True)

    def setup_heroic_list_ui(self):
        self.ui.tableGames.setHorizontalHeaderLabels([self.tr('Game'), self.tr('Compatibility Tool'), self.tr('Install Location'), self.tr('Runner'), ''])
        self.update_game_list_heroic()

        self.ui.tableGames.setColumnWidth(0, 270)
        self.ui.tableGames.setColumnWidth(1, 170)
        self.ui.tableGames.setColumnWidth(2, 250)
        self.ui.tableGames.setColumnWidth(3, 40)
        self.ui.tableGames.setColumnHidden(4, True)

    def setup_epic_list_ui(self):
        self.ui.tableGames.setHorizontalHeaderLabels([self.tr('Game'), self.tr('Compatibility Tool'), self.tr('Install Location'), self.tr('Platform'), ''])
        self.update_game_list_epic()

        self.ui.tableGames.setColumnWidth(0, 270)
        self.ui.tableGames.setColumnWidth(1, 170)
        self.ui.tableGames.setColumnWidth(2, 250)
        self.ui.tableGames.setColumnWidth(3, 70)
        self.ui.tableGames.setColumnHidden(4, True)

    def update_game_list_steam(self, cached=True):
        """ update the game list for the Steam launcher """
        self.games: list[SteamApp] = get_steam_game_list(steam_config_folder=self.install_loc.get('vdf_dir'), cached=cached)
        ctools = [c if c != 'SteamTinkerLaunch' else 'Proton-stl' for c in sort_compatibility_tool_names(list_installed_ctools(self.install_dir, without_version=True), reverse=True)]
        ctools.extend(t.ctool_name for t in get_steam_ctool_list(steam_config_folder=self.install_loc.get('vdf_dir'), cached=True))

        self.ui.tableGames.setRowCount(len(self.games))
        self.protondb_items = {}

        game_id_table_lables = []
        for i, game in enumerate(self.games):
            game_item = QTableWidgetItem(game.game_name)
            game_item.setData(Qt.UserRole, f'{STEAM_APP_PAGE_URL}{game.app_id}')  # e.g. https://store.steampowered.com/app/620
            game_item.setToolTip(f'{game.game_name} ({game.app_id})')

            self.ui.tableGames.setItem(i, 0, game_item)

            # Compat Tool combobox
            combo = QComboBox()
            combo.addItems(['-'] + ctools)
            if game.compat_tool not in ctools:
                combo.addItem(game.compat_tool)

            combo.setCurrentText('-' if game.compat_tool is None else game.compat_tool)

            compat_item = QTableWidgetItem()
            compat_item.setData(Qt.DisplayRole, combo.currentText())
            combo.currentTextChanged.connect(lambda text, game=game, item=compat_item: self.queue_ctool_change_steam(text, game, item))

            self.ui.tableGames.setItem(i, 1, compat_item)
            self.ui.tableGames.setCellWidget(i, 1, combo)

            # ProtonDB status
            btn_fetch_protondb = QPushButton(self.tr('click'))
            btn_fetch_protondb.clicked.connect(lambda checked=False, game=game: get_protondb_status(game, self.protondb_status_fetched))

            pdb_item = QTableWidgetItem()
            self.protondb_items[game] = pdb_item
            self.ui.tableGames.setItem(i, 4, pdb_item)
            self.ui.tableGames.setCellWidget(i, 4, btn_fetch_protondb)

            # Steam Deck compatibility 
            lbltxt = self.get_steamdeck_compatibility(game)

            lbltxt_item = QTableWidgetItem(lbltxt)
            lbltxt_item.setToolTip(lbltxt_item.text())

            self.ui.tableGames.setItem(i, 2, lbltxt_item)

            # AWACY status
            lblicon = QLabel()
            p = QPixmap()
            awacy_tooltip, awacy_icon = self.get_steamapp_awacystatus(game)
            p.loadFromData(pkgutil.get_data(__name__, os.path.join('resources/img', awacy_icon)))
            lblicon.setToolTip(awacy_tooltip)
            lblicon.setPixmap(p)
            lblicon.setAlignment(Qt.AlignCenter)

            lblicon_item = QTableWidgetItem()
            lblicon_item.setData(Qt.DisplayRole, game.awacy_status.value)
            lblicon_item.setTextAlignment(Qt.AlignCenter)

            search_str = ("" if game.awacy_status == AWACYStatus.UNKNOWN else game.game_name)
            lblicon_item.setData(Qt.UserRole, AWACY_WEB_URL.format(GAMENAME=search_str))

            self.ui.tableGames.setItem(i, 3, lblicon_item)
            self.ui.tableGames.setCellWidget(i, 3, lblicon)

            game_id_table_lables.append(game.app_id)

    def update_game_list_lutris(self):
        """ update the game list for the Lutris launcher """
        # Filter blank runners and Steam games, because we can't change any compat tool options for Steam games via Lutris
        # Steam games can be seen from the Steam games list, so no need to duplicate it here
        self.games: list[LutrisGame] = [game for game in get_lutris_game_list(self.install_loc) if self.is_valid_lutris_gameslist_game(game)]

        self.ui.tableGames.setRowCount(len(self.games))

        # Not sure if we can allow compat tool updating from here, as Lutris allows configuring more than just Wine version
        # It lets you set Wine/DXVK/vkd3d/etc independently, so for now the dialog just displays game information
        for i, game in enumerate(self.games):
            name_item = QTableWidgetItem(game.name)
            name_item.setToolTip(f'{game.name} ({game.slug})')
            if game.installer_slug:
                # Only games with an installer_slug will have a Lutris web URL - Could be an edge case that runners get removed/updated from lutris.net?
                name_item.setData(Qt.UserRole, f'{LUTRIS_WEB_URL}{game.slug}')

            runner_item = QTableWidgetItem(game.runner.capitalize())
            runner_item.setTextAlignment(Qt.AlignCenter)
            # Display wine runner information in tooltip
            if game.runner == 'wine':
                game_cfg = game.get_game_config()
                runnerinfo = game_cfg.get('wine', {})

                wine_ver = runnerinfo.get('version')
                dxvk_ver = runnerinfo.get('dxvk_version')
                vkd3d_ver = runnerinfo.get('vkd3d_version')

                tooltip = ''
                tooltip += f'Wine version: {wine_ver}' if wine_ver else ''
                tooltip += f'\nDXVK version: {dxvk_ver}' if dxvk_ver else ''
                tooltip += f'\nvkd3d version: {vkd3d_ver}' if vkd3d_ver else ''

                runner_item.setToolTip(tooltip)

            # Some games may be in Lutris but not have a valid install path, though the yml should *usually* have some path
            install_dir_text = game.install_dir
            install_dir_item = QTableWidgetItem(install_dir_text)
            self.set_item_data_directory(install_dir_item, install_dir_text)

            # Populate Install Date column if we have game.install_date
            # Otherwise set to some safe Unknown values
            if game.installed_at:
                install_date = datetime.fromtimestamp(int(game.installed_at)).isoformat().split('T')
                install_date_short = f'{install_date[0]}'
                install_date_tooltip = self.tr('Installed at {DATE} ({TIME})').format(DATE=install_date[0], TIME=install_date[1])
                install_date_data = int(game.installed_at)
            else:
                install_date = self.tr('Unknown')
                install_date_short = self.tr('Unknown')
                install_date_tooltip = self.tr('Install Date is Unknown')
                install_date_data = 0

            install_date_item = QTableWidgetItem(install_date_short)
            install_date_item.setData(Qt.UserRole, install_date_data)
            install_date_item.setToolTip(install_date_tooltip)
            install_date_item.setTextAlignment(Qt.AlignCenter)

            self.ui.tableGames.setItem(i, 0, name_item)
            self.ui.tableGames.setItem(i, 1, runner_item)
            self.ui.tableGames.setItem(i, 2, install_dir_item)
            self.ui.tableGames.setItem(i, 3, install_date_item)

    def update_game_list_heroic(self):
        heroic_dir = self.get_heroic_dir()
        self.games: list[HeroicGame] = list(filter(lambda heroic_game: (heroic_game.is_installed and len(heroic_game.runner) > 0 and not heroic_game.is_dlc), get_heroic_game_list(heroic_dir)))

        ctools_heroic = get_heroic_ctool_list(heroic_dir)

        self.ui.tableGames.setRowCount(len(self.games))

        for i, game in enumerate(self.games):
            title_item = QTableWidgetItem(game.title)
            if game.store_url:
                title_item.setData(Qt.UserRole, game.store_url)

            title_tooltip = game.title
            if game.executable:
                title_tooltip += f' ({game.executable})'
            title_item.setToolTip(title_tooltip)

            compat_item = QTableWidgetItem()
            # Wine games
            if game.platform.lower() == 'windows':
                compat_item_text = game.wine_info.get('name', '').strip() # Don't trim the proton runner
                compat_tool_bin_path = game.wine_info.get('bin', '')

                compat_tool_tooltip = self.tr('Name: {compat_item_text}').format(compat_item_text=compat_item_text)
                if compat_tool_bin_path:
                    compat_tool_tooltip += self.tr('\nPath: {compat_tool_bin_path}').format(compat_tool_bin_path=compat_tool_bin_path)

                    compat_tool_folder = os.path.join(compat_tool_bin_path.split(compat_item_text)[0], compat_item_text)  # wine_info name is always "<tool_type> - <tool_folder_name>", compat_text_item is always "<tool_folder_name>" if we have the path
                    compat_item.setData(Qt.UserRole, lambda path: os.system(f'xdg-open "{compat_tool_folder}"'))
                compat_tool_tooltip += self.tr('\nType: {wine_type}').format(wine_type=game.wine_info.get("type", "").capitalize()) if game.wine_info.get('type', '') else ''
                
                # Compatibility runner selection
                if game.runner in ('sideload', 'gog', 'legendary'): # limit proton selection until further testing
                    combo = QComboBox()
                    combo.addItems(ctools_heroic)
                    if compat_item_text and compat_item_text not in ctools_heroic:
                        combo.addItem(compat_item_text)  # keep the game's current tool selectable

                    combo.setCurrentText(compat_item_text if compat_item_text else '-')
                    combo.setToolTip(compat_tool_tooltip)
                    combo.currentTextChanged.connect(lambda text, game=game, item=compat_item, orig=combo.currentText(): self.queue_ctool_change_heroic(text, game, item, orig))

                    compat_item.setData(Qt.DisplayRole, combo.currentText())  # used for sorting
                    self.ui.tableGames.setCellWidget(i, 1, combo)                
            else:
                # Linux/Browser games
                compat_item_text = self.tr('Browser') if game.platform.lower() == 'browser' else self.tr('Native')
                compat_tool_tooltip = self.tr('Type: {PLATFORM}').format(PLATFORM=game.platform)
                
            compat_item.setText(compat_item_text)
            compat_item.setToolTip(compat_tool_tooltip)
            compat_item.setTextAlignment(Qt.AlignCenter)

            install_path_item = QTableWidgetItem(game.install_path)
            if game.platform.lower() == 'browser':
                # Browser game paths are browserUrl, so the path won't exist -- Ignore this and set the tooltip and xdg-open action to open the URL 
                self.set_item_data_directory(install_path_item, game.install_path, tooltip_exists=self.tr('Double-click to open in browser'), ignore_invalid_path=True)
            else:
                self.set_item_data_directory(install_path_item, game.install_path)
            
            runner_item = QTableWidgetItem(game.runner)
            runner_item.setTextAlignment(Qt.AlignCenter)

            self.ui.tableGames.setItem(i, 0, title_item)
            self.ui.tableGames.setItem(i, 1, compat_item)
            self.ui.tableGames.setItem(i, 2, install_path_item)
            self.ui.tableGames.setItem(i, 3, runner_item)

    def update_game_list_epic(self):
        epic_dir = get_epic_dir_from_install_dir(self.install_loc.get('install_dir'))
        self.games: list[EpicGame] = get_epic_game_list(epic_dir)

        self.ui.tableGames.setRowCount(len(self.games))

        for i, game in enumerate(self.games):
            title_item = QTableWidgetItem(game.title)
            title_item.setToolTip(f'{game.title} ({game.executable})' if game.executable else game.title)

            compat_item = QTableWidgetItem()
            if game.is_windows():
                compat_item_text = game.compat_tool or self.tr('Unknown')
                compat_tool_tooltip = self.tr('Proton runtime managed by the Epic Games Launcher')
                prefix_path = game.get_prefix_path()
                if os.path.isdir(prefix_path):
                    compat_tool_tooltip += self.tr('\nPrefix: {PREFIX}').format(PREFIX=prefix_path)
                    compat_item.setData(Qt.UserRole, lambda _, path=prefix_path: subprocess.Popen(['xdg-open', path]))
            else:
                compat_item_text = self.tr('Native')
                compat_tool_tooltip = self.tr('Type: {PLATFORM}').format(PLATFORM=game.platform)

            compat_item.setText(compat_item_text)
            compat_item.setToolTip(compat_tool_tooltip)
            compat_item.setTextAlignment(Qt.AlignCenter)

            install_path_item = QTableWidgetItem(game.install_path)
            self.set_item_data_directory(install_path_item, game.install_path)

            platform_item = QTableWidgetItem(game.platform)
            platform_item.setTextAlignment(Qt.AlignCenter)

            self.ui.tableGames.setItem(i, 0, title_item)
            self.ui.tableGames.setItem(i, 1, compat_item)
            self.ui.tableGames.setItem(i, 2, install_path_item)
            self.ui.tableGames.setItem(i, 3, platform_item)

    def set_apply_btn_text(self):
        """ Set text for Apply button to 'Close' if the games list is empty, if the current launcher is not set for queue support or if there are no queued changes."""

        has_queue_support = self.launcher == 'steam' or is_heroic_launcher(self.launcher) # Add support for a supported queue store here; self.launcher needs to be set
        txt = self.tr('Close') if len(self.games) <= 0 or not has_queue_support or len(self.queued_changes) <= 0 else self.tr('Apply')
        self.ui.btnApply.setText(txt)

    def btn_apply_clicked(self):
        if self.launcher == 'steam':
           self.update_queued_ctools_steam()
        elif is_heroic_launcher(self.launcher):
           self.update_queued_ctools_heroic()
        self.ui.close()

    def btn_refresh_games_clicked(self):
        self.queued_changes = {}
        with self.gamelist_sorting_suspended():
            if self.launcher == 'steam':
                self.update_game_list_steam(cached=False)
            elif self.launcher == 'lutris':
                self.update_game_list_lutris()
            elif is_heroic_launcher(self.launcher):
                self.update_game_list_heroic()
            elif is_epic_launcher(self.launcher):
                self.update_game_list_epic()
        self.set_apply_btn_text()  # queue was cleared, so send the button back to 'Close'
        # Refilling the table un-hides all rows, re-apply the active search (after sorting so rows are in their final place)
        self.search_gamelist_games(self.ui.searchBox.text() if self.ui.searchBox.isVisible() else '')
        self.update_tooltip()

    def update_tooltip(self):
        # If game is not found, fall back to tooltip defined in UI file
        if tooltip_game_name := get_random_game_name(self.games):
            self.ui.searchBox.setToolTip(self.tr('e.g. {GAME_NAME}').format(GAME_NAME=tooltip_game_name))

    def btn_search_clicked(self):
        self.ui.searchBox.setVisible(not self.ui.searchBox.isVisible())
        self.ui.btnSearch.setText(self.tr('Done') if self.ui.searchBox.isVisible() else self.tr('Search'))  # "Done" is not good text, try something else
        self.ui.lblSteamRunningWarning.setVisible(self.should_show_steam_warning and not self.ui.searchBox.isVisible())
        self.ui.searchBox.setFocus()

        self.search_gamelist_games(self.ui.searchBox.text() if self.ui.searchBox.isVisible() else '')

        self.update_tooltip()

    def btn_shortcut_editor_clicked(self):
        self.ui.close()
        PupguiShortcutDialog(self.install_loc.get('vdf_dir'), self.game_property_changed, self.ui)

    def is_gamelist_sort_column(self, column):
        return 0 <= column < self._original_order_column and not self.ui.tableGames.isColumnHidden(column)

    def gamelist_sort_changed(self, column, order):
        if column == -1:
            # QTableWidget has no natural unsort operation. Sort its model by
            # the hidden insertion index, leaving the header indicator cleared.
            self.ui.tableGames.model().sort(self._original_order_column, Qt.AscendingOrder)
            order = Qt.AscendingOrder
            self.search_gamelist_games(self.ui.searchBox.text() if self.ui.searchBox.isVisible() else '')
        elif not self.is_gamelist_sort_column(column):
            return
        if self.launcher:
            config_gamelist_sort(self.launcher, (column, 0 if order == Qt.AscendingOrder else 1))

    @contextmanager
    def gamelist_sorting_suspended(self):
        """ Disable Qt sorting of the gamelist and empty it while it is filled from scratch. Sorting is restored even if loading fails """
        gamelist = self.ui.tableGames

        # Sorting must be off while filling the table, otherwise setItem() re-sorts
        # and the row moves away from index i before the other columns are written
        is_sorted = gamelist.isSortingEnabled()
        gamelist.setSortingEnabled(False)
        gamelist.setRowCount(0)  # drop stale items from the previous load
        try:
            yield
        finally:
            # Store an integer sort key while sorting is still disabled.
            for row in range(gamelist.rowCount()):
                item = QTableWidgetItem()
                item.setData(Qt.DisplayRole, row)
                gamelist.setItem(row, self._original_order_column, item)
            gamelist.setSortingEnabled(is_sorted)  # Qt re-applies the sort currently shown in the header

    def search_gamelist_games(self, text):
        for row in range(self.ui.tableGames.rowCount()):
            should_hide: bool = not text.lower() in self.ui.tableGames.item(row, 0).text().lower()
            self.ui.tableGames.setRowHidden(row, should_hide)

    @Slot(SteamApp)
    def update_protondb_status(self, game: SteamApp):
        """ Slot is gets called when get_protondb_status finishes """
        if not game:
            print('Warning: update_protondb_status called with game=None')
            return
        pdb_tier = game.protondb_summary.get('tier', '?')

        # Game may be gone if the list was refreshed while fetching
        if (pdb_item := self.protondb_items.get(game)) is not None:
            # Use QTableWidgetItem to replace Button widget (remove it first, setting the data may re-sort the row)
            self.ui.tableGames.removeCellWidget(self.ui.tableGames.row(pdb_item), 4)
            pdb_item.setData(Qt.DisplayRole, pdb_tier)
            pdb_item.setData(Qt.UserRole, f'{PROTONDB_APP_PAGE_URL}{game.app_id}')  # e.g. https://www.protondb.com/app/412830
            pdb_item.setForeground(QBrush(QColor(PROTONDB_COLORS.get(pdb_tier))))
            pdb_item.setToolTip(self.tr('Confidence: {confidence}\nScore: {score}\nTrending: {trending}')
                .format(confidence=game.protondb_summary.get('confidence', '?'),
                        score=game.protondb_summary.get('score', '?'),
                        trending=game.protondb_summary.get('trendingTier', '?')))

            pdb_item.setSelected(False)

    def queue_ctool_change_steam(self, ctool_name: str, game: SteamApp, compat_item: QTableWidgetItem):
        """ add compatibility tool changes to queue (Steam) """
        ctool_name = None if ctool_name in {'-', ''} else ctool_name

        self.queued_changes[game] = ctool_name
        compat_item.setData(Qt.DisplayRole, ctool_name)
        self.set_apply_btn_text()

    def update_queued_ctools_steam(self):
        """ update the compatibility tools for all queued games (Steam) """
        if len(self.queued_changes) > 0:
            steam_update_ctools(self.queued_changes, steam_config_folder=self.install_loc.get('vdf_dir'))
            self.game_property_changed.emit(True)

    def get_heroic_dir(self) -> str:
        return os.path.join(os.path.expanduser(self.install_loc.get('install_dir')), '../..')

    def queue_ctool_change_heroic(self, ctool_name: str, game: HeroicGame, compat_item: QTableWidgetItem, original_ctool_name: str):
        """ add compatibility tool changes to queue (Heroic) """
        key = id(game) # create unique keys for each item
        if ctool_name == original_ctool_name: # original tool was selected and nothing changes         
            self.queued_changes.pop(key, None)
        else:
            self.queued_changes[key] = (game, ctool_name) # add current game to queue

        compat_item.setData(Qt.DisplayRole, ctool_name)
        self.set_apply_btn_text()

    def update_queued_ctools_heroic(self):
        """ update the compatibility tools for all queued games (Heroic) """
        heroic_dir = self.get_heroic_dir()
        failed_games = [game.title for game, ctool_name in self.queued_changes.values() if not heroic_update_ctool(game, ctool_name, heroic_dir)]

        if len(self.queued_changes) > 0:
            self.queued_changes = {}
            self.game_property_changed.emit(True)

        if failed_games:
            QMessageBox.warning(self.ui, self.tr('Error'), self.tr('Could not update the compatibility tool for the following games:\n{GAMES}').format(GAMES='\n'.join(failed_games)))

    def item_doubleclick_action(self, item):
        """ open link attached for QTableWidgetItem in browser """
        item_url = item.data(Qt.UserRole)
        if isinstance(item_url, str):
            open_webbrowser_thread(item_url)  # Str UserRole should always hold URL
        elif isinstance(item_url, Callable):
            item_url(item.text())

    def set_item_data_directory(self, item: QTableWidgetItem, path: str,
                                    tooltip_exists: str = 'Double click to browse...',
                                    tooltip_invalid: str = 'Install location does not exist!',
                                    ignore_invalid_path: bool = False):
        """ Set the Qt.UserRole data for a QTableWidgetItem to a lambda which uses xdg-open to open a given path, if it exists. """

        # (hacky way to) show default tooltips in parameters while allowing translation (make sure they match the default parameters)
        if tooltip_exists == 'Double click to browse...':
            tooltip_exists = self.tr('Double click to browse...')
        if tooltip_invalid == 'Install location does not exist!':
            tooltip_invalid = self.tr('Install location does not exist!')

        if os.path.isdir(path) or ignore_invalid_path:
            item.setToolTip(tooltip_exists)
            item.setData(Qt.UserRole, lambda path: os.system(f'xdg-open "{path}"'))
        else:
            item.setToolTip(tooltip_invalid)

    def get_steamapp_awacystatus(self, game: SteamApp) -> tuple[str, str]:
        """ Return translated status text and icon representing AreWeAntiCheatYet.com status for a Steam game """
        awacy_status: str = ''
        awacy_icon: str = ''

        if game.awacy_status == AWACYStatus.ASUPPORTED:
            awacy_status = self.tr('Support was explicitly enabled / works out of the box')
            awacy_icon = 'awacy_supported.png'
        elif game.awacy_status == AWACYStatus.PLANNED:
            awacy_status = self.tr('Game plans to support Proton/Wine')
            awacy_icon = 'awacy_planned.png'
        elif game.awacy_status == AWACYStatus.RUNNING:
            awacy_status = self.tr('No official statement but runs fine (may require tinkering)')
            awacy_icon = 'awacy_running.png'
        elif game.awacy_status == AWACYStatus.BROKEN:
            awacy_status = self.tr('Anti-Cheat stops game from running properly')
            awacy_icon = 'awacy_broken.png'
        elif game.awacy_status == AWACYStatus.DENIED:
            awacy_status = self.tr('Linux support was explicitly denied')
            awacy_icon = 'awacy_denied.png'
        else:
            awacy_status = self.tr('Anti-Cheat status unknown')
            awacy_icon = 'awacy_unknown.png'

        return awacy_status, awacy_icon

    def get_steamdeck_compatibility(self, game: SteamApp) -> str:
        """ Return translated Steam Deck compatibility rating text for a Steam game """
        deckc = game.get_deck_compat_category()
        deckt = game.get_deck_recommended_tool()

        if deckc == SteamDeckCompatEnum.UNKNOWN:
            return self.tr('Unknown')
        elif deckc == SteamDeckCompatEnum.UNSUPPORTED:
            return self.tr('Unsupported')
        elif deckc == SteamDeckCompatEnum.PLAYABLE:
            if deckt == '':
                return self.tr('Playable')
            elif deckt == 'native':
                return self.tr('Native (playable)')
            else:
                return self.tr('Playable using {compat_tool}').format(compat_tool=deckt)
        elif deckc == SteamDeckCompatEnum.VERIFIED:
            if deckt == '':
                return self.tr('Verified')
            elif deckt == 'native':
                return self.tr('Native (verified)')
            else:
                return self.tr('Verified for {compat_tool}').format(compat_tool=deckt)
        else:
            return ''

    def is_valid_lutris_gameslist_game(self, game: LutrisGame) -> bool:
        """
        Check if a LutrisGame should be displayed on the Games List based on some criteria.
        * Steam Games are excluded.
        * Games with no runner are excluded.
        * Games with no install_dir are excluded.

        Return Type: bool
        """

        # Lutris DB may store Steam games even if they are not installed
        #
        # This results in only the game.name being available, and many
        # other values like game.runner and game.install_dir being 'None'
        #
        # We can assume a game is not valid to display on the Games List
        # if the runner and install_dir are Falsey, and if 

        if not game.runner:
            return False

        if not game.install_dir:
            return False

        if is_lutris_game_using_runner(game, 'steam'):
            return False

        return True
