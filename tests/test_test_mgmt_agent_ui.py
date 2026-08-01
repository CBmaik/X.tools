"""Tests for agent transcript markdown gate + file card path parsing."""

from __future__ import annotations

from components.ai.xiaotai_markdown import text_needs_markdown_render
from components.test_mgmt.test_mgmt_file_cards import (
    artifact_cards_from_text,
    extract_artifact_paths,
    file_card_html,
    file_cards_grid_html,
    kind_for_path,
    normalize_local_path,
    open_href_for_path,
    path_from_open_href,
)


def test_markdown_gate_lists_and_quotes():
    assert text_needs_markdown_render("- 第一项\n- 第二项")
    assert text_needs_markdown_render("1. 登录\n2. 提交")
    assert text_needs_markdown_render("> 引用说明")
    assert text_needs_markdown_render("详见 [文档](https://example.com)")
    assert text_needs_markdown_render("## 需求清单")
    assert text_needs_markdown_render("这是 **加粗** 文本")
    assert text_needs_markdown_render("- [x] 已完成")
    assert text_needs_markdown_render("~~旧~~")
    assert not text_needs_markdown_render("纯文本没有标记")


def test_kind_for_path():
    assert kind_for_path("a.docx") == "word"
    assert kind_for_path("b.XLSX") == "excel"
    assert kind_for_path("c.pdf") == "pdf"
    assert kind_for_path("d.png") == "image"
    assert kind_for_path("e.md") == "markdown"


def test_extract_win_path_and_backtick():
    text = (
        "已导出 `C:\\Users\\demo\\cases.xlsx`，"
        "另见 [文件] D:\\out\\report.docx"
    )
    paths = extract_artifact_paths(text)
    assert any(p.lower().endswith("cases.xlsx") for p in paths)
    assert any(p.lower().endswith("report.docx") for p in paths)


def test_extract_file_uri_and_generated():
    text = "打开 [结果](file:///C:/tmp/out.xlsx)\n已生成 cases.xlsx"
    paths = extract_artifact_paths(text)
    assert any("out.xlsx" in p.replace("\\", "/") for p in paths)
    assert any(p.endswith("cases.xlsx") for p in paths)


def test_extract_no_false_positives():
    assert extract_artifact_paths("没有文件，只是普通说明。") == []


def test_normalize_file_uri_windows():
    path = normalize_local_path("file:///C:/Users/a/b.docx")
    assert path.replace("/", "\\").lower().endswith("b.docx")
    assert "c:" in path.lower() or "C:" in path


def test_path_from_open_href_roundtrip():
    raw = r"C:\tmp\spec.docx"
    href = open_href_for_path(raw)
    assert href.startswith("tm-open://")
    got = path_from_open_href(href)
    assert got.replace("/", "\\").lower().endswith("spec.docx")
    assert path_from_open_href("file:///C:/tmp/out.xlsx").lower().endswith("out.xlsx")


def test_artifact_cards_filename_only_not_clickable_path():
    cards = artifact_cards_from_text("已生成 report.xlsx")
    assert len(cards) == 1
    assert cards[0]["name"] == "report.xlsx"
    assert cards[0]["path"] == ""


def test_file_card_html_contains_badge():
    html = file_card_html(name="spec.docx", path=r"C:\tmp\spec.docx", kind="word")
    assert "tm-fcard" in html
    assert "tm-open://" in html
    assert "W" in html


def test_file_cards_grid_empty():
    assert file_cards_grid_html([]) == ""


def test_thinking_status_html_before_chunks():
    """流式开始、尚无 thinking_chunk 时也应展示「深度思考中」状态。"""
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.begin_assistant(thinking_mode=True)
    assert view._live_thinking is not None
    assert "深度思考中" in view._live_thinking._header.text()
    assert view._live_assistant is None
    view.set_thinking_body("分析需求文档…")
    view._flush_live()
    assert "分析需求文档" in view._live_thinking.body_text()
    assert not view._live_thinking.is_collapsed()
    view.set_assistant_body("## 需求清单\n- 条目1")
    view._flush_live()
    assert view._live_thinking.is_collapsed()
    assert view._live_assistant is not None
    assert "需求清单" in view._live_assistant.body_text()
    view.close()


