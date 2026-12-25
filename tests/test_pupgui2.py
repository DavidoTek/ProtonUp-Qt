import pytest

from unittest.mock import MagicMock

from pupgui2.pupgui2 import InstallWineThread


def test_install_thread_installs_all_queued_tools() -> None:

    """
    Test that every queued compatibility tool is installed before the thread waits for new ones.
    A tool that is queued during another download wakes the thread while it isn't waiting.
    """

    install_thread = InstallWineThread(MagicMock(pending_downloads=['GE-Proton', 'DXVK']))
    install_thread.install_compat_tool = MagicMock()
    install_thread.buffer_mutex = MagicMock()
    install_thread.buffer_not_empty = MagicMock()
    install_thread.buffer_not_empty.wait.side_effect = InterruptedError

    with pytest.raises(InterruptedError):
        install_thread.run()

    assert [call.args[0] for call in install_thread.install_compat_tool.call_args_list] == ['GE-Proton', 'DXVK']
