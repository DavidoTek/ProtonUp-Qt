# pupgui2 compatibility tools module
# TinkerGame-git
# Copyright (C) 2026 DavidoTek, partially based on AUNaseef's protonup

from PySide6.QtCore import QCoreApplication

from pupgui2.resources.ctmods.ctmod_tinkergame import CtInstaller as tgCtInstaller, CT_DESCRIPTION as TG_CT_DESCRIPTION


CT_NAME = 'TinkerGame-git'
CT_LAUNCHERS = ['steam', 'advmode', 'native-only']
CT_DESCRIPTION = {'en': QCoreApplication.instance().translate('ctmod_tinkergame_git', '''
<b>Git release - May be unstable</b>
<br/><br/>''') + TG_CT_DESCRIPTION['en']}


class CtInstaller(tgCtInstaller):

    def __init__(self, main_window = None):
        super().__init__(main_window, allow_git=True)
