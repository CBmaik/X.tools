from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from components.ai.deepseek_config_store import (
    API_KEY_KEY,
    BASE_URL_KEY,
    DEFAULT_MODEL,
    MODEL_KEY,
    SYSTEM_PROMPT_KEY,
    load_deepseek_config,
    resolve_system_prompt,
    save_deepseek_config,
)
from components.ai.deepseek_stream import STREAM_ENABLED_KEY, THINKING_ENABLED_KEY
from components.ai.xiaotai_popup_base import _DraggableHeader, _XiaotaiPopupBase
from components.common_menu import CommonMenu
from components.common.close_x_button import CloseXButton, close_x_centering_qss
from components.common.cursor_helper import apply_pointer_cursor
from components.alm.theme_bridge.component_styles import (
    xiaotai_input_bar_style,
    xiaotai_input_surface_style,
    xiaotai_popup_chip_style,
    xiaotai_popup_close_btn_style,
    xiaotai_popup_line_input_style,
    xiaotai_popup_primary_btn_style,
    xiaotai_popup_quick_menu_style,
)

if TYPE_CHECKING:
    from components.ai.xiaotai_chat_controller import XiaotaiChatController


class XiaotaiInputPopup(_XiaotaiPopupBase):
    INPUT_BAR_HEIGHT = 40

    QUICK_PROMPTS: tuple[tuple[str, str], ...] = (
        ("当前筛选", "当前筛选有多少？"),
        ("库概览", "数据库里有多少数据？"),
        ("谁最多", "谁的任务最多？"),
        ("写周报", "帮我写一份周报"),
        ("深度分析", "请深度分析本地 ALM 数据，给出风险与建议"),
    )

    def __init__(self, anchor: QWidget, controller: "XiaotaiChatController"):
        super().__init__(anchor, controller.host, object_name="XiaotaiInputPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._controller = controller
        self._surface: QFrame | None = None
        self._input: QLineEdit | None = None
        self._input_bar: QFrame | None = None
        self._quick_menu_btn: QToolButton | None = None
        self._quick_menu: CommonMenu | None = None
        self._thinking_btn: QPushButton | None = None
        self._build_ui()
        self.apply_theme()

    def _build_ui(self) -> None:
        width = self._controller.effective_popup_width()
        bar_height = self.INPUT_BAR_HEIGHT
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._surface = _DraggableHeader(self)
        self._surface.setObjectName("XiaotaiInputSurface")
        root = QHBoxLayout(self._surface)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(8)
        outer.addWidget(self._surface)

        self._input_bar = QFrame(self._surface)
        self._input_bar.setObjectName("XiaotaiInputBar")
        bar_layout = QHBoxLayout(self._input_bar)
        bar_layout.setContentsMargins(4, 3, 4, 3)
        bar_layout.setSpacing(4)

        self._thinking_btn = QPushButton("思考", self._input_bar)
        self._thinking_btn.setCheckable(True)
        self._thinking_btn.setFixedSize(40, bar_height - 6)
        self._thinking_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._thinking_btn.setToolTip("DeepSeek 思考模式")
        self._thinking_btn.toggled.connect(self._on_thinking_toggled)
        bar_layout.addWidget(self._thinking_btn)

        self._input = QLineEdit(self._input_bar)
        self._input.setPlaceholderText("有什么可以帮你的？")
        self._input.setFixedHeight(bar_height - 6)
        self._input.setClearButtonEnabled(True)
        self._input.returnPressed.connect(self._controller.submit_prompt)
        self._input.installEventFilter(self._controller.host)
        bar_layout.addWidget(self._input, 1)

        self._send_btn = QPushButton("发送", self._input_bar)
        self._send_btn.setFixedSize(54, bar_height - 6)
        apply_pointer_cursor(self._send_btn)
        self._send_btn.setDefault(True)
        self._send_btn.clicked.connect(self._controller.submit_prompt)
        bar_layout.addWidget(self._send_btn)
        root.addWidget(self._input_bar, 1)

        self._quick_menu_btn = QToolButton(self._surface)
        self._quick_menu_btn.setText("快捷")
        self._quick_menu_btn.setToolTip("常用问法")
        self._quick_menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._quick_menu_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self._quick_menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.DelayedPopup)
        self._quick_menu = None
        self._quick_menu_btn.clicked.connect(self._open_quick_menu)
        root.addWidget(self._quick_menu_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        close_btn = CloseXButton(self._surface)
        close_btn.setFixedSize(22, 22)
        close_btn.clicked.connect(self._controller.close_all)
        self._close_btn = close_btn
        root.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.setFixedWidth(width)
        self._sync_thinking_button_from_config()
        self._sync_height()

    def _open_quick_menu(self) -> None:
        from components.common_menu import CommonMenu

        menu = CommonMenu(self)
        for label, prompt in self.QUICK_PROMPTS:
            menu.add_option(
                label,
                lambda text=prompt: self._controller.submit_canned_prompt(text),
            )
        self._quick_menu = menu
        menu.show_near(self._quick_menu_btn)
        menu.raise_()

    def config_snapshot(self) -> dict[str, str | bool]:
        config = load_deepseek_config()
        thinking = bool(config.get(THINKING_ENABLED_KEY, False))
        if self._thinking_btn is not None:
            thinking = self._thinking_btn.isChecked()
        return {
            API_KEY_KEY: config.get(API_KEY_KEY, "").strip(),
            BASE_URL_KEY: config.get(BASE_URL_KEY, "").strip(),
            MODEL_KEY: config.get(MODEL_KEY, "").strip() or DEFAULT_MODEL,
            SYSTEM_PROMPT_KEY: resolve_system_prompt(self._controller.host).strip(),
            THINKING_ENABLED_KEY: thinking,
            STREAM_ENABLED_KEY: bool(config.get(STREAM_ENABLED_KEY, True)),
        }

    def _sync_thinking_button_from_config(self) -> None:
        if self._thinking_btn is None:
            return
        config = load_deepseek_config()
        enabled = bool(config.get(THINKING_ENABLED_KEY, False))
        self._thinking_btn.blockSignals(True)
        self._thinking_btn.setChecked(enabled)
        self._thinking_btn.blockSignals(False)
        self._apply_thinking_button_style()

    def _on_thinking_toggled(self, checked: bool) -> None:
        save_deepseek_config(thinking_enabled=checked)
        self._apply_thinking_button_style()

    def _apply_thinking_button_style(self) -> None:
        if self._thinking_btn is None:
            return
        self._thinking_btn.setStyleSheet(xiaotai_popup_chip_style())
        self._thinking_btn.setText("思考")

    def _sync_height(self) -> None:
        self.setFixedHeight(self.INPUT_BAR_HEIGHT + 12)

    def prompt_text(self) -> str:
        return self._input.text().strip() if self._input else ""

    def clear_prompt(self) -> None:
        if self._input is not None:
            self._input.clear()

    def set_busy(self, busy: bool) -> None:
        if self._input is not None:
            self._input.setReadOnly(busy)
        self._send_btn.setEnabled(not busy)

    def focus_prompt(self) -> None:
        if self._input is not None:
            self._input.setFocus()

    def apply_theme(self, _theme: str = "") -> None:
        super().apply_theme(_theme)
        if self._surface is not None:
            self._surface.setStyleSheet(xiaotai_input_surface_style())
        if self._input_bar is not None:
            self._input_bar.setStyleSheet(xiaotai_input_bar_style())
        if self._input is not None:
            self._input.setStyleSheet(xiaotai_popup_line_input_style())
        if hasattr(self, "_close_btn"):
            self._close_btn.setStyleSheet(
                xiaotai_popup_close_btn_style() + close_x_centering_qss()
            )
        self._send_btn.setStyleSheet(xiaotai_popup_primary_btn_style())
        if self._quick_menu_btn is not None:
            self._quick_menu_btn.setStyleSheet(xiaotai_popup_quick_menu_style())
        if self._quick_menu is not None:
            self._quick_menu.apply_theme()
        if self._thinking_btn is not None:
            self._apply_thinking_button_style()

    def _reposition(self) -> None:
        self._controller.relayout_popups()
