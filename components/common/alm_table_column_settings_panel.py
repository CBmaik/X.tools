from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from components.common.alm_table_column_defs import (
    COLUMN_KEY_NUMBER,
    COLUMN_KEY_PRIMARY,
    DEFAULT_COLUMN_LABELS,
    TABLE_KEY_DEFECTS,
    TABLE_KEY_TEST_CASES,
    TABLE_KEY_TEST_PLANS,
    TABLE_KEY_TEST_PLAN_DETAIL,
    TABLE_KEY_WORK_ITEMS,
    DEFECT_COLUMN_LABELS,
    TEST_CASE_COLUMN_LABELS,
    TEST_PLAN_COLUMN_LABELS,
    TEST_PLAN_DETAIL_COLUMN_LABELS,
    WORK_ITEM_COLUMN_LABELS,
    default_column_order_for_table,
    default_hidden_keys_for_table,
    normalize_column_order,
    normalize_hidden_keys,
)
from components.common.filter_checkbox import FilterCheckBox
from components.common.icon_paint_utils import paint_drag_grip_icon

_COLUMN_KEY_ROLE = Qt.ItemDataRole.UserRole
_ROW_HEIGHT = 34
_AUTO_SCROLL_MARGIN = 20
_AUTO_SCROLL_STEP = 10


class _DropIndicatorLine(QWidget):
    """拖动时的插入位置指示线。"""

    def __init__(self, viewport: QWidget) -> None:
        super().__init__(viewport)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def move_to_y(self, y: int, width: int) -> None:
        self.setGeometry(8, max(0, y - 1), max(40, width - 16), 2)
        self.show()
        self.raise_()

    def paintEvent(self, event) -> None:  # noqa: N802
        from utils.theme_manager import global_theme_manager

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(global_theme_manager.tokens.accent)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(self.rect(), 1, 1)


