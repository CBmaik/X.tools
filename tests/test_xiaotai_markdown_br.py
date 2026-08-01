"""Inline markdown / table cell line breaks / extended GFM subset."""

from __future__ import annotations

from components.ai.xiaotai_markdown import (
    _inline_markdown,
    _markdown_block_to_html,
    _markdown_table_to_html,
    prepare_streaming_markdown_source,
    text_needs_markdown_render,
    xiaotai_markdown_document_style,
)


def test_inline_br_becomes_line_break():
    html = _inline_markdown("1. 不输入任何字符<br>2. 点击【确认】")
    assert "<br/>" in html
    assert "&lt;br" not in html
    assert "1. 不输入任何字符<br/>2. 点击【确认】" == html


def test_inline_br_variants():
    assert "<br/>" in _inline_markdown("a<br/>b")
    assert "<br/>" in _inline_markdown("a<br />b")
    assert "<br/>" in _inline_markdown("a<BR>b")


def test_table_cell_br_renders():
    lines = [
        "| 用例编号 | 操作步骤 |",
        "| --- | --- |",
        "| TC-G-027 | 1. 不输入任何字符<br>2. 点击【确认】 |",
    ]
    html = _markdown_table_to_html(lines)
    assert "1. 不输入任何字符<br/>2. 点击【确认】" in html
    assert "&lt;br" not in html


def test_inline_strike_italic_bare_url():
    assert 'class="xm-del"' in _inline_markdown("已 ~~废弃~~")
    assert "<em>斜体</em>" in _inline_markdown("_斜体_")
    assert "<em>斜</em>" in _inline_markdown("*斜*")
    html = _inline_markdown("见 https://example.com/a")
    assert 'href="https://example.com/a"' in html


def test_inline_file_and_tm_open_links():
    html = _inline_markdown("[打开](tm-open://C:/tmp/a.docx)")
    assert 'href="tm-open://C:/tmp/a.docx"' in html
    html2 = _inline_markdown("[本地](file:///C:/tmp/b.xlsx)")
    assert "file://" in html2


def test_task_list_and_nested_lists():
    md = "- [ ] 待办\n- [x] 完成\n- 父项\n  - 子项"
    html = _markdown_block_to_html(md)
    assert 'class="xm-task"' in html
    assert "☐" in html
    assert "☑" in html
    assert "xm-list-nest" in html
    assert "子项" in html


def test_multiline_blockquote():
    html = _markdown_block_to_html("> 第一行\n> 第二行")
    assert "xm-quote" in html
    assert "第一行" in html
    assert "第二行" in html
    assert "<br/>" in html


def test_prepare_streaming_closes_odd_fence():
    src = prepare_streaming_markdown_source("前言\n```python\nprint(1)")
    assert src.rstrip().endswith("```")
    html = _markdown_block_to_html(src)
    assert "xm-code-block" in html
    assert "print(1)" in html


def test_gate_extended_markers():
    assert text_needs_markdown_render("~~删~~")
    assert text_needs_markdown_render("- [ ] 任务")
    assert text_needs_markdown_render("`code`")
    assert text_needs_markdown_render("https://a.com")
    assert text_needs_markdown_render("_斜体_")


def test_document_style_avoids_fragile_pseudo():
    css = xiaotai_markdown_document_style()
    assert ":nth-child" not in css
    assert "tr:last-child" not in css
    assert "th:first-child" not in css
    assert "td:first-child" not in css
    assert "*:first-child" not in css
    assert "*:last-child" not in css
    assert "xm-tr-last" in css
    compact = css.lower().replace(" ", "")
    assert "display:flex" not in compact
    assert "microsoft yahei ui" in css.lower()
    assert "cascadia mono" in css.lower() or "consolas" in css.lower()


def test_table_last_row_class():
    lines = [
        "| A | B |",
        "| --- | --- |",
        "| 1 | 2 |",
        "| 3 | 4 |",
    ]
    html = _markdown_table_to_html(lines)
    assert "xm-tr-last" in html


def test_plain_or_markdown_html_helper():
    from components.ai.xiaotai_markdown import plain_or_markdown_html

    assert "xm-h2" in plain_or_markdown_html("## 标题")
    assert "xm-plain-stream" in plain_or_markdown_html("普通一句")
    streamed = plain_or_markdown_html("```\ncode", streaming=True)
    assert "xm-code-block" in streamed
