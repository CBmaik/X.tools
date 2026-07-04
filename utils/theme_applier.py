"""将当前有效主题应用到主窗口及已创建的核心 UI。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from PyQt6.QtWidgets import QLineEdit, QPushButton, QWidget

from utils.style_manager import global_style_manager
from utils.theme_palette import main_splitter_stylesheet, page_surface_stylesheet, splitter_handle_stylesheet
from utils.theme_styles import (
    _refresh_themed_registry,
    stylesheet_batch,
    themed_stylesheet,
)
from utils.theme_refresh import refresh_themed_descendants

ThemeScope = Literal["auto", "full", "shell", "mqtt"]


@dataclass(frozen=True, slots=True)
class _ThemeRefreshContext:
    add_row_style: str
    inline_search_style: str
    table_view_style: str
    status_bar_style: str
    status_bar_roles: dict[str, str]


def _build_theme_refresh_context() -> _ThemeRefreshContext:
    from components.table_core_abstract import build_table_view_stylesheet
    from utils.theme_styles import (
        status_bar_container_stylesheet,
        status_bar_muted_label_stylesheet,
        status_bar_primary_label_stylesheet,
        status_bar_secondary_label_stylesheet,
        status_bar_separator_stylesheet,
    )

    return _ThemeRefreshContext(
        add_row_style=themed_stylesheet("add_row_button"),
        inline_search_style=themed_stylesheet("inline_search_field"),
        table_view_style=build_table_view_stylesheet(),
        status_bar_style=status_bar_container_stylesheet(),
        status_bar_roles={
            "StatusBarPrimary": status_bar_primary_label_stylesheet(),
            "StatusBarSecondary": status_bar_secondary_label_stylesheet(),
            "StatusBarMuted": status_bar_muted_label_stylesheet(),
            "StatusBarSeparator": status_bar_separator_stylesheet(),
        },
    )


def _refresh_tab_bar_surfaces(tab_manager, sm) -> None:
    """刷新页签栏容器与「+」按钮样式。"""
    top = getattr(tab_manager, "top_container", None)
    if top is not None:
        top.setStyleSheet(sm.get_style("tab", "top_container"))

    tab_container = getattr(tab_manager, "tab_container", None)
    if tab_container is not None:
        tab_container.setStyleSheet(sm.get_style("tab", "bar_container"))

    add_btn = getattr(tab_manager, "add_tab_btn", None)
    if add_btn is not None:
        from utils.theme_styles import apply_themed_style

        apply_themed_style(add_btn, "tab_add_button")

    from utils.theme_styles import apply_themed_style

    for close_btn in getattr(tab_manager, "close_buttons", None) or []:
        apply_themed_style(close_btn, "tab_close_button")


def _active_tab_page_data(tab_manager):
    if tab_manager is None:
        return None
    pages = getattr(tab_manager, "tab_pages", None) or []
    idx = getattr(tab_manager, "active_tab_index", 0)
    if 0 <= idx < len(pages) and isinstance(pages[idx], dict):
        return pages[idx]
    return None


def _theme_widget_roots(main_window, scope: str) -> list[QWidget]:
    """可见工作区下用于单次主题树遍历的根节点。"""
    roots: list[QWidget] = []
    sidebar = getattr(main_window, "sidebar", None)
    if sidebar is not None:
        roots.append(sidebar)

    if scope in ("mqtt", "full"):
        mqtt_tm = getattr(main_window, "mqtt_tab_manager", None)
        if mqtt_tm is not None:
            roots.append(mqtt_tm)
        lcm = getattr(main_window, "left_container_manager", None)
        if lcm is not None:
            left = lcm.get_left_container()
            if left is not None:
                roots.append(left)

    return roots


def _apply_global_widget_style_constants() -> None:
    """更新类级 QSS 常量（与可见工作区无关，主题切换时必须执行）。"""
    add_row_style = themed_stylesheet("add_row_button")

    from components.table.points_table_ui import PointsTableUI

    PointsTableUI.ADD_BUTTON_STYLE = add_row_style
    PointsTableUI.CHECKBOX_STYLE = _checkbox_style()

    import components.common.edit_widget_styles as edit_styles

    edit_styles.EDIT_LINEEDIT_STYLE = edit_styles.get_edit_lineedit_style()
    edit_styles.EDIT_TEXTEDIT_STYLE = edit_styles.get_edit_textedit_style()
    edit_styles.EDIT_TABLE_DESCENDANT_LINEEDIT_QSS = edit_styles.get_edit_table_lineedit_qss()
    edit_styles.EDIT_TABLE_DESCENDANT_COMBOBOX_QSS = edit_styles.get_edit_table_combobox_qss()

    from components.table import checkbox_indicator

    checkbox_indicator.CHECKBOX_STYLE = checkbox_indicator.checkbox_stylesheet()
    checkbox_indicator.TABLE_VIEW_CHECKBOX_INDICATOR_QSS = (
        checkbox_indicator.table_view_checkbox_indicator_qss()
    )


def _apply_chrome_theme(main_window) -> None:
    """窗口壳层：主窗口、侧栏、右侧容器、分割条（与工作区无关）。"""
    sm = global_style_manager

    from utils.theme_styles import main_window_chrome_stylesheet

    main_window.update_window_corner_chrome(force=True)

    sidebar = getattr(main_window, "sidebar", None)
    if sidebar is not None:
        sidebar.setStyleSheet(sm.get_style("window", "sidebar"))
        sidebar.apply_theme()

    menu_btn = getattr(sidebar, "menu_btn", None) if sidebar is not None else None
    if menu_btn is not None:
        menu_btn.setStyleSheet(sm.get_style("button", "settings"))

    right_container = getattr(main_window, "right_container", None)
    if right_container is not None:
        right_container.setStyleSheet(sm.get_style("window", "right_container"))

    splitter = getattr(main_window, "main_splitter", None)
    if splitter is not None:
        splitter.setStyleSheet(main_splitter_stylesheet())
        hover_filter = getattr(main_window, "_main_splitter_hover_filter", None)
        if hover_filter is not None:
            hover_filter.refresh_theme()


def _apply_mqtt_workspace_theme(main_window, *, active_tab_only: bool) -> None:
    sm = global_style_manager

    lcm = getattr(main_window, "left_container_manager", None)
    if lcm is not None:
        left = lcm.get_left_container()
        if left is not None:
            left.setStyleSheet(sm.get_style("window", "left_container"))
        lcm.apply_theme()

        mqtt_tm = getattr(main_window, "mqtt_tab_manager", None)
        if mqtt_tm is not None:
            _refresh_tab_bar_surfaces(mqtt_tm, sm)
            mqtt_tm.update_tab_style()

    msm = getattr(main_window, "mqtt_status_manager", None)
    if msm is not None:
        msm.apply_theme()

    _refresh_mqtt_page_surfaces(main_window, active_only=active_tab_only)
    _refresh_device_detail_surfaces(main_window, active_only=active_tab_only)


def refresh_active_mqtt_workspace(main_window) -> None:
    """仅刷新当前活动 MQTT 页签工作区（页签切换补刷，不触及窗口壳层）。"""
    if main_window is None:
        return

    with stylesheet_batch():
        ctx = _build_theme_refresh_context()
        _apply_mqtt_workspace_theme(main_window, active_tab_only=True)
        for root in _theme_widget_roots(main_window, "mqtt"):
            refresh_themed_descendants(root, ctx, mode="targeted", widget_budget=-1)


def apply_app_theme(main_window, *, scope: ThemeScope = "auto") -> None:
    """应用主题。

    scope:
        auto — 刷新 MQTT 工作区（默认）
        full — 刷新全部 MQTT 页签
        shell — 仅窗口壳层（侧栏/分割条等）
        mqtt — 强制刷新 MQTT 工作区
    """
    if main_window is None:
        return

    from utils.rounded_tooltip import dismiss_app_hover_tooltip, dismiss_large_hover_text

    dismiss_app_hover_tooltip()
    dismiss_large_hover_text()

    if scope == "auto":
        scope = "mqtt"

    with stylesheet_batch():
        _apply_global_widget_style_constants()
        _apply_chrome_theme(main_window)

        if scope == "shell":
            _refresh_open_dialogs(main_window)
            from components.status_bar_detail_popup import refresh_status_bar_detail_theme

            refresh_status_bar_detail_theme()
            return

        ctx = _build_theme_refresh_context()
        active_only = scope != "full"

        if scope in ("mqtt", "full"):
            try:
                _apply_mqtt_workspace_theme(main_window, active_tab_only=active_only)
            except Exception:
                from utils.logger import global_logger
                global_logger.exception("刷新 MQTT 工作区主题失败")

        try:
            for root in _theme_widget_roots(main_window, scope):
                refresh_themed_descendants(root, ctx, mode="targeted", widget_budget=-1)
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("刷新子控件主题失败")

        try:
            _refresh_open_dialogs(main_window)
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("刷新弹窗主题失败")

        try:
            from components.status_bar_detail_popup import refresh_status_bar_detail_theme
            refresh_status_bar_detail_theme()
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("刷新状态栏详情弹窗主题失败")


def _refresh_mqtt_page_surfaces(main_window, *, active_only: bool = False) -> None:
    mqtt_tm = getattr(main_window, "mqtt_tab_manager", None)
    if mqtt_tm is None:
        return

    sm = global_style_manager
    surface = page_surface_stylesheet()
    other_radius = (
        "border-top-left-radius: 4px; border-top-right-radius: 4px; "
        "border-bottom-left-radius: 4px; border-bottom-right-radius: 4px;"
    )

    if active_only:
        page_items = []
        active = _active_tab_page_data(mqtt_tm)
        if active is not None:
            page_items.append(active)
    else:
        page_items = [
            p for p in (getattr(mqtt_tm, "tab_pages", []) or []) if isinstance(p, dict)
        ]

    for page_data in page_items:
        mqtt_page = page_data.get("mqtt_page")
        if isinstance(mqtt_page, QWidget):
            mqtt_page.setStyleSheet(sm.get_style("mqtt_page", "page"))
            from PyQt6.QtWidgets import QLabel

            content = mqtt_page.findChild(QWidget, "MqttMainContent")
            if content is not None:
                content.setStyleSheet(sm.get_style("mqtt_page", "right_content_container"))
            title = mqtt_page.findChild(QLabel, "MqttConfigTitle")
            if title is not None:
                title.setStyleSheet(sm.get_style("mqtt_page", "config_label"))

        mqtt_form = page_data.get("mqtt_form")
        if mqtt_form is not None:
            try:
                mqtt_form.apply_theme()
            except Exception:
                from utils.logger import global_logger
                global_logger.exception("刷新 MQTT 表单主题失败")

        for key in ("content_container", "points_content", "events_content", "other_page"):
            widget = page_data.get(key)
            if isinstance(widget, QWidget):
                if key == "other_page":
                    widget.setStyleSheet(page_surface_stylesheet(radius=other_radius))
                else:
                    widget.setStyleSheet(surface)

        splitter = page_data.get("main_splitter")
        if splitter is not None:
            splitter.setStyleSheet(splitter_handle_stylesheet(vertical=True))
        hover_filter = page_data.get("splitter_hover_filter")
        if hover_filter is not None:
            hover_filter.refresh_theme()

        from utils.log.ui.log_container_ui import LogContainerUI

        LogContainerUI.apply_theme(page_data)

        pill_style = sm.get_style("mqtt_page", "log_toggle_pill")
        tab_container = page_data.get("tab_container")
        if isinstance(tab_container, QWidget) and pill_style:
            from PyQt6.QtWidgets import QPushButton

            try:
                from sip import isdeleted
            except ImportError:
                isdeleted = None

            for pill in tab_container.findChildren(QPushButton, "MqttLogTogglePill"):
                if isdeleted is not None and isdeleted(pill):
                    continue
                try:
                    pill.setStyleSheet(pill_style)
                except RuntimeError:
                    pass


def _collect_other_pages(main_window) -> list:
    pages = []
    tab_manager = getattr(main_window, "mqtt_tab_manager", None)
    if tab_manager is None:
        return pages
    for page_data in getattr(tab_manager, "tab_pages", []) or []:
        if not isinstance(page_data, dict):
            continue
        other_page = page_data.get("other_page")
        if other_page is not None:
            pages.append(other_page)
    return pages


def _iter_other_pages(main_window, *, active_only: bool = False) -> list:
    if active_only:
        tab_manager = getattr(main_window, "mqtt_tab_manager", None)
        active = _active_tab_page_data(tab_manager)
        if active and active.get("other_page"):
            return [active["other_page"]]
        return []
    return _collect_other_pages(main_window)


def _refresh_device_detail_surfaces(
    main_window, *, active_only: bool = False
) -> None:
    """刷新测点/事件/服务详情页：根 surface + 注册表（无 findChildren 扫描）。"""
    from PyQt6.QtWidgets import QWidget

    from utils.theme_palette import page_surface_stylesheet

    other_radius = (
        "border-top-left-radius: 4px; border-top-right-radius: 4px; "
        "border-bottom-left-radius: 4px; border-bottom-right-radius: 4px;"
    )

    for other_page in _iter_other_pages(main_window, active_only=active_only):
        if not isinstance(other_page, QWidget):
            continue
        other_page.setStyleSheet(page_surface_stylesheet(radius=other_radius))
        _refresh_themed_registry(other_page)


def _checkbox_style() -> str:
    from components.table.checkbox_indicator import checkbox_stylesheet

    return checkbox_stylesheet()


def _refresh_open_dialogs(main_window) -> None:
    """主题切换时刷新仍打开的弹窗。"""
    from PyQt6.QtWidgets import QApplication, QDialog

    candidates = []
    if main_window is not None:
        candidates.extend(main_window.findChildren(QDialog))
    app = QApplication.instance()
    if app is not None:
        for w in app.topLevelWidgets():
            if isinstance(w, QDialog) and w not in candidates:
                candidates.append(w)

    for dlg in candidates:
        if not dlg.isVisible():
            continue
        apply_fn = getattr(dlg, "apply_theme", None)
        if not callable(apply_fn):
            continue
        try:
            apply_fn()
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("刷新弹窗主题失败: %r", dlg)
