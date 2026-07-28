from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from components.alm.ui.alm_table_column_defs import (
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
from components.common.checkbox_reorder_popup import CheckboxReorderList
from components.common.rounded_popup_shell import RoundedPopupShellMixin


class AlmTableColumnSettingsPanel(RoundedPopupShellMixin, QFrame):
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
        self._init_rounded_shell()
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

        self._list = CheckboxReorderList(self)
        self._list.setObjectName("AlmColumnSettingsList")
        self._list.set_locked_keys(
            {COLUMN_KEY_PRIMARY},
            tooltips={COLUMN_KEY_PRIMARY: "首列不可隐藏"},
        )
        self._list.order_changed.connect(self._on_row_order_changed)
        self._list.item_toggled.connect(self._on_item_toggled)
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

    def _on_item_toggled(self, _key: str, _checked: bool) -> None:
        self._hidden = {
            key for key, checked in self._list.checked_map().items() if not checked
        }

    def _on_row_order_changed(self, keys: list[str]) -> None:
        self._hidden = {
            key for key, checked in self._list.checked_map().items() if not checked
        }
        self._order = normalize_column_order(keys, table_key=self._table_key)
        self._populate_list()

    def _populate_list(self) -> None:
        self._list.clear_drag_state()
        labels = self._labels()
        items = [(key, labels.get(key, key)) for key in self._order]
        visible = {key for key in self._order if key not in self._hidden}
        self._list.set_items(items, checked_keys=visible)

    def _on_reset(self) -> None:
        self._order = list(default_column_order_for_table(self._table_key))
        self._hidden = default_hidden_keys_for_table(self._table_key)
        self._populate_list()

    def _on_apply(self) -> None:
        checked = self._list.checked_map()
        order = list(self._list.ordered_keys())
        hidden = [key for key in order if not checked.get(key, True)]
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
        from components.alm.http import alm_list_styles

        self.setStyleSheet(alm_list_styles.alm_column_settings_panel_style())
        self.invalidate_rounded_shell()
        self._list.apply_theme()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._list.clear_drag_state()
        super().closeEvent(event)

    def show_below(self, anchor: QWidget) -> None:
        self.adjustSize()
        global_pos = anchor.mapToGlobal(anchor.rect().bottomRight())
        pad = self.shell_shadow_pad()
        panel_width = max(300, self.sizeHint().width()) + pad * 2
        panel_height = min(420, max(280, self.sizeHint().height())) + pad * 2
        self.resize(panel_width, panel_height)
        self.move(global_pos.x() - panel_width + pad, global_pos.y() + 4 - pad)
        self.show()
        self.raise_()
        self.activateWindow()
