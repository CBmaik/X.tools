"""对话区视觉 Wave A–C：安静表面 / 图标操作 / sticky / welcome / plan。"""

from __future__ import annotations

import sys

import pytest
from PyQt6.QtWidgets import QApplication, QGraphicsDropShadowEffect


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    return app


def test_transcript_background_is_flat_transparent(qapp):
    """对话区不再铺独立灰井 background，与 body 同层。"""
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

    view = TestMgmtTranscriptView()
    view.apply_theme()
    css = view.styleSheet()
    assert "QScrollArea#TestMgmtTranscriptScroll" in css
    assert "background: transparent" in css
    # 不应再使用 tokens.background 填满滚动区
    assert "background: #F5F7F7" not in css
    assert "background: #0F1419" not in css
    view.close()


def test_assistant_doc_style_quieter_headings(qapp):
    from components.test_mgmt.test_mgmt_message_widgets import AssistantMessageWidget
    from components.test_mgmt.tm_chat_styles import CHAT_BODY_LH, assistant_doc_css

    w = AssistantMessageWidget()
    css = w._doc_style()
    # 不再用厚左边条装饰 h1
    assert "border-left: 3px solid" not in css
    assert ".tm-assistant-result .xm-h1" in css
    assert "border-left: none" in css or "border: none" in css
    # 正文行高更易读；代码块无描边（inset 底）
    assert str(CHAT_BODY_LH) in css or f"line-height: {CHAT_BODY_LH}" in assistant_doc_css()
    assert "line-height: 1.75" in assistant_doc_css()
    w.close()


def test_action_row_reserved_height_and_icon_tooltips(qapp):
    from components.test_mgmt.test_mgmt_message_widgets import (
        AssistantMessageWidget,
        UserMessageWidget,
    )

    user = UserMessageWidget()
    user.set_text("hello")
    assert user._actions.height() >= 24 or user._actions.minimumHeight() >= 24 or user._actions.sizeHint().height() >= 24
    assert user._edit_btn.toolTip() == "编辑"
    # 未 hover：行仍占位，opacity 为 0
    assert not user._actions.isHidden()
    assert getattr(user, "_actions_opacity", 1.0) == 0.0
    user._actions_revealed = True
    user._sync_actions_visibility()
    assert user._actions_opacity == 1.0
    user.close()

    asst = AssistantMessageWidget()
    asst.set_body("reply", with_actions=True)
    assert not asst._actions.isHidden()
    assert asst._copy_btn.toolTip() == "复制"
    assert asst._regen_btn.toolTip() == "重新生成"
    assert asst._actions_opacity == 0.0
    asst._actions_revealed = True
    asst._sync_actions_visibility()
    assert asst._actions_opacity == 1.0
    assert not asst._regen_btn.isHidden()
    asst.set_busy(True)
    assert asst._regen_btn.isHidden()
    asst.close()


def test_welcome_subtitle_and_project_cta(qapp):
    from components.test_mgmt.test_mgmt_composer import TestMgmtComposer

    composer = TestMgmtComposer()
    assert composer._subtitle.objectName() == "TestMgmtComposerSubtitle"
    assert not composer._subtitle.isHidden()
    assert "项目" in composer._subtitle.text() or "技能" in composer._subtitle.text()
    composer.set_project_context(None)
    assert composer._ctx_project.objectName() == "TestMgmtComposerProjectCta"
    assert "选择项目" in composer._ctx_project.text()
    composer.close()


def test_plan_card_no_drop_shadow(qapp):
    from components.test_mgmt.test_mgmt_plan_choice_card import TestMgmtPlanChoiceCard

    card = TestMgmtPlanChoiceCard()
    card.set_plan(
        {
            "title": "计划",
            "overview": "概述文字",
            "todos": [{"id": "1", "content": "步骤一", "status": "pending"}],
        }
    )
    card.apply_theme()
    assert getattr(card, "_shadow_disabled", False) is True
    effect = card.graphicsEffect()
    assert effect is None or not isinstance(effect, QGraphicsDropShadowEffect)
    # overview 不再是 inset 盒
    overview_ss = card.styleSheet()
    assert "TestMgmtPlanChoiceOverview" in overview_ss
    assert "border: none" in overview_ss
    card.close()


def test_sticky_turn_status_updates_via_transcript_signals(qapp):
    """轻量缝合：不构造完整 Workspace+WebEngine。"""
    from components.test_mgmt.test_mgmt_transcript import (
        TestMgmtTranscriptView,
        _TurnStatusChip,
    )

    view = TestMgmtTranscriptView()
    sticky = _TurnStatusChip()
    sticky.setObjectName("TmStickyTurnStatus")
    view.set_external_turn_status(True)
    view.turn_status_changed.connect(
        lambda t, p, h: sticky.set_status(t, phase=p, hint=h)
    )
    view.turn_status_cleared.connect(sticky.clear_status)

    view.set_turn_status("生成回复中", phase="running", hint="hint")
    qapp.processEvents()
    assert sticky.objectName() == "TmStickyTurnStatus"
    assert not sticky.isHidden()
    assert "生成回复中" in sticky._pill.text()
    # 列表内 chip 应被隐藏
    assert view._turn_status is not None
    assert view._turn_status.isHidden()

    view.clear_turn_status()
    qapp.processEvents()
    assert sticky.isHidden()
    sticky.close()
    view.close()


def test_chat_gap_result_is_16():
    from utils.design_tokens import CHAT_GAP_RESULT

    assert CHAT_GAP_RESULT == 16


def test_step_header_three_columns(qapp):
    from components.test_mgmt.test_mgmt_thinking_block import StepBlockWidget

    w = StepBlockWidget("s1")
    w.set_title("生成表格")
    w.set_status("done")
    assert w._status_mark.text() == "✓"
    assert w._chevron.text() in {"▸", "▾"}
    assert "✓" not in w._header.text()
    w.set_status("running")
    assert w._status_mark.text() == "●"
    w.set_status("error")
    assert w._status_mark.text() == "✕"
    w.close()
