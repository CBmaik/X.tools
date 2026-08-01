"""Agent grep / search_replace / delete / read offset."""

from __future__ import annotations

from pathlib import Path

from components.test_mgmt.test_mgmt_agent_tools import (
    AGENT_TOOLS_SYSTEM_EXTRA,
    ASK_BLOCKED_TOOLS,
    MAX_TOOL_ROUNDS,
    diff_plus_minus,
    execute_tool,
    written_paths_from_results,
)
from components.test_mgmt.test_mgmt_timeline import (
    format_tool_result_summary,
    tool_badge_label,
)


def test_max_rounds_and_prompt():
    assert MAX_TOOL_ROUNDS >= 12
    assert "`grep`" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "`search_replace`" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "`delete_file`" in AGENT_TOOLS_SYSTEM_EXTRA


def test_grep_finds_matches(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("hello TC-001\nfoo\n", encoding="utf-8")
    (root / "b.txt").write_text("nope\n", encoding="utf-8")
    r = execute_tool(
        "grep",
        {"pattern": "TC-001", "glob": "*.md"},
        project_root=str(root),
    )
    assert r["ok"] is True
    assert r["meta"]["count"] >= 1
    assert "a.md" in r["text"]


def test_search_replace_unique(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    f = root / "note.md"
    f.write_text("alpha\nbeta\nalpha\n", encoding="utf-8")
    r = execute_tool(
        "search_replace",
        {"path": "note.md", "old_string": "beta", "new_string": "gamma"},
        project_root=str(root),
    )
    assert r["ok"] is True
    # Accept 前目标不变；overlay 可读
    assert "beta" in f.read_text(encoding="utf-8")
    assert r["meta"]["replacements"] == 1
    assert r["meta"].get("stage_id")
    read = execute_tool("read_file", {"path": "note.md"}, project_root=str(root))
    assert "gamma" in read["text"]
    from components.test_mgmt.test_mgmt_project_fs import commit_staged_write

    commit_staged_write(root, r["meta"]["stage_id"])
    assert "gamma" in f.read_text(encoding="utf-8")
    summary = format_tool_result_summary("search_replace", r)
    assert "+1" in summary or "−1" in summary or "/−" in summary


def test_search_replace_ambiguous(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "note.md").write_text("x\nx\n", encoding="utf-8")
    r = execute_tool(
        "search_replace",
        {"path": "note.md", "old_string": "x", "new_string": "y"},
        project_root=str(root),
    )
    assert r["ok"] is False
    assert "匹配" in str(r.get("error") or "")


def test_search_replace_all(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    f = root / "note.md"
    f.write_text("x\nx\n", encoding="utf-8")
    r = execute_tool(
        "search_replace",
        {
            "path": "note.md",
            "old_string": "x",
            "new_string": "y",
            "replace_all": True,
        },
        project_root=str(root),
    )
    assert r["ok"] is True
    assert f.read_text(encoding="utf-8") == "x\nx\n"
    from components.test_mgmt.test_mgmt_project_fs import commit_staged_write

    commit_staged_write(root, r["meta"]["stage_id"])
    assert f.read_text(encoding="utf-8") == "y\ny\n"


def test_delete_file(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    f = root / "gone.md"
    f.write_text("bye", encoding="utf-8")
    r = execute_tool("delete_file", {"path": "gone.md"}, project_root=str(root))
    assert r["ok"] is True
    assert not f.exists()


def test_delete_rejects_dir(tmp_path: Path):
    root = tmp_path / "proj"
    (root / "d").mkdir(parents=True)
    r = execute_tool("delete_file", {"path": "d"}, project_root=str(root))
    assert r["ok"] is False


def test_read_file_offset_limit(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "lines.txt").write_text(
        "\n".join(f"L{i}" for i in range(1, 21)),
        encoding="utf-8",
    )
    r = execute_tool(
        "read_file",
        {"path": "lines.txt", "offset": 5, "limit": 3},
        project_root=str(root),
    )
    assert r["ok"] is True
    assert "L5" in r["text"]
    assert "L7" in r["text"]
    assert r["meta"]["total_lines"] == 20


def test_ask_mode_blocks_write(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    r = execute_tool(
        "write_file",
        {"path": "a.md", "content": "x"},
        project_root=str(root),
        ask_mode=True,
    )
    assert r["ok"] is False
    assert "Ask" in str(r.get("error") or "")
    assert "write_file" in ASK_BLOCKED_TOOLS


def test_written_paths_include_search_replace():
    paths = written_paths_from_results(
        [
            {"ok": True, "tool": "search_replace", "path": "/tmp/a.md"},
            {"ok": True, "tool": "grep", "path": ""},
        ]
    )
    assert paths == ["/tmp/a.md"]


def test_badges_and_diff_counts():
    assert tool_badge_label("grep") == "GREP"
    assert tool_badge_label("search_replace") == "EDIT"
    assert tool_badge_label("delete_file") == "DEL"
    plus, minus = diff_plus_minus("a\nb\n", "a\nc\n")
    assert plus >= 1 and minus >= 1


def test_move_copy(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "src.md").write_text("hi", encoding="utf-8")
    r = execute_tool(
        "copy_file",
        {"src": "src.md", "dest": "dst.md"},
        project_root=str(root),
    )
    assert r["ok"] is True
    assert (root / "dst.md").read_text(encoding="utf-8") == "hi"
    r2 = execute_tool(
        "move_file",
        {"src": "dst.md", "dest": "out/moved.md"},
        project_root=str(root),
    )
    assert r2["ok"] is True
    assert (root / "out" / "moved.md").exists()