def test_timeline_item_roundtrip():
    from components.test_mgmt.test_mgmt_timeline import (
        TimelineItem,
        deserialize_timeline,
        serialize_timeline,
        timeline_from_messages,
    )

    items = [
        TimelineItem(id="a1", kind="user", body="你好"),
        TimelineItem(
            id="s1",
            kind="step",
            status="done",
            title="读取项目文件",
            body="预读 2 个",
            meta={"paths": [r"C:\a.xlsx"], "collapsed": True, "tool": "prefetch_project"},
        ),
        TimelineItem(
            id="t1",
            kind="thinking",
            body="先看目录",
            meta={"collapsed": True, "duration_ms": 30000},
        ),
        TimelineItem(id="as1", kind="assistant", body="## 结果"),
    ]
    raw = serialize_timeline(items)
    restored = deserialize_timeline(raw)
    assert len(restored) == 4
    assert restored[1].kind == "step"
    assert restored[1].meta["paths"] == [r"C:\a.xlsx"]
    assert restored[2].meta["duration_ms"] == 30000

    degraded = timeline_from_messages(
        [
            {"role": "user", "content": "u"},
            {"role": "assistant", "content": "a"},
        ]
    )
    assert [i.kind for i in degraded] == ["user", "assistant"]


def test_thinking_block_widget_toggle():
    """真控件：点击顶栏可折叠/展开正文。"""
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import ThinkingBlockWidget

    w = ThinkingBlockWidget("t1")
    w.show()
    w.set_live(False)
    w.set_body("内部推理内容")
    w.set_collapsed(False)
    assert w._panel.isVisible()
    assert not w.is_collapsed()
    w._header.click()
    assert w.is_collapsed()
    assert w._panel.isHidden()
    w._header.click()
    assert not w.is_collapsed()
    assert w._panel.isVisible()
    w.close()


def test_thinking_live_glow_and_status_pill():
    """Thinking 态：标题表达状态；paint 呼吸定时器运行。"""
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import ThinkingBlockWidget

    w = ThinkingBlockWidget("t-glow")
    w.show()
    w.set_live(True)
    w.set_collapsed(False)
    w.set_body("")
    app.processEvents()
    assert "深度思考中" in w._header.text()
    assert w._glow_timer.isActive()
    assert "TmThinkingPanel" in w._panel.objectName()
    assert w._panel.isHidden()
    w._on_glow_tick()
    assert w._glow_strength >= 0.0
    # 全振幅：多 tick 后应能接近两端
    for _ in range(20):
        w._on_glow_tick()
    assert 0.0 <= w._glow_strength <= 1.0
    w.set_body("推理中…")
    w.set_collapsed(False)
    app.processEvents()
    assert w._panel.isVisible()
    w.set_live(False)
    app.processEvents()
    assert not w._glow_timer.isActive()
    w.close()


def test_thinking_empty_body_hides_panel():
    """live + 无正文：只留标题，不出现空面板。"""
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import ThinkingBlockWidget

    w = ThinkingBlockWidget("t-empty")
    w.set_live(True)
    w.set_collapsed(False)
    w.set_body("")
    app.processEvents()
    assert "深度思考中" in w._header.text()
    assert w._panel.isHidden()
    w.close()


def test_thinking_body_renders_markdown():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import ThinkingBlockWidget

    w = ThinkingBlockWidget("t-md")
    w.set_live(False)
    w.set_collapsed(False)
    w.set_body("## 分析\n\n- 要点一\n- 要点二")
    app.processEvents()
    html = w._body.toHtml()
    plain = w._body.toPlainText()
    assert "分析" in plain
    assert "要点一" in plain
    assert "xm-h2" in html or "<h2" in html.lower()
    w.close()


def test_user_message_renders_markdown():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_message_widgets import UserMessageWidget

    w = UserMessageWidget()
    w.set_text("请生成：\n\n- **登录**用例\n- 退出用例")
    app.processEvents()
    html = w._body.toHtml()
    plain = w._body.toPlainText()
    assert "登录" in plain
    assert "xm-list" in html or "<ul" in html.lower()
    assert "<strong>" in html.lower() or "font-weight" in html.lower()
    w.close()


