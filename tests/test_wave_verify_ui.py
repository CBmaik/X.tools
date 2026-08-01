"""Wave A–C UI perf verify: stream debounce, height-fit, persist, tools expand, lazy render."""

from __future__ import annotations

from pathlib import Path
import pytest
from PyQt6.QtWidgets import QApplication, QTextBrowser

from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget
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
    store = SessionStore(tmp_path)
    transcript = TestMgmtTranscriptView()
    composer = TestMgmtComposer()
    controller = TestMgmtChatController(transcript, composer, store=store)
    return store, transcript, composer, controller


# ---- Adaptive stream flush -------------------------------------------------


def test_stream_delay_adaptive_after_2k_chars(qapp):
    view = TestMgmtTranscriptView()
    assert view._stream_delay_ms() == view.RENDER_DELAY_MS
    view._assistant_buffer = "x" * view.RENDER_LONG_CHARS
    assert view._stream_delay_ms() == view.RENDER_DELAY_LONG_MS
    assert view.RENDER_DELAY_MS == 100
    assert view.RENDER_DELAY_LONG_MS == 220
    assert view.RENDER_LONG_CHARS == 2000
    view.close()


def test_should_force_flush_delta_newline_fence(qapp):
    view = TestMgmtTranscriptView()
    assert view.FORCE_FLUSH_DELTA == 80
    assert view._should_force_flush(0, "a" * 80) is True
    assert view._should_force_flush(0, "a" * 79) is False
    assert view._should_force_flush(10, "0123456789\nmore") is True
    assert view._should_force_flush(3, "ab```cd") is True
    # fence straddling prev window
    body = "xx```yy"
    assert view._should_force_flush(2, body) is True
    view.close()


def test_set_assistant_body_force_flush_schedules_zero(qapp, monkeypatch):
    view = TestMgmtTranscriptView()
    scheduled: list[int | None] = []
    real_schedule = view._debounce.schedule

    def _spy(delay_ms=None):  # noqa: ANN001
        scheduled.append(delay_ms)
        return real_schedule(delay_ms)

    monkeypatch.setattr(view._debounce, "schedule", _spy)
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("short")
    assert scheduled and scheduled[-1] == view.RENDER_DELAY_MS
    # large delta → schedule(0)
    view.set_assistant_body("short" + ("z" * 80))
    assert scheduled[-1] == 0
    view.close()


# ---- Height-fit skip -------------------------------------------------------


def test_fit_browser_height_skips_small_delta(qapp):
    w = AssistantMessageWidget()
    w.show()
    qapp.processEvents()
    w.set_body("hello world", cursor=False, with_actions=False)
    qapp.processEvents()
    h0 = w._browser.height()
    assert h0 >= 24
    calls: list[int] = []
    real = w._browser.setFixedHeight

    def _track(h: int) -> None:
        calls.append(int(h))
        real(h)

    w._browser.setFixedHeight = _track  # type: ignore[method-assign]
    # Same content → target within <4px of current → skip
    w._fit_browser_height()
    assert calls == []
    # Force a tiny mismatch of 2px still skip
    w._browser.setFixedHeight = real  # type: ignore[method-assign]
    w._browser.setFixedHeight(h0 + 2)
    w._browser.setFixedHeight = _track  # type: ignore[method-assign]
    w._fit_browser_height()
    assert calls == []
    # Large mismatch should update
    w._browser.setFixedHeight = real  # type: ignore[method-assign]
    w._browser.setFixedHeight(h0 + 40)
    calls.clear()
    w._browser.setFixedHeight = _track  # type: ignore[method-assign]
    w._fit_browser_height()
    assert len(calls) == 1
    assert abs(calls[0] - h0) < 4  # back near measured height
    w.close()


# ---- Persist debounce / dirty skip / immediate -------------------------------


def test_persist_debounce_and_dirty_skip(harness, monkeypatch):
    store, _transcript, _composer, controller = harness
    session = store.create_session(title="debounce")
    controller.reset_to_empty_session(session.id)
    controller._messages = [{"role": "user", "content": "hi"}]

    saves: list[str] = []
    real_save = store.save_session

    def _spy(s):
        saves.append(s.id)
        return real_save(s)

    monkeypatch.setattr(store, "save_session", _spy)

    controller._persist_active()
    controller._persist_active()
    assert controller._persist_dirty is True
    assert controller._persist_timer.isActive()
    assert controller._persist_timer.interval() == 400
    assert saves == []

    controller._flush_persist_active()
    assert saves == [session.id]
    assert controller._persist_dirty is False

    # Unchanged snapshot → dirty-skip inside _persist_active_now
    saves.clear()
    controller.persist_active_now()
    assert saves == []


