"""QCalendarWidget 导航栏辅助（月份左右切换可见性）。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QCalendarWidget, QToolButton

from components.alm.theme_bridge.component_styles import (
    calendar_month_header_button_stylesheet,
    calendar_nav_button_stylesheet,
    todo_calendar_month_header_button_stylesheet,
    todo_calendar_nav_button_stylesheet,
)
from utils.qt_font_utils import ensure_positive_point_size


def polish_calendar_navigation(calendar: QCalendarWidget | None) -> None:
    """用高对比文字箭头替换系统深色图标，避免深色主题下看不清。"""
    if calendar is None:
        return

    nav_style = calendar_nav_button_stylesheet()
    glyphs = {
        "qt_calendar_prevmonth": "\u2039",
        "qt_calendar_nextmonth": "\u203a",
    }
    for name, text in glyphs.items():
        btn = calendar.findChild(QToolButton, name)
        if btn is None:
            continue
        btn.setIcon(QIcon())
        btn.setText(text)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        btn.setStyleSheet(nav_style)
        btn.setFont(ensure_positive_point_size(btn.font(), default_pt=15))

    month_btn = calendar.findChild(QToolButton, "qt_calendar_monthbutton")
    if month_btn is not None:
        month_btn.setStyleSheet(calendar_month_header_button_stylesheet())
        month_btn.setFont(ensure_positive_point_size(month_btn.font(), default_pt=12))

    year_btn = calendar.findChild(QToolButton, "qt_calendar_yearbutton")
    if year_btn is not None:
        year_btn.setFont(ensure_positive_point_size(year_btn.font(), default_pt=12))

    calendar.setFont(ensure_positive_point_size(calendar.font(), default_pt=12))


def polish_todo_calendar_navigation(calendar: QCalendarWidget | None) -> None:
    """待办日期弹窗：导航按钮配色与待办清单一致。"""
    if calendar is None:
        return

    nav_style = todo_calendar_nav_button_stylesheet()
    glyphs = {
        "qt_calendar_prevmonth": "\u2039",
        "qt_calendar_nextmonth": "\u203a",
    }
    for name, text in glyphs.items():
        btn = calendar.findChild(QToolButton, name)
        if btn is None:
            continue
        btn.setIcon(QIcon())
        btn.setText(text)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        btn.setStyleSheet(nav_style)
        btn.setFont(ensure_positive_point_size(btn.font(), default_pt=15))

    month_btn = calendar.findChild(QToolButton, "qt_calendar_monthbutton")
    if month_btn is not None:
        month_btn.setStyleSheet(todo_calendar_month_header_button_stylesheet())
        month_btn.setFont(ensure_positive_point_size(month_btn.font(), default_pt=12))

    year_btn = calendar.findChild(QToolButton, "qt_calendar_yearbutton")
    if year_btn is not None:
        year_btn.setStyleSheet(todo_calendar_month_header_button_stylesheet())
        year_btn.setFont(ensure_positive_point_size(year_btn.font(), default_pt=12))

    calendar.setFont(ensure_positive_point_size(calendar.font(), default_pt=12))
