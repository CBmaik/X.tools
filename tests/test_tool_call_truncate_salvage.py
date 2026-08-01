"""截断 tool_call 抢救写入与 append 续写。"""

from __future__ import annotations

from pathlib import Path

from components.test_mgmt.test_mgmt_agent_tools import (
    execute_tool,
    format_malformed_tool_call_feedback,
    format_salvaged_write_feedback,
    format_truncated_tool_call_feedback,
    has_incomplete_tool_call,
    has_unexecutable_tool_call_markup,
    parse_tool_calls,
    salvage_truncated_write_file,
    visible_assistant_text,
)
from components.test_mgmt.test_mgmt_project_fs import (
    commit_staged_write,
    get_staged_overlay_text,
)


def _truncated_write_payload(*, path: str, content: str) -> str:
    # 故意不闭合 </tool_call>，模拟模型输出过长被截断
    return (
        "将写入用例文件。\n"
        "<tool_call>\n"
        '{"name":"write_file","arguments":{'
        f'"path":"{path}","content":"{content}"'
        # 截断：无闭合引号/大括号/tool_call
    )


def test_salvage_truncated_write_file_extracts_path_and_partial_content():
    # 末行不以 | 收尾：半截表行应丢弃；完整表行应保留
    rows = (
        "\\n".join(
            [
                "# 分组测试用例",
                "",
                "| 编号 | 标题 |",
                "| --- | --- |",
                "| TC-001 | 创建分组 |",
                "| TC-002 | 编辑分组 |",
            ]
        )
        + "\\n| TC-003 | 删除分组半截"
    )
    text = _truncated_write_payload(
        path="output/HEMS_分组测试用例.md",
        content=rows,
    )
    assert has_incomplete_tool_call(text)
    salvaged = salvage_truncated_write_file(text)
    assert salvaged is not None
    assert salvaged["name"] == "write_file"
    args = salvaged["arguments"]
    assert args["path"] == "output/HEMS_分组测试用例.md"
    assert args["append"] is False
    content = args["content"]
    assert "# 分组测试用例" in content
    assert "| TC-002 | 编辑分组 |" in content
    assert content.endswith("\n")
    assert "半截" not in content
    assert salvaged["chars"] == len(content)
    assert salvaged["chars"] >= 40


def test_salvage_rejects_tiny_or_complete_tool_call():
    tiny = (
        '<tool_call>\n{"name":"write_file","arguments":{"path":"a.md","content":"short'
    )
    assert salvage_truncated_write_file(tiny) is None

    complete = (
        '<tool_call>\n{"name":"write_file","arguments":{"path":"a.md","content":"x"}}\n'
        "</tool_call>\n"
    )
    assert salvage_truncated_write_file(complete) is None


def test_salvage_then_append_stages_full_file(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    body = "\\n".join(
        [
            "# HEMS",
            "",
            "| 编号 | 标题 |",
            "| --- | --- |",
            "| TC-001 | 创建 |",
            "| TC-002 | 编辑 |",
        ]
    )
    text = _truncated_write_payload(path="output/cases.md", content=body)
    salvaged = salvage_truncated_write_file(text)
    assert salvaged is not None

    r1 = execute_tool(
        "write_file",
        salvaged["arguments"],
        project_root=str(root),
    )
    assert r1["ok"] is True
    staged1 = Path(r1["meta"]["staged_path"])
    part1 = staged1.read_text(encoding="utf-8")
    assert "| TC-001 | 创建 |" in part1

    r2 = execute_tool(
        "write_file",
        {
            "path": "output/cases.md",
            "content": "| TC-003 | 删除 |\n| TC-004 | 查询 |\n",
            "append": True,
        },
        project_root=str(root),
    )
    assert r2["ok"] is True
    assert r2["meta"].get("appended") is True
    overlay = get_staged_overlay_text(root, "output/cases.md")
    assert overlay is not None
    assert "| TC-001 | 创建 |" in overlay
    assert "| TC-004 | 查询 |" in overlay

    committed, err = commit_staged_write(root, r2["meta"]["stage_id"])
    assert err == ""
    final = Path(committed).read_text(encoding="utf-8")
    assert "| TC-002 | 编辑 |" in final
    assert "| TC-004 | 查询 |" in final


def test_feedback_mentions_append_chunking():
    fb = format_truncated_tool_call_feedback()
    assert "append" in fb
    assert "6000" in fb
    salvaged_fb = format_salvaged_write_feedback("output/a.md", chars=1200)
    assert "抢救" in salvaged_fb
    assert "append:true" in salvaged_fb
    assert "output/a.md" in salvaged_fb


def test_malformed_closed_tool_call_is_detected_and_stripped():
    """闭合但非法 JSON：应识别为不可执行，且可见正文被剥掉 tool_call。"""
    text = (
        "好的，我将直接写入。现在执行。\n"
        "<tool_call>\n"
        '{"name":"write_workbook","arguments":{"path":"output/a.xlsx",'
        '"sheets":[{"name":"S","rows":[["a","broken"quote"]]}]}}\n'
        "</tool_call>\n"
    )
    assert not has_incomplete_tool_call(text)
    assert parse_tool_calls(text) == []
    assert has_unexecutable_tool_call_markup(text)
    visible = visible_assistant_text(text)
    assert "现在执行" in visible
    assert "tool_call" not in visible.lower()
    assert "无法解析" in format_malformed_tool_call_feedback()


def test_salvage_truncated_write_workbook_keeps_complete_rows():
    from components.test_mgmt.test_mgmt_agent_tools import (
        is_retryable_stream_error,
        salvage_truncated_write_workbook,
    )

    text = (
        "写入表格\n"
        "<tool_call>\n"
        '{"name":"write_workbook","arguments":{"path":"output/part1.xlsx",'
        '"sheets":[{"name":"S1","rows":['
        '["用例ID","模块"],'
        '["TC_001","登录"],'
        '["TC_002","场站"],'
        '["TC_003","半截'
        # 故意截断：无闭合
    )
    assert has_incomplete_tool_call(text)
    salvaged = salvage_truncated_write_workbook(text)
    assert salvaged is not None
    assert salvaged["name"] == "write_workbook"
    args = salvaged["arguments"]
    assert args["path"] == "output/part1.xlsx"
    rows = args["sheets"][0]["rows"]
    assert rows[0] == ["用例ID", "模块"]
    assert ["TC_001", "登录"] in rows
    assert ["TC_002", "场站"] in rows
    assert all("半截" not in "".join(r) for r in rows)
    assert salvaged["rows"] == 3
    assert is_retryable_stream_error("The read operation timed out")