def test_bind_switch_flushes_pending_debounce(harness, monkeypatch):
    store, _transcript, _composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    controller.bind_session(a.id)
    controller._messages = [{"role": "user", "content": "from A"}]

    saves: list[str] = []
    real_save = store.save_session

    def _spy(s):
        saves.append(s.id)
        return real_save(s)

    monkeypatch.setattr(store, "save_session", _spy)

    controller._persist_active()
    assert controller._persist_timer.isActive()
    assert saves == []

    # Switching away must flush immediately (not wait 400ms)
    controller.bind_session(b.id)
    assert a.id in saves
    assert controller._persist_timer.isActive() is False
    restored = store.get_session(a.id)
    assert restored is not None
    assert restored.messages[0]["content"] == "from A"


def test_public_persist_active_is_immediate(harness, monkeypatch):
    store, _transcript, _composer, controller = harness
    session = store.create_session()
    controller.reset_to_empty_session(session.id)
    controller._messages = [{"role": "user", "content": "sync"}]
    saves: list[str] = []
    real_save = store.save_session
    monkeypatch.setattr(
        store, "save_session", lambda s: (saves.append(s.id), real_save(s))[1]
    )
    controller.persist_active()
    assert saves == [session.id]
    assert controller._persist_timer.isActive() is False


def test_cleanup_persists_immediately(harness, monkeypatch):
    store, _transcript, _composer, controller = harness
    session = store.create_session()
    controller.reset_to_empty_session(session.id)
    controller._messages = [{"role": "user", "content": "cleanup-me"}]
    saves: list[str] = []
    real_save = store.save_session
    monkeypatch.setattr(
        store, "save_session", lambda s: (saves.append(s.id), real_save(s))[1]
    )
    controller.cleanup()
    assert session.id in saves


def test_caret_styled_resets_on_theme(qapp):
    w = AssistantMessageWidget()
    w._ensure_caret_style()
    assert w._caret_styled is True
    w.apply_theme()
    assert w._caret_styled is False
    w.close()


# ---- Tools expand: single deferred apply -----------------------------------


def test_tools_expand_applies_splitter_once(qapp):
    """Expand must defer _apply_splitter_sizes once (not sync+deferred double)."""
    from unittest.mock import MagicMock

    from components.test_mgmt.test_mgmt_workspace import TestMgmtWorkspace

    ws = MagicMock()
    ws._tools_expanded = False
    ws._TOOLS_MIN_WIDTH = 320
    ws._left_width = 260
    ws.tools = MagicMock()
    ws.left = MagicMock()
    ws.transcript = MagicMock()
    ws.content_splitter = MagicMock()
    ws.tools_panel = None
    apply_calls: list[int] = []

    def _apply() -> None:
        apply_calls.append(1)

    ws._apply_splitter_sizes = _apply
    ws._sync_content_widths = MagicMock()
    ws._sync_window_controls_panel_btn = MagicMock()
    ws._finish_tools_expand_layout = (
        lambda: TestMgmtWorkspace._finish_tools_expand_layout(ws)
    )

    TestMgmtWorkspace.set_tools_panel_expanded(ws, True)
    assert apply_calls == []
    qapp.processEvents()
    assert apply_calls == [1]


# ---- Lazy assistant render -------------------------------------------------


def test_load_timeline_lazy_skips_sethtml_until_ensure(qapp, monkeypatch):
    view = TestMgmtTranscriptView()
    view.resize(640, 400)
    view.show()
    qapp.processEvents()

    sethtml_calls: list[str] = []
    real_set_html = QTextBrowser.setHtml

    def _spy(self, html):  # noqa: ANN001
        sethtml_calls.append(str(html)[:80])
        return real_set_html(self, html)

    monkeypatch.setattr(QTextBrowser, "setHtml", _spy)

    # Prevent auto-render of visible assistants in singleShot
    monkeypatch.setattr(
        view, "_ensure_visible_assistants_rendered", lambda: None
    )

    body = "## Result\n\n" + ("paragraph text. " * 40)
    view.load_timeline(
        [
            {
                "id": "a1",
                "kind": "assistant",
                "status": "done",
                "title": "助手",
                "body": body,
                "meta": {},
            }
        ]
    )
    qapp.processEvents()

    w = view._widgets_by_id["a1"]
    assert isinstance(w, AssistantMessageWidget)
    assert w.needs_lazy_render() is True
    # load_timeline with lazy must not have filled result HTML yet
    before = len(sethtml_calls)
    w.ensure_content_rendered()
    qapp.processEvents()
    assert w.needs_lazy_render() is False
    assert len(sethtml_calls) > before
    view.close()
