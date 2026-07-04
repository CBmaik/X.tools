from __future__ import annotations

import os
import sqlite3
import sys

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from components.common.member_avatar import MemberNameWidget
from components.common.ui_debounce import UiDebounceTimer


from components.http.alm_task_store import get_alm_task_db_path

DB_PATH = get_alm_task_db_path()

_ORDER_COLUMN_CANDIDATES = (
    "id",
    "fetched_at",
    "create_time_raw",
    "server_update_stamp",
    "task_uuid",
    "task_key",
)


def _quote_sql_identifier(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _resolve_order_column(columns: list[str]) -> str:
    column_set = {str(column) for column in columns}
    for candidate in _ORDER_COLUMN_CANDIDATES:
        if candidate in column_set:
            return candidate
    return "rowid"


def _build_keyword_filter(columns: list[str], keyword: str) -> tuple[str, list[str]]:
    needle = str(keyword or "").strip()
    if not needle or not columns:
        return "", []
    like = f"%{needle}%"
    clause_parts = [
        f"CAST({_quote_sql_identifier(str(column))} AS TEXT) LIKE ?"
        for column in columns
    ]
    return f"({' OR '.join(clause_parts)})", [like] * len(columns)


class AlmDbViewer(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ALM DB Viewer")
        self.resize(1100, 680)
        self.setStyleSheet(
            """
            QWidget {
                background: #17191d;
                color: #f1f3f5;
                font-size: 12px;
            }
            QComboBox, QPushButton, QLineEdit {
                background: #24272c;
                color: white;
                border: 1px solid #3a3f46;
                border-radius: 5px;
                padding: 6px 10px;
            }
            QLineEdit:focus {
                border: 1px solid #5b9bd5;
            }
            QPushButton:hover {
                background: #30343a;
            }
            QTableWidget {
                background: #111418;
                color: #f1f3f5;
                border: 1px solid #30343a;
                gridline-color: #30343a;
            }
            QHeaderView::section {
                background: #24272c;
                color: white;
                border: 1px solid #30343a;
                padding: 6px;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        self.path_label = QLabel(DB_PATH)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        toolbar.addWidget(self.path_label, 1)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索全部字段…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(220)
        self._search_debounce = UiDebounceTimer(
            self,
            lambda: self.load_table(self.table_combo.currentText()),
            delay_ms=250,
        )
        self.search_edit.textChanged.connect(lambda _text: self._search_debounce.schedule())
        toolbar.addWidget(self.search_edit)

        self.table_combo = QComboBox()
        self.table_combo.currentTextChanged.connect(self.load_table)
        toolbar.addWidget(self.table_combo)

        limit_label = QLabel("显示")
        toolbar.addWidget(limit_label)
        self.limit_combo = QComboBox()
        for label, value in (("全部", 0), ("500 条", 500), ("2000 条", 2000), ("5000 条", 5000)):
            self.limit_combo.addItem(label, value)
        self.limit_combo.currentIndexChanged.connect(
            lambda _index: self.load_table(self.table_combo.currentText())
        )
        toolbar.addWidget(self.limit_combo)

        self.stats_label = QLabel("")
        self.stats_label.setStyleSheet("color: rgba(255, 255, 255, 0.55);")
        toolbar.addWidget(self.stats_label)

        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self.refresh)
        toolbar.addWidget(refresh_btn)
        layout.addLayout(toolbar)

        self.table = QTableWidget()
        self.table.setAlternatingRowColors(False)
        layout.addWidget(self.table, 1)

        self.refresh()

    def refresh(self) -> None:
        self.table_combo.blockSignals(True)
        self.table_combo.clear()
        self.table_combo.addItems(self._table_names())
        self.table_combo.blockSignals(False)
        self.load_table(self.table_combo.currentText())

    def _table_names(self) -> list[str]:
        if not os.path.exists(DB_PATH):
            return []
        with sqlite3.connect(DB_PATH) as conn:
            rows = conn.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type='table' AND name NOT LIKE 'sqlite_%'
                ORDER BY name
                """
            ).fetchall()
        return [str(row[0]) for row in rows]

    def _selected_row_limit(self) -> int | None:
        value = self.limit_combo.currentData()
        if value in (None, 0):
            return None
        return int(value)

    def load_table(self, table_name: str) -> None:
        self.table.clear()
        if not table_name:
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            self.stats_label.setText("")
            return

        quoted_table = _quote_sql_identifier(table_name)
        row_limit = self._selected_row_limit()
        keyword = self.search_edit.text()
        with sqlite3.connect(DB_PATH) as conn:
            columns = [
                row[1]
                for row in conn.execute(f"PRAGMA table_info({quoted_table})").fetchall()
            ]
            keyword_clause, keyword_params = _build_keyword_filter(columns, keyword)
            order_column = _resolve_order_column(columns)
            order_expr = (
                "rowid"
                if order_column == "rowid"
                else _quote_sql_identifier(order_column)
            )
            total_count = int(
                conn.execute(f"SELECT COUNT(*) FROM {quoted_table}").fetchone()[0]
            )
            if keyword_clause:
                matched_count = int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM {quoted_table} WHERE {keyword_clause}",
                        keyword_params,
                    ).fetchone()[0]
                )
            else:
                matched_count = total_count

            query = f"SELECT * FROM {quoted_table}"
            query_params: list[str] = []
            if keyword_clause:
                query += f" WHERE {keyword_clause}"
                query_params.extend(keyword_params)
            query += f" ORDER BY {order_expr} DESC"
            if row_limit is not None:
                query += f" LIMIT {row_limit}"
            rows = conn.execute(query, query_params).fetchall()

        member_columns = {"assign_name", "owner_name"}
        use_member_widgets = len(rows) <= 500
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels([str(column) for column in columns])
        self.table.setRowCount(len(rows))
        self.table.verticalHeader().setDefaultSectionSize(36)

        if keyword_clause:
            if matched_count > len(rows):
                self.stats_label.setText(
                    f"显示 {len(rows)} / 搜索到 {matched_count} 条（共 {total_count} 条）"
                )
            else:
                self.stats_label.setText(
                    f"搜索到 {matched_count} 条（共 {total_count} 条）"
                )
        elif total_count > len(rows):
            self.stats_label.setText(f"显示 {len(rows)} / 共 {total_count} 条")
        else:
            self.stats_label.setText(f"共 {total_count} 条")

        self.table.setUpdatesEnabled(False)
        try:
            for row_index, row_data in enumerate(rows):
                for column_index, value in enumerate(row_data):
                    text = "" if value is None else str(value)
                    column_name = str(columns[column_index])
                    if (
                        use_member_widgets
                        and column_name in member_columns
                        and text.strip()
                    ):
                        item = QTableWidgetItem("")
                        item.setData(Qt.ItemDataRole.UserRole, text)
                        self.table.setItem(row_index, column_index, item)
                        self.table.setCellWidget(
                            row_index,
                            column_index,
                            MemberNameWidget(
                                text,
                                text_style="color: #f1f3f5; background: transparent;",
                                cell_margins=(8, 4, 8, 4),
                            ),
                        )
                    else:
                        self.table.setItem(row_index, column_index, QTableWidgetItem(text))
        finally:
            self.table.setUpdatesEnabled(True)
        self.table.resizeColumnsToContents()


def main() -> int:
    app = QApplication(sys.argv)
    viewer = AlmDbViewer()
    viewer.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
