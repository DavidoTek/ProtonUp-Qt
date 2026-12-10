import threading

import pytest
import requests

from unittest.mock import MagicMock

from PySide6.QtWidgets import QApplication, QMessageBox

from pytest_mock import MockerFixture

from pupgui2.pupgui2installdialog import PupguiInstallDialog


@pytest.mark.parametrize(
    'fetch_error', [
        pytest.param(requests.ConnectionError('codeberg.org unreachable'), id='Host unreachable'),
        pytest.param(requests.JSONDecodeError('Expecting value', '<html>503 Service Unavailable</html>', 0), id='Non-JSON response'),
    ]
)
def test_update_releases_fetch_error_reenables_dialog(fetch_error: requests.RequestException, mocker: MockerFixture) -> None:

    """
    Test that a failed release fetch shows a warning and leaves the install dialog usable.
    """

    existing_app = QApplication.instance()
    app = existing_app or QApplication([])

    try:
        app_mock = mocker.patch('pupgui2.pupgui2installdialog.QApplication')
        mocker.patch('pupgui2.pupgui2installdialog.config_advanced_mode', return_value='disabled')

        installer = MagicMock()
        installer.fetch_releases.side_effect = fetch_error

        ct_loader = MagicMock()
        ct_loader.get_ctobjs.return_value = [{ 'name': 'Luxtorpeda', 'installer': installer, 'description': { 'en': '' } }]

        threads_before = set(threading.enumerate())
        dialog = PupguiInstallDialog({}, ct_loader)

        for thread in set(threading.enumerate()) - threads_before:
            thread.join(timeout=5)
        app.processEvents()

        installer.fetch_releases.assert_called_once()
        app_mock.instance.return_value.message_box_message.emit.assert_called_once()
        _, msg_text, msg_icon = app_mock.instance.return_value.message_box_message.emit.call_args.args
        assert 'Luxtorpeda' in msg_text
        assert str(fetch_error) in msg_text
        assert msg_icon == QMessageBox.Warning

        assert dialog.ui.comboCompatTool.isEnabled()
        assert dialog.ui.comboCompatToolVersion.isEnabled()
        assert dialog.ui.btnInfo.isEnabled()
        assert dialog.ui.btnInstall.isEnabled()
        assert dialog.ui.comboCompatToolVersion.count() == 0

        dialog.ui.close()
    finally:
        if existing_app is None:
            QApplication.shutdown(app)
