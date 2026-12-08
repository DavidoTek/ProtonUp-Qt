# pupgui2 compatibility tools module
# TinkerGame
# Copyright (C) 2026 DavidoTek, partially based on AUNaseef's protonup

import os
import shutil
import subprocess
import requests

from PySide6.QtCore import QObject, QCoreApplication, Signal, Property
from PySide6.QtWidgets import QMessageBox

from pupgui2 import constants
from pupgui2.datastructures import HardwarePlatform
from pupgui2.networkutil import download_file
from pupgui2.util import build_headers_with_authorization, create_missing_dependencies_message, detect_platform
from pupgui2.util import extract_tar, fetch_project_releases, ghapi_rlcheck, remove_if_exists, write_tool_version


CT_NAME = 'TinkerGame'
CT_LAUNCHERS = ['steam', 'native-only']
CT_DESCRIPTION = {'en': QCoreApplication.instance().translate('ctmod_tinkergame', '''
Linux wrapper tool for use with the Steam client which allows for easy graphical configuration of game tools for Proton and native Linux games. TinkerGame is the maintained successor of SteamTinkerLaunch.
<br/><br/>
On <b>Steam Deck</b>, TinkerGame installs itself to ~/tg, downloads its own dependencies and keeps itself up to date. Elsewhere, <b>ensure you have the following dependencies installed</b>:
<ul>
  <li>bash</li>
  <li>git</li>
  <li>jq</li>
  <li>tar</li>
  <li>unzip</li>
  <li>wget</li>
  <li>xprop</li>
  <li>xrandr</li>
  <li>xwininfo</li>
  <li>xxd</li>
  <li>Yad >= <b>v7.2</b></li>
</ul>
For native Linux games, use the <tt>tinkergame</tt> script in the TinkerGame compatibility tool folder as launch option: <tt>/path/to/TinkerGame/tinkergame %command%</tt>.
<br/><br/>
More information is available on the TinkerGame Installation wiki page.''')}


