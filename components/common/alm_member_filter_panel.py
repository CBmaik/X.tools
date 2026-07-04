from __future__ import annotations

import os
from collections.abc import Callable

from PyQt6.QtCore import QDate, QDateTime, QEvent, QPoint, QRect, QRectF, QTime, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import (
    QCalendarWidget,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from components.custom_datetime_picker import CustomDateTimePicker
from components.http.alm_filter_store import (
    ALM_STATUS_OPTIONS,
    DEFAULT_SKIP_REQUEST_WITHOUT_MEMBERS,
    DEFAULT_STATUS_CATEGORIES,
    MEMBER_KIND_KEY,
    MEMBER_KIND_USER_GROUP,
    STATUS_LABEL_BY_CATEGORY,
    VALID_STATUS_CATEGORIES,
    member_record_identity,
    normalize_member_record,
)

from utils.qt_font_utils import ensure_positive_point_size

from .cursor_helper import apply_pointer_cursor
from .filter_checkbox import FilterCheckBox
from .icon_paint_utils import apply_icon_render_hints, paint_settings_gear_icon
from utils.color_utils import qcolor_from_css
from .member_avatar import MemberAvatarLabel, member_display_name
from .member_search_dropdown import MemberSearchDropdown
# 与 alm_filter_store 共用：界面中文，存储/API 为 to_do / in_progress / done
_FILTER_LABEL_TEXTS = (
    "状态",
    "成员",
    "创建日期",
    "最后更新时间",
)
_FILTER_CONTROL_HEIGHT = 28
_MEMBER_SETTINGS_BTN_SIZE = 26
_CREATIVES_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "creatives")
# 导入期不访问 QFontDatabase；首次创建筛选面板时再按字体度量计算。
_FILTER_LABEL_WIDTH_CACHE: int | None = None
_FILTER_LABEL_WIDTH_FALLBACK = 80


def _filter_label_column_width() -> int:
    """统一标签列宽，避免「最后更新时间」等较长文案被裁切。"""
    global _FILTER_LABEL_WIDTH_CACHE
    if _FILTER_LABEL_WIDTH_CACHE is not None:
        return _FILTER_LABEL_WIDTH_CACHE

    from PyQt6.QtWidgets import QApplication

    if QApplication.instance() is None:
        return _FILTER_LABEL_WIDTH_FALLBACK

    font = QFont()
    font.setPixelSize(12)
    font = ensure_positive_point_size(font, default_pt=9)
    metrics = QFontMetrics(font)
    _FILTER_LABEL_WIDTH_CACHE = (
        max(metrics.horizontalAdvance(text) for text in _FILTER_LABEL_TEXTS) + 8
    )
    return _FILTER_LABEL_WIDTH_CACHE


def _configure_filter_field_label(label: QLabel, text: str) -> None:
    label.setObjectName("AlmFilterFieldLabel")
    label.setText(text)
    label.setFixedWidth(_filter_label_column_width())
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    label.setWordWrap(False)


def _filter_combo_arrow_path() -> str:
    from utils.theme_manager import global_theme_manager

    filename = (
        "down_arrow.svg" if global_theme_manager.is_dark else "down_arrow_light.svg"
    )
    return os.path.abspath(os.path.join(_CREATIVES_DIR, filename)).replace("\\", "/")

def _filter_panel_stylesheet() -> str:
    from components.http.alm_list_styles import build_alm_filter_panel_style
    from utils.theme_manager import global_theme_manager

    return build_alm_filter_panel_style(
        global_theme_manager.tokens,
        _filter_combo_arrow_path(),
        is_dark=global_theme_manager.is_dark,
    )


class _FilterHintLabel(QLabel):
    def setText(self, text: str) -> None:  # type: ignore[override]
        normalized = str(text or "").strip()
        super().setText(normalized)
        self.setVisible(bool(normalized))


