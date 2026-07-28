"""勾选行 + grip 拖拽重排列表（BI 指标可见性 / ALM 列设置共用）。"""

from __future__ import annotations

from collections.abc import Sequence

from PyQt6.QtCore import QObject, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from components.common.filter_checkbox import FilterCheckBox
from components.common.cursor_helper import apply_pointer_cursor
from components.custom_scroll_area import CustomScrollArea


ROW_HEIGHT = 34
AUTO_SCROLL_MARGIN = 18
AUTO_SCROLL_STEP = 10


def reorder_keys_for_drop(
    ordered_keys: Sequence[str],
    dragging_key: str,
    *,
    insert_index: int,
) -> list[str] | None:
    """Move dragging_key to insert_index; return None if order unchanged."""
    keys = list(ordered_keys)
    if dragging_key not in keys:
        return None
    from_index = keys.index(dragging_key)
    keys.pop(from_index)
    if from_index < insert_index:
        insert_index -= 1
    insert_index = max(0, min(len(keys), insert_index))
    keys.insert(insert_index, dragging_key)
    if keys == list(ordered_keys):
        return None
    return keys


def resolve_drop_insert_index(
    ordered_keys: Sequence[str],
    row_rects_global: dict[str, tuple[int, int]],
    dragging_key: str,
    global_y: int,
) -> int | None:
    """
    row_rects_global: key -> (top_y, bottom_y) in global coords.
    Returns insert index in ordered_keys space, or None if no change intended.
    """
    if dragging_key not in ordered_keys:
        return None
    keys = list(ordered_keys)
    visible = [k for k in keys if k in row_rects_global]
    if not visible:
        return None

    matched_key: str | None = None
    for key in visible:
        top, bottom = row_rects_global[key]
        if top <= global_y <= bottom:
            matched_key = key
            break

    if matched_key is None:
        first_top = row_rects_global[visible[0]][0]
        last_bottom = row_rects_global[visible[-1]][1]
        if global_y < first_top:
            return 0
        if global_y > last_bottom:
            return len(keys)
        return None

    if matched_key == dragging_key:
        return None
    target_index = keys.index(matched_key)
    top, bottom = row_rects_global[matched_key]
    insert_before = global_y < top + (bottom - top) * 0.5
    return target_index if insert_before else target_index + 1


class ReorderDropIndicator(QFrame):
    """拖拽时的插入位置指示线。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CheckboxReorderDropIndicator")
        self.setFixedHeight(2)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def move_to_y(self, y: int, width: int, *, x: int = 4) -> None:
        self.setGeometry(x, max(0, y - 1), max(40, width), 2)
        self.show()
        self.raise_()

    def paintEvent(self, _event) -> None:  # noqa: N802
        from components.alm.theme_bridge import global_theme_manager

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(global_theme_manager.tokens.accent)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(self.rect(), 1, 1)


class ReorderDragGhost(QLabel):
    """跟随鼠标的拖拽预览标签。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CheckboxReorderDragGhost")
        self.hide()

    def move_with_cursor(self, local_or_global: QPoint, *, as_child: bool = True) -> None:
        self.adjustSize()
        if as_child:
            self.move(local_or_global)
        else:
            self.move(local_or_global.x() + 14, local_or_global.y() + 10)
        if not self.isVisible():
            self.show()
        self.raise_()