def test_step_cell_toggle_and_html():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import StepBlockWidget
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.show()
    step = view.begin_step("读取项目文件", tool="prefetch_project", summary="demo")
    widget = view._widgets_by_id[step.id]
    assert isinstance(widget, StepBlockWidget)
    assert widget._status == "running"
    assert not widget.is_collapsed()

    view.complete_step(
        step.id,
        body="项目目录：C:\\demo\n预读 1 个文件",
        paths=[r"C:\demo\a.xlsx"],
        summary="a.xlsx",
    )
    snap = view.timeline_snapshot()
    assert any(i["kind"] == "step" and i["status"] == "done" for i in snap)
    item = view._items_by_id[step.id]
    assert item.meta.get("collapsed") is True
    assert widget.is_collapsed()
    assert widget._body_wrap.isHidden()

    widget._header.click()
    assert not widget.is_collapsed()
    assert not widget._body_wrap.isHidden()
    assert "预读" in widget._body_label.text() or widget._files_layout.count() > 0
    view.close()


def test_load_timeline_collapses_thinking_and_steps():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import (
        StepBlockWidget,
        ThinkingBlockWidget,
    )
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.load_timeline(
        [
            {"id": "u1", "kind": "user", "status": "done", "title": "你", "body": "生成用例", "meta": {}},
            {
                "id": "s1",
                "kind": "step",
                "status": "running",
                "title": "读取项目文件",
                "body": "x",
                "meta": {"collapsed": False, "paths": [r"C:\a.txt"]},
            },
            {
                "id": "t1",
                "kind": "thinking",
                "status": "done",
                "title": "深度思考",
                "body": "长思考内容",
                "meta": {"collapsed": False},
            },
            {"id": "a1", "kind": "assistant", "status": "done", "title": "助手", "body": "好的", "meta": {}},
        ]
    )
    step = view._items_by_id["s1"]
    thinking = view._items_by_id["t1"]
    assert step.status == "done"
    assert step.meta.get("collapsed") is True
    assert thinking.meta.get("collapsed") is True
    tw = view._widgets_by_id["t1"]
    sw = view._widgets_by_id["s1"]
    assert isinstance(tw, ThinkingBlockWidget)
    assert isinstance(sw, StepBlockWidget)
    assert tw.is_collapsed()
    assert sw.is_collapsed()
    html = view._prefix_html
    assert "生成用例" in html
    assert "深度思考" in html
    assert "助手" in html
    view.close()


def test_step_running_shows_badge_args_and_glow():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import StepBlockWidget

    w = StepBlockWidget("s-run")
    w.set_tool("write_workbook")
    w.set_title("生成表格")
    w.set_args_preview("cases.xlsx")
    w.set_summary("生成中 · cases.xlsx")
    w.set_status("running")
    app.processEvents()
    assert w._badge.text() == "XLS"
    assert "cases.xlsx" in w._args_label.text()
    assert w._glow_timer.isActive()
    assert "进行中" in w._header.text()
    w.set_status("done")
    assert not w._glow_timer.isActive()
    w.close()


def test_turn_status_chip_and_fail_running_steps():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.set_turn_status("调用工具 1/2", phase="tools", hint="读取中")
    assert view._turn_status is not None
    assert not view._turn_status.isHidden()
    assert "调用工具" in view._turn_status._pill.text()
    step = view.begin_step("读取文件", tool="read_file", args_preview="a.md")
    assert step.status == "running"
    n = view.fail_running_steps(reason="已停止")
    assert n == 1
    assert view._items_by_id[step.id].status == "error"
    view.clear_turn_status()
    assert view._turn_status.isHidden()
    view.close()


def test_tool_status_format_helpers():
    from components.test_mgmt.test_mgmt_timeline import (
        TOOL_UI,
        default_step_title,
        format_explored_tools_label,
        format_tool_args_preview,
        format_tool_result_summary,
        format_tool_running_summary,
        tool_badge_label,
    )

    for tool, meta in TOOL_UI.items():
        assert tool_badge_label(tool) == meta["badge"]
        assert default_step_title(tool) == meta["title"]
        assert format_tool_running_summary(tool, {}).startswith(meta["running"])
    assert tool_badge_label("read_file") == "READ"
    assert tool_badge_label("list_files") == "LS"
    assert "a.xlsx" in format_tool_args_preview(
        "write_workbook", {"path": r"C:\out\a.xlsx"}
    )
    assert "枚举中" in format_tool_running_summary(
        "list_files", {"pattern": "*.xlsx"}
    )
    assert "3 个文件" in format_tool_result_summary(
        "list_files",
        {"ok": True, "meta": {"count": 3, "pattern": "*.xlsx"}},
    )
    assert format_explored_tools_label(2) == "已调用 2 个工具"


