from __future__ import annotations

from PyQt6.QtCore import QDate, Qt, pyqtSignal
from PyQt6.QtGui import QTextCharFormat
from PyQt6.QtWidgets import QCalendarWidget, QDialog, QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from components.common.cursor_helper import apply_pointer_cursor
from utils.calendar_widget_helpers import polish_todo_calendar_navigation
from utils.color_utils import qcolor_from_css
from utils.component_theme_styles import (
    apply_todo_calendar_palette,
    build_todo_calendar_today_format,
    todo_date_picker_stylesheet,
    todo_popup_tokens,
)


class TodoDatePopup(QDialog):
    """待办截止日期选择（仅年月日），样式与待办清单一致。"""

    dateSelected = pyqtSignal(QDate)
    dateCleared = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TodoDatePickerPopup")
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.calendar = QCalendarWidget(self)
        self.calendar.setObjectName("TodoDatePickerCalendar")
        self.calendar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self.calendar.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.ShortDayNames)
        apply_pointer_cursor(self.calendar)
        self.calendar.clicked.connect(self.dateSelected.emit)
        self.calendar.currentPageChanged.connect(self._apply_today_format)
        layout.addWidget(self.calendar)

        footer = QFrame(self)
        footer.setObjectName("TodoDatePickerFooter")
        footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(10, 6, 10, 10)
        footer_layout.setSpacing(8)

        today_btn = QPushButton("今天", footer)
        today_btn.setObjectName("TodoDatePickerTodayBtn")
        apply_pointer_cursor(today_btn)
        today_btn.clicked.connect(lambda: self.dateSelected.emit(QDate.currentDate()))
        footer_layout.addWidget(today_btn)

        clear_btn = QPushButton("清除", footer)
        clear_btn.setObjectName("TodoDatePickerClearBtn")
        apply_pointer_cursor(clear_btn)
        clear_btn.clicked.connect(self.dateCleared.emit)
        footer_layout.addWidget(clear_btn)

        footer_layout.addStretch(1)
        layout.addWidget(footer)
        self.setFixedSize(276, 332)
        self.apply_theme()

    def set_date(self, date: QDate) -> None:
        if date.isValid():
            self.calendar.setSelectedDate(date)
        self._apply_today_format()

    def apply_theme(self) -> None:
        sheet = todo_date_picker_stylesheet()
        self.setStyleSheet(sheet)
        self.calendar.setStyleSheet(sheet)
        polish_todo_calendar_navigation(self.calendar)
        apply_todo_calendar_palette(self.calendar)
        self._apply_weekday_formats()
        self._apply_today_format()

    def _apply_today_format(self) -> None:
        today = QDate.currentDate()
        self.calendar.setDateTextFormat(today, build_todo_calendar_today_format())

    def _apply_weekday_formats(self) -> None:
        t = todo_popup_tokens()
        header = QTextCharFormat()
        header.setForeground(qcolor_from_css(t.text_secondary))
        for day in range(1, 8):
            self.calendar.setWeekdayTextFormat(Qt.DayOfWeek(day), header)
