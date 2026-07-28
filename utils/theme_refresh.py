"""主题子树刷新：注册表优先 + 分片 findChildren + 类型化处理器。"""

from __future__ import annotations

from typing import Literal, Optional

from PyQt6.QtWidgets import QLineEdit, QPushButton, QTableView, QWidget

from utils.theme_styles import (
    _THEMED_WIDGET_REGISTRY,
    _apply_style_to_widget,
    _refresh_themed_registry,
)

ThemeRefreshMode = Literal["registry", "targeted", "full"]

_TYPE_HANDLER_CLASSES: tuple[type, ...] | None = None
_SPECIAL_OBJECT_NAMES = frozenset({"MqttStatusBar"})


def _optional_import(path: str, name: str):
    try:
        module = __import__(path, fromlist=[name])
        return getattr(module, name)
    except Exception:
        return None


def _handler_widget_types() -> tuple[type, ...]:
    global _TYPE_HANDLER_CLASSES
    if _TYPE_HANDLER_CLASSES is not None:
        return _TYPE_HANDLER_CLASSES

    classes: list[type] = []
    for path, name in (
        ("components.window_controls", "WindowControls"),
        ("components.tree_selector", "TreeSelector"),
        ("components.service_points_multi_selector", "ServicePointsMultiSelector"),
        ("components.custom_scrollbar", "CustomScrollBar"),
        ("components.log.qt_virtual_log_list", "VirtualLogList"),
        ("components.virtual_file_card_list", "VirtualFileCardList"),
        ("components.custom_datetime_picker", "CustomDateTimePicker"),
        ("components.common.icon_button", "IconButton"),
        ("components.point_history_table", "PointHistoryTable"),
        ("components.table_loading_overlay", "TableLoadingOverlay"),
        ("utils.pages.empty_state", "PageEmptyStateWidget"),
        ("components.value_edit_widget", "ValueEditWidget"),
    ):
        cls = _optional_import(path, name)
        if cls is not None:
            classes.append(cls)
    _TYPE_HANDLER_CLASSES = tuple(classes)
    return _TYPE_HANDLER_CLASSES


def _is_targeted_widget(widget: QWidget) -> bool:
    if widget.property("_theme_style_key"):
        return True
    if widget.objectName() in _SPECIAL_OBJECT_NAMES:
        return True
    if isinstance(widget, QTableView):
        return True
    if isinstance(widget, QLineEdit):
        return bool(widget.property("_theme_style_key"))
    if isinstance(widget, QPushButton):
        return widget.text().strip() == "+" or bool(widget.property("_theme_style_key"))
    return isinstance(widget, _handler_widget_types())


def _collect_candidates(root: QWidget, mode: ThemeRefreshMode) -> list[QWidget]:
    items: list[QWidget] = []
    for widget in root.findChildren(QWidget):
        if widget in _THEMED_WIDGET_REGISTRY:
            continue
        if mode == "targeted" and not _is_targeted_widget(widget):
            continue
        items.append(widget)
    return items


def _handle_virtual_log_list(widget: QWidget) -> bool:
    from components.log.qt_virtual_log_list import VirtualLogList

    if not isinstance(widget, VirtualLogList):
        return False
    try:
        if hasattr(widget, "apply_theme"):
            widget.apply_theme()
            return True
        if hasattr(widget, "scroll_content"):
            from utils.theme_palette import surface_primary

            widget.scroll_content.setStyleSheet(f"background-color: {surface_primary()};")
            return True
    except Exception:
        from utils.logger import global_logger
        global_logger.exception("刷新 VirtualLogList 主题失败: %r", widget)
    return False


def _handle_by_type(widget: QWidget) -> bool:
    if _handle_virtual_log_list(widget):
        return True
    try:
        for cls in _handler_widget_types():
            if isinstance(widget, cls):
                if hasattr(widget, "apply_theme"):
                    widget.apply_theme()
                return True
    except Exception:
        from utils.logger import global_logger
        global_logger.exception("刷新控件类型主题失败: %r", widget)
    return False


def _apply_widget_theme(widget: QWidget, ctx) -> None:
    from PyQt6.QtWidgets import QLabel

    if widget in _THEMED_WIDGET_REGISTRY:
        return

    try:
        if _handle_by_type(widget):
            return

        if widget.objectName() == "MqttStatusBar":
            widget.setStyleSheet(ctx.status_bar_style)
            for label in widget.findChildren(QLabel):
                role_style = ctx.status_bar_roles.get(label.objectName())
                if role_style is not None:
                    label.setStyleSheet(role_style)
            return

        if isinstance(widget, QLineEdit):
            if widget.property("_theme_style_key") == "inline_search_field":
                widget.setStyleSheet(ctx.inline_search_style)
                try:
                    from components.common.inline_search_field import refresh_inline_search_field

                    refresh_inline_search_field(widget)
                except Exception:
                    pass
            return

        if isinstance(widget, QPushButton) and widget.text().strip() == "+":
            widget.setStyleSheet(ctx.add_row_style)
            return

        if isinstance(widget, QTableView):
            table_core = getattr(widget, "table_core", None)
            if table_core is not None and hasattr(table_core, "apply_table_theme"):
                table_core.apply_table_theme()
            else:
                from components.table_core_abstract import apply_table_view_chrome

                apply_table_view_chrome(widget)
                model = getattr(widget, "points_model", None)
                if model is not None and hasattr(model, "apply_theme"):
                    model.apply_theme()
            return

        _apply_style_to_widget(widget)
    except Exception:
        from utils.logger import global_logger
        global_logger.exception("刷新控件主题失败: %r", widget)


def refresh_themed_descendants(
    root: QWidget,
    ctx,
    *,
    mode: ThemeRefreshMode = "full",
    widget_budget: Optional[int] = None,
    offset: int = 0,
) -> tuple[int, int]:
    """刷新 root 下主题控件，返回 (next_offset, total_candidates)。"""
    _refresh_themed_registry(root)

    if mode == "registry":
        return 0, 0

    if widget_budget is None:
        from utils.runtime_tuning import theme_refresh_widget_budget

        widget_budget = theme_refresh_widget_budget()

    candidates = _collect_candidates(root, mode)
    total = len(candidates)

    if widget_budget < 0:
        end = total
    else:
        end = min(total, offset + max(0, widget_budget))

    for widget in candidates[offset:end]:
        _apply_widget_theme(widget, ctx)

    return end, total
