from __future__ import annotations

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt

from components.alm.ui.alm_table_column_defs import (
    COLUMN_KEY_ACTUAL_STEP_STATS,
    COLUMN_KEY_PRIMARY,
    COLUMN_KEY_SUB_TASKS,
    COLUMN_KEY_TO_LOGICAL,
    TABLE_KEY_TEST_PLAN_DETAIL,
    TABLE_KEY_TEST_PLANS,
    column_labels_for_table,
    default_column_order_for_table,
    normalize_column_order,
    normalize_hidden_keys,
    visible_column_keys,
)
from components.alm.ui.alm_test_plan_actual_step_stats import (
    actual_step_stats_from_row,
    format_actual_step_stats_percent_label,
    format_actual_step_stats_tooltip,
)
from components.alm.ui.alm_test_plan_tested_cases_cell import (
    format_tested_cases_percent_label,
    format_tested_cases_tooltip,
    tested_cases_summary_from_row,
)
from components.alm.ui.alm_test_plan_case_progress import decode_test_plan_case_counts
from components.alm.http.alm_table_helpers import (
    format_alm_timestamp,
    format_test_plan_case_progress,
    format_test_plan_case_result_label,
    normalize_description_display,
)
from components.alm.http.alm_ui_constants import AlmTaskRow
from components.alm.ui.member_avatar import member_display_name

ALM_RAW_TEXT_ROLE = Qt.ItemDataRole.UserRole

_LOGICAL_TAG_COLUMNS = frozenset({3, 4, 18, 19, 20, 23, 24})
_LOGICAL_MEMBER_COLUMNS = frozenset({6, 7})


def _row_field(row: AlmTaskRow, index: int) -> str:
    """按列下标读取单元格文本，避免整行 tuple 分配。"""
    return str(row[index] if len(row) > index else "").strip()


def _description_preview(text: str, *, max_len: int = 120) -> str:
    """表格描述列单行截断预览（完整文案见 tooltip）。"""
    one_line = " ".join(normalize_description_display(text).split())
    if len(one_line) <= max_len:
        return one_line
    return f"{one_line[: max_len - 1]}…"