class CtInstaller(QObject):

    BUFFER_SIZE = 65536
    CT_URL = 'https://api.github.com/repos/360900/tinkergame/releases'
    CT_BRANCHES_URL = 'https://api.github.com/repos/360900/tinkergame/branches'
    CT_GH_URL = 'https://github.com/360900/tinkergame'
    CT_INFO_URL = CT_GH_URL + '/releases/tag/'
    CT_DEPS = ['bash', 'git', 'jq', 'tar', 'unzip', 'wget', 'xprop', 'xrandr', 'xwininfo', 'xxd', 'yad']

    p_download_progress_percent = 0
    download_progress_percent = Signal(int)
    message_box_message = Signal((str, str, QMessageBox.Icon))

    def __init__(self, main_window = None, allow_git=False):
        super(CtInstaller, self).__init__()
        self.p_download_canceled = False
        self.allow_git = allow_git

        self.rs = requests.Session()
        rs_headers = build_headers_with_authorization({}, main_window.web_access_tokens, 'github')
        self.rs.headers.update(rs_headers)

    def get_download_canceled(self):
        return self.p_download_canceled

    def set_download_canceled(self, val):
        self.p_download_canceled = val

    download_canceled = Property(bool, get_download_canceled, set_download_canceled)

    def __set_download_progress_percent(self, value : int):
        if self.p_download_progress_percent == value:
            return
        self.p_download_progress_percent = value
        self.download_progress_percent.emit(value)

    def __download(self, url: str, destination: str) -> bool:
        """
        Download files from url to destination
        Return Type: bool
        """

        try:
            return download_file(
                url=url,
                destination=destination,
                progress_callback=self.__set_download_progress_percent,
                download_cancelled=self.download_canceled,
                buffer_size=self.BUFFER_SIZE,
                stream=True
            )
        except Exception as e:
            print(f'Failed to download tool {CT_NAME} - Reason: {e}')

            self.message_box_message.emit(
                self.tr('Download Error!'),
                self.tr('Failed to download tool \'{CT_NAME}\'!\n\nReason: {EXCEPTION}').format(CT_NAME=CT_NAME, EXCEPTION=e),
                QMessageBox.Icon.Warning
            )
            return False

    def is_system_compatible(self) -> bool:
        """
        Are the system requirements met?
        Return Type: bool
        """

        # TinkerGame installs its own dependencies on Steam Deck
        if detect_platform() == HardwarePlatform.STEAM_DECK:
            return True

        msg, success = create_missing_dependencies_message(CT_NAME, self.CT_DEPS)
        if not success:
            self.message_box_message.emit(self.tr('Missing dependencies!'), msg, QMessageBox.Warning)

        return True  # TinkerGame can download Yad itself, so install anyway

    def fetch_releases(self, count=100, page=1):
        """
        List available releases or, for TinkerGame-git, branches
        Return Type: str[]
        """

        if not self.allow_git:
            return fetch_project_releases(self.CT_URL, self.rs, count=count, page=page)
        if page > 1:
            return []

        branches = ghapi_rlcheck(self.rs.get(self.CT_BRANCHES_URL).json())
        if not isinstance(branches, list):
            return []
        names = [branch['name'] for branch in branches]
        if 'main' in names:
            names.insert(0, names.pop(names.index('main')))  # Force main branch to top of list
        return names

    def get_tool(self, version, install_dir, temp_dir):
        """
        Download and install the compatibility tool
        Return Type: bool
        """

        ref = 'heads' if self.allow_git else 'tags'
        archive = os.path.join(temp_dir, f'tinkergame-{version.replace("/", "-")}.tar.gz')
        if not self.__download(url=f'{self.CT_GH_URL}/archive/refs/{ref}/{version}.tar.gz', destination=archive):
            return False

        extract_dir = os.path.join(temp_dir, 'tinkergame')
        remove_if_exists(extract_dir)
        os.makedirs(extract_dir)
        if not extract_tar(archive, extract_dir, mode='gz') or len(os.listdir(extract_dir)) != 1:
            self.__set_download_progress_percent(-1)
            return False
        source_dir = os.path.join(extract_dir, os.listdir(extract_dir)[0])
        entry = os.path.join(source_dir, 'tinkergame')
        if not os.path.isfile(entry):
            print(f'{CT_NAME} archive has no tinkergame script')
            remove_if_exists(extract_dir)
            self.__set_download_progress_percent(-1)
            return False
        os.chmod(entry, 0o755)

        self.__set_download_progress_percent(99)
        if detect_platform() == HardwarePlatform.STEAM_DECK:
            # TinkerGame's own Steam Deck setup installs to ~/tg, fetches dependencies and registers it
            proc_prefix = ['flatpak-spawn', '--host', f'--directory={source_dir}'] if constants.IS_FLATPAK else []
            ok = subprocess.run(proc_prefix + [entry], cwd=source_dir).returncode == 0
        else:
            ok = self.__install_runtime(source_dir, os.path.join(install_dir, CT_NAME), version)

        remove_if_exists(extract_dir)
        self.__set_download_progress_percent(100 if ok else -1)
        return ok

    def __install_runtime(self, source_dir: str, tool_dir: str, version: str) -> bool:
        """
        Install the TinkerGame runtime as a self-contained compatibility tool
        Return Type: bool
        """

        if os.path.islink(tool_dir):
            os.remove(tool_dir)
        remove_if_exists(tool_dir)
        shutil.move(source_dir, tool_dir)

        # Same registration as 'tinkergame compat add', with the script in place instead of a symlink
        with open(os.path.join(tool_dir, 'compatibilitytool.vdf'), 'w') as f:
            f.write('"compatibilitytools"\n{\n  "compat_tools"\n  {\n    "Proton-tg"\n    {\n      "install_path" "."\n      "display_name" "TinkerGame"\n      "from_oslist" "windows"\n      "to_oslist" "linux"\n    }\n  }\n}\n')
        with open(os.path.join(tool_dir, 'toolmanifest.vdf'), 'w') as f:
            f.write('"manifest"\n{\n  "commandline" "/tinkergame run"\n  "commandline_waitforexitandrun" "/tinkergame waitforexitandrun"\n}\n')

        # TinkerGame reads VERSION.txt to leave updating to ProtonUp-Qt
        write_tool_version(tool_dir, version)
        return True

    def get_info_url(self, version):
        """
        Get link with info about version (eg. GitHub release page)
        Return Type: str
        """

        return self.CT_GH_URL if self.allow_git else self.CT_INFO_URL + version