def test_end_assistant_and_set_error_clear_turn_status():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.set_turn_status("生成回复中", phase="running")
    assert not view._turn_status.isHidden()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("hello")
    view.end_assistant()
    assert view._turn_status.isHidden()

    view.set_turn_status("解析附件", phase="tools")
    view.set_error("失败了")
    assert view._turn_status.isHidden()
    assert any(i.kind == "error" for i in view._items)
    view.close()


def test_late_thinking_body_expands():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.begin_assistant(thinking_mode=False)
    assert view._live_thinking is None
    view._thinking_mode = True
    view._active_thinking_id = "late1"
    view.set_thinking_body("晚到的推理")
    view._flush_live()
    assert view._live_thinking is not None
    assert not view._live_thinking.is_collapsed()
    assert "晚到的推理" in view._live_thinking.body_text()
    view.close()


def test_show_explored_tools_persists_notice():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import (
        ExploredGroupWidget,
        StepBlockWidget,
    )
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    s1 = view.begin_step("读", tool="read_file")
    view.complete_step(s1.id, summary="a")
    s2 = view.begin_step("写", tool="write_file")
    view.complete_step(s2.id, summary="b")
    view.set_turn_status("调用工具 2/2", phase="tools")
    view.show_explored_tools(2, [s1.id, s2.id])
    explored = [i for i in view._items if i.kind == "explored"]
    assert explored
    assert "已调用 2 个工具" in explored[-1].title
    assert view._turn_status.isHidden()
    gw = view._widgets_by_id[explored[-1].id]
    assert isinstance(gw, ExploredGroupWidget)
    assert gw.is_collapsed()
    assert s1.id in gw.step_ids()
    assert isinstance(view._widgets_by_id[s1.id], StepBlockWidget)
    view.close()


def test_explored_group_skips_missing_step_ids_on_load():
    """timeline 含 explored 引用缺失 step 时不崩溃，仅挂载存在的步骤。"""
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import ExploredGroupWidget
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.load_timeline(
        [
            {
                "id": "s1",
                "kind": "step",
                "status": "done",
                "title": "读",
                "body": "ok",
                "meta": {"tool": "read_file", "collapsed": True},
            },
            {
                "id": "e1",
                "kind": "explored",
                "status": "done",
                "title": "已调用 2 个工具",
                "body": "",
                "meta": {
                    "collapsed": True,
                    "step_ids": ["s1", "missing-step-id"],
                    "count": 2,
                },
            },
        ]
    )
    gw = view._widgets_by_id["e1"]
    assert isinstance(gw, ExploredGroupWidget)
    assert gw.step_ids() == ["s1"]
    gw.set_collapsed(False)
    assert not gw.is_collapsed()
    view.close()


def test_step_running_empty_hides_body_shell():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import StepBlockWidget

    w = StepBlockWidget("s-empty")
    w.set_tool("read_file")
    w.set_status("running")
    app.processEvents()
    assert w._body_wrap.isHidden()
    assert w._badge.isHidden()
    w.set_args_preview("a.md")
    assert not w._body_wrap.isHidden()
    w.close()


def test_assistant_copy_feedback():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget

    w = AssistantMessageWidget()
    w.set_body("## 完成\n\n- a", cursor=False, with_actions=True)
    app.processEvents()
    # 操作行始终占位；未 hover 时 opacity=0
    assert not w._actions.isHidden()
    assert w._show_actions
    assert getattr(w, "_actions_opacity", 1.0) == 0.0
    w._actions_revealed = True
    w._sync_actions_visibility()
    assert w._actions_opacity == 1.0
    w._copy()
    assert w._copy_btn.text() == "✓" or w._copy_btn.toolTip() == "已复制"
    w.close()


def test_assistant_actions_hidden_while_busy():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget

    w = AssistantMessageWidget()
    w.set_body("## 完成\n\n- a", cursor=False, with_actions=True)
    w._actions_revealed = True
    w._sync_actions_visibility()
    assert not w._regen_btn.isHidden()
    assert w._actions_opacity == 1.0
    w.set_busy(True)
    assert w._regen_btn.isHidden()
    # 行高仍保留
    assert not w._actions.isHidden()
    w.close()


