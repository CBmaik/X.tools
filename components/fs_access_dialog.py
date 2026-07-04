"""FS / BI 等工作区访问密码验证。"""

from __future__ import annotations

import secrets

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from components.common.cursor_helper import apply_pointer_cursor
from components.dialogs.base_dialog import ModalDialog
from utils.style_manager import global_style_manager
from utils.theme_manager import global_theme_manager

WORKSPACE_ACCESS_PASSWORD = "chint@2026"


def verify_workspace_access_password(password: str) -> bool:
    entered = str(password or "")
    expected = WORKSPACE_ACCESS_PASSWORD
    return secrets.compare_digest(
        entered.encode("utf-8"),
        expected.encode("utf-8"),
    )


class WorkspaceAccessDialog(ModalDialog):
    def __init__(self, parent=None, *, workspace: str = "FS") -> None:
        super().__init__(parent)
        self._workspace = str(workspace or "FS").strip() or "FS"
        self.setWindowTitle(f"{self._workspace} 访问验证")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setFixedWidth(420)
        self.setStyleSheet(global_style_manager.get_style("dialog"))
        global_theme_manager.theme_changed.connect(self._apply_dialog_theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        title = QLabel(f"{self._workspace} 访问验证")
        title.setObjectName("Title")
        layout.addWidget(title)

        self.hint = QLabel(f"请输入密码以进入 {self._workspace} 页面。")
        self.hint.setObjectName("Hint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 0)
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("密码")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.returnPressed.connect(self._try_enter)
        form.addRow(self._field_label("密码"), self.password_input)
        layout.addLayout(form)

        actions = QHBoxLayout()
        actions.addStretch(1)

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        actions.addWidget(cancel_btn)

        enter_btn = QPushButton("进入")
        enter_btn.setObjectName("Primary")
        enter_btn.setDefault(True)
        enter_btn.clicked.connect(self._try_enter)
        actions.addWidget(enter_btn)
        layout.addLayout(actions)

        for btn in (cancel_btn, enter_btn):
            apply_pointer_cursor(btn)

        self.password_input.setFocus()

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Field")
        return label

    def _try_enter(self) -> None:
        if verify_workspace_access_password(self.password_input.text()):
            self.accept()
            return
        self.hint.setText("密码错误，请重试。")
        self.password_input.selectAll()
        self.password_input.setFocus()

    def _apply_dialog_theme(self, _theme: str = "") -> None:
        self.setStyleSheet(global_style_manager.get_style("dialog"))

    @staticmethod
    def prompt_unlock(parent=None, *, workspace: str = "FS") -> bool:
        dialog = WorkspaceAccessDialog(parent, workspace=workspace)
        return dialog.exec() == int(QDialog.DialogCode.Accepted)
