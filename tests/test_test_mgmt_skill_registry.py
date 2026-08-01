"""test_mgmt skill registry discovery / packing."""

from __future__ import annotations

from components.test_mgmt.test_mgmt_skill_registry import (
    discover_skills,
    get_skill,
    pack_skill_context,
    skills_root,
)


def test_skills_root_exists():
    root = skills_root()
    assert root.is_dir(), f"skills root missing: {root}"


def test_discover_skills_includes_ui_e2e():
    skills = discover_skills()
    ids = {s.id for s in skills}
    assert "web-test-case" in ids
    assert "test-case-review" in ids
    assert "doc-knowledge-base" in ids
    assert "ui-e2e" in ids
    assert len(skills) >= 4


def test_pack_web_test_case_includes_body_and_shared():
    packed = pack_skill_context("web-test-case")
    assert "Skill: web-test-case" in packed
    assert "Web Test Case" in packed or "测试用例" in packed
    assert "shared-rules" in packed or "图文优先级" in packed or "Dependency:" in packed
    assert len(packed) > 500


def test_pack_respects_max_chars():
    packed = pack_skill_context("web-test-case", max_chars=1500)
    assert len(packed) <= 1500
    assert "skill 上下文已截断" in packed


def test_get_skill_by_id():
    spec = get_skill("test-case-review")
    assert spec is not None
    assert spec.id == "test-case-review"
    assert spec.skill_md_path.is_file()