class _FilterToggleSwitch(QWidget):
    """筛选设置用轻量开关（与筛选区配色一致）。"""

    toggled = pyqtSignal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MemberFilterToggleSwitch")
        self.setFixedSize(30, 16)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._checked = DEFAULT_SKIP_REQUEST_WITHOUT_MEMBERS

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool) -> None:
        checked = bool(checked)
        if self._checked == checked:
            return
        self._checked = checked
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked)
            self.toggled.emit(self._checked)
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        _ = event
        from utils.theme_manager import global_theme_manager

        tokens = global_theme_manager.tokens
        painter = QPainter(self)
        apply_icon_render_hints(painter)
        track = QRectF(0.5, 2.5, self.width() - 1.0, self.height() - 5.0)
        radius = track.height() / 2.0
        if self._checked:
            painter.setPen(QPen(qcolor_from_css(tokens.accent_border), 1.0))
            painter.setBrush(qcolor_from_css(tokens.accent_soft))
            thumb_color = qcolor_from_css(tokens.accent)
        else:
            painter.setPen(QPen(qcolor_from_css(tokens.alm_filter_field_border), 1.0))
            painter.setBrush(qcolor_from_css(tokens.alm_filter_field_bg))
            thumb_color = qcolor_from_css(tokens.alm_filter_hint)
        painter.drawRoundedRect(track, radius, radius)
        thumb_d = track.height() - 4.0
        thumb_y = track.top() + 2.0
        thumb_x = track.right() - thumb_d - 2.0 if self._checked else track.left() + 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(thumb_color)
        painter.drawEllipse(QRectF(thumb_x, thumb_y, thumb_d, thumb_d))
        painter.end()


