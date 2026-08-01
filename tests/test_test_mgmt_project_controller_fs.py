"""Controller injects project workspace into system prompt (no live API)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_session_store import SessionStore
from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def harness(qapp, tmp_path: Path):
    store = SessionStore(tmp_path / "agent_ui")
    transcript = TestMgmtTranscriptView()
    composer = TestMgmtComposer()
    controller = TestMgmtChatController(transcript, composer, store=store)
    return store, transcript, composer, controller, tmp_path


def test_build_project_workspace_block(harness):
    store, _t, _c, controller, tmp_path = harness
    root = tmp_path / "myproj"
    root.mkdir()
    (root / "spec.md").write_text("SPEC_UNIQUE_TOKEN", encoding="utf-8")

    controller.set_pending_project(
        "p_test",
        "myproj",
        path=str(root),
    )
    block, paths = controller._build_project_workspace_block(
        "请阅读 spec.md",
        config={},
    )
    # use_llm_planner True but empty config → planner fails, heuristic still works
    assert "spec.md" in paths
    assert "SPEC_UNIQUE_TOKEN" in block
    assert str(root.resolve()) in block


def test_submit_injects_project_into_task_messages(harness):
    _store, _t, composer, controller, tmp_path = harness
    root = tmp_path / "repo"
    root.mkdir()
    (root / "readme.md").write_text("REPO_README_MARK", encoding="utf-8")
    controller.set_pending_project("p_repo", "repo", path=str(root))
    composer.set_project_context("p_repo", "repo")

    captured: dict = {}

    class _FakeTask:
        def __init__(self, messages, config=None, signals=None):
            captured["messages"] = messages
            captured["config"] = config
            self.signals = signals

        def cancel(self):
            pass

    with patch(
        "components.test_mgmt.test_mgmt_chat_controller.DeepSeekChatTask",
        _FakeTask,
    ), patch.object(controller._pool, "start", lambda task: None), patch(
        "components.test_mgmt.test_mgmt_chat_controller.load_deepseek_config",
        return_value={
            "api_key": "test-key",
            "model": "test-model",
            "base_url": "http://localhost",
        },
    ), patch(
        "components.test_mgmt.test_mgmt_chat_controller.apply_vision_model_if_needed",
        side_effect=lambda cfg, **kw: cfg,
    ):
        controller.submit("请阅读 readme.md")

    assert "messages" in captured
    system = captured["messages"][0]["content"]
    assert "# Project Workspace" in system
    assert "REPO_README_MARK" in system
    assert "readme.md" in system
