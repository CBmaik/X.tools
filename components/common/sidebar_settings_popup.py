"""侧栏设置：齿轮按钮 + 复用 FloatingActionMenu。"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPainter
from PyQt6.QtWidgets import (
    QPushButton,
    QWidget,
)

from components.common.floating_action_menu import FloatingActionMenu, FloatingMenuRow
from components.common.icon_paint_utils import apply_icon_render_hints, paint_settings_gear_icon
from components.common.segmented_control import (
    SEGMENT_BUTTON_ID,
    SEGMENT_FRAME_ID,
    SegmentedControl,
    segmented_control_stylesheet,
)
from components.common.xiaotai_floating_preferences import is_xiaotai_enabled
from components.toggle_switch import ToggleSwitch
from utils.app_theme_manager import (
    THEME_DARK,
    THEME_LIGHT,
    THEME_SYSTEM,
    global_app_theme_manager,
)
from utils.system_tray_manager import load_close_to_tray
from utils.theme_palette import is_app_dark


_POPUP_CONTENT_WIDTH = 268


class SettingsGearButton(QPushButton):
    """侧栏底栏设置齿轮。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SidebarSettingsGearBtn")
        self.setFixedSize(35, 35)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip("设置")
        self._color_css = "#9AA0A6"
        self.apply_theme()

    def apply_theme(self) -> None:
        from utils.theme_palette import chrome_icon_color

        self._color_css = chrome_icon_color()
        hover = "rgba(255,255,255,0.12)" if is_app_dark() else "rgba(0,0,0,0.08)"
        self.setStyleSheet(
            "QPushButton#SidebarSettingsGearBtn {"
            "background: transparent; border: none; border-radius: 8px; padding: 0;"
            "}"
            "QPushButton#SidebarSettingsGearBtn:hover {"
            f"background: {hover};"
            "}"
        )
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        apply_icon_render_hints(painter)
        paint_settings_gear_icon(
            painter,
            self.rect().adjusted(5, 5, -5, -5),
            self._color_css,
            pad_ratio=0.12,
        )
        painter.end()


class AppearanceSegment(SegmentedControl):
    """深色 / 浅色 两段切换。"""

    preference_changed = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            (
                (THEME_DARK, "深色"),
                (THEME_LIGHT, "浅色"),
            ),
            parent=parent,
            frame_id=SEGMENT_FRAME_ID,
            button_id=SEGMENT_BUTTON_ID,
        )
        self._sync(global_app_theme_manager.preference)
        self.value_changed.connect(self._on_value_changed)
        global_app_theme_manager.preference_changed.connect(self._sync)
        global_app_theme_manager.effective_theme_changed.connect(self._on_effective_changed)

    def _on_value_changed(self, preference: str) -> None:
        if preference == global_app_theme_manager.preference:
            return
        global_app_theme_manager.set_preference(preference)
        self.preference_changed.emit(preference)

    def _on_pick(self, key: str) -> None:
        # 避免未变更时重复 set_preference；变更时走 value_changed
        if key == self.value():
            return
        self.set_value(key, emit=True)

    def _on_effective_changed(self, _theme: str) -> None:
        self._sync(global_app_theme_manager.preference)

    def _sync(self, preference: str) -> None:
        selected = preference
        if selected == THEME_SYSTEM:
            selected = global_app_theme_manager.effective_theme
        self.set_value(selected, emit=False)


class SidebarSettingsPopup(FloatingActionMenu):
    """侧栏设置菜单（复用设备卡片悬浮菜单）。"""

    def __init__(
        self,
        *,
        tutorial_url: str,
        feishu_update_url: str,
        on_feature_code: Callable[[], None] | None = None,
        on_xiaotai_enabled: Callable[[bool], None] | None = None,
        on_close_to_tray: Callable[[bool], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tutorial_url = tutorial_url
        self._feishu_update_url = feishu_update_url
        self._on_feature_code = on_feature_code
        self._on_xiaotai_enabled = on_xiaotai_enabled
        self._on_close_to_tray = on_close_to_tray

        self.add_option("功能码输入", self._open_feature_code, icon="🔑")

        self._xiaotai_switch = ToggleSwitch(self)
        self._xiaotai_switch.is_on = is_xiaotai_enabled()
        self._xiaotai_switch.state_changed.connect(self._on_xiaotai_switch_changed)
        xiaotai_row = FloatingMenuRow(
            title="小泰AI+",
            icon="✨",
            trailing=self._xiaotai_switch,
            clickable=False,
            parent=self,
        )
        self.add_custom_row(xiaotai_row)

        self._tray_switch = ToggleSwitch(self)
        self._tray_switch.is_on = load_close_to_tray()
        self._tray_switch.state_changed.connect(self._on_tray_switch_changed)
        tray_row = FloatingMenuRow(
            title="最小化到托盘",
            icon="📥",
            trailing=self._tray_switch,
            clickable=False,
            parent=self,
        )
        self.add_custom_row(tray_row)

        self._appearance_segment = AppearanceSegment(self)
        appearance_row = FloatingMenuRow(
            title="外观",
            icon="🌓",
            trailing=self._appearance_segment,
            clickable=False,
            parent=self,
        )
        self.add_custom_row(appearance_row)

        self.add_separator()
        self.add_option("使用教程", self._open_tutorial, icon="❓")
        self.add_option("飞讯更新", self._open_feishu_update, icon="⬇️")

        self.setMinimumWidth(_POPUP_CONTENT_WIDTH)
        self.apply_theme()

    def set_feature_code_handler(self, handler: Callable[[], None] | None) -> None:
        self._on_feature_code = handler

    def set_xiaotai_enabled_handler(self, handler: Callable[[bool], None] | None) -> None:
        self._on_xiaotai_enabled = handler

    def set_close_to_tray_handler(self, handler: Callable[[bool], None] | None) -> None:
        self._on_close_to_tray = handler

    def apply_theme(self) -> None:
        super().apply_theme()
        self.setStyleSheet(
            self.styleSheet()
            + segmented_control_stylesheet(
                frame_id=SEGMENT_FRAME_ID,
                button_id=SEGMENT_BUTTON_ID,
            )
        )
        # FloatingActionMenu.__init__ 会先调用 apply_theme，此时分段控件尚未创建
        segment = getattr(self, "_appearance_segment", None)
        if segment is not None:
            segment.apply_theme()
            segment._sync(global_app_theme_manager.preference)

    def show_near(self, anchor: QWidget, *, prefer: str = "right-bottom") -> None:  # noqa: ARG002
        self._xiaotai_switch.is_on = is_xiaotai_enabled()
        self._tray_switch.blockSignals(True)
        self._tray_switch.is_on = load_close_to_tray()
        self._tray_switch.blockSignals(False)
        self._appearance_segment._sync(global_app_theme_manager.preference)
        super().show_near(anchor, prefer="right-bottom")

    def _on_xiaotai_switch_changed(self, enabled: bool) -> None:
        if self._on_xiaotai_enabled is not None:
            self._on_xiaotai_enabled(bool(enabled))

    def _on_tray_switch_changed(self, enabled: bool) -> None:
        if self._on_close_to_tray is not None:
            self._on_close_to_tray(bool(enabled))
        else:
            from utils.system_tray_manager import save_close_to_tray

            save_close_to_tray(bool(enabled))


    def _open_feature_code(self) -> None:
        if self._on_feature_code is not None:
            self._on_feature_code()

    def _open_tutorial(self) -> None:
        QDesktopServices.openUrl(QUrl(self._tutorial_url))

    def _open_feishu_update(self) -> None:
        QDesktopServices.openUrl(QUrl(self._feishu_update_url))