class _MemberFilterSettingsPopup(QFrame):
    """成员筛选设置：与成员输入框同风格的轻量浮层。"""

    switch_changed = pyqtSignal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("MemberFilterSettingsPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(False)
        self.setFixedHeight(_FILTER_CONTROL_HEIGHT)

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(8)

        self._label = QLabel("无成员时不请求:", self)
        self._label.setObjectName("MemberFilterSettingsLabel")
        row.addWidget(self._label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._switch = _FilterToggleSwitch(self)
        self._switch.toggled.connect(self.switch_changed.emit)
        row.addWidget(self._switch, 0, Qt.AlignmentFlag.AlignVCenter)

    def apply_theme(self) -> None:
        self.setStyleSheet(_filter_panel_stylesheet())

    def set_checked(self, checked: bool) -> None:
        self._switch.setChecked(checked)

    def isChecked(self) -> bool:
        return self._switch.isChecked()

    def show_near(self, anchor: QWidget) -> None:
        if anchor is None or not anchor.isVisible():
            return
        self.apply_theme()
        self.adjustSize()
        width = max(self.sizeHint().width(), 188)
        self.setFixedWidth(width)
        anchor_global = anchor.mapToGlobal(QPoint(0, 0))
        x = anchor_global.x() + anchor.width() - width
        y = anchor_global.y() - self.height() - 4
        screen = anchor.screen()
        if screen is not None:
            geo = screen.availableGeometry().adjusted(8, 8, -8, -8)
            x = max(geo.left(), min(x, geo.right() - width))
            y = max(geo.top(), min(y, geo.bottom() - self.height()))
        self.move(x, y)
        self.show()
        self.raise_()


class _MemberSearchSettingsButton(QWidget):
    """成员搜索框内右侧设置图标（矢量绘制）。"""

    clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MemberSearchSettingsButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(_MEMBER_SETTINGS_BTN_SIZE, _MEMBER_SETTINGS_BTN_SIZE)
        self._hovered = False

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def _icon_color(self) -> str:
        from utils.theme_manager import global_theme_manager

        tokens = global_theme_manager.tokens
        if self._hovered:
            return tokens.alm_filter_field_text
        return tokens.alm_filter_hint

    def paintEvent(self, event) -> None:  # noqa: N802
        _ = event
        painter = QPainter(self)
        paint_settings_gear_icon(
            painter,
            self.rect(),
            self._icon_color(),
            hovered=False,
            pad_ratio=0.14,
        )
        painter.end()


class _FilterDatePicker(CustomDateTimePicker):
    _PICKER_WIDTH = 118
    _CLEAR_BTN_MARGIN = 2

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmCreatedDatePicker")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(False)
        self._has_value = False
        self.setFixedHeight(22)
        self.setFixedWidth(self._PICKER_WIDTH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(4, 0, 16, 0)
            layout.setSpacing(0)
            layout.removeWidget(self.datetime_label)
            self.datetime_label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            self.datetime_label.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
            layout.addWidget(self.datetime_label, 1)
        self.clear_btn = QPushButton("×", self)
        self.clear_btn.setObjectName("AlmCreatedDateClearButton")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setFixedSize(16, 16)
        self.clear_btn.clicked.connect(self._on_clear_clicked)
        self.apply_picker_theme()
        self.clear()
        self._position_clear_button()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._position_clear_button()

    def _position_clear_button(self) -> None:
        if not hasattr(self, "clear_btn"):
            return
        btn = self.clear_btn
        x = max(0, self.width() - btn.width() - self._CLEAR_BTN_MARGIN)
        y = max(0, (self.height() - btn.height()) // 2)
        btn.move(x, y)
        btn.raise_()

    def apply_picker_theme(self, *, focused: bool = False) -> None:
        from components.http.alm_list_styles import build_alm_filter_date_picker_style
        from utils.theme_manager import global_theme_manager

        t = global_theme_manager.tokens
        self.setStyleSheet(
            build_alm_filter_date_picker_style(
                t,
                is_dark=global_theme_manager.is_dark,
                focused=focused,
            )
        )
        self.datetime_label.setStyleSheet(
            f"color: {t.alm_filter_field_text}; background: transparent; "
            "border: none; font-size: 12px;"
        )

    def focusInEvent(self, event) -> None:  # type: ignore[override]
        self.apply_picker_theme(focused=True)
        self.setFont(ensure_positive_point_size(self.font(), default_pt=12))
        QFrame.focusInEvent(self, event)

    def focusOutEvent(self, event) -> None:  # type: ignore[override]
        self.apply_picker_theme(focused=False)
        self.setFont(ensure_positive_point_size(self.font(), default_pt=12))
        QFrame.focusOutEvent(self, event)

    def clear(self) -> None:
        self._has_value = False
        self.current_datetime = QDateTime.currentDateTime()
        self.current_datetime.setTime(QTime(0, 0))
        self.datetime_label.setText("不限")
        if hasattr(self, "clear_btn"):
            self.clear_btn.setVisible(False)
        self._position_clear_button()

    def _on_clear_clicked(self) -> None:
        self.clear()
        self.dateTimeChanged.emit(self.current_datetime)

    def set_date_value(self, value: str) -> None:
        normalized = str(value or "").strip()
        if not normalized:
            self.clear()
            return

        parsed = QDate.fromString(normalized, "yyyy-MM-dd")
        if not parsed.isValid():
            self.clear()
            return

        self._has_value = True
        self.setDateTime(QDateTime(parsed, QTime(0, 0)))
        self.datetime_label.setText(parsed.toString("yyyy-MM-dd"))
        if hasattr(self, "clear_btn"):
            self.clear_btn.setVisible(True)
        self._position_clear_button()

    def date_value(self) -> str:
        if not self._has_value:
            return ""
        return self.dateTime().date().toString("yyyy-MM-dd")

    def show_popup(self) -> None:  # type: ignore[override]
        if self.popup and self.popup.isVisible():
            self.popup.close()
            return

        self.popup = _FilterDatePopup(self)
        self.popup.set_date(self.current_datetime.date())
        self.popup.dateSelected.connect(self._on_date_selected)

        global_pos = self.mapToGlobal(self.rect().bottomLeft())
        screen = self.screen()
        screen_geometry = screen.geometry() if screen is not None else self.window().screen().geometry()
        popup_size = self.popup.sizeHint()
        x = max(screen_geometry.left(), min(global_pos.x(), screen_geometry.right() - popup_size.width()))
        y = global_pos.y() + 5
        if y + popup_size.height() > screen_geometry.bottom():
            y = max(screen_geometry.top(), global_pos.y() - popup_size.height() - 5)
        self.popup.move(x, y)
        self.popup.exec()

    def _on_date_selected(self, date: QDate) -> None:
        self._has_value = True
        datetime = QDateTime(date, QTime(0, 0))
        self.current_datetime = datetime
        self.datetime_label.setText(date.toString("yyyy-MM-dd"))
        self.clear_btn.setVisible(True)
        self._position_clear_button()
        self.dateTimeChanged.emit(datetime)
        if self.popup is not None:
            self.popup.close()

    def on_datetime_selected(self, datetime):  # type: ignore[override]
        self._has_value = True
        self.current_datetime = datetime
        self.datetime_label.setText(datetime.date().toString("yyyy-MM-dd"))
        self.clear_btn.setVisible(True)
        self._position_clear_button()
        self.dateTimeChanged.emit(datetime)
        self.popup.close()


class _FilterDateTodayButton(QPushButton):
    """日历弹窗底部「今天」：左侧当前日期图标 + 文案。"""

    _ICON_SLOT = 28

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("今天", parent)
        self.setObjectName("TodayButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)

    def paintEvent(self, event) -> None:  # noqa: N802
        from components.common.icon_paint_utils import paint_calendar_today_icon
        from utils.color_utils import qcolor_from_css
        from utils.theme_manager import global_theme_manager

        del event
        painter = QPainter(self)
        tokens = global_theme_manager.tokens
        bg = tokens.popup_item_hover if self.underMouse() else tokens.calendar_bg
        bg_color = qcolor_from_css(bg)
        if bg_color.isValid():
            painter.fillRect(self.rect(), bg_color)
        border_color = qcolor_from_css(tokens.popup_border)
        if border_color.isValid():
            painter.setPen(QPen(border_color, 1))
            painter.drawLine(0, 0, self.width(), 0)

        accent = tokens.link_accent if self.isEnabled() else tokens.alm_filter_hint
        icon_rect = QRect(8, 0, self._ICON_SLOT, self.height())
        paint_calendar_today_icon(painter, icon_rect, accent)
        text_color = qcolor_from_css(accent)
        painter.setPen(text_color if text_color.isValid() else accent)
        painter.setFont(self.font())
        text_rect = QRect(self._ICON_SLOT, 0, self.width() - self._ICON_SLOT, self.height())
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            self.text(),
        )
        painter.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)


class _FilterDatePopup(QDialog):
    dateSelected = pyqtSignal(QDate)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        from utils.component_theme_styles import calendar_popup_stylesheet

        self.setStyleSheet(calendar_popup_stylesheet())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.calendar = QCalendarWidget(self)
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self.calendar.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.ShortDayNames)
        from utils.calendar_widget_helpers import polish_calendar_navigation

        polish_calendar_navigation(self.calendar)
        apply_pointer_cursor(self.calendar)
        self.calendar.clicked.connect(self.dateSelected.emit)
        self.calendar.currentPageChanged.connect(self._apply_today_format)
        layout.addWidget(self.calendar)

        today_btn = _FilterDateTodayButton(self)
        today_btn.setFixedHeight(36)
        apply_pointer_cursor(today_btn)
        today_btn.clicked.connect(self._go_today)
        layout.addWidget(today_btn)
        self.setFixedSize(276, 302)

    def _go_today(self) -> None:
        today = QDate.currentDate()
        self.calendar.setSelectedDate(today)
        self.calendar.setCurrentPage(today.year(), today.month())
        self._apply_today_format()
        self.dateSelected.emit(today)

    def _apply_today_format(self) -> None:
        from utils.component_theme_styles import build_alm_calendar_today_format

        self.calendar.setDateTextFormat(QDate.currentDate(), build_alm_calendar_today_format())

    def set_date(self, date: QDate) -> None:
        if date.isValid():
            self.calendar.setSelectedDate(date)
        self._apply_today_format()


class AlmMemberFilterPanel(QFrame):
    """Inline filter rows below the ALM toolbar; rows can be extended later."""

    # kind: "status" | "scope" | "date" | "reset"
    filters_changed = pyqtSignal(str)
    skip_request_without_members_changed = pyqtSignal(bool)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        search_callback: Callable[[str, MemberSearchDropdown, QLabel], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("AlmMemberFilterPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(False)
        self._search_callback = search_callback
        self._selected_members: list[dict[str, str]] = []
        self._user_group_records: list[dict[str, str]] = []
        self._user_group_member_uuids: dict[str, list[str]] = {}
        self._suppress_user_group_dropdown_once = False
        self._skip_request_without_members = DEFAULT_SKIP_REQUEST_WITHOUT_MEMBERS
        self._settings_popup = _MemberFilterSettingsPopup(self.window())

        self._page_search_text = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 6, 12, 6)
        root.setSpacing(0)

        self._rows_layout = QVBoxLayout()
        self._rows_layout.setSpacing(5)
        root.addLayout(self._rows_layout)

        self._status_checkboxes: dict[str, FilterCheckBox] = {}
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        status_label = QLabel()
        _configure_filter_field_label(status_label, "状态")
        status_row.addWidget(status_label, 0, Qt.AlignmentFlag.AlignVCenter)

        status_options = QHBoxLayout()
        status_options.setSpacing(14)
        status_options.setContentsMargins(0, 0, 0, 0)
        for label, category in ALM_STATUS_OPTIONS:
            checkbox = FilterCheckBox(label)
            checkbox.setObjectName("AlmStatusCheckbox")
            checkbox.setChecked(category in DEFAULT_STATUS_CATEGORIES)
            checkbox.stateChanged.connect(self._on_status_changed)
            self._status_checkboxes[category] = checkbox
            status_options.addWidget(
                checkbox,
                0,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )
        status_options.addStretch(1)
        status_row.addLayout(status_options, 1)
        member_row = QHBoxLayout()
        member_row.setSpacing(8)
        member_label = QLabel()
        _configure_filter_field_label(member_label, "成员")
        member_row.addWidget(member_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._member_field_combo = QComboBox()
        self._member_field_combo.setObjectName("AlmFilterFieldCombo")
        self._member_field_combo.addItems(["成员", "用户组"])
        self._member_field_combo.setFixedWidth(96)
        self._member_field_combo.setFixedHeight(_FILTER_CONTROL_HEIGHT)
        apply_pointer_cursor(self._member_field_combo)
        member_row.addWidget(self._member_field_combo, 0, Qt.AlignmentFlag.AlignVCenter)

        self._member_box = QFrame()
        self._member_box.setObjectName("MemberSearchBox")
        self._member_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._member_box.setAutoFillBackground(False)
        self._member_box.setFixedHeight(_FILTER_CONTROL_HEIGHT)
        self._member_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._member_box_layout = QHBoxLayout(self._member_box)
        self._member_box_layout.setContentsMargins(6, 1, 2, 1)
        self._member_box_layout.setSpacing(4)

        self._member_chips_host = QWidget(self._member_box)
        self._member_chips_host.setObjectName("MemberChipsHost")
        self._member_chips_host.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Fixed,
        )
        self._member_chips_layout = QHBoxLayout(self._member_chips_host)
        self._member_chips_layout.setContentsMargins(0, 0, 0, 0)
        self._member_chips_layout.setSpacing(4)
        self._member_box_layout.addWidget(
            self._member_chips_host,
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )

        self._member_input = QLineEdit()
        self._member_input.setPlaceholderText("搜索并添加成员")
        self._member_input.setMinimumWidth(120)
        self._member_input.setFixedHeight(20)
        self._member_input.installEventFilter(self)
        self._member_box_layout.addWidget(self._member_input, 1)
        self._member_settings_btn = _MemberSearchSettingsButton(self._member_box)
        self._member_settings_btn.clicked.connect(self._toggle_member_settings_popup)
        self._member_box_layout.addWidget(
            self._member_settings_btn,
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        self._settings_popup.switch_changed.connect(self._on_skip_request_without_members_changed)
        member_row.addWidget(self._member_box, 1)
        self._search_status = _FilterHintLabel("")
        self._search_status.setObjectName("AlmFilterHint")
        member_row.addWidget(self._search_status, 0, Qt.AlignmentFlag.AlignVCenter)

        self._member_dropdown = MemberSearchDropdown(self.window())
        self._member_dropdown.set_anchor(self._member_box)

        self._member_input.textChanged.connect(self._schedule_member_search)
        self._member_field_combo.currentIndexChanged.connect(self._on_member_field_changed)
        self._member_dropdown.member_selected.connect(self._select_member)

        date_row = QHBoxLayout()
        date_row.setSpacing(8)
        self._date_field_label = QLabel()
        _configure_filter_field_label(self._date_field_label, "创建日期")
        date_row.addWidget(self._date_field_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._created_date_box = QFrame()
        self._created_date_box.setObjectName("CreatedDateBox")
        self._created_date_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._created_date_box.setAutoFillBackground(False)
        self._created_date_box.setFixedHeight(_FILTER_CONTROL_HEIGHT)
        self._created_date_box.setFixedWidth(318)
        self._created_date_box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        created_layout = QHBoxLayout(self._created_date_box)
        created_layout.setContentsMargins(6, 2, 6, 2)
        created_layout.setSpacing(7)

        start_label = QLabel("开始")
        start_label.setObjectName("AlmCreatedDateBoundLabel")
        created_layout.addWidget(start_label)
        self._created_start_edit = self._build_date_picker()
        created_layout.addWidget(self._created_start_edit, 0)

        range_sep = QLabel("至")
        range_sep.setObjectName("AlmCreatedDateRangeSep")
        range_sep.setAlignment(Qt.AlignmentFlag.AlignCenter)
        created_layout.addWidget(range_sep)

        self._created_end_edit = self._build_date_picker()
        created_layout.addWidget(self._created_end_edit, 0)
        date_row.addWidget(self._created_date_box, 0)

        top_row = QHBoxLayout()
        top_row.setSpacing(14)
        top_row.addLayout(status_row, 1)
        separator = QLabel("|")
        separator.setObjectName("AlmFilterSectionSeparator")
        separator.setAlignment(Qt.AlignmentFlag.AlignCenter)
        separator.setFixedWidth(12)
        top_row.addWidget(separator, 0, Qt.AlignmentFlag.AlignVCenter)
        top_row.addLayout(date_row, 0)
        self._rows_layout.addLayout(top_row)
        self._rows_layout.addLayout(member_row)
        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(_filter_panel_stylesheet())
        for checkbox in self._status_checkboxes.values():
            checkbox.apply_theme()
        for picker in self.findChildren(_FilterDatePicker):
            picker.apply_picker_theme()
        if hasattr(self, "_member_settings_btn"):
            self._member_settings_btn.update()
        if hasattr(self, "_settings_popup"):
            self._settings_popup.apply_theme()

    def skip_request_without_members(self) -> bool:
        return bool(self._skip_request_without_members)

    def set_skip_request_without_members(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self._skip_request_without_members == enabled:
            self._settings_popup.set_checked(enabled)
            return
        self._skip_request_without_members = enabled
        self._settings_popup.set_checked(enabled)

    def _toggle_member_settings_popup(self) -> None:
        if self._settings_popup.isVisible():
            self._settings_popup.hide()
            return
        self._settings_popup.set_checked(self._skip_request_without_members)
        self._settings_popup.show_near(self._member_settings_btn)

    def _on_skip_request_without_members_changed(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self._skip_request_without_members == enabled:
            return
        self._skip_request_without_members = enabled
        self.skip_request_without_members_changed.emit(enabled)

    def selected_member_records(self) -> list[dict[str, str]]:
        return [dict(record) for record in self._selected_members]

    def selected_status_categories(self) -> list[str]:
        categories: list[str] = []
        for _label, category in ALM_STATUS_OPTIONS:
            checkbox = self._status_checkboxes.get(category)
            if checkbox is not None and checkbox.isChecked():
                categories.append(category)
        return categories

    def selected_created_date_range(self) -> tuple[str, str]:
        start = self._date_edit_value(self._created_start_edit)
        end = self._date_edit_value(self._created_end_edit)
        if start and end and start > end:
            start, end = end, start
        return start, end

    def set_status_categories(self, categories: list[str]) -> None:
        selected = {str(value).strip() for value in categories if str(value).strip() in VALID_STATUS_CATEGORIES}
        for category, checkbox in self._status_checkboxes.items():
            checkbox.blockSignals(True)
            checkbox.setChecked(category in selected)
            checkbox.blockSignals(False)

    def set_member_records(self, members: list[dict[str, str]]) -> None:
        self._selected_members = []
        seen: set[str] = set()
        for item in members:
            record = normalize_member_record(item)
            if record is None:
                continue
            identity = member_record_identity(record)
            if identity in seen:
                continue
            seen.add(identity)
            self._selected_members.append(record)
        self._render_member_chips()

    def set_created_date_range(self, start: str, end: str) -> None:
        self._set_date_edit_value(self._created_start_edit, start)
        self._set_date_edit_value(self._created_end_edit, end)

    def set_date_field_label(self, label: str) -> None:
        text = str(label or "").strip() or "创建日期"
        if hasattr(self, "_date_field_label"):
            _configure_filter_field_label(self._date_field_label, text)

    def set_user_group_records(self, groups: list[dict[str, str]]) -> None:
        records: list[dict[str, str]] = []
        member_uuids_by_group: dict[str, list[str]] = {}
        seen: set[str] = set()
        for item in groups:
            record = normalize_member_record(
                {
                    "name": str(item.get("name", "")).strip(),
                    "uuid": str(item.get("uuid", "")).strip(),
                    MEMBER_KIND_KEY: MEMBER_KIND_USER_GROUP,
                }
            )
            if record is None:
                continue
            identity = member_record_identity(record)
            if identity in seen:
                continue
            seen.add(identity)
            records.append(record)
            group_uuid = str(record.get("uuid", "")).strip()
            raw_members = item.get("members")
            member_uuids: list[str] = []
            if isinstance(raw_members, list):
                for member_id in raw_members:
                    member_uuid = str(member_id or "").strip()
                    if member_uuid and member_uuid not in member_uuids:
                        member_uuids.append(member_uuid)
            if group_uuid:
                member_uuids_by_group[group_uuid] = member_uuids
        records.sort(key=lambda record: str(record.get("name", "")))
        self._user_group_records = records
        self._user_group_member_uuids = member_uuids_by_group

    def member_uuids_for_user_group(self, group_uuid: str) -> list[str]:
        uuid = str(group_uuid or "").strip()
        if not uuid:
            return []
        return list(self._user_group_member_uuids.get(uuid, []))

    def eventFilter(self, watched, event):  # type: ignore[override]
        if watched is self._member_input:
            if event.type() == QEvent.Type.KeyPress:
                key = event.key()
                if (
                    key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete)
                    and not self._member_input.text().strip()
                    and self._selected_members
                ):
                    if self._remove_last_selected_member():
                        return True
            if event.type() == QEvent.Type.MouseButtonPress:
                if self._member_field_combo.currentIndex() == 1:
                    QTimer.singleShot(0, self._show_user_group_dropdown_from_input)
        return super().eventFilter(watched, event)

    def focus_search_input(self) -> None:
        self._member_input.setFocus()

    def page_search_text(self) -> str:
        """列表搜索词由工具栏维护；此处保留只读缓存供持久化快照兼容。"""
        return str(getattr(self, "_page_search_text", "")).strip()

    def set_page_search_text(self, text: str) -> None:
        self._page_search_text = str(text or "").strip()

    def _on_status_changed(self, _state: int) -> None:
        self._emit_filters_changed("status")

    def _on_member_field_changed(self, _index: int) -> None:
        self._member_input.clear()
        self._search_status.setText("")
        self._member_dropdown.hide_popup()
        self._member_dropdown.clear_results()

    def _build_date_picker(self) -> _FilterDatePicker:
        picker = _FilterDatePicker()
        picker.dateTimeChanged.connect(lambda _date_time: self._emit_filters_changed("date"))
        return picker

    def _date_edit_value(self, edit: _FilterDatePicker) -> str:
        return edit.date_value()

    def _set_date_edit_value(self, edit: _FilterDatePicker, value: str) -> None:
        edit.blockSignals(True)
        try:
            edit.set_date_value(value)
        finally:
            edit.blockSignals(False)

    def _emit_filters_changed(self, kind: str = "scope") -> None:
        self.filters_changed.emit(kind)

    def _find_member_index(self, identity: str) -> int | None:
        for index, record in enumerate(self._selected_members):
            if member_record_identity(record) == identity:
                return index
        return None

    def _remove_member(self, identity: str) -> None:
        index = self._find_member_index(identity)
        if index is not None:
            self._selected_members.pop(index)
            self._render_member_chips()
            self._emit_filters_changed("scope")
        self._member_input.setFocus()

    def _remove_last_selected_member(self) -> bool:
        if not self._selected_members:
            return False
        last_record = self._selected_members[-1]
        self._remove_member(member_record_identity(last_record))
        return True

    def _render_member_chips(self) -> None:
        while self._member_chips_layout.count():
            item = self._member_chips_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for record in self._selected_members:
            identity = member_record_identity(record)
            raw_name = str(record.get("name", "")).strip()
            key = str(record.get("key", "")).strip()
            tooltip_name = f"{raw_name}({key})" if raw_name and key and f"({key})" not in raw_name else raw_name
            chip_name = member_display_name(raw_name)
            chip = QFrame()
            chip.setObjectName("MemberChip")
            chip.setToolTip(
                tooltip_name if tooltip_name and tooltip_name != chip_name else ""
            )
            chip_layout = QHBoxLayout(chip)
            chip_layout.setContentsMargins(4, 1, 2, 1)
            chip_layout.setSpacing(4)
            chip.setFixedHeight(22)
            chip_layout.addWidget(MemberAvatarLabel(chip_name, size=16))
            chip_label = QLabel(chip_name)
            chip_label.setObjectName("MemberNameLabel")
            remove_btn = QPushButton("×")
            remove_btn.setFixedSize(14, 14)
            remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            remove_btn.clicked.connect(lambda _checked=False, value=identity: self._remove_member(value))
            chip_layout.addWidget(chip_label)
            chip_layout.addWidget(remove_btn)
            self._member_chips_layout.addWidget(chip)
        self._member_chips_host.setVisible(bool(self._selected_members))

    def _select_member(self, record: dict) -> None:
        normalized = normalize_member_record(record)
        if normalized is None:
            return
        identity = member_record_identity(normalized)
        if self._find_member_index(identity) is None:
            self._selected_members.append(normalized)
            self._render_member_chips()
            self._emit_filters_changed("scope")
        self._member_dropdown.hide_popup()
        self._member_dropdown.clear_results()
        self._search_status.setText("")
        self._suppress_user_group_dropdown_once = True
        self._member_input.clear()
        self._member_input.setFocus()
        QTimer.singleShot(0, self._allow_user_group_dropdown)

    def _allow_user_group_dropdown(self) -> None:
        self._suppress_user_group_dropdown_once = False

    def _show_user_group_dropdown_from_input(self) -> None:
        if self._suppress_user_group_dropdown_once:
            return
        self._show_user_group_dropdown(self._member_input.text().strip())

    def _show_user_group_dropdown(self, keyword: str = "") -> None:
        keyword_lower = str(keyword or "").strip().lower()
        rows = [
            {
                "name": record["name"],
                "uuid": record["uuid"],
                MEMBER_KIND_KEY: MEMBER_KIND_USER_GROUP,
                "display": record["name"],
            }
            for record in self._user_group_records
            if not keyword_lower or keyword_lower in record["name"].lower()
        ][:50]
        if rows:
            self._search_status.setText("")
            self._member_dropdown.set_results(rows)
        else:
            self._member_dropdown.hide_popup()
            self._member_dropdown.clear_results()
            self._search_status.setText("未搜索到用户组" if keyword_lower else "暂无用户组数据")

    def _schedule_member_search(self) -> None:
        keyword = self._member_input.text().strip()
        if self._member_field_combo.currentIndex() == 1:
            if self._suppress_user_group_dropdown_once:
                return
            self._show_user_group_dropdown(keyword)
            return
        if not keyword:
            self._search_status.setText("")
            self._member_dropdown.hide_popup()
            self._member_dropdown.clear_results()
            return
        self._member_dropdown.hide_popup()
        self._member_dropdown.clear_results()
        self._search_status.setText("搜索中...")
        if self._member_field_combo.currentIndex() == 1:
            keyword_lower = keyword.lower()
            rows = [
                {
                    "name": record["name"],
                    "uuid": record["uuid"],
                    MEMBER_KIND_KEY: MEMBER_KIND_USER_GROUP,
                    "display": record["name"],
                }
                for record in self._user_group_records
                if keyword_lower in record["name"].lower()
            ][:50]
            if rows:
                self._search_status.setText(f"匹配到 {len(rows)} 个用户组")
                self._member_dropdown.set_results(rows)
            else:
                self._search_status.setText("未搜索到用户组")
            return
        if self._search_callback is not None:
            self._search_callback(keyword, self._member_dropdown, self._search_status)
