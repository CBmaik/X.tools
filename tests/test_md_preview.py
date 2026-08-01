"""Markdown 文件预览：默认渲染、源码切换、路径卡片。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from components.ai.xiaotai_markdown import xiaotai_markdown_document_style
from components.test_mgmt.test_mgmt_file_browser import TestMgmtFileBrowser
from components.test_mgmt.test_mgmt_file_cards import (
    badge_label,
    extract_artifact_paths,
    kind_for_path,
)
from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


_SAMPLE_MD = """# 用例标题

## 测试用例表

| 编号 | 模块 | 优先级 |
| --- | --- | --- |
| TC-001 | 列表 | P1 |
| TC-002 | 筛选 | P2 |

## 说明

- **优先级定义**
"""


def test_md_preview_default_renders_table(qapp, tmp_path: Path):
    sample = tmp_path / "cases.md"
    sample.write_text(_SAMPLE_MD, encoding="utf-8")
    browser = TestMgmtFileBrowser()
    browser.open_path(str(sample), hide_tree=True)

    assert not browser._md_mode_bar.isHidden()
    assert browser._md_view_mode == "preview"
    assert browser._preview_stack.currentWidget() is browser._md
    assert browser._btn_md_preview.isChecked()

    html = browser._md.toHtml()
    assert "xm-table" in html or "<table" in html.lower()
    assert "用例标题" in browser._md.toPlainText()
    # 源码页仍缓存原文
    assert "| TC-001 |" in browser._preview.toPlainText()


def test_md_preview_toggle_source(qapp, tmp_path: Path):
    sample = tmp_path / "note.md"
    sample.write_text("# Hello\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n", encoding="utf-8")
    browser = TestMgmtFileBrowser()
    browser.open_path(str(sample), hide_tree=True)

    browser._set_md_view_mode("source")
    assert browser._preview_stack.currentWidget() is browser._preview
    assert browser._btn_md_source.isChecked()
    assert "| a | b |" in browser._preview.toPlainText()

    browser._set_md_view_mode("preview")
    assert browser._preview_stack.currentWidget() is browser._md
    assert "Hello" in browser._md.toPlainText()


def test_tools_panel_md_preview(qapp, tmp_path: Path):
    sample = tmp_path / "a.md"
    sample.write_text("# title\n\nbody", encoding="utf-8")
    panel = TestMgmtToolsPanel()
    panel.set_project_path(str(tmp_path))
    panel.preview_file(str(sample))
    assert panel._file_browser is not None
    fb = panel._file_browser
    assert fb._preview_stack.currentWidget() is fb._md
    assert "title" in fb._md.toPlainText()
    assert "title" in fb._preview.toPlainText()


def test_non_md_hides_mode_bar(qapp, tmp_path: Path):
    sample = tmp_path / "note.txt"
    sample.write_text("plain", encoding="utf-8")
    browser = TestMgmtFileBrowser()
    browser.open_path(str(sample), hide_tree=True)
    assert browser._md_mode_bar.isHidden()
    assert browser._preview_stack.currentWidget() is browser._preview


def test_document_style_variant():
    chat = xiaotai_markdown_document_style()
    doc = xiaotai_markdown_document_style(variant="document")
    assert ".xm-doc" not in chat or "xm-doc .xm-h1" not in chat
    assert ".xm-doc" in doc
    assert "max-content" in doc


def test_kind_and_badge_markdown():
    assert kind_for_path("output/a.md") == "markdown"
    assert kind_for_path("x.MARKDOWN") == "markdown"
    assert badge_label("markdown") == "MD"


def test_extract_md_backtick_and_generated():
    text = (
        "已更新 `output/HEMS_cases.md`，"
        "另见写入 cases.markdown"
    )
    paths = extract_artifact_paths(text)
    assert any(p.replace("\\", "/").endswith("output/HEMS_cases.md") or p.endswith("HEMS_cases.md") for p in paths)
    assert any(p.endswith("cases.markdown") for p in paths)
