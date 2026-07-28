"""功能码输入对话框（UI + 可替换提交回调）。"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import install_dialog_chrome
from utils.design_tokens import color
from utils.style_manager import global_style_manager
from utils.surface_styles import flat_input_stylesheet
from utils.theme_palette import is_app_dark


def _feature_code_input_stylesheet() -> str:
    # 浅色用 inset 底，保证在 elevated 弹窗底板上仍能看出输入区
    return flat_input_stylesheet(inset=True)


def _apply_feature_code_input_palette(edit: QLineEdit) -> None:
    """透明圆角壳下补充调色板，避免浅色模式文字继承成近白色。"""
    dark = is_app_dark()
    fg = QColor(color("foreground", dark=dark))
    muted = QColor(color("muted", dark=dark))
    if dark:
        base = QColor(color("input-bg", dark=True))
    else:
        base = QColor(color("surface-inset", dark=False))
    pal = edit.palette()
    pal.setColor(QPalette.ColorRole.Text, fg)
    pal.setColor(QPalette.ColorRole.WindowText, fg)
    pal.setColor(QPalette.ColorRole.PlaceholderText, muted)
    pal.setColor(QPalette.ColorRole.Base, base)
    pal.setColor(QPalette.ColorRole.Window, base)
    edit.setPalette(pal)


class FeatureCodeDialog(ModalDialog):
    """输入功能码；确定时调用 on_submit(code)，返回 True 才关闭。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        on_submit: Callable[[str], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("功能码输入")
        self.setModal(True)
        self.setMinimumWidth(360)
        self._on_submit = on_submit

        sm = global_style_manager
        self.setStyleSheet(sm.get_style("confirm_dialog", "dialog") or "")

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        install_dialog_chrome(self, main_layout, "功能码输入", apply_shell=False)

        content = QWidget(self)
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(20, 16, 20, 20)
        content_layout.setSpacing(12)

        hint = QLabel("请输入功能码", content)
        hint.setStyleSheet(
            sm.get_style("confirm_dialog", "title")
            or sm.get_style("confirm_dialog", "message")
            or ""
        )
        content_layout.addWidget(hint)

        self._input = QLineEdit(content)
        self._input.setObjectName("FeatureCodeInput")
        self._input.setPlaceholderText("功能码")
        self._input.setClearButtonEnabled(True)
        self._input.setMinimumHeight(36)
        self._input.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._input.setStyleSheet(_feature_code_input_stylesheet())
        _apply_feature_code_input_palette(self._input)
        self._input.textChanged.connect(self._clear_error)
        self._input.returnPressed.connect(self._on_confirm)
        content_layout.addWidget(self._input)

        self._error_label = QLabel("", content)
        self._error_label.setObjectName("FeatureCodeError")
        self._error_label.setWordWrap(True)
        self._error_label.setVisible(False)
        self._apply_error_style()
        content_layout.addWidget(self._error_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        buttons.addStretch(1)
        cancel_btn = QPushButton("取消", content)
        cancel_btn.setStyleSheet(sm.get_style("confirm_dialog", "cancel_button") or "")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        ok_btn = QPushButton("确定", content)
        ok_btn.setStyleSheet(sm.get_style("confirm_dialog", "confirm_button") or "")
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self._on_confirm)
        buttons.addWidget(ok_btn)
        content_layout.addLayout(buttons)

        main_layout.addWidget(content)
        self.adjustSize()
        self._input.setFocus(Qt.FocusReason.PopupFocusReason)

    def set_submit_handler(self, handler: Callable[[str], bool] | None) -> None:
        self._on_submit = handler

    def apply_theme(self) -> None:
        sm = global_style_manager
        dialog_style = sm.get_style("confirm_dialog", "dialog")
        if dialog_style:
            self.setStyleSheet(dialog_style)
        self._input.setStyleSheet(_feature_code_input_stylesheet())
        _apply_feature_code_input_palette(self._input)
        self._apply_error_style()

    def _apply_error_style(self) -> None:
        dark = is_app_dark()
        err = color("destructive", dark=dark)
        self._error_label.setStyleSheet(
            f"color: {err}; font-size: 12px; background: transparent; padding: 0 2px;"
        )

    def _clear_error(self, *_args) -> None:
        if self._error_label.isVisible():
            self._error_label.clear()
            self._error_label.setVisible(False)

    def _show_error(self, message: str) -> None:
        self._error_label.setText(message)
        self._error_label.setVisible(True)
        self._input.setFocus(Qt.FocusReason.OtherFocusReason)
        self._input.selectAll()

    def _on_confirm(self) -> None:
        code = self._input.text().strip()
        if not code:
            self._show_error("请输入功能码")
            return
        handler = self._on_submit
        if handler is None:
            self.accept()
            return
        try:
            ok = bool(handler(code))
        except Exception:
            ok = False
        if ok:
            self.accept()
            return
        self._show_error("功能码无效")


def prompt_feature_code(
    parent: QWidget | None = None,
    *,
    on_submit: Callable[[str], bool] | None = None,
) -> None:
    dialog = FeatureCodeDialog(parent, on_submit=on_submit)
    dialog.exec()