def test_notice_variant_tools_and_stop():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_message_widgets import NoticeMessageWidget

    w = NoticeMessageWidget()
    w.set_content("已调用 2 个工具", title="工具")
    assert w._variant == "tools"
    assert w._badge.isHidden()
    assert "工具 ·" in w._line.text()
    assert "已调用 2 个工具" in w._line.text()

    w.set_content("已停止生成。", title="已停止")
    assert w._variant == "stop"
    assert w._badge.isHidden()
    assert "已停止" in w._line.text()
    w.close()


def test_turn_status_pulse_while_running():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.set_turn_status("生成回复中", phase="running", hint="处理中")
    chip = view._turn_status
    assert not chip.isHidden()
    assert chip._pulse.isActive()
    assert not chip._dot.isHidden()
    chip._on_pulse()
    assert 0.0 <= chip._pulse_strength <= 1.0
    # 无胶囊边框
    assert "border-radius: 999px" not in chip._pill.styleSheet()
    view.clear_turn_status()
    assert chip.isHidden()
    assert not chip._pulse.isActive()
    view.close()


def test_assistant_result_rule_after_artifacts(tmp_path):
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget

    path = tmp_path / "out.xlsx"
    path.write_bytes(b"PK")
    w = AssistantMessageWidget()
    w.set_body(
        f"已生成 `{path}`\n\n## 结果\n\n完成。",
        cursor=False,
        with_actions=True,
        artifact_paths=[str(path)],
    )
    app.processEvents()
    # 极简：分隔线隐藏，靠间距区分
    assert w._result_rule.isHidden()
    assert w._browser.property("afterArtifacts") is True
    w.close()


def test_step_glow_tick_keeps_running_shell():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import StepBlockWidget

    w = StepBlockWidget("s-glow")
    w.set_tool("read_file")
    w.set_status("running")
    app.processEvents()
    assert w._glow_timer.isActive()
    w._on_glow_tick()
    assert 0.0 <= w._glow_strength <= 1.0
    assert "transparent" in w.styleSheet() or "border: none" in w.styleSheet()
    w.set_status("done")
    assert not w._glow_timer.isActive()
    assert w._badge.isHidden()
    w.close()


def test_write_file_result_body_diff():
    from components.test_mgmt.test_mgmt_timeline import format_tool_result_body

    body_new = format_tool_result_body(
        "write_file",
        {
            "ok": True,
            "path": r"C:\tmp\a.md",
            "meta": {"prev_text": "", "new_text": "hello\nworld"},
        },
    )
    assert "新建文件" in body_new

    body_diff = format_tool_result_body(
        "write_file",
        {
            "ok": True,
            "path": r"C:\tmp\a.md",
            "meta": {"prev_text": "hello\n", "new_text": "hello\nworld\n"},
        },
    )
    assert "@@" in body_diff or "+" in body_diff or "-" in body_diff


def test_smart_scroll_stays_pinned_while_streaming():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.resize(480, 240)
    view.apply_available_width(480)
    view.show()
    app.processEvents()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("行1\n行2\n行3\n" + ("段落文字加长以便滚动\n" * 80))
    view._flush_live()
    app.processEvents()
    view._refit_assistant_heights()
    app.processEvents()
    view._finish_scroll_to_end()
    app.processEvents()
    assert view.is_scroll_pinned()
    bar = view._scroll.verticalScrollBar()
    assert (bar.maximum() - bar.value()) <= view.NEAR_BOTTOM_PX
    view.close()


def test_smart_scroll_unpins_and_does_not_force_follow():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.resize(480, 220)
    view.apply_available_width(480)
    view.show()
    app.processEvents()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("内容足够长用于上翻\n" * 120)
    view._flush_live()
    app.processEvents()
    view._refit_assistant_heights()
    app.processEvents()
    view._finish_scroll_to_end()
    app.processEvents()

    bar = view._scroll.verticalScrollBar()
    assert bar.maximum() > view.NEAR_BOTTOM_PX
    # 模拟用户上翻
    view._scroll_programmatic = False
    bar.setValue(0)
    app.processEvents()
    assert not view.is_scroll_pinned()
    stuck = bar.value()
    view.set_assistant_body("内容足够长用于上翻\n" * 160)
    view._flush_live()
    app.processEvents()
    assert bar.value() == stuck
    assert view._jump_btn.isVisible()
    view.close()


