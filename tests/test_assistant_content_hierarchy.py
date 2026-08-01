"""助手正文主次层级：preamble / result 拆分与定稿 HTML。"""

from __future__ import annotations

import pytest
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_assistant_layout import (
    prepare_assistant_blocks,
    promote_bare_result_title,
    scrub_result_artifact_paths,
    split_assistant_preamble,
    truncate_preamble_for_display,
)
from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_split_by_markdown_heading():
    text = (
        "好的，继续生成剩余测试用例。\n\n"
        "## 测试用例生成完成\n\n"
        "- 列表展示\n"
        "- 筛选操作"
    )
    preamble, result = split_assistant_preamble(text)
    assert "继续生成" in preamble
    assert result.startswith("## 测试用例生成完成")
    assert "列表展示" in result


def test_split_chatter_heuristic_without_heading():
    text = "好的，我将重新生成完整的 Excel 文件。\n\n已覆盖需求点 A、B、C。"
    preamble, result = split_assistant_preamble(text)
    assert preamble.startswith("好的")
    assert "已覆盖" in result


def test_split_plain_result_only():
    text = "需求清单如下：\n1. 登录\n2. 退出"
    preamble, result = split_assistant_preamble(text)
    assert preamble == ""
    assert result == text


def test_split_bare_completion_title():
    text = (
        "好的，继续生成剩余测试用例。我将重新生成完整的Excel文件，"
        "包含之前已写部分和后续补充内容，确保所有需求点覆盖完整。\n\n"
        "测试用例生成完成\n\n"
        "1. 列表展示\n"
        "2. 筛选操作"
    )
    preamble, result = split_assistant_preamble(text)
    assert "继续生成" in preamble
    assert result.startswith("测试用例生成完成")


def test_split_on_horizontal_rule():
    text = "好的，正在处理。\n\n---\n\n## 结果\n\n- a"
    preamble, result = split_assistant_preamble(text)
    assert "正在处理" in preamble
    assert result.startswith("## 结果")


def test_truncate_preamble_keeps_first_sentence():
    long_pre = (
        "好的，继续生成剩余测试用例。"
        "我将重新生成完整的Excel文件，包含之前已写部分和后续补充内容，"
        "确保所有需求点覆盖完整。"
    )
    short = truncate_preamble_for_display(long_pre)
    assert short.startswith("好的")
    assert "确保所有需求点" not in short
    assert len(short) < len(long_pre)


def test_promote_bare_result_title():
    out = promote_bare_result_title("测试用例生成完成\n\n- a")
    assert out.startswith("## 测试用例生成完成")


def test_scrub_result_paths():
    path = r"C:\Users\demo\output\cases.xlsx"
    body = f"已写入 `{path}` 请查收。"
    scrubbed = scrub_result_artifact_paths(body, [path])
    assert "cases.xlsx" in scrubbed
    assert r"C:\Users\demo" not in scrubbed


def test_prepare_assistant_blocks_pipeline():
    text = (
        "好的，继续生成剩余测试用例。我将重新生成很长说明。\n\n"
        "测试用例生成完成\n\n"
        "- 分组"
    )
    preamble, result = prepare_assistant_blocks(text)
    # 无产物时仍可保留截断后的寒暄
    assert "很长说明" not in preamble
    assert result.startswith("## 测试用例生成完成")


def test_prepare_hides_short_chatter_when_artifacts():
    path = r"C:\tmp\out.xlsx"
    text = (
        f"好的，文件已写入。\n\n"
        f"## 测试用例生成完成\n\n"
        f"文件绝对路径：`{path}`\n\n"
        f"- 分组"
    )
    preamble, result = prepare_assistant_blocks(text, artifact_paths=[path])
    assert preamble == ""
    assert "文件绝对路径" not in result
    assert "out.xlsx" in result or "分组" in result
    assert result.startswith("## 测试用例生成完成")


def test_strip_redundant_meta_lines():
    from components.test_mgmt.test_mgmt_assistant_layout import strip_redundant_meta_lines

    body = "## 完成\n\n文件绝对路径：`a.xlsx`\n\n- 项"
    out = strip_redundant_meta_lines(body, has_artifacts=True)
    assert "文件绝对路径" not in out
    assert "- 项" in out


def test_assistant_set_body_hierarchy_html(qapp, tmp_path):
    xlsx = tmp_path / "cases.xlsx"
    xlsx.write_bytes(b"PK")
    w = AssistantMessageWidget()
    body = (
        f"根据上述需求，我整理了完整的用例覆盖说明如下，请查收。\n\n"
        f"## 测试用例生成完成\n\n"
        f"文件绝对路径：`{xlsx}`\n\n"
        f"- 分组列表\n"
        f"- 弹窗校验"
    )
    w.set_body(body, cursor=False, with_actions=True)
    qapp.processEvents()
    assert "测试用例生成完成" in w._layout_result
    assert w._label.isHidden()
    assert not w._files.isHidden()
    assert w._files_layout.count() >= 1
    # 顺序：preamble(可选) → files → browser
    root = w.layout()
    assert root.indexOf(w._preamble) < root.indexOf(w._files)
    assert root.indexOf(w._files) < root.indexOf(w._browser)
    assert "文件绝对路径" not in w._browser.toPlainText()
    assert "cases.xlsx" in w._browser.toPlainText() or w._files_layout.count() >= 1
    # 结果在 browser；preamble 若显示则在独立 label
    html = w._browser.toHtml()
    assert "tm-assistant-result" in html or 'name="tm-assistant-result"' in html
    w.close()


