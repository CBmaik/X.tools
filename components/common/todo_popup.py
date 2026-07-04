from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QDate, QEvent, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QFont,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRegion,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from components.common.cursor_helper import apply_pointer_cursor
from components.common.draggable_popup import (
    DraggablePopupHeader,
    DraggablePopupMixin,
    clamp_popup_to_screen,
)
from components.common.filter_checkbox import FilterCheckBox
from components.common.icon_paint_utils import apply_icon_render_hints, icon_geometry, stroke_pen
from components.common.todo_date_popup import TodoDatePopup
from components.common_menu import CommonMenu
from components.custom_scroll_area import CustomScrollArea
from utils.color_utils import qcolor_from_css
from utils.component_theme_styles import (
    todo_popup_is_dark,
    todo_popup_stylesheet,
    todo_popup_tokens,
)
from utils.qt_font_utils import ensure_positive_point_size
from utils.todo_store import (
    ALL_GROUP_ID,
    ALL_GROUP_LABEL,
    TodoGroup,
    TodoItem,
    add_group,
    add_todo,
    clear_completed,
    delete_group,
    get_active_group_id,
    has_completed,
    is_all_group,
    load_groups,
    load_todos,
    pending_count,
    rename_group,
    set_active_group_id,
    set_todo_due_date,
    set_todo_group_id,
    toggle_todo,
    update_todo_text,
)

_POPUP_MIN_W = 300
_POPUP_MAX_W = 440
_POPUP_PREF_W = 380
_SHADOW_PAD = 8
_GLASS_RADIUS = 16
_WINDOW_RADIUS = _GLASS_RADIUS + _SHADOW_PAD
_LIST_MIN_H = 72
_LIST_MAX_H = 280
_LIST_RADIUS = 12
_ROW_MIN_H = 36
_HEADER_H = 32
_INPUT_H = 32
_INPUT_CONTROL_H = 24
_INLINE_EDIT_H = 24
_TABS_INNER_H = 28
_TAB_SHELL_H = 32
_FOOTER_H = 28
_CHECKBOX_W = FilterCheckBox.INDICATOR_SIZE + FilterCheckBox.PADDING_RIGHT
_TIME_BTN_SIZE = 26
_ROW_ACTION_H = _TIME_BTN_SIZE
_TEXT_TOP_INSET = 5
_MINIMIZED_W = 72
_MINIMIZED_H = 36
_CHIP_RADIUS = 12
_DRAG_THRESHOLD_PX = 5


class _TodoGlassPanel(QFrame):
    """半透明圆角底板，仅在本控件 rect 内绘制，避免分层窗口越界。"""

    def __init__(self, popup: "TodoPopup", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._popup = popup
        self.setObjectName("TodoPopupGlass")

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, _GLASS_RADIUS, _GLASS_RADIUS)

        tokens = todo_popup_tokens()
        is_dark = todo_popup_is_dark()
        fill = qcolor_from_css(tokens.popup_bg)
        fill.setAlpha(208 if is_dark else 228)
        painter.fillPath(path, QBrush(fill))

        gloss = QLinearGradient(0.0, rect.top(), 0.0, rect.top() + rect.height() * 0.42)
        top_gloss = qcolor_from_css("#ffffff")
        top_gloss.setAlpha(48 if is_dark else 72)
        bottom_gloss = qcolor_from_css("#ffffff")
        bottom_gloss.setAlpha(0)
        gloss.setColorAt(0.0, top_gloss)
        gloss.setColorAt(1.0, bottom_gloss)
        painter.fillPath(path, QBrush(gloss))

        border = qcolor_from_css(tokens.popup_border)
        border.setAlpha(150 if is_dark else 170)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        super().paintEvent(event)


class _TodoMinimizedChip(QFrame):
    """缩小后的可拖动「待办」按钮，点击展开面板。"""

    expand_requested = pyqtSignal()

    def __init__(self, popup: "TodoPopup", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._popup = popup
        self.setObjectName("TodoPopupMinimizedChip")
        self.setFixedSize(_MINIMIZED_W, _MINIMIZED_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._press_global = QPoint()
        self._moved = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._label = QLabel("待办", self)
        self._label.setObjectName("TodoPopupMinimizedLabel")
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self._label)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, _CHIP_RADIUS, _CHIP_RADIUS)

        tokens = todo_popup_tokens()
        is_dark = todo_popup_is_dark()
        fill = qcolor_from_css(tokens.popup_bg)
        fill.setAlpha(208 if is_dark else 228)
        painter.fillPath(path, QBrush(fill))

        gloss = QLinearGradient(0.0, rect.top(), 0.0, rect.top() + rect.height() * 0.42)
        top_gloss = qcolor_from_css("#ffffff")
        top_gloss.setAlpha(48 if is_dark else 72)
        bottom_gloss = qcolor_from_css("#ffffff")
        bottom_gloss.setAlpha(0)
        gloss.setColorAt(0.0, top_gloss)
        gloss.setColorAt(1.0, bottom_gloss)
        painter.fillPath(path, QBrush(gloss))

        border = qcolor_from_css(tokens.popup_border)
        border.setAlpha(150 if is_dark else 170)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        super().paintEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._moved = False
            self._popup.start_drag(self._press_global)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            global_pos = event.globalPosition().toPoint()
            if (
                not self._moved
                and (global_pos - self._press_global).manhattanLength() >= _DRAG_THRESHOLD_PX
            ):
                self._moved = True
            self._popup.update_drag(global_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._popup.stop_drag()
            if not self._moved:
                self.expand_requested.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _TodoListViewport(QWidget):
    """圆角裁剪列表视口，避免滚动时内容超出圆角区域。"""

    def __init__(self, radius: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._radius = radius

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), self._radius, self._radius)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))


