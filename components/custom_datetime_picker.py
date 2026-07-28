from PyQt6.QtWidgets import (
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QListWidget,
    QListWidgetItem,
    QCalendarWidget,
    QDialog,
)
from PyQt6.QtCore import Qt, QDateTime, QTime, pyqtSignal

from components.dialogs.rounded_dialog_shell import RoundedDialogShellMixin


class CustomDateTimePicker(QFrame):
    """自定义日期时间选择器组件"""

    dateTimeChanged = pyqtSignal(QDateTime)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CustomDateTimePicker")
        self.current_datetime = QDateTime.currentDateTime()
        self.current_datetime.setTime(QTime(self.current_datetime.time().hour(), 0))
        self.init_ui()

    def init_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(8, 0, 8, 0)
        main_layout.setSpacing(0)

        self.datetime_label = QLabel(self.current_datetime.toString("yyyy-MM-dd HH:mm"), self)
        self.datetime_label.setObjectName("DateTimePickerLabel")
        self.datetime_label.setCursor(Qt.CursorShape.PointingHandCursor)
        main_layout.addWidget(self.datetime_label)

        self.setFixedHeight(25)
        self.setMinimumWidth(160)
        self.popup = None
        self.apply_theme()

    def apply_theme(self) -> None:
        from utils.theme_styles import (
            datetime_picker_container_stylesheet,
            datetime_picker_label_stylesheet,
        )

        self.setStyleSheet(datetime_picker_container_stylesheet(focused=self.hasFocus()))
        self.datetime_label.setStyleSheet(datetime_picker_label_stylesheet())
        if self.popup is not None and hasattr(self.popup, "apply_theme"):
            self.popup.apply_theme()

    def show_popup(self):
        if self.popup and self.popup.isVisible():
            self.popup.close()
            return

        self.popup = DateTimePopup(self)
        self.popup.setDateTime(self.current_datetime)
        self.popup.dateTimeSelected.connect(self.on_datetime_selected)
        self.popup.rejected.connect(self.on_popup_rejected)
        self.popup.apply_theme()

        global_pos = self.mapToGlobal(self.rect().bottomLeft())
        screen = self.screen()
        screen_geometry = screen.geometry()
        popup_size = self.popup.size()

        x = global_pos.x()
        y = global_pos.y() + 5

        x = max(screen_geometry.left(), min(x, screen_geometry.right() - popup_size.width()))
        y = max(screen_geometry.top(), y)

        if y + popup_size.height() > screen_geometry.bottom():
            y = max(screen_geometry.top(), global_pos.y() - popup_size.height() - 5)

        self.popup.move(x, y)
        self.popup.exec()

    def on_datetime_selected(self, datetime):
        self.current_datetime = datetime
        self.datetime_label.setText(datetime.toString("yyyy-MM-dd HH:mm"))
        self.dateTimeChanged.emit(datetime)
        self.popup.close()

    def on_popup_rejected(self):
        if self.popup:
            self.popup.close()

    def setDateTime(self, datetime):
        self.current_datetime = datetime
        self.datetime_label.setText(datetime.toString("yyyy-MM-dd HH:mm"))

    def dateTime(self):
        return self.current_datetime

    def focusInEvent(self, event):
        self.apply_theme()
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.apply_theme()
        super().focusOutEvent(event)

    def mousePressEvent(self, event):
        self.show_popup()
        super().mousePressEvent(event)


class DateTimePopup(RoundedDialogShellMixin, QDialog):
    """日期时间选择弹窗"""

    dateTimeSelected = pyqtSignal(QDateTime)
    shell_fill_token = "surface-elevated"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DateTimePopup")
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self._init_rounded_shell()
        self.current_datetime = QDateTime.currentDateTime()
        self.hour_list = None
        self.minute_list = None
        self.init_ui()

    def init_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.calendar = QCalendarWidget(self)
        self.calendar.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.NoHorizontalHeader)
        self.calendar.clicked.connect(self.on_date_changed)
        main_layout.addWidget(self.calendar)

        time_layout = QVBoxLayout()
        time_layout.setContentsMargins(5, 5, 5, 5)
        time_layout.setSpacing(5)

        time_select_layout = QHBoxLayout()
        time_select_layout.setContentsMargins(0, 0, 0, 0)
        time_select_layout.setSpacing(5)

        self.hour_list = self._create_time_list("时", 24, self.on_hour_changed)
        time_select_layout.addWidget(self.hour_list)

        self.minute_list = self._create_time_list("分", 60, self.on_minute_changed)
        time_select_layout.addWidget(self.minute_list)

        time_layout.addLayout(time_select_layout)

        button_layout = QHBoxLayout()
        button_layout.setContentsMargins(0, 5, 0, 0)
        button_layout.setSpacing(5)

        self.save_btn = QPushButton("保存")
        self.cancel_btn = QPushButton("取消")
        button_layout.addWidget(self.save_btn)
        button_layout.addWidget(self.cancel_btn)

        time_layout.addLayout(button_layout)
        main_layout.addLayout(time_layout)

        self.save_btn.clicked.connect(self.on_save_clicked)
        self.cancel_btn.clicked.connect(self.on_cancel_clicked)

        self.setFixedSize(350, 250)
        self.apply_theme()

    def apply_theme(self) -> None:
        from utils.theme_styles import (
            apply_themed_style,
            datetime_picker_calendar_stylesheet,
            datetime_picker_popup_stylesheet,
            datetime_picker_time_list_stylesheet,
        )

        self.setStyleSheet(datetime_picker_popup_stylesheet())
        self.calendar.setStyleSheet(datetime_picker_calendar_stylesheet())
        list_style = datetime_picker_time_list_stylesheet()
        if self.hour_list is not None:
            self.hour_list.setStyleSheet(list_style)
        if self.minute_list is not None:
            self.minute_list.setStyleSheet(list_style)
        apply_themed_style(self.save_btn, "primary_action")
        apply_themed_style(self.cancel_btn, "neutral_action")

    def setDateTime(self, datetime):
        self.current_datetime = datetime
        self.calendar.setSelectedDate(datetime.date())

        hour = datetime.time().hour()
        self.hour_list.setCurrentRow(hour)
        self.hour_list.scrollToItem(self.hour_list.item(hour), QListWidget.ScrollHint.PositionAtCenter)

        minute = datetime.time().minute()
        self.minute_list.setCurrentRow(minute)
        self.minute_list.scrollToItem(self.minute_list.item(minute), QListWidget.ScrollHint.PositionAtCenter)

    def on_date_changed(self, date):
        self.current_datetime.setDate(date)

    def on_hour_changed(self, item):
        hour = int(item.text())
        self.current_datetime.setTime(QTime(hour, self.current_datetime.time().minute()))

    def _create_time_list(self, title, max_value, click_handler):
        time_list = QListWidget(self)
        time_list.setFixedHeight(200)
        time_list.setFixedWidth(35)
        time_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        time_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        for i in range(max_value):
            item = QListWidgetItem(f"{i:02d}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            time_list.addItem(item)

        time_list.itemClicked.connect(click_handler)
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(time_list)
        return time_list

    def on_minute_changed(self, item):
        minute = int(item.text())
        self.current_datetime.setTime(QTime(self.current_datetime.time().hour(), minute))

    def on_save_clicked(self):
        self.dateTimeSelected.emit(self.current_datetime)
        self.close()

    def on_cancel_clicked(self):
        self.close()