def test_smart_scroll_programmatic_does_not_unpin():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.resize(480, 220)
    view.apply_available_width(480)
    view.show()
    app.processEvents()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("块\n" * 100)
    view._flush_live()
    app.processEvents()
    view._refit_assistant_heights()
    app.processEvents()
    assert view.is_scroll_pinned()
    view._scroll_to_end()
    assert view._scroll_programmatic is True or view.is_scroll_pinned()
    app.processEvents()
    view._finish_scroll_to_end()
    app.processEvents()
    assert view.is_scroll_pinned()
    view.close()


def test_smart_scroll_begin_assistant_repins():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.resize(480, 220)
    view.apply_available_width(480)
    view.show()
    app.processEvents()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("历史回复足够长\n" * 100)
    view._flush_live()
    app.processEvents()
    view._refit_assistant_heights()
    app.processEvents()
    view._finish_scroll_to_end()
    app.processEvents()
    bar = view._scroll.verticalScrollBar()
    assert bar.maximum() > view.NEAR_BOTTOM_PX
    view._scroll_programmatic = False
    bar.setValue(0)
    app.processEvents()
    assert not view.is_scroll_pinned()
    view.begin_assistant(thinking_mode=True)
    app.processEvents()
    view._finish_scroll_to_end()
    app.processEvents()
    assert view.is_scroll_pinned()
    view.close()


def test_smart_scroll_jump_latest_repins():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.resize(480, 220)
    view.apply_available_width(480)
    view.show()
    app.processEvents()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("内容足够长用于跳转\n" * 120)
    view._flush_live()
    app.processEvents()
    view._refit_assistant_heights()
    app.processEvents()
    view._finish_scroll_to_end()
    app.processEvents()
    bar = view._scroll.verticalScrollBar()
    assert bar.maximum() > view.NEAR_BOTTOM_PX
    view._scroll_programmatic = False
    bar.setValue(0)
    app.processEvents()
    assert not view.is_scroll_pinned()
    assert view._jump_btn.isVisible()
    view._jump_btn.click()
    app.processEvents()
    view._finish_scroll_to_end()
    app.processEvents()
    assert view.is_scroll_pinned()
    assert (bar.maximum() - bar.value()) <= view.NEAR_BOTTOM_PX
    assert view._jump_btn.isHidden()
    view.close()


def test_step_body_diff_not_markdown_table():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import StepBlockWidget
    from components.test_mgmt.test_mgmt_timeline import format_diff_body_html

    diff = (
        "--- a\n+++ b\n@@ -1,2 +1,3 @@\n hello\n-| old | row |\n+| new | row |\n"
        "+| TC-001 | 创建 |"
    )
    html = format_diff_body_html(diff, dark=True)
    assert "xm-table" not in html
    assert "tm-diff-add" in html
    assert "tm-diff-del" in html

    w = StepBlockWidget("s-diff")
    w.set_tool("write_file")
    w.set_status("done")
    w.set_body(diff)
    app.processEvents()
    text = w._body_label.text()
    assert "xm-table" not in text
    assert "tm-diff-add" in text or "tm-diff-del" in text
    w.close()


def test_step_write_review_rejected_shows_chip():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import StepBlockWidget

    w = StepBlockWidget("s-rej")
    w.set_tool("write_file")
    w.set_status("done")
    w.set_write_review("write_file", {"write_rejected": True}, status="done")
    app.processEvents()
    assert not w._review.isHidden()
    assert w._accept_btn.text() == "已拒绝"
    assert not w._accept_btn.isEnabled()
    assert w._reject_btn.isHidden()
    w.set_write_review("write_file", {"pending_review": True}, status="done")
    assert w._accept_btn.text() == "接受"
    assert w._accept_btn.isEnabled()
    assert not w._reject_btn.isHidden()
    w.close()


