"""Stability / performance regressions for test management."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from components.ai.deepseek_alm_query_task import DeepSeekChatSignals, DeepSeekChatTask
from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_project_fs import list_files
from components.test_mgmt.test_mgmt_session_store import SessionStore
from components.test_mgmt.test_mgmt_timeline import (
    MAX_TIMELINE_ITEMS,
    TimelineItem,
    serialize_timeline,
)
from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_cancelled_chat_task_does_not_emit_finished(qapp):
    signals = DeepSeekChatSignals()
    finished: list[str] = []
    errors: list[str] = []
    signals.finished.connect(finished.append)
    signals.error.connect(errors.append)
    task = DeepSeekChatTask(
        [{"role": "user", "content": "hi"}],
        config={"api_key": "", "model": "x"},
        signals=signals,
        run_id=1,
    )
    task.cancel()
    task.run()
    assert finished == []
    assert errors == []


def test_stale_finished_ignored_after_stop(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))
    controller.ensure_active_session()

    controller._busy = True
    controller._run_id = 1
    controller._task = DeepSeekChatTask(
        [{"role": "user", "content": "a"}],
        config={"api_key": "k", "model": "m"},
        signals=controller._signals,
        run_id=1,
    )
    # stop bumps run_id and clears busy
    controller.stop()
    assert controller.busy is False
    assert controller._run_id == 2

    # stale finished from old task must be ignored
    before = len(controller.messages())
    controller._busy = True  # simulate new turn
    controller._run_id = 2
    controller._task = DeepSeekChatTask(
        [{"role": "user", "content": "b"}],
        config={"api_key": "k", "model": "m"},
        signals=controller._signals,
        run_id=1,  # stale
    )
    controller._on_finished("stale-reply")
    assert len(controller.messages()) == before
    assert controller.busy is True


def test_stale_error_ignored(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))
    controller._busy = True
    controller._run_id = 5
    controller._task = DeepSeekChatTask(
        [{"role": "user", "content": "x"}],
        config={"api_key": "k", "model": "m"},
        signals=controller._signals,
        run_id=4,
    )
    controller._on_error("old error")
    assert controller.busy is True


def test_atomic_session_write(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    session = store.create_session(title="原子写")
    session.messages = [{"role": "user", "content": "hello"}]
    store.save_session(session)
    path = store._session_path(session.id)
    assert path.is_file()
    assert not path.with_suffix(path.suffix + ".tmp").exists()
    loaded = store.get_session(session.id)
    assert loaded is not None
    assert loaded.messages[0]["content"] == "hello"


def test_corrupt_session_does_not_fallback_empty(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    session = store.create_session(title="损坏")
    session.messages = [{"role": "user", "content": "keep-me"}]
    store.save_session(session)
    path = store._session_path(session.id)
    path.write_text("{not-json", encoding="utf-8")
    loaded = store.get_session(session.id)
    assert loaded is None
    assert path.with_suffix(path.suffix + ".corrupt.bak").is_file()


def test_list_sessions_index_only(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    session = store.create_session(title="轻量")
    session.messages = [{"role": "user", "content": "heavy" * 1000}]
    store.save_session(session)
    # 删掉 body 文件后，索引仍可列出（不含 messages）
    path = store._session_path(session.id)
    path.unlink()
    listed = store.list_sessions()
    assert any(s.id == session.id for s in listed)
    entry = next(s for s in listed if s.id == session.id)
    assert entry.title == "轻量"
    assert entry.messages == []


def test_timeline_serialize_caps():
    items = [
        TimelineItem(id=f"i{i}", kind="thinking", body="x" * 20_000)
        for i in range(MAX_TIMELINE_ITEMS + 20)
    ]
    raw = serialize_timeline(items)
    assert len(raw) == MAX_TIMELINE_ITEMS
    assert "已截断" in raw[-1]["body"]


def test_project_fs_skips_node_modules(tmp_path: Path):
    (tmp_path / "keep.txt").write_text("ok", encoding="utf-8")
    nm = tmp_path / "node_modules" / "pkg"
    nm.mkdir(parents=True)
    (nm / "big.js").write_text("skip", encoding="utf-8")
    files = list_files(tmp_path)
    assert "keep.txt" in files
    assert not any("node_modules" in f for f in files)
