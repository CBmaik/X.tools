"""Agent 写入文件：project_fs + tool_call 协议。"""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import load_workbook

from components.test_mgmt.test_mgmt_agent_tools import (
    claimed_missing_paths,
    execute_tool,
    execute_tool_calls,
    has_incomplete_tool_call,
    parse_tool_calls,
    strip_tool_calls,
    warn_missing_artifacts,
    written_paths_from_results,
)
from components.test_mgmt.test_mgmt_project_fs import (
    resolve_under_root,
    write_project_text,
    write_project_workbook,
)


def test_write_project_text_and_jail(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    abs_path, err = write_project_text(root, "output/hi.md", "# hello")
    assert err == ""
    assert abs_path
    assert Path(abs_path).is_file()
    assert Path(abs_path).read_text(encoding="utf-8") == "# hello"

    bad, err2 = write_project_text(root, "../escape.md", "x")
    assert bad is None
    assert err2
    assert resolve_under_root(root, "../escape.md") is None


def test_write_project_workbook(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    sheets = [
        {
            "name": "用例",
            "rows": [["编号", "标题"], ["TC-1", "登录"]],
        }
    ]
    abs_path, err = write_project_workbook(root, "output/cases", sheets)
    assert err == ""
    assert abs_path and abs_path.endswith(".xlsx")
    wb = load_workbook(abs_path, read_only=True, data_only=True)
    try:
        assert "用例" in wb.sheetnames
        rows = list(wb["用例"].iter_rows(values_only=True))
        assert rows[0] == ("编号", "标题")
        assert rows[1] == ("TC-1", "登录")
    finally:
        wb.close()


def test_parse_and_strip_tool_calls():
    text = (
        "将写入文件。\n"
        "<tool_call>\n"
        '{"name":"write_file","arguments":{"path":"output/a.md","content":"x"}}\n'
        "</tool_call>\n"
        "<tool_call>\n"
        '{"name":"write_workbook","arguments":{"path":"output/b.xlsx","sheets":[{"name":"S","rows":[["a"]]}]}}\n'
        "</tool_call>\n"
    )
    calls = parse_tool_calls(text)
    assert len(calls) == 2
    assert calls[0]["name"] == "write_file"
    assert calls[1]["name"] == "write_workbook"
    visible = strip_tool_calls(text)
    assert "tool_call" not in visible
    assert "将写入文件" in visible


def test_parse_bad_json_ignored():
    text = "<tool_call>\n{not json}\n</tool_call>\n完"
    assert parse_tool_calls(text) == []
    assert "完" in strip_tool_calls(text)


def test_execute_write_tools(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    r1 = execute_tool(
        "write_file",
        {"path": "output/note.md", "content": "hello"},
        project_root=str(root),
    )
    assert r1["ok"] is True
    target = Path(r1["path"])
    # 真暂存：Accept 前目标文件不变
    assert not target.is_file()
    assert r1["meta"].get("stage_id")
    staged = Path(r1["meta"]["staged_path"])
    assert staged.is_file()
    assert staged.read_text(encoding="utf-8") == "hello"

    from components.test_mgmt.test_mgmt_project_fs import commit_staged_write

    committed, err = commit_staged_write(root, r1["meta"]["stage_id"])
    assert err == ""
    assert Path(committed).is_file()
    assert Path(committed).read_text(encoding="utf-8") == "hello"

    r2 = execute_tool(
        "write_workbook",
        {
            "path": "output/t.xlsx",
            "sheets": [{"name": "A", "rows": [["x", "y"], [1, 2]]}],
        },
        project_root=str(root),
    )
    assert r2["ok"] is True
    assert Path(r2["path"]).is_file()

    results = execute_tool_calls(
        [
            {"name": "write_file", "arguments": {"path": "output/b.md", "content": "b"}},
        ],
        project_root=str(root),
    )
    assert written_paths_from_results(results)
    # 路径指向目标；内容在 staged
    assert results[0]["meta"].get("stage_id")


def test_accept_reject_new_and_large_restore(tmp_path: Path):
    from components.test_mgmt.test_mgmt_project_fs import (
        commit_staged_write,
        reject_staged_write,
    )

    root = tmp_path / "proj"
    root.mkdir()
    big = "X" * 40_000
    r = execute_tool(
        "write_file",
        {"path": "output/big.md", "content": big},
        project_root=str(root),
    )
    assert r["ok"]
    assert not (root / "output" / "big.md").exists()
    # 展示可截断，还原用磁盘全文
    assert len(r["meta"]["new_text"]) <= 16_000
    stage_id = r["meta"]["stage_id"]
    committed, err = commit_staged_write(root, stage_id)
    assert err == ""
    assert Path(committed).read_text(encoding="utf-8") == big

    # 修改后拒绝：字节级还原
    r2 = execute_tool(
        "write_file",
        {"path": "output/big.md", "content": "tiny"},
        project_root=str(root),
    )
    assert r2["ok"]
    assert (root / "output" / "big.md").read_text(encoding="utf-8") == big  # 未 Accept
    rejected, err2, info = reject_staged_write(root, r2["meta"]["stage_id"])
    assert err2 == ""
    assert info.get("action") in {"discard", "restored"}
    assert (root / "output" / "big.md").read_text(encoding="utf-8") == big

    # 新建拒绝：目标不存在
    r3 = execute_tool(
        "write_file",
        {"path": "output/new.md", "content": "n"},
        project_root=str(root),
    )
    assert not (root / "output" / "new.md").exists()
    reject_staged_write(root, r3["meta"]["stage_id"])
    assert not (root / "output" / "new.md").exists()


def test_execute_without_project_root():
    r = execute_tool("write_file", {"path": "a.md", "content": "x"}, project_root=None)
    assert r["ok"] is False
    assert "项目" in r["error"]


def test_incomplete_tool_call_detected():
    truncated = (
        "准备写入。\n"
        "<tool_call>\n"
        '{"name":"write_workbook","arguments":{"path":"output/a.xlsx","sheets":[{"name":"S","rows":[["a"'
    )
    assert has_incomplete_tool_call(truncated) is True
    assert parse_tool_calls(truncated) == []
    visible = strip_tool_calls(truncated)
    assert "tool_call" not in visible.lower()
    assert "准备写入" in visible

    complete = (
        '<tool_call>\n{"name":"list_files","arguments":{}}\n</tool_call>'
    )
    assert has_incomplete_tool_call(complete) is False


def test_visible_assistant_text_never_falls_back_to_tool_call_json():
    """纯 tool_call 正文剥离后应为空，避免 Markdown 把 JSON/表格渲染成竖排乱版。"""
    from components.test_mgmt.test_mgmt_agent_tools import visible_assistant_text

    only = (
        "<tool_call>\n"
        '{"name":"write_file","arguments":{"path":"output/a.md","content":"'
        "\\n## 7. 补充\\n\\n| 编号 | 标题 |\\n| --- | --- |\\n| TC-1 | x |"
        '"}}\n'
        "</tool_call>\n"
    )
    visible = visible_assistant_text(only)
    assert visible == ""
    # 旧逻辑 strip or content 会把 JSON 塞回气泡
    assert (strip_tool_calls(only) or only) == only

    mixed = "正在更新文件。\n" + only
    assert visible_assistant_text(mixed) == "正在更新文件。"
    assert "tool_call" not in visible_assistant_text(mixed).lower()
    assert "|" not in visible_assistant_text(mixed)


def test_claimed_missing_paths_and_warn(tmp_path: Path):
    ghost = tmp_path / "missing.xlsx"
    text = f"已生成 `{ghost}`"
    assert claimed_missing_paths(text) == [str(ghost)]
    assert "未落盘" in warn_missing_artifacts(text)

    real = tmp_path / "ok.xlsx"
    real.write_bytes(b"PK")
    ok_text = f"已生成 `{real}`"
    assert claimed_missing_paths(ok_text) == []
    assert warn_missing_artifacts(ok_text) == ""


def test_claimed_missing_paths_ignores_staged_and_known(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    target = root / "output" / "HEMS1.3.3_补充用例.md"
    r = execute_tool(
        "write_file",
        {"path": "output/HEMS1.3.3_补充用例.md", "content": "# staged\n"},
        project_root=str(root),
    )
    assert r["ok"] is True
    assert not target.is_file()
    claim = f"已写入 `{r['path']}`"
    assert claimed_missing_paths(claim) == [r["path"]]
    assert claimed_missing_paths(claim, project_root=str(root)) == []
    assert claimed_missing_paths(claim, known_paths=[r["path"]]) == []
    assert warn_missing_artifacts(claim, project_root=str(root)) == ""
    assert "append:true" in warn_missing_artifacts(f"已生成 `{tmp_path / 'ghost.md'}`")
