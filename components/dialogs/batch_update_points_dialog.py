"""批量修改测点：按标识符（key）统一写入配置值（val）。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import DialogHeaderBar, install_dialog_chrome
from components.service_points_multi_selector import ServicePointsMultiSelector
from components.value_edit_widget import ValueEditWidget
from utils.design_tokens import color, radius
from utils.style_manager import global_style_manager
from utils.theme_palette import is_app_dark


def _hand(btn: QPushButton) -> QPushButton:
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return btn


class BatchUpdatePointsDialog(ModalDialog):
    """选择标识符 + 配置值组件，返回 (key, val)。"""

    def __init__(self, parent=None, point_keys: list[str] | None = None):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle("批量修改测点")
        self._result_key = ""
        self._result_val = ""
        self._point_keys = [str(k).strip() for k in (point_keys or []) if str(k).strip()]

        sm = global_style_manager
        shell = sm.get_style("app_dialog", "shell")
        if shell:
            self.setStyleSheet(shell)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        install_dialog_chrome(self, main_layout, "批量修改测点", apply_shell=False)
        self._chrome_header = DialogHeaderBar("批量修改测点", self, show_close=True)
        main_layout.addWidget(self._chrome_header)

        body = QWidget(self)
        body.setObjectName("DialogChromeBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 14, 18, 16)
        body_layout.setSpacing(14)
        main_layout.addWidget(body, 1)

        self.setFixedWidth(460)

        self._hint = QLabel(
            "将修改当前页签中所有相同标识符的测点配置值。",
            body,
        )
        self._hint.setWordWrap(True)
        body_layout.addWidget(self._hint)

        key_row = QVBoxLayout()
        key_row.setSpacing(6)
        self._key_label = QLabel("标识符", body)
        self._key_selector = ServicePointsMultiSelector(
            body,
            single_select=True,
            chevron_tooltip="选择测点标识符",
            search_placeholder="搜索标识符",
        )
        self._key_selector.set_options(self._point_keys)
        self._key_selector.setFixedHeight(34)
        if hasattr(self._key_selector, "_shell"):
            self._key_selector._shell.setMinimumHeight(34)
            self._key_selector._shell.setMaximumHeight(34)
        key_row.addWidget(self._key_label)
        key_row.addWidget(self._key_selector)
        body_layout.addLayout(key_row)

        val_row = QVBoxLayout()
        val_row.setSpacing(6)
        self._val_label = QLabel("配置值", body)
        self._value_edit = ValueEditWidget(body, value_type="固定", value="")
        try:
            self._value_edit.set_batch_toolbar_mode(True)
        except Exception:
            pass
        val_row.addWidget(self._val_label)
        val_row.addWidget(self._value_edit)
        body_layout.addLayout(val_row)

        self._error_label = QLabel("", body)
        self._error_label.hide()
        body_layout.addWidget(self._error_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        self._cancel_btn = _hand(QPushButton("取消", body))
        self._cancel_btn.setFixedHeight(36)
        self._cancel_btn.setMinimumWidth(88)
        self._cancel_btn.clicked.connect(self.reject)
        self._ok_btn = _hand(QPushButton("确定", body))
        self._ok_btn.setFixedHeight(36)
        self._ok_btn.setMinimumWidth(96)
        self._ok_btn.setObjectName("PrimaryButton")
        self._ok_btn.clicked.connect(self._on_accept)
        btn_row.addWidget(self._cancel_btn)
        btn_row.addWidget(self._ok_btn)
        body_layout.addLayout(btn_row)

        self.apply_theme()
        self.adjustSize()
        self.center_in_parent()

    def showEvent(self, event) -> None:
        self.apply_theme()
        super().showEvent(event)

    def apply_theme(self) -> None:
        dark = is_app_dark()
        sm = global_style_manager
        shell = sm.get_style("app_dialog", "shell")
        if shell:
            self.setStyleSheet(shell)
        if hasattr(self, "_chrome_header"):
            self._chrome_header.apply_theme()

        fg = color("foreground", dark=dark)
        muted = color("muted", dark=dark)
        primary = color("primary", dark=dark)
        primary_hover = color("primary-hover", dark=dark)
        r = radius("md")

        self._hint.setStyleSheet(
            f"color: {muted}; font-size: 12px; background: transparent;"
        )
        label_style = (
            f"color: {fg}; font-size: 13px; font-weight: 600; background: transparent;"
        )
        self._key_label.setStyleSheet(label_style)
        self._val_label.setStyleSheet(label_style)
        if hasattr(self, "_key_selector"):
            self._key_selector.apply_theme()
        self._error_label.setStyleSheet(
            f"color: {color('destructive', dark=dark)}; font-size: 12px; background: transparent;"
        )

        cancel_style = sm.get_style("app_dialog", "secondary_button") or sm.get_style(
            "confirm_dialog", "cancel_button"
        )
        ok_style = sm.get_style("app_dialog", "primary_button") or sm.get_style(
            "confirm_dialog", "confirm_button"
        )
        if cancel_style:
            self._cancel_btn.setStyleSheet(cancel_style)
        if ok_style:
            self._ok_btn.setStyleSheet(ok_style)
        else:
            self._ok_btn.setStyleSheet(
                f"""
                QPushButton {{
                    background: {primary};
                    color: {color('on-primary', dark=dark)};
                    border: none;
                    border-radius: {r}px;
                    padding: 8px 18px;
                    font-size: 14px;
                    font-weight: 600;
                }}
                QPushButton:hover {{ background: {primary_hover}; }}
                """
            )

    def _set_error(self, message: str) -> None:
        if message:
            self._error_label.setText(message)
            self._error_label.show()
        else:
            self._error_label.hide()
            self._error_label.clear()

    def _on_accept(self) -> None:
        key = (self._key_selector.get_value() or "").strip()
        if not key:
            self._set_error("请选择测点标识符")
            return
        if key not in self._point_keys:
            self._set_error("所选标识符不在当前页签测点中")
            return
        if hasattr(self._value_edit, "validate") and not self._value_edit.validate():
            self._set_error("配置值无效，请检查类型与参数")
            return
        self._result_key = key
        self._result_val = self._value_edit.get_value()
        self._set_error("")
        self.accept()

    def result_payload(self) -> tuple[str, str]:
        return self._result_key, self._result_val

    @classmethod
    def run(cls, parent=None, point_keys: list[str] | None = None) -> tuple[bool, str, str]:
        dlg = cls(parent, point_keys=point_keys)
        accepted = dlg.exec() == cls.DialogCode.Accepted
        if not accepted:
            return False, "", ""
        key, val = dlg.result_payload()
        return True, key, val
