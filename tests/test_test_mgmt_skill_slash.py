"""Tests for / skill slash token parsing and filtering."""

from __future__ import annotations

from components.test_mgmt.test_mgmt_skill_registry import SkillSpec
from components.test_mgmt.test_mgmt_skill_slash import (
    filter_skills,
    find_active_slash_token,
)
from pathlib import Path


def test_find_slash_at_line_start():
    text = "/web"
    token = find_active_slash_token(text, len(text))
    assert token is not None
    assert token.query == "web"
    assert token.start == 0


def test_find_slash_after_space():
    text = "写用例 /test"
    token = find_active_slash_token(text, len(text))
    assert token is not None
    assert token.query == "test"
    assert text[token.start] == "/"


def test_no_slash_mid_word():
    assert find_active_slash_token("a/b", 3) is None


def test_slash_ends_on_space():
    text = "/web "
    assert find_active_slash_token(text, len(text)) is None


def test_filter_skills_by_query():
    skills = [
        SkillSpec(
            id="web-test-case",
            name="web-test-case",
            description="编写 Web 测试用例",
            dir=Path("."),
            skill_md_path=Path("."),
        ),
        SkillSpec(
            id="test-case-review",
            name="test-case-review",
            description="评审用例",
            dir=Path("."),
            skill_md_path=Path("."),
        ),
    ]
    matched = filter_skills(skills, "review")
    assert len(matched) == 1
    assert matched[0].id == "test-case-review"
    assert len(filter_skills(skills, "")) == 2
