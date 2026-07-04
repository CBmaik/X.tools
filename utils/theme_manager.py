from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal

from utils.theme_store import load_ui_theme, save_ui_theme
from utils.theme_system import detect_system_theme, resolve_theme_preference
from utils.theme_tokens import (
    THEME_DARK,
    THEME_LIGHT,
    THEME_PREFERENCE_CYCLE,
    THEME_SYSTEM,
    ThemeTokens,
    tokens_for_theme,
)


class ThemeManager(QObject):
    """全局主题：用户偏好（深/浅/跟随系统）与当前生效外观分离。"""

    theme_changed = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self._preference = load_ui_theme()
        self._effective_theme = resolve_theme_preference(self._preference)
        self._tokens = tokens_for_theme(self._effective_theme)
        self._app_listeners_installed = False

    @property
    def theme(self) -> str:
        """用户选择的主题偏好（含 system）。"""
        return self._preference

    @property
    def preference(self) -> str:
        return self._preference

    @property
    def effective_theme(self) -> str:
        """当前实际应用的深/浅主题。"""
        return self._effective_theme

    @property
    def tokens(self) -> ThemeTokens:
        return self._tokens

    @property
    def is_dark(self) -> bool:
        return self._effective_theme != THEME_LIGHT

    def install_app_listeners(self, app) -> None:
        if self._app_listeners_installed or app is None:
            return
        self._app_listeners_installed = True
        hints = app.styleHints()
        hints.colorSchemeChanged.connect(self._on_system_color_scheme_changed)
        self.sync_with_system()

    def sync_with_system(self) -> None:
        if self._preference != THEME_SYSTEM:
            return
        next_effective = detect_system_theme()
        if next_effective == self._effective_theme:
            return
        self._apply_effective_theme(next_effective, persist=False)
        self.theme_changed.emit(self._preference)

    def _on_system_color_scheme_changed(self, _scheme) -> None:
        self.sync_with_system()

    def set_theme(self, theme: str, *, persist: bool = True) -> None:
        normalized = str(theme or THEME_SYSTEM).strip().lower()
        if normalized not in THEME_PREFERENCE_CYCLE:
            normalized = THEME_SYSTEM
        next_effective = resolve_theme_preference(normalized)
        if normalized == self._preference and next_effective == self._effective_theme:
            return
        self._preference = normalized
        if persist:
            save_ui_theme(normalized)
        self._apply_effective_theme(next_effective, persist=False)
        self.theme_changed.emit(normalized)

    def _apply_effective_theme(self, effective: str, *, persist: bool) -> None:
        if effective not in (THEME_DARK, THEME_LIGHT):
            effective = THEME_DARK
        if effective == self._effective_theme:
            return
        self._effective_theme = effective
        apply_global_theme(effective)
        if persist:
            save_ui_theme(self._preference)

    def cycle_theme_preference(self) -> str:
        try:
            index = THEME_PREFERENCE_CYCLE.index(self._preference)
        except ValueError:
            index = -1
        next_preference = THEME_PREFERENCE_CYCLE[(index + 1) % len(THEME_PREFERENCE_CYCLE)]
        self.set_theme(next_preference)
        return next_preference


global_theme_manager = ThemeManager()


def apply_global_theme(theme: str) -> None:
    """同步 StyleManager、ALM 样式与 QToolTip（传入已解析的 dark/light）。"""
    from components.http.alm_list_styles import refresh_alm_theme_styles, install_alm_table_tooltip_style
    from utils.style_manager import global_style_manager

    effective = theme if theme in (THEME_DARK, THEME_LIGHT) else THEME_DARK
    global_theme_manager._effective_theme = effective
    global_theme_manager._tokens = tokens_for_theme(effective)
    global_style_manager.rebuild(effective)
    refresh_alm_theme_styles(effective)
    install_alm_table_tooltip_style()
    from utils.pointed_tooltip import refresh_pointed_tooltip_theme
    from utils.xiaotai_pointed_tooltip import refresh_xiaotai_pointed_tooltip_theme

    refresh_pointed_tooltip_theme()
    refresh_xiaotai_pointed_tooltip_theme()
    from components.common.alm_table_row_paint import refresh_alm_table_row_paint_colors

    refresh_alm_table_row_paint_colors()
    from components.common.alm_test_plan_percent_bar_cell import (
        refresh_test_plan_percent_bar_paint_colors,
    )

    refresh_test_plan_percent_bar_paint_colors()
    _refresh_installed_scrollbars()
    _refresh_scroll_area_corners()
    _refresh_custom_scroll_areas()
    _refresh_theme_aware_popups()
    _refresh_context_menus()
    _refresh_alm_task_table_views()


def _refresh_alm_task_table_views() -> None:
    from PyQt6.QtWidgets import QApplication

    try:
        from components.common.alm_task_table_view import AlmTaskTableView
    except ImportError:
        return
    app = QApplication.instance()
    if app is None:
        return
    for table in app.findChildren(AlmTaskTableView):
        table.apply_theme()
        table.viewport().update()


def _refresh_context_menus() -> None:
    try:
        from components.common_menu import CommonMenu
    except ImportError:
        return
    for menu in CommonMenu.active_instances():
        menu.apply_theme()


def _refresh_theme_aware_popups() -> None:
    from components.common.assignee_member_picker_popup import AssigneeMemberPickerPopup
    from components.common.member_search_dropdown import MemberSearchDropdown
    from components.common.todo_popup import TodoPopup
    from components.http.http_request_log_popup import HttpRequestLogPopup

    for dropdown in MemberSearchDropdown.instances():
        dropdown.apply_theme()
    for picker in AssigneeMemberPickerPopup.instances():
        picker.apply_theme()
    from components.common.searchable_filter_combo import SearchableFilterPopup, SearchableMultiFilterPopup

    for popup in SearchableFilterPopup.instances():
        popup.apply_theme()
    for popup in SearchableMultiFilterPopup.instances():
        popup.apply_theme()
    from components.bi.bi_metric_visibility_popup import BiMetricVisibilityPopup

    for popup in BiMetricVisibilityPopup.instances():
        popup.apply_theme()
    popup = HttpRequestLogPopup.current_popup
    if popup is not None and popup.isVisible():
        popup.apply_theme()
    todo_popup = TodoPopup.current_popup
    if todo_popup is not None and todo_popup.isVisible():
        todo_popup.apply_theme()


def _refresh_custom_scroll_areas() -> None:
    from PyQt6.QtWidgets import QApplication

    try:
        from components.custom_scroll_area import CustomScrollArea
    except ImportError:
        return
    app = QApplication.instance()
    if app is None:
        return
    for area in app.findChildren(CustomScrollArea):
        area.apply_theme()


def _refresh_installed_scrollbars() -> None:
    from PyQt6.QtWidgets import QApplication

    from components.custom_scrollbar import CustomScrollBar

    app = QApplication.instance()
    if app is None:
        return
    theme = global_theme_manager.effective_theme
    for scrollbar in app.findChildren(CustomScrollBar):
        scrollbar.apply_theme_style(theme)


def _refresh_scroll_area_corners() -> None:
    from PyQt6.QtWidgets import QApplication, QAbstractScrollArea

    from utils.scrollbar_helper import suppress_scroll_area_corner

    app = QApplication.instance()
    if app is None:
        return
    for host in app.findChildren(QAbstractScrollArea):
        if getattr(host, "_custom_scrollbars_installed", False):
            suppress_scroll_area_corner(host)


# 启动时与持久化配置对齐（system 在无 QApplication 时先按深色兜底）
apply_global_theme(global_theme_manager._effective_theme)
