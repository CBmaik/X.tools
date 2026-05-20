from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from components.dialogs.base_dialog import ModalDialog

from .alm_credentials_store import clear_alm_credentials, load_alm_credentials, save_alm_credentials


class ALMLoginDialog(ModalDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ALM 登录")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setFixedWidth(420)
        self.setStyleSheet(
            """
            QDialog {
                background: #202328;
                border: 1px solid #3a3d42;
                border-radius: 10px;
            }
            QLabel {
                color: white;
                background: transparent;
            }
            QLabel#Title {
                font-size: 18px;
                font-weight: 700;
            }
            QLabel#Hint {
                color: rgba(255,255,255,0.62);
                font-size: 12px;
            }
            QLabel#Field {
                color: rgba(255,255,255,0.78);
                font-size: 12px;
                font-weight: 600;
            }
            QLineEdit {
                background: #12171d;
                color: white;
                border: 1px solid #596575;
                border-radius: 8px;
                padding: 8px 10px;
                min-height: 18px;
            }
            QLineEdit:hover {
                border-color: #718092;
                background: #171d24;
            }
            QLineEdit:focus {
                border: 1px solid #2f9bff;
                background: #171d24;
            }
            QPushButton {
                background: rgba(255,255,255,0.08);
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 14px;
            }
            QPushButton:hover {
                background: rgba(255,255,255,0.16);
            }
            QPushButton#Primary {
                background: #1677ff;
                font-weight: 600;
            }
            QPushButton#Primary:hover {
                background: #2b86ff;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        title = QLabel("ALM 登录")
        title.setObjectName("Title")
        layout.addWidget(title)

        self.hint = QLabel("保存账号和密码后，自动登录会直接复用本地凭据完成浏览器登录。")
        self.hint.setObjectName("Hint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 0)
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.account_input = QLineEdit()
        self.account_input.setPlaceholderText("账号")
        form.addRow(self._field_label("账号"), self.account_input)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("密码")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(self._field_label("密码"), self.password_input)
        layout.addLayout(form)

        credentials = load_alm_credentials()
        self.account_input.setText(credentials.get("username", ""))
        self.password_input.setText(credentials.get("password", ""))

        actions = QHBoxLayout()
        actions.addStretch(1)

        clear_btn = QPushButton("清除")
        clear_btn.clicked.connect(self._clear_credentials)
        actions.addWidget(clear_btn)

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        actions.addWidget(cancel_btn)

        save_btn = QPushButton("确认")
        save_btn.setObjectName("Primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)
        actions.addWidget(save_btn)
        layout.addLayout(actions)

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Field")
        return label

    def _clear_credentials(self) -> None:
        self.account_input.clear()
        self.password_input.clear()
        clear_alm_credentials()

    def accept(self) -> None:
        username = self.account_input.text().strip()
        password = self.password_input.text()
        if not username or not password:
            self.hint.setText("请输入 ALM 账号和密码。")
            (self.account_input if not username else self.password_input).setFocus()
            return
        save_alm_credentials(username, password)
        super().accept()


ALMSessionDialog = ALMLoginDialog
