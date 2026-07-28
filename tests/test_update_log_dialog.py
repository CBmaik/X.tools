"""更新日志弹窗：内容与管理器开关。"""

from io import StringIO
from unittest.mock import MagicMock, patch

from PyQt6.QtWidgets import QApplication, QLabel, QTextEdit

_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_update_log_dialog_renders_markdown():
    _qapp()
    from components.dialogs.update_log_dialog import UpdateLogDialog

    dlg = UpdateLogDialog(None, markdown="## v1.0\n\nhello")
    edits = dlg.findChildren(QTextEdit)
    assert edits
    text = edits[0].toPlainText()
    assert "v1.0" in text or "hello" in text
    dlg.close()


def test_update_log_dialog_error_mode():
    _qapp()
    from components.dialogs.update_log_dialog import UpdateLogDialog

    dlg = UpdateLogDialog(None, error_text="无法读取更新日志文件")
    labels = [w for w in dlg.findChildren(QLabel) if w.objectName() == "UpdateLogError"]
    assert labels
    assert "无法读取" in labels[0].text()
    dlg.close()


def test_manager_show_sets_flag_and_clears_after_exec():
    _qapp()
    from utils.left_container.update_log_manager import UpdateLogManager

    mw = MagicMock()
    mgr = UpdateLogManager(mw)

    class _FakeDlg:
        def __init__(self, *a, **k):
            self._visible = True

        def isVisible(self):
            return self._visible

        def exec(self):
            self._visible = False
            return 0

        def reject(self):
            self._visible = False

        def raise_(self):
            pass

        def activateWindow(self):
            pass

    with patch(
        "utils.left_container.update_log_manager.global_path_manager.resolve_data_file",
        return_value="update_log.txt",
    ), patch("builtins.open", return_value=StringIO("## x\n")), patch(
        "components.dialogs.update_log_dialog.UpdateLogDialog",
        _FakeDlg,
    ):
        mgr.show_update_log()

    assert mgr.is_update_log_showing is False
    assert mgr._dialog is None
