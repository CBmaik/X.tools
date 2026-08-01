"""read_lints + 只读工具并行。"""

from __future__ import annotations

from pathlib import Path

from components.test_mgmt.test_mgmt_agent_tools import (
    AGENT_TOOLS_SYSTEM_EXTRA,
    READONLY_PARALLEL_TOOLS,
    execute_tool,
    execute_tool_calls,
)


def test_read_lints_ok_and_error(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    good = root / "ok.py"
    good.write_text("x = 1\n", encoding="utf-8")
    bad = root / "bad.py"
    bad.write_text("def broken(\n", encoding="utf-8")

    r_ok = execute_tool(
        "read_lints", {"path": "ok.py"}, project_root=str(root)
    )
    assert r_ok["ok"] is True
    assert r_ok["meta"]["checked"] == 1

    r_bad = execute_tool(
        "read_lints", {"paths": ["bad.py"]}, project_root=str(root)
    )
    assert r_bad["ok"] is False
    assert r_bad["meta"]["error_count"] >= 1
    assert "read_lints" in AGENT_TOOLS_SYSTEM_EXTRA


def test_read_lints_skips_non_py(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("# hi", encoding="utf-8")
    r = execute_tool("read_lints", {"path": "a.md"}, project_root=str(root))
    assert r["meta"]["checked"] == 0
    assert any(d.get("severity") == "info" for d in r["meta"]["diagnostics"])


def test_parallel_readonly_preserves_order(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.txt").write_text("A", encoding="utf-8")
    (root / "b.txt").write_text("B", encoding="utf-8")
    assert "read_file" in READONLY_PARALLEL_TOOLS
    results = execute_tool_calls(
        [
            {"name": "read_file", "arguments": {"path": "a.txt"}},
            {"name": "read_file", "arguments": {"path": "b.txt"}},
            {
                "name": "write_file",
                "arguments": {"path": "c.txt", "content": "C"},
            },
        ],
        project_root=str(root),
    )
    assert len(results) == 3
    assert results[0]["ok"] and "A" in results[0]["text"]
    assert results[1]["ok"] and "B" in results[1]["text"]
    assert results[2]["ok"] and results[2]["meta"].get("stage_id")