class AlmTaskTableModel(QAbstractTableModel):
    """ALM 任务/缺陷表数据模型（QTableView 仅渲染可见行）。"""

    def __init__(
        self,
        table_key: str,
        *,
        column_order: list[str] | None = None,
        hidden_keys: set[str] | list[str] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._table_key = table_key
        self._column_order = normalize_column_order(
            column_order or list(default_column_order_for_table(table_key)),
            table_key=table_key,
        )
        self._hidden_keys = normalize_hidden_keys(hidden_keys)
        self._primary_column_label = ""
        self._headers: list[str] = []
        self._visible_keys: list[str] = []
        self._rows: list[AlmTaskRow] = []
        self._rebuild_visible_columns()

    @property
    def table_key(self) -> str:
        return self._table_key

    @property
    def column_order(self) -> list[str]:
        return list(self._column_order)

    @property
    def hidden_keys(self) -> set[str]:
        return set(self._hidden_keys)

    def headers(self) -> list[str]:
        return list(self._headers)

    def rows(self) -> list[AlmTaskRow]:
        return self._rows

    def row_at(self, row: int) -> AlmTaskRow | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def logical_column(self, view_column: int) -> int:
        if 0 <= view_column < len(self._visible_keys):
            key = self._visible_keys[view_column]
            return COLUMN_KEY_TO_LOGICAL[key]
        return 0

    def column_key_at(self, view_column: int) -> str | None:
        if 0 <= view_column < len(self._visible_keys):
            return self._visible_keys[view_column]
        return None

    def primary_view_column(self) -> int | None:
        try:
            return self._visible_keys.index(COLUMN_KEY_PRIMARY)
        except ValueError:
            return None

    def apply_column_layout(self, order: list[str], hidden_keys: set[str] | list[str]) -> None:
        self.beginResetModel()
        self._column_order = normalize_column_order(order, table_key=self._table_key)
        self._hidden_keys = normalize_hidden_keys(hidden_keys)
        count = len(self._rows)
        self._rebuild_visible_columns()
        self.endResetModel()
        self.set_primary_column_count(count)

    def _rebuild_visible_columns(self) -> None:
        self._visible_keys = visible_column_keys(
            self._column_order,
            self._hidden_keys,
            table_key=self._table_key,
        )
        labels = column_labels_for_table(self._table_key, self._column_order, self._hidden_keys)
        self._headers = labels
        primary_index = self.primary_view_column()
        if primary_index is not None and labels:
            self._primary_column_label = labels[primary_index].split("  ", 1)[0].strip()

    def set_rows(self, rows: list[AlmTaskRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()
        self.set_primary_column_count(len(self._rows))

    def replace_rows(self, rows: list[AlmTaskRow]) -> None:
        """增量更新行：优先 append/trim/中间 diff，避免不必要的 beginResetModel。"""
        if rows is self._rows:
            new_rows = rows
        else:
            new_rows = list(rows)
        old_rows = self._rows
        if new_rows is old_rows:
            self.set_primary_column_count(len(new_rows))
            return
        if len(new_rows) == len(old_rows) and new_rows == old_rows:
            self.set_primary_column_count(len(new_rows))
            return

        old_len = len(old_rows)
        new_len = len(new_rows)

        prefix = 0
        while prefix < old_len and prefix < new_len and old_rows[prefix] == new_rows[prefix]:
            prefix += 1

        suffix = 0
        while (
            suffix < old_len - prefix
            and suffix < new_len - prefix
            and old_rows[old_len - 1 - suffix] == new_rows[new_len - 1 - suffix]
        ):
            suffix += 1

        remove_count = old_len - prefix - suffix
        insert_count = new_len - prefix - suffix

        # 中间段等长仅值变化：原地替换 + dataChanged，避免 remove/insert 触发的全行重布局
        if (
            remove_count > 0
            and remove_count == insert_count
            and self.columnCount() > 0
        ):
            for offset in range(remove_count):
                self._rows[prefix + offset] = new_rows[prefix + offset]
            last_col = self.columnCount() - 1
            self.dataChanged.emit(
                self.index(prefix, 0),
                self.index(prefix + remove_count - 1, last_col),
            )
            self.set_primary_column_count(len(self._rows))
            return

        if remove_count > 0:
            self.beginRemoveRows(QModelIndex(), prefix, prefix + remove_count - 1)
            del self._rows[prefix : prefix + remove_count]
            self.endRemoveRows()

        if insert_count > 0:
            self.beginInsertRows(QModelIndex(), prefix, prefix + insert_count - 1)
            for offset, row in enumerate(new_rows[prefix : prefix + insert_count]):
                self._rows.insert(prefix + offset, row)
            self.endInsertRows()

        self.set_primary_column_count(len(self._rows))

    def set_primary_column_count(self, count: int) -> None:
        """首列表头显示为「工作项  23」/「缺陷  23」等形式。"""
        if self._table_key == TABLE_KEY_TEST_PLAN_DETAIL:
            return
        view_index = self.primary_view_column()
        if view_index is None or not self._primary_column_label:
            return
        normalized_count = max(0, int(count))
        label = f"{self._primary_column_label}  {normalized_count}"
        if self._headers[view_index] == label:
            return
        self._headers[view_index] = label
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, view_index, view_index)

    def append_rows(self, rows: list[AlmTaskRow]) -> None:
        if not rows:
            return
        start = len(self._rows)
        end = start + len(rows) - 1
        self.beginInsertRows(QModelIndex(), start, end)
        self._rows.extend(rows)
        self.endInsertRows()
        self.set_primary_column_count(len(self._rows))

    def patch_row(self, row_index: int, row: AlmTaskRow) -> None:
        if row_index < 0 or row_index >= len(self._rows):
            return
        self._rows[row_index] = row
        if self.columnCount() <= 0:
            return
        self.dataChanged.emit(
            self.index(row_index, 0),
            self.index(row_index, self.columnCount() - 1),
        )

    def cell_text_for_width(self, row: int, view_column: int) -> str:
        task_row = self.row_at(row)
        if task_row is None:
            return ""
        return self._column_plain_text(task_row, self.logical_column(view_column))

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._headers)

    def headerData(self, section: int, orientation: Qt.Orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self._headers):
            return self._headers[section]
        return None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if not index.isValid():
            return None
        task_row = self.row_at(index.row())
        if task_row is None:
            return None
        logical = self.logical_column(index.column())

        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            if logical in _LOGICAL_TAG_COLUMNS:
                return ""
            if (
                self._table_key == TABLE_KEY_TEST_PLAN_DETAIL
                and self._visible_keys[index.column()] == COLUMN_KEY_SUB_TASKS
            ):
                return ""
            return self._column_plain_text(task_row, logical)

        if role == ALM_RAW_TEXT_ROLE:
            if logical in _LOGICAL_MEMBER_COLUMNS:
                return self._member_raw_name(task_row, logical)
            return self._column_plain_text(task_row, logical)

        if role == Qt.ItemDataRole.ToolTipRole:
            return self._column_extra_tooltip(task_row, logical)

        return None

    def _member_raw_name(self, row: AlmTaskRow, logical_column: int) -> str:
        if logical_column == 6:
            return _row_field(row, 1)
        return _row_field(row, 0)

    def _column_plain_text(self, row: AlmTaskRow, logical_column: int) -> str:
        if logical_column == 0:
            return _row_field(row, 2)
        if logical_column == 1:
            return _row_field(row, 6)
        if logical_column == 2:
            return _row_field(row, 7)
        if logical_column == 3:
            return _row_field(row, 8)
        if logical_column == 4:
            return _row_field(row, 4)
        if logical_column == 5:
            return format_alm_timestamp(_row_field(row, 3))
        if logical_column == 6:
            return member_display_name(_row_field(row, 1))
        if logical_column == 7:
            return member_display_name(_row_field(row, 0))
        if logical_column == 8:
            if self._table_key == TABLE_KEY_TEST_PLANS:
                summary = tested_cases_summary_from_row(row)
                if summary is not None:
                    return format_tested_cases_percent_label(summary)
                return ""
            return _row_field(row, 12)
        if logical_column == 9:
            return _row_field(row, 13)
        if logical_column == 10:
            if self._table_key == TABLE_KEY_TEST_PLANS:
                counts = decode_test_plan_case_counts(_row_field(row, 14))
                if any(counts.values()):
                    return format_test_plan_case_progress(**counts)
                return ""
            if self._table_key == TABLE_KEY_TEST_PLAN_DETAIL:
                return format_test_plan_case_result_label(_row_field(row, 14))
            return _row_field(row, 14)
        if logical_column == 11:
            return _row_field(row, 15)
        if logical_column == 12:
            if self._table_key == TABLE_KEY_TEST_PLAN_DETAIL:
                return _row_field(row, 16)
            return format_alm_timestamp(_row_field(row, 16))
        if logical_column == 13:
            if self._table_key == TABLE_KEY_TEST_PLAN_DETAIL:
                return format_test_plan_case_result_label(_row_field(row, 14))
            return _row_field(row, 17)
        if logical_column == 14:
            return _description_preview(_row_field(row, 18))
        if logical_column == 15:
            return _row_field(row, 19)
        if logical_column == 16:
            stats = actual_step_stats_from_row(
                row,
                test_plan_detail=self._table_key == TABLE_KEY_TEST_PLAN_DETAIL,
            )
            if stats is not None:
                return format_actual_step_stats_percent_label(stats)
            return ""
        if logical_column == 17:
            return format_alm_timestamp(_row_field(row, 20))
        if logical_column == 18:
            return _row_field(row, 21)
        if logical_column == 19:
            return _row_field(row, 24)
        if logical_column == 20:
            return _row_field(row, 27)
        if logical_column == 21:
            return _row_field(row, 30)
        if logical_column == 22:
            return _row_field(row, 31)
        if logical_column == 23:
            return _row_field(row, 32)
        if logical_column == 24:
            return _row_field(row, 35)
        return ""

    def _column_extra_tooltip(self, row: AlmTaskRow, logical_column: int) -> str | None:
        """成员列、描述列、已测用例与实际结果统计列的悬停文案。"""
        if logical_column == 8 and self._table_key == TABLE_KEY_TEST_PLANS:
            summary = tested_cases_summary_from_row(row)
            if summary is not None:
                return format_tested_cases_tooltip(summary)
            return None
        if logical_column == 16 and self._table_key in {
            TABLE_KEY_TEST_PLANS,
            TABLE_KEY_TEST_PLAN_DETAIL,
        }:
            stats = actual_step_stats_from_row(
                row,
                test_plan_detail=self._table_key == TABLE_KEY_TEST_PLAN_DETAIL,
            )
            if stats is not None:
                return format_actual_step_stats_tooltip(stats)
            return None
        if logical_column == 14:
            text = normalize_description_display(_row_field(row, 18))
            return text if text else None
        if logical_column not in _LOGICAL_MEMBER_COLUMNS:
            return None
        raw = self._member_raw_name(row, logical_column)
        display = member_display_name(raw)
        if raw and raw != display:
            return raw
        return None
