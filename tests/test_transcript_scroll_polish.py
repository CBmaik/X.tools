"""对话区自动滚动：滞回、意图锁、流式单一 commit、跳转动画可取消。"""

from __future__ import annotations

import sys
import time

import pytest
from PyQt6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication(sys.argv)


def _tall_view(qapp):
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.resize(480, 220)
    view.apply_available_width(480)
    view.show()
    qapp.processEvents()
    view.begin_assistant(thinking_mode=False)
    view.set_assistant_body("滚动内容行\n" * 120)
    view._flush_live()
    qapp.processEvents()
    view._refit_assistant_heights()
    qapp.processEvents()
    view._finish_scroll_to_end()
    qapp.processEvents()
    return view


def test_hysteresis_stays_pinned_in_band(qapp):
    """离底在 NEAR~FAR 之间时仍保持跟随，不立刻 unpin。"""
    view = _tall_view(qapp)
    bar = view._scroll.verticalScrollBar()
    assert view.is_scroll_pinned()
    mid = (view.NEAR_BOTTOM_PX + view.FAR_BOTTOM_PX) // 2
    view._scroll_programmatic = False
    bar.setValue(max(0, bar.maximum() - mid))
    qapp.processEvents()
    assert view.is_scroll_pinned()
    view.close()


def test_user_intent_latch_blocks_follow(qapp):
    view = _tall_view(qapp)
    bar = view._scroll.verticalScrollBar()
    view._mark_user_scroll_away()
    assert not view.is_scroll_pinned()
    stuck = bar.value()
    view.set_assistant_body("滚动内容行\n" * 160)
    view._flush_live()
    qapp.processEvents()
    view._run_layout_scroll()
    qapp.processEvents()
    assert bar.value() == stuck
    view.close()


def test_stream_set_body_defers_fit_while_cursor(qapp):
    from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget

    w = AssistantMessageWidget()
    w.set_body("hello\n" * 20, cursor=True, with_actions=False)
    # 流式路径不立刻量高到完整文档高度（留给 transcript commit）
    # 仍应有 HTML；高度可能保持默认/较小
    assert w._streaming or w._browser.property("streaming")
    h_before = w._browser.height()
    w._fit_browser_height()
    assert w._browser.height() >= h_before
    w.close()


def test_jump_latest_uses_animate_flag(qapp):
    view = _tall_view(qapp)
    bar = view._scroll.verticalScrollBar()
    view._scroll_programmatic = False
    bar.setValue(0)
    qapp.processEvents()
    assert not view.is_scroll_pinned()
    view._on_jump_latest()
    # 调度了带动画的 layout scroll
    assert view._layout_scroll_want_scroll or view._layout_scroll.is_active()
    assert view.is_scroll_pinned()
    view._finish_scroll_to_end()
    qapp.processEvents()
    assert (bar.maximum() - bar.value()) <= view.NEAR_BOTTOM_PX
    view.close()


def test_cancel_animation_on_user_away(qapp):
    view = _tall_view(qapp)
    bar = view._scroll.verticalScrollBar()
    view._scroll_programmatic = False
    bar.setValue(0)
    qapp.processEvents()
    view._pin_and_scroll_to_end(animate=True)
    view._run_layout_scroll()
    qapp.processEvents()
    if view._scroll_animating:
        view._mark_user_scroll_away()
        assert not view._scroll_animating
        assert not view.is_scroll_pinned()
    view.close()