def _is_due_date_overdue(due_date: str) -> bool:
    parsed = QDate.fromString(str(due_date or "").strip(), "yyyy-MM-dd")
    return parsed.isValid() and parsed < QDate.currentDate()


class _TodoDueDateLabel(QLabel):
    """已设置截止日期时可点击，用于修改或清除。"""

    clicked = pyqtSignal()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _TodoTimeButton(QPushButton):
    """无截止日期时显示：简洁表盘图标，点击设置日期。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TodoPopupTimeBtn")
        self.setFixedSize(_TIME_BTN_SIZE, _TIME_BTN_SIZE)
        self.setFlat(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hovered = False
        self.setMouseTracking(True)

    def refresh_theme(self) -> None:
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        apply_icon_render_hints(painter)
        cx, cy, r = icon_geometry(self.rect(), 13, pad_ratio=0.24)
        t = todo_popup_tokens()
        color = qcolor_from_css(t.accent if self._hovered else t.text_secondary)
        if not color.isValid():
            color = qcolor_from_css(t.text_primary)
        pen = stroke_pen(color, 1.45)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        dial = QRectF(cx - r * 0.78, cy - r * 0.78, r * 1.56, r * 1.56)
        painter.drawEllipse(dial)
        painter.drawLine(QPointF(cx, cy), QPointF(cx, cy - r * 0.42))
        painter.drawLine(QPointF(cx, cy), QPointF(cx + r * 0.34, cy + r * 0.1))
        painter.end()


class _TodoMoveButton(QPushButton):
    """点击选择目标分组。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TodoPopupMoveBtn")
        self.setFixedSize(_TIME_BTN_SIZE, _TIME_BTN_SIZE)
        self.setFlat(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("更改分组")
        self._hovered = False
        self.setMouseTracking(True)

    def refresh_theme(self) -> None:
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        apply_icon_render_hints(painter)
        cx, cy, r = icon_geometry(self.rect(), 13, pad_ratio=0.24)
        t = todo_popup_tokens()
        color = qcolor_from_css(t.accent if self._hovered else t.text_secondary)
        if not color.isValid():
            color = qcolor_from_css(t.text_primary)
        pen = stroke_pen(color, 1.35)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        bar_w = r * 0.46
        bar_h = r * 0.5
        gap = r * 0.2
        total_w = bar_w * 2 + gap
        start_x = cx - total_w * 0.5
        for index in range(2):
            left = start_x + index * (bar_w + gap)
            rect = QRectF(left, cy - bar_h * 0.5, bar_w, bar_h)
            painter.drawRoundedRect(rect, 2.0, 2.0)
        painter.end()


class _TodoItemLabel(QLabel):
    """待办正文，双击进入编辑。"""

    edit_requested = pyqtSignal()

    def __init__(self, text: str, *, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("TodoPopupItemText")
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setToolTip("双击编辑")

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.edit_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _TodoItemEdit(QLineEdit):
    """行内编辑待办内容。"""

    cancel_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TodoPopupItemEdit")
        self.setFixedHeight(_INLINE_EDIT_H)
        self.hide()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.cancel_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class _TodoRow(QWidget):
    toggled = pyqtSignal(str, bool)
    due_date_changed = pyqtSignal(str, str)
    text_changed = pyqtSignal(str, str)
    group_changed = pyqtSignal(str, str)

    def __init__(self, item: TodoItem, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.todo_id = item.id
        self._group_id = item.group_id
        self._groups: list[TodoGroup] = []
        self._due_date = ""
        self._edit_original = item.text
        self._date_popup: TodoDatePopup | None = None
        self.setObjectName("TodoPopupRow")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_group_menu)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 8, 6)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        box = FilterCheckBox("", self)
        box.blockSignals(True)
        box.setChecked(item.done)
        box.blockSignals(False)
        box.setFixedSize(_CHECKBOX_W, FilterCheckBox.INDICATOR_SIZE)
        box.apply_theme(contrast_popup=True)
        box.toggled.connect(lambda checked, tid=item.id: self.toggled.emit(tid, checked))

        self._leading = QWidget(self)
        self._leading.setObjectName("TodoPopupRowLeading")
        self._leading.setFixedSize(_CHECKBOX_W, _ROW_ACTION_H)
        leading_layout = QVBoxLayout(self._leading)
        leading_layout.setContentsMargins(0, 0, 0, 0)
        leading_layout.setSpacing(0)
        leading_layout.addWidget(box, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._leading, 0, Qt.AlignmentFlag.AlignTop)

        self._text_label = _TodoItemLabel(item.text, parent=self)
        self._text_label.setProperty("done", "true" if item.done else "false")
        self._text_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._text_label.edit_requested.connect(self._start_edit)
        layout.addWidget(self._text_label, 1, Qt.AlignmentFlag.AlignTop)

        self._text_edit = _TodoItemEdit(self)
        self._text_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._text_edit.returnPressed.connect(self._commit_edit)
        self._text_edit.editingFinished.connect(self._commit_edit)
        self._text_edit.cancel_requested.connect(self._cancel_edit)
        layout.addWidget(self._text_edit, 1, Qt.AlignmentFlag.AlignTop)

        self._trailing_host = QWidget(self)
        self._trailing_host.setObjectName("TodoPopupRowTrailing")
        self._trailing_host.setFixedHeight(_ROW_ACTION_H)
        self._trailing_host.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Fixed,
        )
        trailing = QHBoxLayout(self._trailing_host)
        trailing.setContentsMargins(0, 0, 0, 0)
        trailing.setSpacing(4)
        trailing.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        self._move_btn = _TodoMoveButton(self._trailing_host)
        apply_pointer_cursor(self._move_btn)
        self._move_btn.clicked.connect(self._open_group_menu_from_button)
        trailing.addWidget(self._move_btn)
        self._date_label = _TodoDueDateLabel("", self._trailing_host)
        self._date_label.setObjectName("TodoPopupDueDate")
        self._date_label.setWordWrap(False)
        self._date_label.setFixedHeight(_ROW_ACTION_H)
        self._date_label.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._date_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter,
        )
        self._date_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._date_label.clicked.connect(self._open_date_picker)
        trailing.addWidget(self._date_label)
        self._time_btn = _TodoTimeButton(self._trailing_host)
        apply_pointer_cursor(self._time_btn)
        self._time_btn.clicked.connect(self._open_date_picker)
        trailing.addWidget(self._time_btn)
        layout.addWidget(
            self._trailing_host,
            0,
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
        )

        self.set_due_date(item.due_date, done=item.done)

    def set_move_groups(self, groups: list[TodoGroup]) -> None:
        self._groups = list(groups)
        has_target = any(group.id != self._group_id for group in self._groups)
        self._move_btn.setVisible(has_target and len(self._groups) > 1)

    def _set_trailing_visible(self, visible: bool) -> None:
        self._trailing_host.setVisible(visible)

    def _open_group_menu_from_button(self) -> None:
        self._show_group_menu_at(self._move_btn.mapToGlobal(QPoint(0, self._move_btn.height())))

    def _show_group_menu(self, pos: QPoint) -> None:
        if self.is_editing():
            return
        self._show_group_menu_at(self.mapToGlobal(pos))

    def _show_group_menu_at(self, global_pos: QPoint) -> None:
        if self.is_editing() or len(self._groups) <= 1:
            return
        targets = [group for group in self._groups if group.id != self._group_id]
        if not targets:
            return
        menu = CommonMenu(self)
        for group in targets:
            menu.add_option(
                group.name,
                lambda _checked=False, gid=group.id: self.group_changed.emit(self.todo_id, gid),
            )
        menu.show_menu(global_pos)

    def set_text(self, text: str) -> None:
        normalized = str(text or "").strip()
        self._edit_original = normalized
        self._text_label.setText(normalized)
        if self._text_edit.isVisible():
            self._text_edit.setText(normalized)

    def is_editing(self) -> bool:
        return self._text_edit.isVisible()

    def _start_edit(self) -> None:
        if self._text_edit.isVisible():
            return
        self._edit_original = self._text_label.text()
        self._set_trailing_visible(False)
        self._text_label.hide()
        self._text_edit.setText(self._edit_original)
        self._text_edit.show()
        self._text_edit.setFocus()
        self._text_edit.selectAll()

    def _cancel_edit(self) -> None:
        if not self._text_edit.isVisible():
            return
        self._text_edit.blockSignals(True)
        self._text_edit.setText(self._edit_original)
        self._text_edit.hide()
        self._text_edit.blockSignals(False)
        self._text_label.show()
        self._set_trailing_visible(True)

    def _commit_edit(self) -> None:
        if not self._text_edit.isVisible():
            return
        new_text = self._text_edit.text().strip()
        self._text_edit.hide()
        self._text_label.show()
        self._set_trailing_visible(True)
        if not new_text:
            self._text_label.setText(self._edit_original)
            return
        if new_text == self._edit_original:
            return
        self._text_label.setText(new_text)
        self.text_changed.emit(self.todo_id, new_text)

    def set_due_date(self, due_date: str, *, done: bool | None = None) -> None:
        self._due_date = str(due_date or "").strip()
        if self._due_date:
            self._date_label.setText(self._due_date)
            self._date_label.show()
            self._time_btn.hide()
        else:
            self._date_label.clear()
            self._date_label.hide()
            self._time_btn.show()
        if done is not None:
            self._date_label.setProperty("done", "true" if done else "false")
        is_done = self._date_label.property("done") == "true"
        overdue = _is_due_date_overdue(self._due_date) and not is_done
        self._date_label.setProperty("overdue", "true" if overdue else "false")
        self._date_label.style().unpolish(self._date_label)
        self._date_label.style().polish(self._date_label)

    def _open_date_picker(self) -> None:
        if self._date_popup is not None and self._date_popup.isVisible():
            self._date_popup.close()
            return

        popup = TodoDatePopup(self.window())
        popup.apply_theme()
        if self._due_date:
            parsed = QDate.fromString(self._due_date, "yyyy-MM-dd")
            popup.set_date(parsed if parsed.isValid() else QDate.currentDate())
        else:
            popup.set_date(QDate.currentDate())
        popup.dateSelected.connect(self._on_date_selected)
        popup.dateCleared.connect(self._on_date_cleared)
        popup.finished.connect(self._on_date_popup_closed)

        anchor_widget = self._date_label if self._due_date else self._time_btn
        anchor = anchor_widget.mapToGlobal(QPoint(0, 0))
        screen = QApplication.screenAt(anchor) or QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen is not None else popup.screen().availableGeometry()
        size = popup.size()
        x = max(
            geo.left(),
            min(anchor.x() + anchor_widget.width() - size.width(), geo.right() - size.width()),
        )
        y = anchor.y() + anchor_widget.height() + 4
        if y + size.height() > geo.bottom():
            y = max(geo.top(), anchor.y() - size.height() - 4)
        popup.move(x, y)
        self._date_popup = popup
        popup.exec()

    def _on_date_popup_closed(self) -> None:
        self._date_popup = None

    def _on_date_selected(self, date: QDate) -> None:
        if not date.isValid():
            return
        self.due_date_changed.emit(self.todo_id, date.toString("yyyy-MM-dd"))
        if self._date_popup is not None:
            self._date_popup.close()

    def _on_date_cleared(self) -> None:
        self.due_date_changed.emit(self.todo_id, "")
        if self._date_popup is not None:
            self._date_popup.close()


