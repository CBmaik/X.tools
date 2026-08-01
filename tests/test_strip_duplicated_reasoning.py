"""Tests for reasoning/content separation helpers."""

from __future__ import annotations

from components.ai.deepseek_stream import strip_duplicated_reasoning


def test_strip_exact_reasoning_prefix():
    think = "我们被问到测试用例编写。需要先确认文件。注意：必须附加JSON。"
    answer = think + "\n\n## 测试用例编写计划\n- 步骤1"
    out = strip_duplicated_reasoning(answer, think)
    assert out.startswith("## 测试用例编写计划")
    assert "我们被问到" not in out


def test_strip_screenshot_style_duplicate():
    think = (
        "我们被要求编写测试用例。用户消息只有“编写测试用例”，但没有具体指定哪个项目或需求。"
        "我们需要根据Project Workspace中的文件来推断。查看文件列表，有Alot文档和xlsx。"
        "用户没有指定具体文件，所以应该先制定计划询问用户选择哪个。"
    )
    answer = think + "\n根据要求，todos至少2条，status pending。"
    out = strip_duplicated_reasoning(answer, think)
    assert out.startswith("根据要求")
    assert "我们被要求编写测试用例" not in out


def test_strip_whitespace_mismatch():
    think = "第一句推理。第二句推理。第三句足够长度。"
    answer = "第一句推理。\n\n第二句推理。  第三句足够长度。\n\n## 正式回答"
    out = strip_duplicated_reasoning(answer, think)
    assert "## 正式回答" in out
    assert "第一句推理" not in out


def test_strip_streaming_partial_duplicate():
    think = "我们被问到测试用例编写。需要先确认文件再输出计划。"
    partial = "我们被问到测试用例编写。"
    assert strip_duplicated_reasoning(partial, think) == ""


def test_strip_identical_content_and_reasoning():
    think = "这是一段足够长的深度思考内容，模型又原样写进了 content。"
    assert strip_duplicated_reasoning(think, think) == ""
    assert strip_duplicated_reasoning(think + "\n\n", think) == ""


def test_strip_keeps_unrelated_answer():
    think = "这是一段足够长的深度思考内容用于测试剥离逻辑。"
    answer = "## 直接回答\n没有重复前缀"
    assert strip_duplicated_reasoning(answer, think) == answer


def test_strip_short_reasoning_unchanged():
    assert strip_duplicated_reasoning("我们开始", "我们") == "我们开始"


def test_controller_strips_during_stream(qapp=None):
    from PyQt6.QtWidgets import QApplication
    import sys
    from pathlib import Path
    import tempfile

    app = QApplication.instance() or QApplication(sys.argv)
    from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
    from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
    from components.test_mgmt.test_mgmt_session_store import SessionStore
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    tmp = Path(tempfile.mkdtemp())
    store = SessionStore(tmp)
    transcript = TestMgmtTranscriptView()
    composer = TestMgmtComposer()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller._busy = True
    controller._signals_alive = True
    transcript.begin_assistant(thinking_mode=True)

    dup = "我们被要求编写测试用例。用户消息只有编写测试用例但没有指定项目。"
    # 思考先到
    controller._on_thinking_chunk(dup)
    # 正文带重复前缀
    controller._on_chunk(dup + "\n根据要求，todos至少2条。")
    assert "根据要求" in transcript._assistant_buffer
    assert "我们被要求" not in transcript._assistant_buffer

    # 思考后补全也不应回写推理到正文
    controller._on_thinking_chunk("额外补充一句推理文字。")
    controller._display_assistant()
    assert "我们被要求" not in transcript._assistant_buffer
    assert "根据要求" in transcript._assistant_buffer
    transcript.close()