def test_streaming_uses_html_caret(qapp):
    w = AssistantMessageWidget()
    w.set_body("正在生成…", cursor=True, with_actions=False)
    qapp.processEvents()
    html = w._browser.toHtml()
    # 光标为独立 label + opacity，不写进 HTML
    assert not w._caret_label.isHidden()
    assert "|" in w._caret_label.text()
    assert "color:" in html.lower() or "tm-streaming" in html
    assert w._browser.property("streaming") is True
    w.close()


def test_streaming_markdown_renders_heading(qapp):
    w = AssistantMessageWidget()
    w.set_body("## 标题\n\n- 一项", cursor=True, with_actions=False)
    qapp.processEvents()
    html = w._browser.toHtml()
    plain = w._browser.toPlainText()
    assert "标题" in plain
    assert "一项" in plain
    assert not w._caret_label.isHidden()
    assert "|" in w._caret_label.text()
    assert "xm-h2" in html or "<h2" in html.lower()
    assert w._browser.property("streaming") is True
    w.close()


def test_finalize_after_artifacts_separator(qapp, tmp_path):
    xlsx = tmp_path / "sep.xlsx"
    xlsx.write_bytes(b"PK")
    w = AssistantMessageWidget()
    w.set_body(
        "## 完成\n\n- 列表",
        cursor=False,
        with_actions=True,
        artifact_paths=[str(xlsx)],
    )
    qapp.processEvents()
    assert w._browser.property("afterArtifacts") is True
    css = w.styleSheet()
    assert "afterArtifacts" in css
    w.close()


def test_step_status_visual_marks(qapp):
    from components.test_mgmt.test_mgmt_thinking_block import StepBlockWidget

    w = StepBlockWidget("s1")
    w.set_title("生成表格")
    w.set_status("done")
    assert w._status_mark.text() == "✓"
    w.set_status("running")
    assert w._status_mark.text() == "●"
    assert w._glow_timer.isActive()
    w.set_status("error")
    assert w._status_mark.text() == "✕"
    # 极简：外壳无 QSS 左边条，运行态靠 paintEvent
    assert "border: none" in w.styleSheet() or "transparent" in w.styleSheet()
    w.close()


def test_attachment_row_kind_accent(qapp, tmp_path):
    from components.test_mgmt.test_mgmt_message_widgets import _AttachmentRow

    xlsx = tmp_path / "a.xlsx"
    xlsx.write_bytes(b"PK")
    row = _AttachmentRow(str(xlsx), variant="elevated")
    css = row.styleSheet()
    assert "border-left" in css
    assert row._badge.isHidden()
    row.close()


def test_discard_open_assistant_body(qapp):
    from components.test_mgmt import test_mgmt_transcript as tm

    view = tm.TestMgmtTranscriptView()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("好的，我将写入文件。")
    qapp.processEvents()
    assert view._live_assistant is not None
    view.discard_open_assistant_body()
    assert view._live_assistant is None
    assert view._assistant_buffer == ""
    view.end_assistant()
    assistants = [i for i in view._items if i.kind == "assistant"]
    assert assistants == []
    view.close()


def test_artifacts_only_hides_empty_browser(qapp, tmp_path):
    xlsx = tmp_path / "only.xlsx"
    xlsx.write_bytes(b"PK")
    w = AssistantMessageWidget()
    w.set_body(
        "",
        cursor=False,
        with_actions=True,
        artifact_paths=[str(xlsx)],
    )
    # 空正文但 with_actions 且有 path：prepare 后 result 可能为空
    # 用仅路径 meta + 极短正文无标题
    w.set_body(
        " ",
        cursor=False,
        with_actions=True,
        artifact_paths=[str(xlsx)],
    )
    qapp.processEvents()
    assert not w._files.isHidden()
    w.close()


def test_merge_artifact_cards_from_meta_paths(tmp_path):
    from components.test_mgmt.test_mgmt_file_cards import merge_artifact_cards

    xlsx = tmp_path / "host_write.xlsx"
    xlsx.write_bytes(b"PK")
    # 正文无反引号路径，仅靠宿主 meta
    cards = merge_artifact_cards("## 完成\n\n- 覆盖点", [str(xlsx)])
    assert len(cards) == 1
    assert cards[0]["path"] == str(xlsx)
    assert cards[0]["name"] == "host_write.xlsx"


def test_assistant_meta_paths_show_card_without_backticks(qapp, tmp_path):
    xlsx = tmp_path / "meta_only.xlsx"
    xlsx.write_bytes(b"PK")
    w = AssistantMessageWidget()
    w.set_body(
        "## 测试用例生成完成\n\n- 列表",
        cursor=False,
        with_actions=True,
        artifact_paths=[str(xlsx)],
    )
    qapp.processEvents()
    assert not w._files.isHidden()
    assert w._files_caption.isHidden()
    assert w._files_caption.text() == "产物"
    assert w._files_layout.count() >= 1
    root = w.layout()
    assert root.indexOf(w._files_caption) < root.indexOf(w._files)
    assert root.indexOf(w._files) < root.indexOf(w._browser)
    w.close()


def test_transcript_commit_stores_artifact_meta(qapp, tmp_path):
    from components.test_mgmt import test_mgmt_transcript as tm

    xlsx = tmp_path / "t.xlsx"
    xlsx.write_bytes(b"PK")
    view = tm.TestMgmtTranscriptView()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("## 完成\n\n- a")
    view.end_assistant(artifact_paths=[str(xlsx)])
    qapp.processEvents()
    assistants = [i for i in view._items if i.kind == "assistant"]
    assert assistants
    assert str(xlsx) in (assistants[-1].meta or {}).get("artifact_paths", [])
    view.close()