class _TodoGroupTabButton(QPushButton):
    rename_requested = pyqtSignal()

    def __init__(self, group: TodoGroup, *, parent: QWidget | None = None) -> None:
        super().__init__(group.name, parent)
        self.group_id = group.id
        self.setObjectName("TodoPopupGroupTabBtn")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("双击重命名")

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.rename_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _TodoAllTabButton(QPushButton):
    """虚拟「全部待办」Tab，不可重命名或删除。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("全部", parent)
        self.group_id = ALL_GROUP_ID
        self.setObjectName("TodoPopupGroupTabBtn")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(ALL_GROUP_LABEL)


class _TodoGroupTabBar(QWidget):
    group_selected = pyqtSignal(str)
    group_renamed = pyqtSignal(str, str)
    group_added = pyqtSignal()
    group_deleted = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TodoPopupGroupTabBar")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("TodoPopupGroupTabScroll")
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFixedHeight(_TABS_INNER_H)

        self._tab_host = QWidget(self)
        self._tab_host.setObjectName("TodoPopupGroupTabHost")
        self._tab_host.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._layout = QHBoxLayout(self._tab_host)
        self._layout.setContentsMargins(4, 0, 4, 0)
        self._layout.setSpacing(4)
        self._scroll.setWidget(self._tab_host)
        outer.addWidget(self._scroll)

        self._buttons: dict[str, _TodoGroupTabButton] = {}
        self._groups: list[TodoGroup] = []
        self._active_id = ""
        self._rename_edit: QLineEdit | None = None
        self._rename_group_id = ""
        self._rename_original = ""

        self._add_btn = QPushButton("+", self._tab_host)
        self._add_btn.setObjectName("TodoPopupGroupAddBtn")
        self._add_btn.setFixedSize(24, 24)
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setToolTip("新建分组")
        apply_pointer_cursor(self._add_btn)
        self._add_btn.clicked.connect(self.group_added.emit)

    def set_groups(self, groups: list[TodoGroup], active_id: str) -> None:
        from utils.pointed_tooltip import hide_pointed_tooltip

        hide_pointed_tooltip()
        self._cancel_rename()
        self._groups = list(groups)
        self._active_id = active_id
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self._add_btn:
                widget.deleteLater()
        self._buttons.clear()

        all_btn = _TodoAllTabButton(self._tab_host)
        all_btn.setChecked(active_id == ALL_GROUP_ID)
        apply_pointer_cursor(all_btn)
        all_btn.clicked.connect(lambda _checked=False: self._on_tab_clicked(ALL_GROUP_ID))
        self._buttons[ALL_GROUP_ID] = all_btn
        self._layout.addWidget(all_btn, 0)

        for group in groups:
            btn = _TodoGroupTabButton(group, parent=self._tab_host)
            btn.setChecked(group.id == active_id)
            apply_pointer_cursor(btn)
            btn.clicked.connect(lambda _checked=False, gid=group.id: self._on_tab_clicked(gid))
            btn.rename_requested.connect(lambda gid=group.id: self._start_rename(gid))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, gid=group.id, button=btn: self._show_context_menu(gid, button, pos)
            )
            self._buttons[group.id] = btn
            self._layout.addWidget(btn, 0)
        self._layout.addWidget(self._add_btn, 0)
        self._tab_host.adjustSize()
        self._tab_host.setMinimumWidth(self._tab_host.sizeHint().width())

    def _on_tab_clicked(self, group_id: str) -> None:
        if self._rename_edit is not None:
            self._commit_rename()
        if group_id == self._active_id:
            return
        self._active_id = group_id
        for gid, btn in self._buttons.items():
            btn.setChecked(gid == group_id)
        self.group_selected.emit(group_id)

    def _start_rename(self, group_id: str) -> None:
        if group_id == ALL_GROUP_ID:
            return
        btn = self._buttons.get(group_id)
        if btn is None or self._rename_edit is not None:
            return
        self._rename_group_id = group_id
        self._rename_original = btn.text()
        edit = QLineEdit(btn.text(), self._tab_host)
        edit.setObjectName("TodoPopupGroupTabEdit")
        edit.setFixedHeight(_INLINE_EDIT_H)
        edit.returnPressed.connect(self._commit_rename)
        edit.editingFinished.connect(self._commit_rename)
        edit.installEventFilter(self)
        self._rename_edit = edit
        index = self._layout.indexOf(btn)
        self._layout.insertWidget(index, edit, 0)
        btn.hide()
        edit.show()
        edit.setFocus()
        edit.selectAll()

    def _commit_rename(self) -> None:
        edit = self._rename_edit
        if edit is None:
            return
        group_id = self._rename_group_id
        btn = self._buttons.get(group_id)
        new_name = edit.text().strip()
        edit.deleteLater()
        self._rename_edit = None
        self._rename_group_id = ""
        if btn is not None:
            btn.show()
        if btn is None:
            return
        if not new_name or new_name == self._rename_original:
            return
        self.group_renamed.emit(group_id, new_name)

    def _cancel_rename(self) -> None:
        edit = self._rename_edit
        if edit is None:
            return
        group_id = self._rename_group_id
        btn = self._buttons.get(group_id)
        edit.blockSignals(True)
        edit.deleteLater()
        self._rename_edit = None
        self._rename_group_id = ""
        if btn is not None:
            btn.show()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._rename_edit and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self._cancel_rename()
                return True
        return super().eventFilter(watched, event)

    def _show_context_menu(self, group_id: str, button: QPushButton, pos: QPoint) -> None:
        if group_id == ALL_GROUP_ID:
            return
        menu = CommonMenu(button)
        menu.add_option("重命名", lambda _checked=False: self._start_rename(group_id))
        if len(self._groups) > 1:
            menu.add_option("删除分组", lambda _checked=False: self.group_deleted.emit(group_id))
        menu.show_menu(button.mapToGlobal(pos))


class TodoPopup(DraggablePopupMixin, QWidget):
    """侧边栏触发的待办悬浮窗。"""

    current_popup: TodoPopup | None = None

    def __init__(
        self,
        anchor: QWidget,
        *,
        on_pending_changed: Callable[[int], None] | None = None,
    ) -> None:
        super().__init__(None)
        self._anchor = anchor
        self._on_pending_changed = on_pending_changed
        self._pending = 0
        self._active_group_id = get_active_group_id()
        self._minimized = False
        self._expanded_width = _POPUP_PREF_W
        self._init_drag_state()
        self._build_ui()
        self.apply_theme()
        self._reload()

    def _resolve_drag_position(self, pos: QPoint) -> QPoint:
        return clamp_popup_to_screen(self, pos)

    def _build_ui(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setObjectName("TodoPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumWidth(_POPUP_MIN_W)
        self.setMaximumWidth(_POPUP_MAX_W)

        self._outer_layout = QVBoxLayout(self)
        self._outer_layout.setContentsMargins(
            _SHADOW_PAD,
            _SHADOW_PAD,
            _SHADOW_PAD,
            _SHADOW_PAD,
        )
        self._outer_layout.setSpacing(0)

        self._glass = _TodoGlassPanel(self, self)
        self._outer_layout.addWidget(self._glass)

        self._minimized_chip = _TodoMinimizedChip(self, self)
        self._minimized_chip.expand_requested.connect(self._expand)
        self._minimized_chip.hide()
        self._outer_layout.addWidget(self._minimized_chip)

        root = QVBoxLayout(self._glass)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(8)
        self._glass_layout = root

        header = DraggablePopupHeader(self, parent=self._glass)
        header.setFixedHeight(_HEADER_H)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(0, 0, 0, 0)
        self._title = QLabel("待办", header)
        self._title.setObjectName("TodoPopupTitle")
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        hl.addWidget(self._title)
        self._stats = QLabel("", header)
        self._stats.setObjectName("TodoPopupStats")
        self._stats.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        hl.addWidget(self._stats, 1)
        self._minimize_btn = QPushButton("−", header)
        self._minimize_btn.setObjectName("TodoPopupMinimizeBtn")
        self._minimize_btn.setFixedSize(22, 22)
        self._minimize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._minimize_btn.setToolTip("缩小")
        self._minimize_btn.clicked.connect(self._minimize)
        hl.addWidget(self._minimize_btn)
        close = QPushButton("×", header)
        close.setObjectName("TodoPopupCloseBtn")
        close.setFixedSize(22, 22)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.close)
        hl.addWidget(close)
        root.addWidget(header)

        input_row = QFrame(self._glass)
        input_row.setObjectName("TodoPopupInputFrame")
        input_row.setFixedHeight(_INPUT_H)
        il = QHBoxLayout(input_row)
        il.setContentsMargins(8, 4, 4, 4)
        il.setSpacing(6)
        self._input = QLineEdit(input_row)
        self._input.setObjectName("TodoPopupInput")
        self._input.setFixedHeight(_INPUT_CONTROL_H)
        self._input.setPlaceholderText("添加待办…")
        self._input.returnPressed.connect(self._on_add)
        self._input.textChanged.connect(self._sync_add_enabled)
        il.addWidget(self._input, 1)
        self._add_btn = QPushButton("添加", input_row)
        self._add_btn.setObjectName("TodoPopupAddBtn")
        self._add_btn.setFixedHeight(_INPUT_CONTROL_H)
        apply_pointer_cursor(self._add_btn)
        self._add_btn.clicked.connect(self._on_add)
        il.addWidget(self._add_btn)
        root.addWidget(input_row)

        self._list_card = QFrame(self._glass)
        self._list_card.setObjectName("TodoPopupListCard")
        card_layout = QVBoxLayout(self._list_card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        self._tab_shell = QFrame(self._list_card)
        self._tab_shell.setObjectName("TodoPopupTabShell")
        self._tab_shell.setFixedHeight(_TAB_SHELL_H)
        tab_shell_layout = QVBoxLayout(self._tab_shell)
        tab_shell_layout.setContentsMargins(0, 0, 0, 0)
        tab_shell_layout.setSpacing(0)
        self._tab_bar = _TodoGroupTabBar(self._tab_shell)
        self._tab_bar.group_selected.connect(self._on_group_selected)
        self._tab_bar.group_renamed.connect(self._on_group_renamed)
        self._tab_bar.group_added.connect(self._on_group_added)
        self._tab_bar.group_deleted.connect(self._on_group_deleted)
        tab_shell_layout.addWidget(self._tab_bar)
        card_layout.addWidget(self._tab_shell)

        self._list_shell = QFrame(self._list_card)
        self._list_shell.setObjectName("TodoPopupListShell")
        shell_layout = QVBoxLayout(self._list_shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        self._scroll = CustomScrollArea(self._list_shell)
        self._scroll.setObjectName("TodoPopupScroll")
        self._scroll.setWidgetResizable(False)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        viewport = _TodoListViewport(_LIST_RADIUS, self._scroll)
        self._scroll.setViewport(viewport)

        self._list = QWidget()
        self._list.setObjectName("TodoPopupListHost")
        self._list_layout = QVBoxLayout(self._list)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(0)
        self._list_layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        self._empty = QLabel("暂无待办，添加一条吧", self._list)
        self._empty.setObjectName("TodoPopupEmpty")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setWordWrap(True)
        self._scroll.setWidget(self._list)
        shell_layout.addWidget(self._scroll)
        card_layout.addWidget(self._list_shell, 0)
        root.addWidget(self._list_card, 0)

        self._footer = QWidget(self._glass)
        self._footer.setObjectName("TodoPopupFooter")
        fl = QHBoxLayout(self._footer)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addStretch(1)
        self._clear_btn = QPushButton("清除已完成", self._footer)
        self._clear_btn.setObjectName("TodoPopupClearBtn")
        apply_pointer_cursor(self._clear_btn)
        self._clear_btn.clicked.connect(self._on_clear)
        fl.addWidget(self._clear_btn)
        root.addWidget(self._footer)
        self._footer.hide()

    def apply_theme(self) -> None:
        sheet = todo_popup_stylesheet()
        self.setStyleSheet(sheet)
        self._glass.setStyleSheet(sheet)
        self._list_card.setStyleSheet(sheet)
        self._tab_shell.setStyleSheet(sheet)
        self._list_shell.setStyleSheet(sheet)
        self._scroll.setStyleSheet(sheet)
        self._scroll.apply_theme()
        self._tab_bar.setStyleSheet(sheet)
        self._glass.update()
        self._list_card.update()
        self._tab_shell.update()
        self._list_shell.update()
        font = ensure_positive_point_size(self._title.font(), default_pt=14)
        font.setWeight(QFont.Weight.DemiBold)
        self._title.setFont(font)
        self._stats.setFont(ensure_positive_point_size(self._stats.font(), default_pt=12))
        chip_font = ensure_positive_point_size(
            self._minimized_chip._label.font(), default_pt=13
        )
        chip_font.setWeight(QFont.Weight.DemiBold)
        self._minimized_chip._label.setFont(chip_font)
        self._minimized_chip.setStyleSheet(sheet)
        self._minimized_chip.update()
        self._sync_checkbox_themes()
        if self.isVisible():
            if self._minimized:
                self._apply_minimized_size()
            else:
                self._fit()

    def _sync_checkbox_themes(self) -> None:
        for box in self._list.findChildren(FilterCheckBox):
            box.apply_theme(contrast_popup=True)
        for btn in self._list.findChildren(_TodoTimeButton):
            btn.refresh_theme()
        for btn in self._list.findChildren(_TodoMoveButton):
            btn.refresh_theme()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def _sync_add_enabled(self) -> None:
        self._add_btn.setEnabled(bool(self._input.text().strip()))

    def _notify(self) -> None:
        if callable(self._on_pending_changed):
            self._on_pending_changed(pending_count())

    def _scroll_value(self) -> int:
        bar = self._scroll.vertical_scrollbar
        return bar.value() if bar is not None else 0

    def _set_scroll(self, value: int) -> None:
        bar = self._scroll.vertical_scrollbar
        if bar is not None:
            bar.setValue(max(bar.minimum(), min(value, bar.maximum())))

    def _viewport_w(self) -> int:
        w = self._scroll.viewport().width()
        if w > 0:
            return w
        inner = self._glass_layout.contentsMargins()
        pad = inner.left() + inner.right()
        glass_w = self._glass.width()
        if glass_w > 0:
            return max(160, glass_w - pad)
        return max(160, self.width() - pad - 2 * _SHADOW_PAD)

    def _apply_window_mask(self) -> None:
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), _WINDOW_RADIUS, _WINDOW_RADIUS)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_window_mask()

    def _measure_list_h(self) -> int:
        width = self._viewport_w()
        self._list.setFixedWidth(width)
        if self._list_layout.indexOf(self._empty) >= 0 and self._empty.isVisible():
            return max(_LIST_MIN_H, self._empty.sizeHint().height() + 12)
        m = self._list_layout.contentsMargins()
        total = m.top() + m.bottom()
        for row in self._rows():
            row.setFixedWidth(width)
            row.adjustSize()
            total += max(_ROW_MIN_H, row.sizeHint().height())
        return max(_ROW_MIN_H, total)

    def _rows(self) -> list[QWidget]:
        out: list[QWidget] = []
        for i in range(self._list_layout.count()):
            w = self._list_layout.itemAt(i).widget()
            if w is not None and w is not self._empty:
                out.append(w)
        return out

    def _clear_rows(self) -> None:
        for i in reversed(range(self._list_layout.count())):
            w = self._list_layout.itemAt(i).widget()
            if w is None or w is self._empty:
                continue
            self._list_layout.removeWidget(w)
            w.deleteLater()
        QApplication.processEvents()

    def _set_footer(self, visible: bool) -> None:
        self._footer.setVisible(visible)
        self._clear_btn.setVisible(visible)
        if visible:
            self._footer.setFixedHeight(_FOOTER_H)
            self._footer.setMaximumHeight(_FOOTER_H)
        else:
            self._footer.setFixedHeight(0)
            self._footer.setMaximumHeight(0)

    def _window_height(self, scroll_h: int) -> int:
        outer = self._outer_layout.contentsMargins()
        inner = self._glass_layout.contentsMargins()
        spacing = self._glass_layout.spacing()
        gap_count = 3 if self._footer.isVisible() else 2
        total = (
            outer.top()
            + outer.bottom()
            + inner.top()
            + inner.bottom()
            + _HEADER_H
            + _INPUT_H
            + _TAB_SHELL_H
            + scroll_h
            + spacing * gap_count
        )
        if self._footer.isVisible():
            total += _FOOTER_H
        return total

    def _minimize(self) -> None:
        if self._minimized:
            return
        self._expanded_width = max(_POPUP_MIN_W, min(self.width(), _POPUP_MAX_W))
        anchor = self.pos()
        self._minimized = True
        self._glass.hide()
        self._minimized_chip.show()
        self._apply_minimized_size()
        self.move(clamp_popup_to_screen(self, anchor))

    def _expand(self) -> None:
        if not self._minimized:
            return
        anchor = self.pos()
        self._minimized = False
        self._minimized_chip.hide()
        self._glass.show()
        self.setMinimumWidth(_POPUP_MIN_W)
        self.setMaximumWidth(_POPUP_MAX_W)
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        self._fit()
        self.move(clamp_popup_to_screen(self, anchor))
        self._input.setFocus()

    def _apply_minimized_size(self) -> None:
        outer = self._outer_layout.contentsMargins()
        width = _MINIMIZED_W + outer.left() + outer.right()
        height = _MINIMIZED_H + outer.top() + outer.bottom()
        self.setMinimumSize(width, height)
        self.setMaximumSize(width, height)
        self.resize(width, height)
        self._apply_window_mask()

    def _fit(self) -> None:
        if self._minimized:
            return
        list_h = self._measure_list_h()
        scroll_h = min(list_h, _LIST_MAX_H)
        viewport_w = max(120, self._viewport_w())
        self._list.setFixedSize(viewport_w, list_h)
        self._list_shell.setFixedHeight(scroll_h)
        self._scroll.setFixedHeight(scroll_h)
        self._scroll.setMinimumHeight(scroll_h)
        self._scroll.setMaximumHeight(scroll_h)
        self._scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if list_h > scroll_h
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        body_h = self._window_height(scroll_h)
        width = self._expanded_width
        if width < _POPUP_MIN_W or width > _POPUP_MAX_W:
            width = _POPUP_PREF_W
            self._expanded_width = width
        content_w = width - 2 * _SHADOW_PAD
        self._glass.setFixedWidth(content_w)
        self._glass_layout.activate()
        self._outer_layout.activate()
        self.resize(width, body_h)
        self.setFixedHeight(body_h)
        self._apply_window_mask()
        self._sync_add_enabled()

    def _refit_after_layout(self) -> None:
        if not self.isVisible():
            return
        anchor = self.pos()
        self._fit()
        self.move(clamp_popup_to_screen(self, anchor))

    def _reload(self, *, scroll_top: bool = False) -> None:
        saved = 0 if scroll_top else self._scroll_value()
        self._clear_rows()
        self._active_group_id = get_active_group_id()
        groups = load_groups()
        self._tab_bar.set_groups(groups, self._active_group_id)
        items = load_todos(self._active_group_id)
        self._pending = pending_count(group_id=self._active_group_id)
        self._stats.setText(
            f"{self._pending} 项未完成" if self._pending else "全部完成"
        )
        self._set_footer(has_completed(group_id=self._active_group_id))
        if not items:
            if self._list_layout.indexOf(self._empty) < 0:
                self._list_layout.addWidget(self._empty)
            self._empty.show()
        else:
            self._empty.hide()
            if self._list_layout.indexOf(self._empty) >= 0:
                self._list_layout.removeWidget(self._empty)
            last_index = len(items) - 1
            for index, item in enumerate(items):
                row = _TodoRow(item, parent=self._list)
                row.set_move_groups(groups)
                row.setProperty("showDivider", "true" if index < last_index else "false")
                row.style().unpolish(row)
                row.style().polish(row)
                row.toggled.connect(self._on_toggle)
                row.due_date_changed.connect(self._on_due_date)
                row.text_changed.connect(self._on_text_changed)
                row.group_changed.connect(self._on_item_group_changed)
                self._list_layout.addWidget(row)
        self._sync_checkbox_themes()
        self._notify()
        anchor = self.pos()
        self._fit()
        if not scroll_top:
            QTimer.singleShot(0, lambda: self._set_scroll(saved))
        QTimer.singleShot(0, self._refit_after_layout)
        self.move(clamp_popup_to_screen(self, anchor))

    def _on_group_selected(self, group_id: str) -> None:
        if not set_active_group_id(group_id):
            return
        self._reload(scroll_top=True)

    def _on_group_renamed(self, group_id: str, name: str) -> None:
        if not rename_group(group_id, name):
            self._reload()
            return
        self._reload()

    def _on_group_added(self) -> None:
        group_id = add_group()
        if not group_id:
            return
        self._reload(scroll_top=True)
        self._input.setFocus()

    def _on_group_deleted(self, group_id: str) -> None:
        if not delete_group(group_id):
            return
        self._reload(scroll_top=True)
        self._input.setFocus()

    def _on_add(self) -> None:
        target_group = None if is_all_group(self._active_group_id) else self._active_group_id
        if not add_todo(self._input.text(), group_id=target_group):
            return
        self._input.clear()
        self._reload(scroll_top=True)
        self._input.setFocus()

    def _on_toggle(self, todo_id: str, done: bool) -> None:
        if toggle_todo(todo_id, done=done):
            self._reload()

    def _on_due_date(self, todo_id: str, due_date: str) -> None:
        if not set_todo_due_date(todo_id, due_date):
            return
        for row in self._rows():
            if isinstance(row, _TodoRow) and row.todo_id == todo_id:
                row.set_due_date(due_date)
                break
        QTimer.singleShot(0, self._refit_after_layout)

    def _on_text_changed(self, todo_id: str, text: str) -> None:
        if not update_todo_text(todo_id, text):
            for row in self._rows():
                if isinstance(row, _TodoRow) and row.todo_id == todo_id:
                    row.set_text(row._edit_original)
                    break
            return
        for row in self._rows():
            if isinstance(row, _TodoRow) and row.todo_id == todo_id:
                row.set_text(text)
                break
        QTimer.singleShot(0, self._refit_after_layout)

    def _on_item_group_changed(self, todo_id: str, group_id: str) -> None:
        if not set_todo_group_id(todo_id, group_id):
            return
        self._reload()

    def _on_clear(self) -> None:
        if not has_completed(group_id=self._active_group_id) or not clear_completed(
            group_id=self._active_group_id
        ):
            return
        self._reload(scroll_top=True)
        self._input.setFocus()

    def _place_near_anchor(self) -> None:
        pt = self._anchor.mapToGlobal(QPoint(0, 0))
        x = pt.x() + self._anchor.width() + 8
        y = pt.y() - 4
        screen = QApplication.screenAt(pt) or QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            if x + self.width() > geo.right():
                x = pt.x() - self.width() - 8
        self.move(clamp_popup_to_screen(self, QPoint(x, y)))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._minimized:
            self._apply_minimized_size()
        else:
            self._place_near_anchor()
            self._input.setFocus()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if TodoPopup.current_popup is self:
            TodoPopup.current_popup = None
        self._notify()
        self.deleteLater()

    @classmethod
    def toggle(
        cls,
        anchor: QWidget,
        *,
        on_pending_changed: Callable[[int], None] | None = None,
    ) -> None:
        popup = cls.current_popup
        if popup is not None and popup._anchor is anchor and popup.isVisible():
            cls._close()
            return
        cls._close()
        cls.current_popup = cls(anchor, on_pending_changed=on_pending_changed)
        cls.current_popup.show()

    @classmethod
    def _close(cls) -> None:
        popup = cls.current_popup
        if popup is None:
            return
        cb = popup._on_pending_changed
        cls.current_popup = None
        popup._on_pending_changed = None
        popup.hide()
        popup.deleteLater()
        QApplication.processEvents()
        if callable(cb):
            cb(pending_count())
