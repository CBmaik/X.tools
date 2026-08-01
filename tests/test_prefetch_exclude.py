"""prefetch 排除与 @ 去重。"""

from __future__ import annotations

from pathlib import Path

from components.test_mgmt.test_mgmt_project_prefetch import (
    add_prefetch_exclude,
    load_prefetch_excludes,
    prefetch_project_files,
)


def test_prefetch_exclude_persistent(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "keep.md").write_text("k", encoding="utf-8")
    (root / "skip.md").write_text("s", encoding="utf-8")
    add_prefetch_exclude(root, "skip.md")
    assert "skip.md" in load_prefetch_excludes(root)
    paths, _block = prefetch_project_files(
        root,
        "请看 `keep.md` 和 `skip.md`",
        use_llm_planner=False,
    )
    assert "keep.md" in paths
    assert "skip.md" not in paths


def test_prefetch_exclude_paths_arg(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("a", encoding="utf-8")
    paths, _ = prefetch_project_files(
        root,
        "见 `a.md`",
        use_llm_planner=False,
        exclude_paths=["a.md"],
    )
    assert paths == []
