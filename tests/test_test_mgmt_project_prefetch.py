"""Project prefetch heuristic / JSON planner parse tests."""

from __future__ import annotations

from pathlib import Path

from components.test_mgmt.test_mgmt_project_prefetch import (
    extract_path_hints,
    heuristic_prefetch_paths,
    parse_planner_files_json,
    prefetch_project_files,
)


def test_extract_path_hints():
    hints = extract_path_hints('请阅读 `docs/req.md` 和 "cases.xlsx" 以及 README.md')
    assert "docs/req.md" in hints
    assert "cases.xlsx" in hints
    assert "README.md" in hints


def test_heuristic_prefetch_paths(tmp_path: Path):
    root = tmp_path / "proj"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "req.md").write_text("需求正文", encoding="utf-8")
    (root / "README.md").write_text("readme", encoding="utf-8")

    paths = heuristic_prefetch_paths(root, "请阅读 docs/req.md")
    assert "docs/req.md" in paths

    by_name = heuristic_prefetch_paths(root, "看看 README.md 里写了什么")
    assert "README.md" in by_name


def test_parse_planner_files_json():
    assert parse_planner_files_json('{"files":["a.md","b.txt"]}') == ["a.md", "b.txt"]
    assert parse_planner_files_json('```json\n{"files":["x.docx"]}\n```') == ["x.docx"]
    assert parse_planner_files_json("not json") == []
    assert parse_planner_files_json('{"files":["../etc/passwd"]}') == []


def test_prefetch_without_llm(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "note.md").write_text("note body", encoding="utf-8")
    paths, block = prefetch_project_files(
        root,
        "请阅读 note.md",
        use_llm_planner=False,
    )
    assert paths == ["note.md"]
    assert "note body" in block
    assert "# Project Workspace" in block


def test_prefetch_no_root():
    paths, block = prefetch_project_files("/no/such/dir/xxx", "hi", use_llm_planner=False)
    assert paths == []
    assert block == ""
