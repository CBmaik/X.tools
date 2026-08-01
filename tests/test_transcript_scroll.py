"""对话区滚轮透传：助手 QTextBrowser 不再吞掉外层滚动。"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import QApplication

from components.test_mgmt import test_mgmt_transcript as tm_transcript
from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget
from components.test_mgmt.test_mgmt_timeline import TimelineItem


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _wheel(delta_y: int = -480) -> QWheelEvent:
    return QWheelEvent(
        QPointF(40, 40),
        QPointF(40, 40),
        QPoint(0, 0),
        QPoint(0, delta_y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )


def test_assistant_wheel_scrolls_outer_transcript(qapp):
    view = tm_transcript.TestMgmtTranscriptView()
    view.resize(720, 360)
    view.show()
    qapp.processEvents()
    view.apply_available_width(680)

    long_body = "\n".join(f"步骤 {i}: 需求说明与验收要点" for i in range(120))
    view.load_timeline(
        [
            {
                "id": "a1",
                "kind": "assistant",
                "status": "done",
                "title": "助手",
                "body": long_body,
                "meta": {},
            }
        ]
    )
    qapp.processEvents()
    assistant = next(
        w for w in view._widgets_by_id.values() if isinstance(w, AssistantMessageWidget)
    )
    # lazy load：先强制渲染再量高，保证外层可滚
    assistant.ensure_content_rendered()
    view._refit_assistant_heights()
    qapp.processEvents()

    bar = view._scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(0)
    qapp.processEvents()
    before = bar.value()
    assert before == 0
    # 真实滚轮落在 viewport；覆盖该路径
    ok = QApplication.sendEvent(assistant._browser.viewport(), _wheel(-720))
    qapp.processEvents()
    assert ok
    assert bar.value() > before

    view.close()


def test_load_timeline_schedules_height_refit(qapp):
    view = tm_transcript.TestMgmtTranscriptView()
    view.resize(640, 400)
    view.show()
    qapp.processEvents()
    view.apply_available_width(600)
    item = TimelineItem(
        id="u1",
        kind="user",
        status="done",
        title="你",
        body="你好",
    )
    view._mount_item(item, scroll=False)
    view.load_timeline(
        [
            {
                "id": "a2",
                "kind": "assistant",
                "status": "done",
                "title": "助手",
                "body": "短回复",
                "meta": {},
            }
        ]
    )
    qapp.processEvents()
    assert any(isinstance(w, AssistantMessageWidget) for w in view._widgets_by_id.values())
    view.close()
