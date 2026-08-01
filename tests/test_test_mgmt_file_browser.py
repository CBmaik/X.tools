"""File browser layout smoke."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_file_browser import TestMgmtFileBrowser


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_file_browser_horizontal_preview_left_tree_right(qapp, tmp_path: Path):
    (tmp_path / "sample.json").write_text('{"a": 1}', encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    w = TestMgmtFileBrowser()
    w.set_root(str(tmp_path))
    assert w._split.orientation() == Qt.Orientation.Horizontal
    assert w._split.widget(0) is w._preview_pane
    assert w._split.widget(1) is w._tree_pane
    assert w._tree_title.text() == tmp_path.name
    assert w._tree.isHeaderHidden()
    w._open_file(str(tmp_path / "sample.json"))
    assert "sample.json" in w._crumb.text()
    assert w._preview.toPlainText().startswith("{")
    assert w._preview_stack.currentWidget() is w._preview


def test_file_browser_xlsx_preview(qapp, tmp_path: Path):
    xlsx = tmp_path / "demo.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws["A1"] = "name"
    ws["B1"] = "value"
    ws["A2"] = "alpha"
    ws["B2"] = 42
    ws2 = wb.create_sheet("Sheet2")
    ws2["A1"] = "second"
    wb.save(xlsx)
    wb.close()

    w = TestMgmtFileBrowser()
    w.set_root(str(tmp_path))
    w._open_file(str(xlsx))
    assert w._preview_stack.currentWidget() is w._sheet_page
    assert w._sheet_combo.count() == 2
    assert w._sheet_combo.itemText(0) == "Sheet1"
    assert w._sheet_table.rowCount() == 2
    assert w._sheet_table.columnCount() == 2
    assert w._sheet_table.item(0, 0).text() == "name"
    assert w._sheet_table.item(1, 1).text() == "42"

    w._sheet_combo.setCurrentIndex(1)
    assert w._sheet_table.item(0, 0).text() == "second"
