"""ALM 成员筛选控件：供 ALM 筛选面板与 BI 工具栏复用。"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from components.alm.http.alm_filter_store import (
    MEMBER_KIND_KEY,
    MEMBER_KIND_USER_GROUP,
    member_record_identity,
    normalize_member_record,
)

from .cursor_helper import apply_pointer_cursor
from .member_avatar import MemberAvatarLabel, member_display_name
from .member_search_dropdown import MemberSearchDropdown

_FILTER_CONTROL_HEIGHT = 28


class _FilterHintLabel(QLabel):
    def setText(self, text: str) -> None:  # type: ignore[override]
        normalized = str(text or "").strip()
        super().setText(normalized)
        self.setVisible(bool(normalized))


_MEMBER_SETTINGS_BTN_SIZE = 26


class _MemberSearchSettingsButton(QWidget):
    clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(_MEMBER_SETTINGS_BTN_SIZE, _MEMBER_SETTINGS_BTN_SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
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
        from components.alm.theme_bridge import global_theme_manager

        tokens = global_theme_manager.tokens
        if self._hovered:
            return tokens.alm_filter_field_text
        return tokens.alm_filter_hint

    def paintEvent(self, event) -> None:  # noqa: N802
        from PyQt6.QtGui import QPainter

        from components.alm.ui.icon_paint_utils import paint_settings_gear_icon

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


class AlmMemberFilterField(QWidget):
    """成员/用户组搜索与 chips 选择框。"""

    members_changed = pyqtSignal()
    settings_clicked = pyqtSignal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        search_callback: Callable[[str, MemberSearchDropdown, QLabel], None] | None = None,
        show_settings: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("AlmMemberFilterField")
        self._search_callback = search_callback
        self._show_settings = bool(show_settings)
        self._selected_members: list[dict[str, str]] = []
        self._user_group_records: list[dict[str, str]] = []
        self._user_group_member_uuids: dict[str, list[str]] = {}
        self._suppress_user_group_dropdown_once = False

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self._member_field_combo = QComboBox()
        self._member_field_combo.setObjectName("AlmFilterFieldCombo")
        self._member_field_combo.addItems(["成员", "用户组"])
        self._member_field_combo.setFixedWidth(96)
        self._member_field_combo.setFixedHeight(_FILTER_CONTROL_HEIGHT)
        apply_pointer_cursor(self._member_field_combo)
        row.addWidget(self._member_field_combo, 0, Qt.AlignmentFlag.AlignVCenter)

        self._member_box = QFrame()
        self._member_box.setObjectName("MemberSearchBox")
        self._member_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._member_box.setAutoFillBackground(False)
        self._member_box.setFixedHeight(_FILTER_CONTROL_HEIGHT)
        self._member_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        box_layout = QHBoxLayout(self._member_box)
        box_layout.setContentsMargins(6, 1, 2, 1)
        box_layout.setSpacing(4)

        self._member_chips_host = QWidget(self._member_box)
        self._member_chips_host.setObjectName("MemberChipsHost")
        self._member_chips_host.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Fixed,
        )
        self._member_chips_layout = QHBoxLayout(self._member_chips_host)
        self._member_chips_layout.setContentsMargins(0, 0, 0, 0)
        self._member_chips_layout.setSpacing(4)
        box_layout.addWidget(self._member_chips_host, 0, Qt.AlignmentFlag.AlignVCenter)

        self._member_input = QLineEdit()
        self._member_input.setPlaceholderText("搜索并添加成员")
        self._member_input.setMinimumWidth(120)
        self._member_input.setFixedHeight(20)
        self._member_input.installEventFilter(self)
        box_layout.addWidget(self._member_input, 1)

        self._member_settings_btn: _MemberSearchSettingsButton | None = None
        if self._show_settings:
            self._member_settings_btn = _MemberSearchSettingsButton(self._member_box)
            self._member_settings_btn.clicked.connect(self.settings_clicked.emit)
            box_layout.addWidget(
                self._member_settings_btn,
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )

        row.addWidget(self._member_box, 1)

        self._search_status = _FilterHintLabel("")
        self._search_status.setObjectName("AlmFilterHint")
        row.addWidget(self._search_status, 0, Qt.AlignmentFlag.AlignVCenter)

        self._member_dropdown = MemberSearchDropdown(self.window())
        self._member_dropdown.set_anchor(self._member_box)
        self._member_input.textChanged.connect(self._schedule_member_search)
        self._member_field_combo.currentIndexChanged.connect(self._on_member_field_changed)
        self._member_dropdown.member_selected.connect(self._select_member)

    def set_search_callback(
        self,
        callback: Callable[[str, MemberSearchDropdown, QLabel], None] | None,
    ) -> None:
        self._search_callback = callback

    def selected_member_records(self) -> list[dict[str, str]]:
        return [dict(record) for record in self._selected_members]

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

    def focus_search_input(self) -> None:
        self._member_input.setFocus()

    def apply_theme(self) -> None:
        from components.alm.ui.alm_member_filter_panel import _filter_panel_stylesheet

        self.setStyleSheet(_filter_panel_stylesheet())
        if self._member_settings_btn is not None:
            self._member_settings_btn.update()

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

    def _on_member_field_changed(self, _index: int) -> None:
        self._member_input.clear()
        self._search_status.setText("")
        self._member_dropdown.hide_popup()
        self._member_dropdown.clear_results()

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
            self.members_changed.emit()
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
            self.members_changed.emit()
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
        if self._search_callback is not None:
            self._search_callback(keyword, self._member_dropdown, self._search_status)