def test_todo_step_checklist_html():
    from components.test_mgmt.test_mgmt_timeline import (
        format_step_body_html,
        format_tool_result_body,
    )

    body = format_tool_result_body(
        "todo_write",
        {
            "ok": True,
            "todos": [
                {"id": "t1", "content": "写用例", "status": "done"},
                {"id": "t2", "content": "评审", "status": "in_progress"},
            ],
        },
    )
    assert "✓" in body
    assert "●" in body
    html = format_step_body_html("todo_write", body, dark=True)
    assert "tm-todo-list" in html
    assert "xm-table" not in html


def test_explored_batch_review_visible_when_pending():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_thinking_block import ExploredGroupWidget

    g = ExploredGroupWidget("eg")
    g.set_pending_review_count(1)
    assert g._batch.isHidden()
    g.set_pending_review_count(2)
    assert not g._batch.isHidden()
    g.close()


def test_stream_caret_is_pipe():
    from PyQt6.QtWidgets import QApplication
    import sys
    from unittest.mock import patch

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget

    w = AssistantMessageWidget()
    w.set_body("流式中", cursor=True, with_actions=False)
    app.processEvents()
    assert w._caret_timer.isActive()
    assert not w._caret_label.isHidden()
    assert w._caret_label.text() == "|"
    # 脉冲只改 overlay 透明度，禁止每 tick 全量 markdown setHtml
    with patch.object(w._browser, "setHtml") as set_html:
        w._on_caret_pulse()
        set_html.assert_not_called()
    assert 0.35 <= w._caret_opacity <= 0.9
    w.set_body("定稿", cursor=False, with_actions=True)
    assert not w._caret_timer.isActive()
    assert w._caret_label.isHidden()
    w.close()


def test_error_message_quiet_left_bar():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_message_widgets import ErrorMessageWidget
    from utils.design_tokens import CHAT_BODY_PX

    w = ErrorMessageWidget()
    w.set_message("失败说明")
    w.apply_theme()
    app.processEvents()
    ss = w.styleSheet()
    assert "border-left" in ss
    assert "rgba(" not in ss or "0.12" not in ss
    assert not hasattr(w, "_label") or getattr(w, "_label", None) is None
    assert f"font-size: {CHAT_BODY_PX}px" in ss or f"font-size:{CHAT_BODY_PX}px" in ss
    assert "提示" not in w._body.text()
    w.close()


def test_explored_collapsed_summary_text():
    from components.test_mgmt.test_mgmt_timeline import format_explored_collapsed_summary
    from components.test_mgmt.test_mgmt_thinking_block import ExploredGroupWidget
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    s = format_explored_collapsed_summary(
        ["a.md · +12/−3", "done"],
        paths=[],
        step_count=2,
    )
    assert "a.md" in s
    assert "+12" in s and "−3" in s

    g = ExploredGroupWidget("eg")
    g.set_title("已调用 2 个工具")
    g.set_detail_summary(s)
    assert "a.md" in g._header.text()
    assert "+12" in g._header.text()
    g.close()


def test_assistant_table_horizontal_scroll_policy():
    from PyQt6.QtWidgets import QApplication
    import sys
    from PyQt6.QtCore import Qt

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget

    md = (
        "| A | B | C | D | E | F | G | H |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |\n"
    )
    w = AssistantMessageWidget()
    w.setFixedWidth(280)
    w.set_body(md, cursor=False, with_actions=True)
    app.processEvents()
    w._fit_browser_height()
    app.processEvents()
    if w._has_wide_table:
        policy = w._browser.horizontalScrollBarPolicy()
        assert policy in (
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        # 宽表路径应允许 AsNeeded（视口很窄时）
        if w._browser.document().idealWidth() > w._browser.viewport().width() + 4:
            assert policy == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    w.close()


def test_chat_gap_tokens_used_in_transcript():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView
    from utils.design_tokens import CHAT_GAP_PROCESS, CHAT_GAP_RESULT

    assert CHAT_GAP_PROCESS <= 4
    assert 12 <= CHAT_GAP_RESULT <= 18
    view = TestMgmtTranscriptView()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("hello")
    view.end_assistant()
    app.processEvents()
    assistants = [
        w
        for w in view._widgets_by_id.values()
        if w.__class__.__name__ == "AssistantMessageWidget"
    ]
    assert assistants
    m = assistants[-1].contentsMargins()
    assert m.top() == CHAT_GAP_RESULT
    view.close()
