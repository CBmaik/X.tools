"""Project FS sandbox tests."""

from __future__ import annotations

from pathlib import Path

from components.test_mgmt.test_mgmt_project_fs import (
    build_tree_summary,
    list_files,
    normalize_root,
    pack_project_context,
    read_project_file,
    resolve_under_root,
)


def test_normalize_and_resolve(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "docs").mkdir()
    f = root / "docs" / "requirements.md"
    f.write_text("hello req", encoding="utf-8")

    assert normalize_root(root) == root.resolve()
    assert normalize_root(tmp_path / "missing") is None

    ok = resolve_under_root(root, "docs/requirements.md")
    assert ok == f.resolve()

    assert resolve_under_root(root, "../outside.txt") is None
    assert resolve_under_root(root, r"..\..\Windows\System32") is None
    outside = tmp_path / "outside.txt"
    outside.write_text("x", encoding="utf-8")
    assert resolve_under_root(root, outside) is None


def test_tree_and_list_and_read(tmp_path: Path):
    root = tmp_path / "app"
    root.mkdir()
    (root / "README.md").write_text("# App\nline2", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "main.py").write_text("print(1)\n", encoding="utf-8")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("x", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "pkg.js").write_text("x", encoding="utf-8")

    tree = build_tree_summary(root)
    assert "README.md" in tree
    assert "src/" in tree
    assert "node_modules" not in tree
    assert ".git" not in tree

    files = list_files(root)
    assert "README.md" in files
    assert "src/main.py" in files
    assert not any("node_modules" in f for f in files)

    read = read_project_file(root, "README.md")
    assert read.ok
    assert "App" in read.text

    truncated = read_project_file(root, "README.md", max_chars=4)
    assert truncated.ok
    assert truncated.truncated


def test_pack_context_includes_root_and_reads(tmp_path: Path):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.md").write_text("alpha content unique", encoding="utf-8")
    block = pack_project_context(root, ["a.md"])
    assert "# Project Workspace" in block
    assert str(root.resolve()) in block
    assert "alpha content unique" in block
    assert "a.md" in block


def test_escape_rejected_in_read(tmp_path: Path):
    root = tmp_path / "safe"
    root.mkdir()
    (root / "ok.txt").write_text("ok", encoding="utf-8")
    bad = read_project_file(root, "../../etc/passwd")
    assert bad.ok is False
