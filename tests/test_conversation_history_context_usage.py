"""Agent context usage estimate + composer ring API."""

from __future__ import annotations

import pytest
from PyQt6.QtWidgets import QApplication

from components.ai.conversation_history import (
    AGENT_CONTEXT_CHAR_BUDGET,
    MAX_CHAT_MESSAGES,
    estimate_agent_context_usage,
)
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_estimate_empty():
    usage = estimate_agent_context_usage([])
    assert usage["used"] == 0
    assert usage["ratio"] == 0.0
    assert usage["message_count"] == 0
    assert usage["limit"] == AGENT_CONTEXT_CHAR_BUDGET


def test_estimate_draft_counts():
    usage = estimate_agent_context_usage([], "hello-draft")
    assert usage["used"] == len("hello-draft")
    assert usage["draft_chars"] == len("hello-draft")
    assert usage["history_chars"] == 0


def test_estimate_includes_extra_char_buckets():
    usage = estimate_agent_context_usage(
        [],
        "draft",
        system_extra_chars=100,
        prefetch_chars=200,
        attachment_chars=50,
    )
    assert usage["used"] == len("draft") + 350
    assert usage["extra_chars"] == 350


def test_estimate_trims_to_max_messages():
    messages = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}-" + ("x" * 100)}
        for i in range(40)
    ]
    usage = estimate_agent_context_usage(messages)
    assert usage["message_count"] <= MAX_CHAT_MESSAGES
    assert usage["message_count"] == 26
    assert usage["used"] > 0
    assert 0 < usage["ratio"] <= 1.0


def test_estimate_ratio_rises_with_long_history():
    short = estimate_agent_context_usage(
        [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]
    )
    long_msgs = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": "字" * 2000}
        for i in range(16)
    ]
    long = estimate_agent_context_usage(long_msgs)
    assert long["ratio"] > short["ratio"]


def test_composer_set_context_usage(qapp):
    c = TestMgmtComposer()
    c.set_context_usage(0.5, used=500, limit=1000, turns=4, max_turns=16)
    assert abs(c._context_usage._ratio - 0.5) < 1e-6
    c.set_context_usage(
        history=[
            {"role": "user", "content": "你好"},
            {"role": "assistant", "content": "世界"},
        ]
    )
    c._input.setPlainText("草稿")
    c._refresh_context_usage_from_draft()
    assert c._context_usage._turns == 2
    assert c._context_usage._used == len("你好") + len("世界") + len("草稿")
