"""带搜索框的可筛选下拉选择器（用于 BI 项目/迭代等长列表）。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QPoint, QObject, Qt, QSize, pyqtSignal
from PyQt6.QtGui import QInputMethodEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from components.common.cursor_helper import apply_pointer_cursor
from components.common.filter_checkbox import FilterCheckBox
from components.common.rounded_popup_shell import RoundedPopupShellMixin
from components.alm.http.alm_list_styles import alm_filter_field_control_stylesheet
from utils.qt_font_utils import ensure_positive_point_size

FILTER_POPUP_ROW_HEIGHT = 30


def fuzzy_match_option(text: str, query: str) -> bool:
    """子串或顺序字符模糊匹配。"""
    normalized = str(text or "").strip().casefold()
    token = str(query or "").strip().casefold()
    if not token:
        return True
    if token in normalized:
        return True
    position = 0
    for char in token:
        index = normalized.find(char, position)
        if index < 0:
            return False
        position = index + 1
    return True


def _apply_elided_line_edit(display: QLineEdit, full: str) -> None:
    """将全文写入只读展示框：宽度不足时右省略，tooltip 始终为全文。"""
    text = str(full or "").strip()
    if not text:
        display.clear()
        display.setToolTip("")
        return
    display.setPlaceholderText("")
    avail = max(24, int(display.width()) - 4)
    elided = display.fontMetrics().elidedText(
        text, Qt.TextElideMode.ElideRight, avail
    )
    display.setText(elided)
    display.setToolTip(text)


class _CompositionAwareLineEdit(QLineEdit):
    """组字（IME）期间不向外触发过滤，避免中文输入被列表刷新打断。"""

    committed_text_changed = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ime_composing = False
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.textChanged.connect(self._on_text_changed)

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:  # noqa: N802
        was_composing = self._ime_composing
        super().inputMethodEvent(event)
        self._ime_composing = bool(event.preeditString())
        if was_composing and not self._ime_composing:
            self.committed_text_changed.emit(self.text())

    def _on_text_changed(self, text: str) -> None:
        if not self._ime_composing:
            self.committed_text_changed.emit(text)


class SearchableFilterPopup(RoundedPopupShellMixin, QFrame):
    """下拉浮层：顶部搜索 + 可滚动列表。"""

    option_selected = pyqtSignal(dict)
    ROW_HEIGHT = FILTER_POPUP_ROW_HEIGHT
    MAX_VISIBLE_ROWS = 8
    _active_instances: list["SearchableFilterPopup"] = []

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("SearchableFilterPopup")
        self._init_rounded_shell()
        self._anchor: QWidget | None = None
        self._all_options: list[dict[str, Any]] = []
        self._uuid_key = "uuid"
        self._name_key = "name"
        SearchableFilterPopup._active_instances.append(self)
        self.destroyed.connect(self._on_destroyed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        search_box = QFrame(self)
        search_box.setObjectName("SearchableFilterSearchBox")
        search_box.setFixedHeight(32)
        search_row = QHBoxLayout(search_box)
        search_row.setContentsMargins(8, 0, 8, 0)
        search_row.setSpacing(0)

        self._search_input = _CompositionAwareLineEdit(search_box)
        self._search_input.setObjectName("SearchableFilterSearchInput")
        self._search_input.setPlaceholderText("搜索")
        self._search_input.committed_text_changed.connect(self._apply_filter)
        search_row.addWidget(self._search_input, 1)
        layout.addWidget(search_box)

        self._list = QListWidget(self)
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        apply_pointer_cursor(self._list)
        self._list.itemClicked.connect(self._handle_item_clicked)
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(self._list)
        layout.addWidget(self._list, 1)

        self.apply_theme()

    @classmethod
    def instances(cls) -> list["SearchableFilterPopup"]:
        return [item for item in cls._active_instances if item is not None]

    def _on_destroyed(self, *_args) -> None:
        try:
            SearchableFilterPopup._active_instances.remove(self)
        except ValueError:
            pass

    def apply_theme(self) -> None:
        from components.alm.theme_bridge.component_styles import searchable_filter_popup_stylesheet

        self.setStyleSheet(searchable_filter_popup_stylesheet())
        self.invalidate_rounded_shell()

    def configure_keys(self, *, uuid_key: str, name_key: str) -> None:
        self._uuid_key = str(uuid_key or "uuid").strip() or "uuid"
        self._name_key = str(name_key or "name").strip() or "name"

    def set_anchor(self, anchor: QWidget) -> None:
        self._anchor = anchor

    def open_with_options(self, options: list[dict[str, Any]]) -> None:
        self._all_options = list(options or [])
        self._search_input.blockSignals(True)
        self._search_input.clear()
        self._search_input.blockSignals(False)
        self._apply_filter("")
        if self._anchor is not None:
            pad = self.shell_shadow_pad()
            self.setFixedWidth(max(220, self._anchor.width()) + pad * 2)
        self._show_below_anchor()
        self._search_input.setFocus(Qt.FocusReason.PopupFocusReason)

    def _apply_filter(self, query: str) -> None:
        self._list.clear()
        matched: list[dict[str, Any]] = []
        for option in self._all_options:
            name = str(option.get(self._name_key, "") or "").strip()
            if not name:
                continue
            if fuzzy_match_option(name, query):
                matched.append(option)

        if not matched:
            item = QListWidgetItem("无匹配结果")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(item)
        else:
            for option in matched:
                name = str(option.get(self._name_key, "") or "").strip()
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, option)
                item.setSizeHint(QSize(0, self.ROW_HEIGHT))
                self._list.addItem(item)

        visible_rows = max(1, min(self._list.count(), self.MAX_VISIBLE_ROWS))
        list_height = visible_rows * self.ROW_HEIGHT + 4
        search_height = 32 + 6 + 6 + 4
        self.setFixedHeight(search_height + list_height + 8)
        if self._list.count() <= self.MAX_VISIBLE_ROWS:
            self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        else:
            self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def _show_below_anchor(self) -> None:
        if self._anchor is None:
            self.hide()
            return
        pad = self.shell_shadow_pad()
        global_pos = self._anchor.mapToGlobal(
            QPoint(-pad, self._anchor.height() + 2 - pad)
        )
        self.move(global_pos)
        self.show()
        self.raise_()
        self.activateWindow()

    def _handle_item_clicked(self, item: QListWidgetItem) -> None:
        option = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(option, dict):
            return
        name = str(option.get(self._name_key, "") or "").strip()
        if not name:
            return
        self.option_selected.emit(option)
        self.hide()


class SearchableFilterCombo(QWidget):
    """只读展示 + 弹出可搜索列表，选项为 {uuid_key, name_key, ...} 字典。"""

    selection_changed = pyqtSignal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        uuid_key: str,
        name_key: str,
        placeholder: str = "请选择",
        clearable: bool = False,
        cleared_placeholder: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._uuid_key = str(uuid_key or "uuid").strip() or "uuid"
        self._name_key = str(name_key or "name").strip() or "name"
        self._placeholder = str(placeholder or "请选择")
        self._cleared_placeholder = str(cleared_placeholder or placeholder or "请选择")
        self._clearable = bool(clearable)
        self._options: list[dict[str, Any]] = []
        self._selected: dict[str, str] = {self._uuid_key: "", self._name_key: ""}
        self._interactive = False
        self._suppress_signal = False
        self._display_full_text = ""

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._wrap = QFrame(self)
        self._wrap.setObjectName("AlmFilterFieldComboWrap")
        self._wrap.setFixedHeight(28)
        wrap_layout = QHBoxLayout(self._wrap)
        wrap_layout.setContentsMargins(8, 0, 0, 0)
        wrap_layout.setSpacing(0)

        self._display = QLineEdit(self._wrap)
        self._display.setObjectName("AlmFilterFieldComboDisplay")
        self._display.setReadOnly(True)
        self._display.setPlaceholderText(self._placeholder)
        apply_pointer_cursor(self._display)
        self._display.installEventFilter(self)
        wrap_layout.addWidget(self._display, 1)

        self._clear_btn: QPushButton | None = None
        if self._clearable:
            self._clear_btn = QPushButton("×", self._wrap)
            self._clear_btn.setObjectName("AlmFilterFieldComboClearButton")
            self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._clear_btn.setFixedSize(18, 18)
            self._clear_btn.setVisible(False)
            self._clear_btn.clicked.connect(self._on_clear_clicked)
            wrap_layout.addWidget(self._clear_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self._arrow = QLabel("▼", self._wrap)
        self._arrow.setObjectName("AlmFilterFieldComboArrow")
        self._arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._arrow.setFixedWidth(22)
        apply_pointer_cursor(self._arrow)
        self._arrow.installEventFilter(self)
        wrap_layout.addWidget(self._arrow, 0)

        outer.addWidget(self._wrap, 1)

        self._popup = SearchableFilterPopup(self.window())
        self._popup.configure_keys(uuid_key=self._uuid_key, name_key=self._name_key)
        self._popup.option_selected.connect(self._on_popup_option_selected)
        apply_pointer_cursor(self._wrap, recursive=True)
        self._wrap.installEventFilter(self)

    def eventFilter(self, watched: QObject, event) -> bool:  # type: ignore[override]
        from PyQt6.QtCore import QEvent

        if event.type() == QEvent.Type.Resize and watched is self._display:
            self._refresh_display_elide()
        if event.type() == QEvent.Type.MouseButtonPress:
            if watched in {self._wrap, self._display, self._arrow} and self._interactive:
                self._open_popup()
                return True
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._refresh_display_elide()

    def _set_display_text(self, full: str) -> None:
        self._display_full_text = str(full or "").strip()
        _apply_elided_line_edit(self._display, self._display_full_text)

    def _clear_display_text(self, *, placeholder: str) -> None:
        self._display_full_text = ""
        self._display.clear()
        self._display.setToolTip("")
        self._display.setPlaceholderText(placeholder)

    def _refresh_display_elide(self) -> None:
        if self._display_full_text:
            _apply_elided_line_edit(self._display, self._display_full_text)

    def apply_theme(self) -> None:
        style = alm_filter_field_control_stylesheet()
        self.setStyleSheet(style)
        self._popup.apply_theme()

    def set_options(
        self,
        options: list[dict[str, Any]],
        *,
        preferred_uuid: str = "",
        preferred_name: str = "",
        allow_empty: bool | None = None,
    ) -> None:
        normalized: list[dict[str, Any]] = []
        for option in options or []:
            if not isinstance(option, dict):
                continue
            name = str(option.get(self._name_key, "") or "").strip()
            if not name:
                continue
            normalized.append(dict(option))

        self._options = normalized
        self._interactive = bool(self._options)
        self._wrap.setEnabled(self._interactive)
        self._display.setEnabled(self._interactive)

        if not self._options:
            self._selected = {self._uuid_key: "", self._name_key: ""}
            self._clear_display_text(placeholder=self._placeholder)
            self._update_clear_button_visibility()
            return

        if allow_empty is None:
            allow_empty = self._clearable

        preferred = self._resolve_preferred(preferred_uuid, preferred_name)
        if preferred is None:
            if allow_empty:
                self.clear_selection(emit=False)
            else:
                self._apply_selection(self._options[0], emit=False)
        else:
            self._apply_selection(preferred, emit=False)

    def clear_selection(self, *, emit: bool = True) -> None:
        """清空当前选中（用于可清除的下拉框，表示不按该项筛选）。"""
        self._selected = {self._uuid_key: "", self._name_key: ""}
        self._clear_display_text(placeholder=self._cleared_placeholder)
        self._update_clear_button_visibility()
        if emit and not self._suppress_signal:
            self.selection_changed.emit()

    def has_selection(self) -> bool:
        return bool(str(self._selected.get(self._name_key, "") or "").strip())

    def set_empty_state(self, placeholder_text: str, *, enabled: bool = False) -> None:
        self._options = []
        self._interactive = False
        self._selected = {self._uuid_key: "", self._name_key: ""}
        self._wrap.setEnabled(enabled)
        self._display.setEnabled(enabled)
        self._clear_display_text(placeholder=str(placeholder_text or self._placeholder))
        self._update_clear_button_visibility()

    def selected(self) -> dict[str, str]:
        return {
            self._uuid_key: str(self._selected.get(self._uuid_key, "") or "").strip(),
            self._name_key: str(self._selected.get(self._name_key, "") or "").strip(),
        }

    def is_interactive(self) -> bool:
        return self._interactive

    def _resolve_preferred(
        self,
        preferred_uuid: str,
        preferred_name: str,
    ) -> dict[str, Any] | None:
        uuid = str(preferred_uuid or "").strip()
        name = str(preferred_name or "").strip()
        if uuid:
            for option in self._options:
                if str(option.get(self._uuid_key, "") or "").strip() == uuid:
                    return option
        if name:
            for option in self._options:
                if str(option.get(self._name_key, "") or "").strip() == name:
                    return option
        return None

    def _apply_selection(self, option: dict[str, Any], *, emit: bool) -> None:
        self._selected = {
            self._uuid_key: str(option.get(self._uuid_key, "") or "").strip(),
            self._name_key: str(option.get(self._name_key, "") or "").strip(),
        }
        self._set_display_text(self._selected[self._name_key])
        self._update_clear_button_visibility()
        if emit and not self._suppress_signal:
            self.selection_changed.emit()

    def _update_clear_button_visibility(self) -> None:
        if self._clear_btn is None:
            return
        self._clear_btn.setVisible(
            self._clearable and self._interactive and self.has_selection()
        )
        self._refresh_display_elide()

    def _on_clear_clicked(self) -> None:
        if not self._clearable or not self._interactive:
            return
        previous = dict(self._selected)
        self.clear_selection(emit=False)
        if previous != self._selected:
            self.selection_changed.emit()

    def _open_popup(self) -> None:
        if not self._interactive or not self._options:
            return
        self._popup.set_anchor(self._wrap)
        self._popup.configure_keys(uuid_key=self._uuid_key, name_key=self._name_key)
        self._popup.open_with_options(self._options)

    def _on_popup_option_selected(self, option: dict[str, Any]) -> None:
        previous = dict(self._selected)
        self._apply_selection(option, emit=False)
        if self._selected != previous:
            self.selection_changed.emit()


class _MultiFilterOptionRow(QWidget):
    """多选下拉列表行：复选框 + 选项名。"""

    toggled = pyqtSignal(dict, bool)

    def __init__(
        self,
        option: dict[str, Any],
        *,
        uuid_key: str,
        name_key: str,
        checked: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._option = dict(option)
        self._uuid_key = uuid_key
        self._name_key = name_key
        self.setFixedHeight(FILTER_POPUP_ROW_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(6)
        name = str(option.get(name_key, "") or "").strip()
        self._checkbox = FilterCheckBox(name, self)
        row_font = ensure_positive_point_size(self._checkbox.font(), default_pt=12)
        self._checkbox.setFont(row_font)
        self._checkbox.blockSignals(True)
        self._checkbox.setChecked(checked)
        self._checkbox.blockSignals(False)
        self._checkbox.stateChanged.connect(self._on_state_changed)
        layout.addWidget(self._checkbox, 1)
        apply_pointer_cursor(self, recursive=True)
        self._sync_row_font()

    def _sync_row_font(self) -> None:
        font = self._checkbox.font()
        font.setPointSize(12)
        self._checkbox.setFont(ensure_positive_point_size(font, default_pt=12))

    def option_key(self) -> str:
        uuid = str(self._option.get(self._uuid_key, "") or "").strip()
        if uuid:
            return f"uuid:{uuid}"
        name = str(self._option.get(self._name_key, "") or "").strip()
        return f"name:{name}"

    def set_checked(self, checked: bool) -> None:
        self._checkbox.blockSignals(True)
        self._checkbox.setChecked(checked)
        self._checkbox.blockSignals(False)

    def apply_theme(self) -> None:
        self._checkbox.apply_theme()
        self._sync_row_font()

    def _on_state_changed(self, _state: int) -> None:
        self.toggled.emit(self._option, self._checkbox.isChecked())


class SearchableMultiFilterPopup(RoundedPopupShellMixin, QFrame):
    """多选下拉浮层：搜索 + 带复选框的选项列表。"""

    option_toggled = pyqtSignal(dict, bool)
    ROW_HEIGHT = FILTER_POPUP_ROW_HEIGHT
    MAX_VISIBLE_ROWS = 8
    _active_instances: list["SearchableMultiFilterPopup"] = []

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("SearchableFilterPopup")
        self._init_rounded_shell()
        self._anchor: QWidget | None = None
        self._all_options: list[dict[str, Any]] = []
        self._uuid_key = "uuid"
        self._name_key = "name"
        self._selected_keys: set[str] = set()
        self._row_widgets: dict[str, _MultiFilterOptionRow] = {}
        SearchableMultiFilterPopup._active_instances.append(self)
        self.destroyed.connect(self._on_destroyed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        search_box = QFrame(self)
        search_box.setObjectName("SearchableFilterSearchBox")
        search_box.setFixedHeight(32)
        search_row = QHBoxLayout(search_box)
        search_row.setContentsMargins(8, 0, 8, 0)
        search_row.setSpacing(0)

        self._search_input = _CompositionAwareLineEdit(search_box)
        self._search_input.setObjectName("SearchableFilterSearchInput")
        self._search_input.setPlaceholderText("搜索")
        self._search_input.committed_text_changed.connect(self._apply_filter)
        search_row.addWidget(self._search_input, 1)
        layout.addWidget(search_box)

        self._list = QListWidget(self)
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        apply_pointer_cursor(self._list)
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(self._list)
        layout.addWidget(self._list, 1)

        self.apply_theme()

    @classmethod
    def instances(cls) -> list["SearchableMultiFilterPopup"]:
        return [item for item in cls._active_instances if item is not None]

    def _on_destroyed(self, *_args) -> None:
        try:
            SearchableMultiFilterPopup._active_instances.remove(self)
        except ValueError:
            pass

    def apply_theme(self) -> None:
        from components.alm.theme_bridge.component_styles import searchable_filter_popup_stylesheet

        self.setStyleSheet(searchable_filter_popup_stylesheet())
        self.invalidate_rounded_shell()
        for row in self._row_widgets.values():
            row.apply_theme()

    def configure_keys(self, *, uuid_key: str, name_key: str) -> None:
        self._uuid_key = str(uuid_key or "uuid").strip() or "uuid"
        self._name_key = str(name_key or "name").strip() or "name"

    def set_anchor(self, anchor: QWidget) -> None:
        self._anchor = anchor

    def open_with_options(
        self,
        options: list[dict[str, Any]],
        *,
        selected_keys: set[str],
    ) -> None:
        self._all_options = list(options or [])
        self._selected_keys = set(selected_keys)
        self._search_input.blockSignals(True)
        self._search_input.clear()
        self._search_input.blockSignals(False)
        self._apply_filter("")
        if self._anchor is not None:
            pad = self.shell_shadow_pad()
            self.setFixedWidth(max(220, self._anchor.width()) + pad * 2)
        self._show_below_anchor()
        self._search_input.setFocus(Qt.FocusReason.PopupFocusReason)

    def update_selection_keys(self, selected_keys: set[str]) -> None:
        self._selected_keys = set(selected_keys)
        for key, row in self._row_widgets.items():
            row.set_checked(key in self._selected_keys)

    @staticmethod
    def option_key(option: dict[str, Any], *, uuid_key: str, name_key: str) -> str:
        uuid = str(option.get(uuid_key, "") or "").strip()
        if uuid:
            return f"uuid:{uuid}"
        name = str(option.get(name_key, "") or "").strip()
        return f"name:{name}"

    def _apply_filter(self, query: str) -> None:
        self._list.clear()
        self._row_widgets.clear()
        matched: list[dict[str, Any]] = []
        for option in self._all_options:
            name = str(option.get(self._name_key, "") or "").strip()
            if not name:
                continue
            if fuzzy_match_option(name, query):
                matched.append(option)

        if not matched:
            item = QListWidgetItem("无匹配结果")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(item)
        else:
            for option in matched:
                key = self.option_key(option, uuid_key=self._uuid_key, name_key=self._name_key)
                row = _MultiFilterOptionRow(
                    option,
                    uuid_key=self._uuid_key,
                    name_key=self._name_key,
                    checked=key in self._selected_keys,
                )
                row.toggled.connect(self._handle_row_toggled)
                self._row_widgets[key] = row
                item = QListWidgetItem(self._list)
                item.setSizeHint(QSize(0, self.ROW_HEIGHT))
                self._list.addItem(item)
                self._list.setItemWidget(item, row)

        visible_rows = max(1, min(self._list.count(), self.MAX_VISIBLE_ROWS))
        list_height = visible_rows * self.ROW_HEIGHT + 4
        search_height = 32 + 6 + 6 + 4
        self.setFixedHeight(search_height + list_height + 8)
        if self._list.count() <= self.MAX_VISIBLE_ROWS:
            self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        else:
            self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def _show_below_anchor(self) -> None:
        if self._anchor is None:
            self.hide()
            return
        pad = self.shell_shadow_pad()
        global_pos = self._anchor.mapToGlobal(
            QPoint(-pad, self._anchor.height() + 2 - pad)
        )
        self.move(global_pos)
        self.show()
        self.raise_()
        self.activateWindow()

    def _handle_row_toggled(self, option: dict[str, Any], checked: bool) -> None:
        key = self.option_key(option, uuid_key=self._uuid_key, name_key=self._name_key)
        if checked:
            self._selected_keys.add(key)
        else:
            self._selected_keys.discard(key)
        self.option_toggled.emit(option, checked)


class SearchableMultiFilterCombo(QWidget):
    """多选可搜索下拉：展示已选摘要，弹层内勾选多个选项。"""

    selection_changed = pyqtSignal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        uuid_key: str,
        name_key: str,
        placeholder: str = "请选择",
        clearable: bool = False,
        cleared_placeholder: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._uuid_key = str(uuid_key or "uuid").strip() or "uuid"
        self._name_key = str(name_key or "name").strip() or "name"
        self._placeholder = str(placeholder or "请选择")
        self._cleared_placeholder = str(cleared_placeholder or placeholder or "请选择")
        self._clearable = bool(clearable)
        self._options: list[dict[str, Any]] = []
        self._selected_items: list[dict[str, Any]] = []
        self._interactive = False
        self._suppress_signal = False
        self._display_full_text = ""

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._wrap = QFrame(self)
        self._wrap.setObjectName("AlmFilterFieldComboWrap")
        self._wrap.setFixedHeight(28)
        wrap_layout = QHBoxLayout(self._wrap)
        wrap_layout.setContentsMargins(8, 0, 0, 0)
        wrap_layout.setSpacing(0)

        self._display = QLineEdit(self._wrap)
        self._display.setObjectName("AlmFilterFieldComboDisplay")
        self._display.setReadOnly(True)
        self._display.setPlaceholderText(self._placeholder)
        apply_pointer_cursor(self._display)
        self._display.installEventFilter(self)
        wrap_layout.addWidget(self._display, 1)

        self._clear_btn: QPushButton | None = None
        if self._clearable:
            self._clear_btn = QPushButton("×", self._wrap)
            self._clear_btn.setObjectName("AlmFilterFieldComboClearButton")
            self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._clear_btn.setFixedSize(18, 18)
            self._clear_btn.setVisible(False)
            self._clear_btn.clicked.connect(self._on_clear_clicked)
            wrap_layout.addWidget(self._clear_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self._arrow = QLabel("▼", self._wrap)
        self._arrow.setObjectName("AlmFilterFieldComboArrow")
        self._arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._arrow.setFixedWidth(22)
        apply_pointer_cursor(self._arrow)
        self._arrow.installEventFilter(self)
        wrap_layout.addWidget(self._arrow, 0)

        outer.addWidget(self._wrap, 1)

        self._popup = SearchableMultiFilterPopup(self.window())
        self._popup.configure_keys(uuid_key=self._uuid_key, name_key=self._name_key)
        self._popup.option_toggled.connect(self._on_popup_option_toggled)
        apply_pointer_cursor(self._wrap, recursive=True)
        self._wrap.installEventFilter(self)

    def eventFilter(self, watched: QObject, event) -> bool:  # type: ignore[override]
        from PyQt6.QtCore import QEvent

        if event.type() == QEvent.Type.Resize and watched is self._display:
            self._refresh_display_elide()
        if event.type() == QEvent.Type.MouseButtonPress:
            if watched in {self._wrap, self._display, self._arrow} and self._interactive:
                self._open_popup()
                return True
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._refresh_display_elide()

    def _set_display_text(self, full: str) -> None:
        self._display_full_text = str(full or "").strip()
        _apply_elided_line_edit(self._display, self._display_full_text)

    def _clear_display_text(self, *, placeholder: str) -> None:
        self._display_full_text = ""
        self._display.clear()
        self._display.setToolTip("")
        self._display.setPlaceholderText(placeholder)

    def _refresh_display_elide(self) -> None:
        if self._display_full_text:
            _apply_elided_line_edit(self._display, self._display_full_text)

    def apply_theme(self) -> None:
        style = alm_filter_field_control_stylesheet()
        self.setStyleSheet(style)
        self._popup.apply_theme()

    def set_options(
        self,
        options: list[dict[str, Any]],
        *,
        preferred_uuids: list[str] | None = None,
        preferred_names: list[str] | None = None,
        allow_empty: bool | None = None,
    ) -> None:
        normalized: list[dict[str, Any]] = []
        for option in options or []:
            if not isinstance(option, dict):
                continue
            name = str(option.get(self._name_key, "") or "").strip()
            if not name:
                continue
            normalized.append(dict(option))

        self._options = normalized
        self._interactive = bool(self._options)
        self._wrap.setEnabled(self._interactive)
        self._display.setEnabled(self._interactive)

        if not self._options:
            self._selected_items = []
            self._clear_display_text(placeholder=self._placeholder)
            self._update_clear_button_visibility()
            return

        if allow_empty is None:
            allow_empty = self._clearable

        preferred_items = self._resolve_preferred_items(
            preferred_uuids or [],
            preferred_names or [],
        )
        if not preferred_items:
            if allow_empty:
                self.clear_selection(emit=False)
            else:
                self._apply_selection([self._options[0]], emit=False)
        else:
            self._apply_selection(preferred_items, emit=False)

    def clear_selection(self, *, emit: bool = True) -> None:
        self._selected_items = []
        self._clear_display_text(placeholder=self._cleared_placeholder)
        self._update_clear_button_visibility()
        if self._popup.isVisible():
            self._popup.update_selection_keys(set())
        if emit and not self._suppress_signal:
            self.selection_changed.emit()

    def has_selection(self) -> bool:
        return bool(self._selected_items)

    def set_empty_state(self, placeholder_text: str, *, enabled: bool = False) -> None:
        self._options = []
        self._interactive = False
        self._selected_items = []
        self._wrap.setEnabled(enabled)
        self._display.setEnabled(enabled)
        self._clear_display_text(placeholder=str(placeholder_text or self._placeholder))
        self._update_clear_button_visibility()

    def selected_items(self) -> list[dict[str, str]]:
        items: list[dict[str, str]] = []
        for option in self._selected_items:
            items.append(
                {
                    self._uuid_key: str(option.get(self._uuid_key, "") or "").strip(),
                    self._name_key: str(option.get(self._name_key, "") or "").strip(),
                }
            )
        return items

    def selected(self) -> dict[str, str]:
        items = self.selected_items()
        if not items:
            return {self._uuid_key: "", self._name_key: ""}
        return {
            self._uuid_key: ",".join(item[self._uuid_key] for item in items if item[self._uuid_key]),
            self._name_key: "、".join(item[self._name_key] for item in items if item[self._name_key]),
        }

    def is_interactive(self) -> bool:
        return self._interactive

    def set_field_enabled(self, enabled: bool, *, placeholder: str = "") -> None:
        self._wrap.setEnabled(enabled)
        self._display.setEnabled(enabled)
        if placeholder and not self.has_selection():
            self._display.setPlaceholderText(placeholder)

    def apply_selection(self, items: list[dict[str, Any]], *, emit: bool = False) -> None:
        resolved = self._resolve_preferred_items(
            [str(item.get(self._uuid_key, "") or "").strip() for item in items],
            [str(item.get(self._name_key, "") or "").strip() for item in items],
        )
        self._apply_selection(resolved, emit=emit)

    def _resolve_preferred_items(
        self,
        preferred_uuids: list[str],
        preferred_names: list[str],
    ) -> list[dict[str, Any]]:
        resolved: list[dict[str, Any]] = []
        seen: set[str] = set()
        for uuid in preferred_uuids:
            token = str(uuid or "").strip()
            if not token:
                continue
            for option in self._options:
                key = SearchableMultiFilterPopup.option_key(
                    option,
                    uuid_key=self._uuid_key,
                    name_key=self._name_key,
                )
                if key in seen:
                    continue
                if str(option.get(self._uuid_key, "") or "").strip() == token:
                    resolved.append(option)
                    seen.add(key)
                    break
        for name in preferred_names:
            token = str(name or "").strip()
            if not token:
                continue
            for option in self._options:
                key = SearchableMultiFilterPopup.option_key(
                    option,
                    uuid_key=self._uuid_key,
                    name_key=self._name_key,
                )
                if key in seen:
                    continue
                if str(option.get(self._name_key, "") or "").strip() == token:
                    resolved.append(option)
                    seen.add(key)
                    break
        return resolved

    def _selected_keys(self) -> set[str]:
        return {
            SearchableMultiFilterPopup.option_key(
                option,
                uuid_key=self._uuid_key,
                name_key=self._name_key,
            )
            for option in self._selected_items
        }

    def _apply_selection(self, items: list[dict[str, Any]], *, emit: bool) -> None:
        previous_keys = self._selected_keys()
        self._selected_items = [dict(item) for item in items]
        self._refresh_display_text()
        self._update_clear_button_visibility()
        if self._popup.isVisible():
            self._popup.update_selection_keys(self._selected_keys())
        if emit and not self._suppress_signal and self._selected_keys() != previous_keys:
            self.selection_changed.emit()

    def _refresh_display_text(self) -> None:
        if not self._selected_items:
            self._clear_display_text(placeholder=self._cleared_placeholder)
            return
        if len(self._selected_items) == 1:
            text = str(self._selected_items[0].get(self._name_key, "") or "").strip()
        else:
            text = f"已选 {len(self._selected_items)} 项"
        self._set_display_text(text)

    def _update_clear_button_visibility(self) -> None:
        if self._clear_btn is None:
            return
        self._clear_btn.setVisible(
            self._clearable and self._interactive and self.has_selection()
        )
        self._refresh_display_elide()

    def _on_clear_clicked(self) -> None:
        if not self._clearable or not self._interactive:
            return
        previous = list(self._selected_items)
        self.clear_selection(emit=False)
        if previous:
            self.selection_changed.emit()

    def _open_popup(self) -> None:
        if not self._interactive or not self._options:
            return
        self._popup.set_anchor(self._wrap)
        self._popup.configure_keys(uuid_key=self._uuid_key, name_key=self._name_key)
        self._popup.open_with_options(self._options, selected_keys=self._selected_keys())

    def _on_popup_option_toggled(self, option: dict[str, Any], checked: bool) -> None:
        key = SearchableMultiFilterPopup.option_key(
            option,
            uuid_key=self._uuid_key,
            name_key=self._name_key,
        )
        current_keys = self._selected_keys()
        if checked:
            if key in current_keys:
                return
            self._selected_items.append(dict(option))
        else:
            self._selected_items = [
                item
                for item in self._selected_items
                if SearchableMultiFilterPopup.option_key(
                    item,
                    uuid_key=self._uuid_key,
                    name_key=self._name_key,
                )
                != key
            ]
        self._refresh_display_text()
        self._update_clear_button_visibility()
        if not self._suppress_signal:
            self.selection_changed.emit()
