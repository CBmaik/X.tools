"""统一弹窗圆角外壳。"""

from __future__ import annotations

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication


def test_modal_dialog_has_rounded_shell():
    app = QApplication.instance() or QApplication(sys.argv)
    assert app is not None

    from components.dialogs.base_dialog import ModalDialog

    dlg = ModalDialog(None)
    assert dlg.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert dlg.shell_corner_radius() == 12
    assert dlg.rounded_shell_enabled is True


def test_confirm_dialog_inherits_shell():
    app = QApplication.instance() or QApplication(sys.argv)
    assert app is not None

    from components.confirm_dialog import ConfirmDialog

    dlg = ConfirmDialog(None, title="t", message="m")
    assert dlg.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert hasattr(dlg, "paintEvent")


def test_gateway_uses_base_shell_not_local_paint():
    app = QApplication.instance() or QApplication(sys.argv)
    assert app is not None

    from components.gateway_container import GatewayContainer
    from components.dialogs.rounded_dialog_shell import RoundedDialogShellMixin

    assert issubclass(GatewayContainer, RoundedDialogShellMixin)
    # 不再在子类上定义独立 paintEvent
    assert "paintEvent" not in GatewayContainer.__dict__