class ReorderDragHandle(QLabel):
    """行左侧拖拽手柄（三横线）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CheckboxReorderDragHandle")
        self.setFixedSize(16, 20)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("拖动排序")
        self._pressed = False

    def set_pressed(self, pressed: bool) -> None:
        self._pressed = bool(pressed)
        self.setCursor(
            Qt.CursorShape.ClosedHandCursor
            if self._pressed
            else Qt.CursorShape.OpenHandCursor
        )
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        from components.alm.theme_bridge import global_theme_manager

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = global_theme_manager.tokens
        color = QColor(
            tokens.alm_filter_label if not global_theme_manager.is_dark else tokens.text_primary
        )
        if self._pressed or self.underMouse():
            color = QColor(tokens.accent)
        pen = QPen(color, 1.6, Qt.PenStyle.SolidLine)
        painter.setPen(pen)
        center_x = self.width() // 2
        for offset in (-4, 0, 4):
            painter.drawLine(center_x - 4, 6 + offset, center_x + 4, 6 + offset)
        painter.end()


class CheckboxReorderRow(QFrame):
    """勾选 + 标题 + grip 行。"""

    toggled = pyqtSignal(bool)

    def __init__(
        self,
        item_key: str,
        title: str,
        *,
        checked: bool,
        checkbox_enabled: bool = True,
        checkbox_tooltip: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("CheckboxReorderRow")
        self._item_key = item_key
        self._title = title

        row = QHBoxLayout(self)
        row.setContentsMargins(4, 6, 10, 6)
        row.setSpacing(8)

        self._drag_handle = ReorderDragHandle(self)
        row.addWidget(self._drag_handle, 0, Qt.AlignmentFlag.AlignVCenter)

        self._checkbox = FilterCheckBox("", self)
        self._checkbox.setChecked(checked)
        self._checkbox.setEnabled(checkbox_enabled)
        if checkbox_tooltip:
            self._checkbox.setToolTip(checkbox_tooltip)
        self._checkbox.stateChanged.connect(
            lambda _state: self.toggled.emit(self._checkbox.isChecked())
        )
        row.addWidget(self._checkbox, 0, Qt.AlignmentFlag.AlignVCenter)

        self._title_label = QLabel(title, self)
        self._title_label.setObjectName("CheckboxReorderTitle")
        self._title_label.setWordWrap(True)
        row.addWidget(self._title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        apply_pointer_cursor(self, recursive=True)
        self.apply_theme()

    def item_key(self) -> str:
        return self._item_key

    def title_text(self) -> str:
        return self._title

    def drag_handle(self) -> ReorderDragHandle:
        return self._drag_handle

    def is_checked(self) -> bool:
        return self._checkbox.isChecked()

    def set_checked(self, checked: bool) -> None:
        self._checkbox.blockSignals(True)
        self._checkbox.setChecked(checked)
        self._checkbox.blockSignals(False)

    def set_drag_highlight(self, active: bool) -> None:
        self.setProperty("drag_target", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_dragging(self, active: bool) -> None:
        self.setProperty("dragging", "true" if active else "false")
        self._drag_handle.set_pressed(active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def apply_theme(self) -> None:
        self._checkbox.apply_theme(contrast_popup=True)
        self._drag_handle.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            local = event.position().toPoint()
            if not self._checkbox.geometry().contains(local):
                if not self._drag_handle.geometry().contains(local):
                    if self._checkbox.isEnabled():
                        self._checkbox.toggle()
            event.accept()
            return
        super().mousePressEvent(event)


class CheckboxReorderList(QWidget):
    """可滚动勾选列表：拖拽排序 + 落点指示。"""

    order_changed = pyqtSignal(list)
    item_toggled = pyqtSignal(str, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CheckboxReorderList")
        self._rows: dict[str, CheckboxReorderRow] = {}
        self._ordered_keys: list[str] = []
        self._titles: dict[str, str] = {}
        self._dragging_key: str | None = None
        self._drag_target_key: str | None = None
        self._drag_global_pos = QPoint()
        self._locked_keys: set[str] = set()
        self._locked_tooltips: dict[str, str] = {}
        self._auto_scroll_timer = QTimer(self)
        self._auto_scroll_timer.setInterval(16)
        self._auto_scroll_timer.timeout.connect(self._auto_scroll_tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._scroll = CustomScrollArea(self)
        self._scroll.setObjectName("CheckboxReorderScroll")
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        layout.addWidget(self._scroll, 1)

        self._list_host = QWidget(self._scroll)
        self._list_host.setObjectName("CheckboxReorderListHost")
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(2)
        self._scroll.setWidget(self._list_host)

        self._drop_indicator = ReorderDropIndicator(self._list_host)
        self._drag_ghost = ReorderDragGhost(self)

    def scroll_area(self) -> CustomScrollArea:
        return self._scroll

    def ordered_keys(self) -> list[str]:
        return list(self._ordered_keys)

    def checked_map(self) -> dict[str, bool]:
        return {key: row.is_checked() for key, row in self._rows.items()}

    def set_locked_keys(
        self,
        locked: set[str] | None,
        *,
        tooltips: dict[str, str] | None = None,
    ) -> None:
        self._locked_keys = set(locked or ())
        self._locked_tooltips = dict(tooltips or {})

    def set_items(
        self,
        items: Sequence[tuple[str, str]],
        *,
        checked_keys: set[str] | None = None,
    ) -> None:
        """items: (key, title). checked_keys: visible/checked keys (default all)."""
        checked = checked_keys if checked_keys is not None else {key for key, _ in items}
        self._titles = {key: title for key, title in items}
        self._ordered_keys = [key for key, _ in items]
        self._rebuild_rows(checked)

    def set_item_checked(self, item_key: str, checked: bool) -> None:
        row = self._rows.get(item_key)
        if row is not None:
            row.set_checked(checked)

    def apply_theme(self) -> None:
        for row in self._rows.values():
            row.apply_theme()
        self._drop_indicator.update()

    def clear_drag_state(self) -> None:
        if self._dragging_key:
            self._finish_drag(commit=False)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if self._dragging_key and event is not None:
            self._update_drag(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if (
            self._dragging_key
            and event is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self._finish_drag(commit=True)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def eventFilter(self, watched: QObject, event) -> bool:  # type: ignore[override]
        from PyQt6.QtCore import QEvent

        if isinstance(watched, ReorderDragHandle):
            event_type = event.type()
            if event_type == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton:
                    row = watched.parent()
                    if isinstance(row, CheckboxReorderRow):
                        self._begin_drag(row.item_key())
                    return True
            if event_type == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
                if self._dragging_key:
                    self._update_drag(event.globalPosition().toPoint())
                    return True
            if event_type == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton and self._dragging_key:
                    self._finish_drag(commit=True)
                    return True
        if self._dragging_key and event.type() in {
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonRelease,
        }:
            if isinstance(event, QMouseEvent):
                if event.type() == QEvent.Type.MouseMove:
                    self._update_drag(event.globalPosition().toPoint())
                    return True
                if event.button() == Qt.MouseButton.LeftButton:
                    self._finish_drag(commit=True)
                    return True
        return super().eventFilter(watched, event)

    def _rebuild_rows(self, checked: set[str]) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self._drop_indicator:
                widget.deleteLater()
        self._rows.clear()

        for key in self._ordered_keys:
            title = self._titles.get(key, key)
            locked = key in self._locked_keys
            row = CheckboxReorderRow(
                key,
                title,
                checked=key in checked,
                checkbox_enabled=not locked,
                checkbox_tooltip=self._locked_tooltips.get(key, ""),
                parent=self._list_host,
            )
            row.drag_handle().installEventFilter(self)
            row.toggled.connect(
                lambda is_checked, item_key=key: self.item_toggled.emit(item_key, is_checked)
            )
            self._list_layout.addWidget(row)
            self._rows[key] = row

        self._drop_indicator.setParent(self._list_host)
        self._drop_indicator.hide()

    def _begin_drag(self, item_key: str) -> None:
        self._dragging_key = item_key
        self._drag_target_key = None
        row = self._rows.get(item_key)
        if row is not None:
            row.set_dragging(True)
            self._drag_ghost.setText(row.title_text())
            self._drag_ghost.adjustSize()
            self._drag_ghost.show()
            self._drag_ghost.raise_()
        self._drop_indicator.hide()
        self.grabMouse()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self._auto_scroll_timer.start()

    def _row_rects_global(self) -> dict[str, tuple[int, int]]:
        rects: dict[str, tuple[int, int]] = {}
        for key in self._ordered_keys:
            row = self._rows.get(key)
            if row is None or not row.isVisible():
                continue
            top = row.mapToGlobal(QPoint(0, 0)).y()
            rects[key] = (top, top + row.height())
        return rects

    def _update_drag(self, global_pos: QPoint) -> None:
        if not self._dragging_key:
            return
        self._drag_global_pos = QPoint(global_pos)
        ghost_pos = self.mapFromGlobal(global_pos + QPoint(14, 10))
        self._drag_ghost.move_with_cursor(ghost_pos, as_child=True)

        rects = self._row_rects_global()
        target_key = None
        for key, (top, bottom) in rects.items():
            if top <= global_pos.y() <= bottom:
                target_key = key
                break
        if target_key != self._drag_target_key:
            self._drag_target_key = target_key
            for key, row in self._rows.items():
                row.set_drag_highlight(key == target_key and key != self._dragging_key)
        self._update_drop_indicator(global_pos)

    def _update_drop_indicator(self, global_pos: QPoint) -> None:
        global_y = global_pos.y()
        rects = self._row_rects_global()
        line_global_y: int | None = None
        insert = resolve_drop_insert_index(
            self._ordered_keys, rects, self._dragging_key or "", global_y
        )
        if insert is None:
            self._drop_indicator.hide()
            return

        keys = list(self._ordered_keys)
        if insert <= 0 and keys:
            line_global_y = rects.get(keys[0], (0, 0))[0]
        elif insert >= len(keys) and keys:
            line_global_y = rects.get(keys[-1], (0, 0))[1]
        elif 0 < insert < len(keys):
            line_global_y = rects.get(keys[insert], (0, 0))[0]
        else:
            self._drop_indicator.hide()
            return

        line_local = self._list_host.mapFromGlobal(QPoint(0, line_global_y))
        width = max(40, self._list_host.width() - 8)
        self._drop_indicator.move_to_y(line_local.y(), width)
        # silence unused
        del insert

    def _auto_scroll_tick(self) -> None:
        if not self._dragging_key:
            return
        viewport = self._scroll.viewport()
        local = viewport.mapFromGlobal(self._drag_global_pos)
        bar = self._scroll.verticalScrollBar()
        if local.y() < AUTO_SCROLL_MARGIN:
            bar.setValue(max(bar.minimum(), bar.value() - AUTO_SCROLL_STEP))
            self._update_drag(self._drag_global_pos)
        elif local.y() > viewport.height() - AUTO_SCROLL_MARGIN:
            bar.setValue(min(bar.maximum(), bar.value() + AUTO_SCROLL_STEP))
            self._update_drag(self._drag_global_pos)

    def _finish_drag(self, *, commit: bool) -> None:
        self._auto_scroll_timer.stop()
        if self.mouseGrabber() is self:
            self.releaseMouse()
        self.unsetCursor()
        self._drag_ghost.hide()
        self._drop_indicator.hide()

        dragging_key = self._dragging_key
        global_pos = QPoint(self._drag_global_pos)
        self._dragging_key = None
        self._drag_target_key = None

        dragging_row = self._rows.get(dragging_key) if dragging_key else None
        if dragging_row is not None:
            dragging_row.set_dragging(False)
        for row in self._rows.values():
            row.set_drag_highlight(False)

        if not commit or not dragging_key:
            return

        insert = resolve_drop_insert_index(
            self._ordered_keys,
            self._row_rects_global(),
            dragging_key,
            global_pos.y(),
        )
        if insert is None:
            return
        keys = reorder_keys_for_drop(self._ordered_keys, dragging_key, insert_index=insert)
        if keys is None:
            return
        checked = {key for key, row in self._rows.items() if row.is_checked()}
        self._ordered_keys = keys
        self._rebuild_rows(checked)
        self.order_changed.emit(list(self._ordered_keys))