class _DragGhost(QLabel):
    """跟随鼠标的拖动预览卡片。"""

    def __init__(self, text: str) -> None:
        super().__init__(
            text,
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setObjectName("AlmColumnDragGhost")
        self._apply_theme()

    def _apply_theme(self) -> None:
        from utils.theme_manager import global_theme_manager

        tokens = global_theme_manager.tokens
        self.setStyleSheet(
            f"QLabel#AlmColumnDragGhost {{"
            f"background: {tokens.alm_filter_panel_bg};"
            f"color: {tokens.alm_filter_field_text};"
            f"border: 1px solid {tokens.accent_border};"
            f"border-radius: 6px;"
            f"padding: 6px 12px;"
            f"font-size: 12px;"
            f"font-weight: 500;"
            f"}}"
        )

    def move_with_cursor(self, global_pos: QPoint) -> None:
        self.adjustSize()
        self.move(global_pos.x() + 14, global_pos.y() + 10)
        if not self.isVisible():
            self.show()


class _DragGrip(QWidget):
    """列设置行左侧拖动手柄（扩大可点击区域）。"""

    ZONE_WIDTH = 28

    def __init__(self, list_widget: "_ColumnSettingsList", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmColumnSettingsGrip")
        self._list = list_widget
        self._hovered = False
        self._pressed = False
        self.setFixedWidth(self.ZONE_WIDTH)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("按住拖动排序")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def sizeHint(self):  # noqa: N802
        from PyQt6.QtCore import QSize

        return QSize(self.ZONE_WIDTH, _ROW_HEIGHT)

    def _row_index(self) -> int:
        row_widget = self.parent()
        if not isinstance(row_widget, _ColumnSettingsRow):
            return -1
        return self._list.row_index_of(row_widget)

    def _is_active_row(self) -> bool:
        row = self._row_index()
        return row >= 0 and self._list.drag_from_index() == row

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        from PyQt6.QtGui import QBrush

        from utils.theme_manager import global_theme_manager

        tokens = global_theme_manager.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        zone = QRect(2, 4, self.width() - 4, self.height() - 8)
        if self._is_active_row() or self._pressed:
            fill = QColor(tokens.accent_soft)
            border = QColor(tokens.accent_border)
            painter.setPen(QPen(border, 1))
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(zone, 4, 4)
        elif self._hovered:
            fill = QColor(tokens.alm_filter_field_border)
            fill.setAlpha(48 if global_theme_manager.is_dark else 72)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(zone, 4, 4)

        icon_rect = zone.adjusted(4, 0, -4, 0)
        if self._is_active_row() or self._pressed or self._hovered:
            color = tokens.alm_table_header_icon_hover
        else:
            color = tokens.alm_filter_hint
        paint_drag_grip_icon(painter, icon_rect, color)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        row = self._row_index()
        if row < 0:
            return
        self._pressed = True
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.update()
        self._list.begin_row_drag(row, event.globalPosition().toPoint())
        event.accept()


class _ColumnSettingsList(QListWidget):
    """列设置列表：拖动时显示指示线与预览，松手后数据重排。"""

    row_order_changed = pyqtSignal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmColumnSettingsList")
        self.setDragDropMode(QListWidget.DragDropMode.NoDragDrop)
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setSpacing(2)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self._drag_from: int | None = None
        self._drop_to: int | None = None
        self._app_filter_installed = False
        self._drop_line = _DropIndicatorLine(self.viewport())
        self._ghost: _DragGhost | None = None

    def row_index_of(self, row_widget: QWidget) -> int:
        for index in range(self.count()):
            if self.itemWidget(self.item(index)) is row_widget:
                return index
        return -1

    def drag_from_index(self) -> int | None:
        return self._drag_from

    def begin_row_drag(self, from_row: int, global_pos: QPoint) -> None:
        if from_row < 0 or from_row >= self.count():
            return
        self._drag_from = from_row
        self._drop_to = from_row
        self._set_row_dragging(from_row, True)
        label = self._row_label(from_row)
        self._ghost = _DragGhost(label)
        self._ghost.move_with_cursor(global_pos)
        app = QApplication.instance()
        if app is not None:
            app.setOverrideCursor(Qt.CursorShape.ClosedHandCursor)
            if not self._app_filter_installed:
                app.installEventFilter(self)
                self._app_filter_installed = True
        self._update_drop_visuals(global_pos)
        self.viewport().update()

    def update_row_drag(self, global_pos: QPoint) -> None:
        if self._drag_from is None:
            return
        if self._ghost is not None:
            self._ghost.move_with_cursor(global_pos)
        self._auto_scroll(global_pos)
        drop_to = self._resolve_drop_index(global_pos)
        if self._drop_to != drop_to:
            self._drop_to = drop_to
        self._update_drop_visuals(global_pos)

    def finish_row_drag(self) -> None:
        if self._drag_from is None:
            self._clear_drag_state()
            return
        from_row = self._drag_from
        to_row = self._drop_to if self._drop_to is not None else from_row
        self._clear_drag_state()
        if from_row == to_row or from_row < 0 or to_row < 0:
            return
        keys = self._column_keys()
        if from_row >= len(keys) or to_row >= len(keys):
            return
        key = keys.pop(from_row)
        keys.insert(to_row, key)
        self.row_order_changed.emit(keys)

    def _clear_drag_state(self) -> None:
        if self._drag_from is not None:
            self._set_row_dragging(self._drag_from, False)
        self._drag_from = None
        self._drop_to = None
        self._drop_line.hide()
        if self._ghost is not None:
            self._ghost.hide()
            self._ghost.deleteLater()
            self._ghost = None
        app = QApplication.instance()
        if app is not None:
            if self._app_filter_installed:
                app.removeEventFilter(self)
                self._app_filter_installed = False
            app.restoreOverrideCursor()
        self._clear_row_highlights()
        self.viewport().update()

    def _resolve_drop_index(self, global_pos: QPoint) -> int:
        local_y = self.viewport().mapFromGlobal(global_pos).y()
        if self.count() == 0:
            return 0
        for index in range(self.count()):
            item = self.item(index)
            if item is None:
                continue
            rect = self.visualItemRect(item)
            if not rect.isValid():
                continue
            if local_y < rect.center().y():
                return index
        return self.count() - 1

    def _drop_line_y(self, drop_to: int) -> int:
        if self.count() == 0:
            return 0
        drop_to = max(0, min(drop_to, self.count() - 1))
        item = self.item(drop_to)
        if item is None:
            return 0
        rect = self.visualItemRect(item)
        if self._drag_from is not None and drop_to > self._drag_from:
            return rect.bottom() - 1
        return rect.top()

    def _auto_scroll(self, global_pos: QPoint) -> None:
        local = self.viewport().mapFromGlobal(global_pos)
        scrollbar = self.verticalScrollBar()
        if local.y() < _AUTO_SCROLL_MARGIN:
            scrollbar.setValue(scrollbar.value() - _AUTO_SCROLL_STEP)
        elif local.y() > self.viewport().height() - _AUTO_SCROLL_MARGIN:
            scrollbar.setValue(scrollbar.value() + _AUTO_SCROLL_STEP)

    def _update_drop_visuals(self, global_pos: QPoint) -> None:
        if self._drop_to is None:
            self._drop_line.hide()
            return
        line_y = self._drop_line_y(self._drop_to)
        self._drop_line.move_to_y(line_y, self.viewport().width())

    def _row_label(self, index: int) -> str:
        row = self.itemWidget(self.item(index))
        if isinstance(row, _ColumnSettingsRow):
            return row.label_text()
        return ""

    def _set_row_dragging(self, index: int, dragging: bool) -> None:
        row = self.itemWidget(self.item(index))
        if isinstance(row, _ColumnSettingsRow):
            row.set_dragging(dragging)

    def _clear_row_highlights(self) -> None:
        for index in range(self.count()):
            row = self.itemWidget(self.item(index))
            if isinstance(row, _ColumnSettingsRow):
                row.set_dragging(False)

    def _column_keys(self) -> list[str]:
        keys: list[str] = []
        for index in range(self.count()):
            item = self.item(index)
            if item is None:
                continue
            row = self.itemWidget(item)
            if isinstance(row, _ColumnSettingsRow):
                keys.append(row.column_key)
                continue
            key = str(item.data(_COLUMN_KEY_ROLE) or "").strip()
            if key:
                keys.append(key)
        return keys

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if self._drag_from is None:
            return False
        if event.type() == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            self.update_row_drag(event.globalPosition().toPoint())
            return True
        if (
            event.type() == QEvent.Type.MouseButtonRelease
            and isinstance(event, QMouseEvent)
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.finish_row_drag()
            return True
        return False


class _ColumnSettingsRow(QWidget):
    def __init__(
        self,
        key: str,
        label: str,
        *,
        visible: bool,
        list_widget: _ColumnSettingsList,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.column_key = key
        self._label_text = label
        self.setObjectName("AlmColumnSettingsRow")
        self._dragging = False
        self._hovered = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 10, 2)
        layout.setSpacing(4)

        grip = _DragGrip(list_widget, self)
        layout.addWidget(grip, 0, Qt.AlignmentFlag.AlignVCenter)

        self._checkbox = FilterCheckBox("", self)
        self._checkbox.setChecked(visible)
        if key == COLUMN_KEY_PRIMARY:
            self._checkbox.setEnabled(False)
            self._checkbox.setToolTip("首列不可隐藏")
        layout.addWidget(self._checkbox, 0, Qt.AlignmentFlag.AlignVCenter)

        self._name_label = QLabel(label)
        self._name_label.setObjectName("AlmColumnSettingsLabel")
        layout.addWidget(self._name_label, 1)

        self._apply_row_style()

    def label_text(self) -> str:
        return self._label_text

    def sizeHint(self):  # noqa: N802
        from PyQt6.QtCore import QSize

        return QSize(super().sizeHint().width(), _ROW_HEIGHT)

    def enterEvent(self, event) -> None:  # noqa: N802
        if not self._dragging:
            self._hovered = True
            self._apply_row_style()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._apply_row_style()
        super().leaveEvent(event)

    def set_dragging(self, dragging: bool) -> None:
        if self._dragging == dragging:
            return
        self._dragging = dragging
        self.setEnabled(not dragging)
        self._apply_row_style()

    def _apply_row_style(self) -> None:
        from utils.theme_manager import global_theme_manager

        tokens = global_theme_manager.tokens
        if self._dragging:
            self.setStyleSheet(
                f"QWidget#AlmColumnSettingsRow {{"
                f"background: transparent;"
                f"border: 1px dashed {tokens.alm_filter_field_border};"
                f"border-radius: 4px;"
                f"}}"
                f"QLabel#AlmColumnSettingsLabel {{"
                f"color: {tokens.alm_filter_hint};"
                f"}}"
            )
            return
        if self._hovered:
            hover_bg = tokens.alm_member_card_hover_bg
            self.setStyleSheet(
                f"QWidget#AlmColumnSettingsRow {{"
                f"background: {hover_bg};"
                f"border: 1px solid transparent;"
                f"border-radius: 4px;"
                f"}}"
            )
            return
        self.setStyleSheet("")

    def is_visible(self) -> bool:
        return self._checkbox.isChecked()


class AlmTableColumnSettingsPanel(QFrame):
    """列显隐与排序设置浮层。"""

    layout_applied = pyqtSignal(list, list)

    def __init__(
        self,
        *,
        table_key: str,
        primary_label: str,
        order: list[str],
        hidden: set[str],
        parent=None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("AlmColumnSettingsPanel")
        self._table_key = table_key
        self._primary_label = primary_label
        self._order = normalize_column_order(order, table_key=table_key)
        self._hidden = normalize_hidden_keys(hidden)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        title = QLabel("列设置")
        title.setObjectName("AlmColumnSettingsTitle")
        root.addWidget(title)

        hint = QLabel("拖动手柄调整顺序，取消勾选可隐藏列")
        hint.setObjectName("AlmColumnSettingsHint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self._list = _ColumnSettingsList(self)
        self._list.row_order_changed.connect(self._on_row_order_changed)
        root.addWidget(self._list, 1)

        self._populate_list()
        self._apply_theme()

        button_row = QHBoxLayout()
        button_row.setSpacing(8)
        button_row.addStretch(1)
        reset_btn = QPushButton("重置")
        reset_btn.setObjectName("AlmColumnSettingsResetBtn")
        reset_btn.clicked.connect(self._on_reset)
        apply_btn = QPushButton("确定")
        apply_btn.setObjectName("AlmColumnSettingsApplyBtn")
        apply_btn.clicked.connect(self._on_apply)
        button_row.addWidget(reset_btn)
        button_row.addWidget(apply_btn)
        root.addLayout(button_row)

    def _labels(self) -> dict[str, str]:
        if self._table_key == TABLE_KEY_TEST_PLAN_DETAIL:
            return dict(TEST_PLAN_DETAIL_COLUMN_LABELS)
        if self._table_key == TABLE_KEY_TEST_CASES:
            return dict(TEST_CASE_COLUMN_LABELS)
        labels = dict(DEFAULT_COLUMN_LABELS)
        if self._table_key == TABLE_KEY_TEST_PLANS:
            labels.update(TEST_PLAN_COLUMN_LABELS)
        elif self._table_key == TABLE_KEY_WORK_ITEMS:
            labels.update(WORK_ITEM_COLUMN_LABELS)
        elif self._table_key == TABLE_KEY_DEFECTS:
            labels.update(DEFECT_COLUMN_LABELS)
        labels[COLUMN_KEY_PRIMARY] = self._primary_label
        return labels

    def _collect_hidden_from_list(self) -> set[str]:
        hidden: set[str] = set()
        for index in range(self._list.count()):
            row = self._list.itemWidget(self._list.item(index))
            if isinstance(row, _ColumnSettingsRow) and not row.is_visible():
                hidden.add(row.column_key)
        return hidden

    def _on_row_order_changed(self, keys: list[str]) -> None:
        self._hidden = self._collect_hidden_from_list()
        self._order = normalize_column_order(keys, table_key=self._table_key)
        self._populate_list()

    def _populate_list(self) -> None:
        self._list._clear_drag_state()
        self._list.clear()
        labels = self._labels()
        for key in self._order:
            item = QListWidgetItem(self._list)
            item.setData(_COLUMN_KEY_ROLE, key)
            row = _ColumnSettingsRow(
                key,
                labels.get(key, key),
                visible=key not in self._hidden,
                list_widget=self._list,
                parent=self._list,
            )
            item.setSizeHint(row.sizeHint())
            self._list.addItem(item)
            self._list.setItemWidget(item, row)

    def _on_reset(self) -> None:
        self._order = list(default_column_order_for_table(self._table_key))
        self._hidden = default_hidden_keys_for_table(self._table_key)
        self._populate_list()

    def _on_apply(self) -> None:
        order: list[str] = []
        hidden: list[str] = []
        for index in range(self._list.count()):
            item = self._list.item(index)
            row = self._list.itemWidget(item)
            key = ""
            if isinstance(row, _ColumnSettingsRow):
                key = row.column_key
                if not row.is_visible():
                    hidden.append(key)
            else:
                key = str(item.data(_COLUMN_KEY_ROLE) or "").strip()
            if key:
                order.append(key)
        if self._table_key == TABLE_KEY_TEST_CASES:
            if COLUMN_KEY_NUMBER not in order:
                order.insert(0, COLUMN_KEY_NUMBER)
        elif COLUMN_KEY_PRIMARY not in order:
            order.insert(0, COLUMN_KEY_PRIMARY)
        self.layout_applied.emit(
            normalize_column_order(order, table_key=self._table_key),
            hidden,
        )
        self.close()

    def _apply_theme(self) -> None:
        from components.http import alm_list_styles

        self.setStyleSheet(alm_list_styles.alm_column_settings_panel_style())

    def closeEvent(self, event) -> None:  # noqa: N802
        self._list._clear_drag_state()
        super().closeEvent(event)

    def show_below(self, anchor: QWidget) -> None:
        self.adjustSize()
        global_pos = anchor.mapToGlobal(anchor.rect().bottomRight())
        panel_width = max(300, self.sizeHint().width())
        panel_height = min(420, max(280, self.sizeHint().height()))
        self.resize(panel_width, panel_height)
        self.move(global_pos.x() - panel_width, global_pos.y() + 4)
        self.show()
        self.raise_()
        self.activateWindow()
