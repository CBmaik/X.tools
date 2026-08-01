"""对话附件 → 功能区文件预览。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_file_browser import TestMgmtFileBrowser
from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_open_path_txt_hides_tree(qapp, tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    sample = tmp_path / "note.txt"
    sample.write_text("hello preview", encoding="utf-8")

    browser = TestMgmtFileBrowser()
    browser.set_root(str(root))
    assert not browser._tree_pane.isHidden()

    browser.open_path(str(sample), hide_tree=True)
    assert browser._tree_pane.isHidden()
    assert "hello preview" in browser._preview.toPlainText()
    assert browser._current_file

    browser.open_path(str(sample), hide_tree=False)
    assert not browser._tree_pane.isHidden()


def test_open_path_missing_file(qapp, tmp_path: Path):
    browser = TestMgmtFileBrowser()
    missing = tmp_path / "gone.txt"
    browser.open_path(str(missing), hide_tree=True)
    text = browser._preview.toPlainText()
    assert "不存在" in text or "无法" in text


def test_open_path_docx_when_available(qapp, tmp_path: Path):
    pytest.importorskip("docx")
    from docx import Document

    doc_path = tmp_path / "sample.docx"
    doc = Document()
    doc.add_paragraph("场站管理组件预览正文")
    doc.save(str(doc_path))

    browser = TestMgmtFileBrowser()
    browser.open_path(str(doc_path), hide_tree=True)
    assert browser._tree_pane.isHidden()
    body = browser._preview.toPlainText()
    assert "场站管理组件预览正文" in body


def test_tools_panel_preview_file(qapp, tmp_path: Path):
    sample = tmp_path / "a.md"
    sample.write_text("# title\nbody", encoding="utf-8")
    panel = TestMgmtToolsPanel()
    panel.set_project_path(str(tmp_path))
    panel.preview_file(str(sample))
    assert panel._file_browser is not None
    assert panel._file_browser._tree_pane.isHidden()
    assert "title" in panel._file_browser._preview.toPlainText()
