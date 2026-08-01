"""测试管理工作区：欢迎居中输入 → 对话态（上方 transcript + 底部 composer）。"""

from __future__ import annotations

import os
from pathlib import Path

from PyQt6.QtCore import QPoint, QSize, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSpacerItem,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from components.common.app_page_chrome import build_app_page_header
from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_left_panel import TestMgmtLeftPanel
from components.test_mgmt.test_mgmt_plan_choice_card import TestMgmtPlanChoiceCard
from components.test_mgmt.test_mgmt_session_store import SessionStore
from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel
from components.test_mgmt.test_mgmt_transcript import (
    TestMgmtTranscriptView,
    _TurnStatusChip,
)
from utils.style_manager import global_style_manager
from utils.theme_palette import is_app_dark, main_splitter_stylesheet


class _TestMgmtBody(QWidget):
    """右侧内容区：尺寸变化时驱动对话卡片宽度。"""

    def __init__(self, workspace: "TestMgmtWorkspace", parent=None):
        super().__init__(parent)
        self._workspace = workspace

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # 避免 QSplitter 把对话区 minHint 撑得过大，导致打不开 50/50
        return QSize(280, 120)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(480, 360)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._workspace._sync_content_widths()


class TestMgmtWorkspace(QWidget):
    """水平分割：左侧会话列表 + 对话区 + 可收起功能容器。"""

    _BODY_MARGIN_H = 30  # 对话区相对右侧容器左右间距
    _BODY_MARGIN_V = 24
    _TOOLS_MIN_WIDTH = 240

    def __init__(self, main_window, parent=None, left_width: int = 250):
        super().__init__(parent or main_window)
        self._main_window = main_window
        self._left_width = left_width
        self._conversation_active = False
        self._tools_expanded = False
        self._content_ratio: float | None = None  # chat/(chat+tools)，用户拖过分隔条后保留
        self._store = SessionStore()
        # 每会话 composer 草稿（含 __draft__）；切换会话时保存/恢复
        self._composer_drafts: dict[str, str] = {}
        self._DRAFT_KEY = "__draft__"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 外层：左侧会话树 | 主栏（顶栏窗控始终贴主栏右上角）
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setObjectName("TestMgmtOuterSplitter")
        self.splitter.setStyleSheet(main_splitter_stylesheet())

        self.left = QWidget(self.splitter)
        self.left.setObjectName("test_mgmt_left_container")
        self.left.setMinimumWidth(left_width)
        self.left.setStyleSheet(global_style_manager.get_style("window", "left_container"))
        left_layout = QVBoxLayout(self.left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        self.left_panel = TestMgmtLeftPanel(self.left, store=self._store)
        left_layout.addWidget(self.left_panel, 1)

        self.right = QWidget(self.splitter)
        self.right.setObjectName("test_mgmt_right_container")
        self.right.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        right_layout = QVBoxLayout(self.right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.header = build_app_page_header(
            self.right,
            title="测试管理",
            main_window=main_window,
            include_window_controls=True,
        )
        right_layout.addWidget(self.header)

        # 内层：对话区 | 功能容器（窗控在上方横跨二者）
        self.content_splitter = QSplitter(Qt.Orientation.Horizontal, self.right)
        self.content_splitter.setObjectName("TestMgmtContentSplitter")
        self.content_splitter.setHandleWidth(1)
        self.content_splitter.setStyleSheet(self._content_splitter_stylesheet())

        self.chat = QWidget(self.content_splitter)
        self.chat.setObjectName("test_mgmt_chat_container")
        chat_layout = QVBoxLayout(self.chat)
        chat_layout.setContentsMargins(0, 0, 0, 0)
        chat_layout.setSpacing(0)

        self.body = _TestMgmtBody(self, self.chat)
        self.body.setObjectName("TestMgmtBody")
        self._body_layout = QVBoxLayout(self.body)
        self._body_layout.setContentsMargins(
            self._BODY_MARGIN_H,
            self._BODY_MARGIN_V,
            self._BODY_MARGIN_H,
            self._BODY_MARGIN_V,
        )
        self._body_layout.setSpacing(12)

        self.transcript = TestMgmtTranscriptView(self.body)
        self.transcript.hide()
        self.transcript.set_external_turn_status(True)
        self.transcript.turn_status_changed.connect(self._on_sticky_turn_status)
        self.transcript.turn_status_cleared.connect(self._on_sticky_turn_cleared)
        self._body_layout.addWidget(self.transcript, 1)

        self._top_spacer = QSpacerItem(
            0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding
        )
        self._body_layout.addItem(self._top_spacer)

        # Plan 卡浮动覆盖在 body 上（可盖住下方输入区），不参与纵向挤占
        self.plan_choice_card = TestMgmtPlanChoiceCard(self.body)
        self.plan_choice_card.execute_requested.connect(self._on_choice_execute)
        self.plan_choice_card.choice_confirmed.connect(self._on_choice_confirmed)
        self.plan_choice_card.replan_requested.connect(self._on_plan_replan)
        self.plan_choice_card.dismissed.connect(self._on_choice_dismiss)
        self.plan_choice_card.plan_edited.connect(self._on_plan_edited)
        self.plan_choice_card.hide()

        # B3：粘性回合状态（composer 上方），镜像 transcript.set_turn_status
        self._sticky_turn = _TurnStatusChip(self.body)
        self._sticky_turn.setObjectName("TmStickyTurnStatus")
        self._body_layout.addWidget(
            self._sticky_turn, 0, Qt.AlignmentFlag.AlignHCenter
        )

        self._status_strip = QLabel("", self.body)
        self._status_strip.setObjectName("TestMgmtStatusStrip")
        self._status_strip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status_strip.setWordWrap(False)
        self._status_strip.hide()
        self._body_layout.addWidget(self._status_strip, 0, Qt.AlignmentFlag.AlignHCenter)

        center_row = QHBoxLayout()
        center_row.setContentsMargins(0, 0, 0, 0)
        center_row.setSpacing(0)
        center_row.addStretch(1)
        self.composer = TestMgmtComposer(self.body)
        self.composer.submitted.connect(self._on_composer_submit)
        self.composer.stop_requested.connect(self._on_stop_requested)
        self.composer.stop_and_submit_requested.connect(
            self._on_stop_and_submit_requested
        )
        center_row.addWidget(self.composer, 0, Qt.AlignmentFlag.AlignHCenter)
        center_row.addStretch(1)
        self._body_layout.addLayout(center_row)

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(400)
        self._status_timer.timeout.connect(self._refresh_status_strip)

        self._bottom_spacer = QSpacerItem(
            0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding
        )
        self._body_layout.addItem(self._bottom_spacer)

        chat_layout.addWidget(self.body, 1)

        self.tools = QWidget(self.content_splitter)
        self.tools.setObjectName("test_mgmt_tools_container")
        self.tools.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._apply_tools_container_style()
        tools_layout = QVBoxLayout(self.tools)
        tools_layout.setContentsMargins(0, 0, 0, 0)
        tools_layout.setSpacing(0)
        self.tools_panel = TestMgmtToolsPanel(
            self.tools, main_window=main_window
        )
        tools_layout.addWidget(self.tools_panel, 1)

        self.content_splitter.addWidget(self.chat)
        self.content_splitter.addWidget(self.tools)
        self.content_splitter.setStretchFactor(0, 1)
        self.content_splitter.setStretchFactor(1, 0)
        self.content_splitter.setCollapsible(0, False)
        self.content_splitter.setCollapsible(1, True)
        right_layout.addWidget(self.content_splitter, 1)

        self.controller = TestMgmtChatController(
            self.transcript,
            self.composer,
            self,
            store=self._store,
        )
        self.controller.session_changed.connect(self._on_session_changed)
        self.controller.session_meta_changed.connect(self._on_session_meta_changed)
        self.controller.draft_started.connect(self._on_draft_started)
        self.controller.project_required.connect(self._on_project_required)
        self.controller.plan_updated.connect(self._on_plan_updated)
        self.controller.plan_phase_changed.connect(self._on_plan_phase_changed)
        self.controller.user_choice_requested.connect(self._on_user_choice_requested)
        self.controller.busy_sessions_changed.connect(self._on_busy_sessions_changed)
        self.controller.session_run_finished.connect(self._on_session_run_finished)
        self.controller.model_changed.connect(lambda *_: self._refresh_status_strip())
        self.controller.plan_phase_changed.connect(lambda *_: self._refresh_status_strip())
        self.controller.busy_changed.connect(self._on_busy_changed_for_status)

        self.left_panel.new_task_requested.connect(self._on_new_task)
        self.left_panel.session_selected.connect(self._on_left_session_selected)
        self.left_panel.skill_chosen.connect(self._on_skill_chosen)
        self.left_panel.session_delete_requested.connect(self._on_session_delete)
        self.left_panel.session_stop_requested.connect(self._on_left_session_stop)
        self.left_panel.project_new_session_requested.connect(
            self._on_project_new_session
        )
        self.left_panel.project_remove_requested.connect(self._on_project_remove)
        self.composer.project_picker_requested.connect(self._open_project_picker)
        self.composer.plan_mode_changed.connect(self._on_composer_plan_mode)
        self.composer.agent_mode_changed.connect(self.controller.set_agent_mode)
        self.transcript.regenerate_requested.connect(self.controller.regenerate_assistant)
        self.transcript.error_retry_requested.connect(self.controller.retry_error)
        self.transcript.edit_user_requested.connect(self.controller.edit_user_turn)
        self.transcript.write_accept_requested.connect(self.controller.accept_write_step)
        self.transcript.write_reject_requested.connect(self.controller.reject_write_step)
        self.transcript.write_accept_all_requested.connect(
            self.controller.accept_all_pending_writes
        )
        self.transcript.write_reject_all_requested.connect(
            self.controller.reject_all_pending_writes
        )
        self.transcript.attachment_open_requested.connect(self.preview_attachment)
        self.transcript.step_panel_requested.connect(self._on_step_panel_requested)
        self.controller.preview_file_requested.connect(self.preview_attachment)
        self.controller.shell_output_requested.connect(self._on_shell_output)
        self.controller.shell_begin_requested.connect(self._on_shell_begin)
        self.controller.shell_chunk_requested.connect(self._on_shell_chunk)
        self.controller.browser_panel_requested.connect(self._on_browser_panel_requested)
        self.controller.set_browser_action_handler(self._on_browser_action)
        self.tools_panel.terminal_stop_requested.connect(self._on_stop_requested)

        self.splitter.addWidget(self.left)
        self.splitter.addWidget(self.right)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        self.splitter.splitterMoved.connect(lambda *_: self._sync_content_widths())
        self.content_splitter.splitterMoved.connect(self._on_content_splitter_moved)
        self.set_tools_panel_expanded(False)

        try:
            from components.test_mgmt.test_mgmt_mcp_registry import (
                load_mcp_servers_from_json,
            )

            load_mcp_servers_from_json()
        except Exception:
            pass

        layout.addWidget(self.splitter)

        from utils.splitter_hover_filter import SplitterHandleHoverFilter

        self._hover_filter = SplitterHandleHoverFilter(self.splitter, vertical=False)
        # 内容区分割条需常显，不用悬停隐藏的 hover filter

        self._restore_latest_session()
        self._sync_tools_project_path()
        if not self.controller.active_session_id:
            # 无历史会话：进入未选项目的草稿欢迎态（显示文件夹选择）
            self.controller.begin_draft()
            self.left_panel.clear_session_selection()
            self.left_panel.refresh_tree()
            self._sync_project_chip()

        self._install_global_shortcuts()
        self._refresh_status_strip()
        self._apply_status_strip_theme()

    # ---- Wave3 shortcuts / status -------------------------------------------

    def _install_global_shortcuts(self) -> None:
        """挂载工作区快捷键（子控件焦点下亦可触发）。"""
        ctx = Qt.ShortcutContext.WidgetWithChildrenShortcut
        specs = (
            (QKeySequence(Qt.Key.Key_Escape), self._on_shortcut_escape),
            (QKeySequence("Ctrl+N"), self._on_new_task),
            (QKeySequence("Ctrl+L"), self.focus_composer),
            (QKeySequence("Ctrl+B"), self.toggle_tools_panel),
        )
        self._shortcuts: list[QShortcut] = []
        for seq, slot in specs:
            sc = QShortcut(seq, self)
            sc.setContext(ctx)
            sc.activated.connect(slot)
            self._shortcuts.append(sc)

    def _composer_consumes_escape(self) -> bool:
        composer = getattr(self, "composer", None)
        if composer is None:
            return False
        helper = getattr(composer, "consumes_escape", None)
        if callable(helper):
            return bool(helper())
        for name in ("_slash_popup", "_at_popup"):
            popup = getattr(composer, name, None)
            if popup is not None and popup.isVisible():
                return True
        return False

    def _on_shortcut_escape(self) -> None:
        # 不抢 slash / @ 弹层；计划卡自行处理 Esc
        if self._composer_consumes_escape():
            return
        card = getattr(self, "plan_choice_card", None)
        if card is not None and card.isVisible():
            return
        if self.controller.busy:
            self._on_stop_requested()

    def focus_composer(self) -> None:
        try:
            self.composer._input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        except Exception:
            pass

    def _on_busy_changed_for_status(self, busy: bool) -> None:
        if busy:
            if not self._status_timer.isActive():
                self._status_timer.start()
        else:
            self._status_timer.stop()
        self._refresh_status_strip()

    def _refresh_status_strip(self) -> None:
        strip = getattr(self, "_status_strip", None)
        if strip is None:
            return
        try:
            from components.test_mgmt.test_mgmt_agent_tools import MAX_TOOL_ROUNDS
        except Exception:
            MAX_TOOL_ROUNDS = 12

        model = "—"
        try:
            model = self.controller.current_model_name() or "—"
        except Exception:
            pass
        phase = "—"
        try:
            p = str(self.controller.plan_phase or "idle")
            if p and p != "idle":
                phase = p
            elif self.controller.busy:
                phase = "running"
        except Exception:
            pass
        round_text = "—"
        try:
            if self.controller.busy or int(self.controller.tool_round or 0) > 0:
                round_text = f"{int(self.controller.tool_round)}/{int(MAX_TOOL_ROUNDS)}"
        except Exception:
            pass
        ctx_text = "—"
        try:
            ratio = float(self.composer.context_usage_ratio())
            ctx_text = f"{int(round(ratio * 100))}%"
        except Exception:
            pass

        text = f"{model} · {phase} · {round_text} · {ctx_text}"
        strip.setText(text)
        # 欢迎空态且全空闲时弱化；对话/忙时显示
        show = bool(self._conversation_active or self.controller.busy or phase != "—")
        strip.setVisible(show)

    def _on_sticky_turn_status(self, text: str, phase: str, hint: str) -> None:
        chip = getattr(self, "_sticky_turn", None)
        if chip is None:
            return
        chip.set_status(str(text or ""), phase=str(phase or "running"), hint=str(hint or ""))

    def _on_sticky_turn_cleared(self) -> None:
        chip = getattr(self, "_sticky_turn", None)
        if chip is not None:
            chip.clear_status()

    def _apply_status_strip_theme(self) -> None:
        strip = getattr(self, "_status_strip", None)
        if strip is None:
            return
        from utils import design_tokens as tokens
        from utils.theme_palette import is_app_dark, text_muted

        dark = is_app_dark()
        muted = text_muted()
        strip.setStyleSheet(
            f"""
            QLabel#TestMgmtStatusStrip {{
                color: {muted};
                font-size: 11px;
                font-family: {tokens.font_stack("ui")};
                background: transparent;
                border: none;
                padding: 0 4px 2px 4px;
            }}
            """
        )
        sticky = getattr(self, "_sticky_turn", None)
        if sticky is not None:
            sticky.apply_theme()

    def _on_session_run_finished(self, session_id: str) -> None:
        sid = str(session_id or "").strip()
        if not sid:
            return
        if sid == (self.controller.active_session_id or ""):
            return
        self.left_panel.mark_session_finished(sid)

    def _on_left_session_stop(self, session_id: str) -> None:
        sid = str(session_id or "").strip()
        if sid:
            self.controller.stop_session(sid)

    def _content_available_width(self) -> int:
        body = getattr(self, "body", None)
        if body is None:
            return 0
        margins = body.layout().contentsMargins() if body.layout() else None
        pad = (
            (margins.left() + margins.right())
            if margins is not None
            else self._BODY_MARGIN_H * 2
        )
        return max(0, body.width() - pad)

    def _sync_content_widths(self) -> None:
        available = self._content_available_width()
        composer = getattr(self, "composer", None)
        if composer is not None:
            composer.apply_available_width(available)
        transcript = getattr(self, "transcript", None)
        if transcript is not None and not transcript.isHidden():
            transcript.apply_available_width(available)
        self._position_plan_choice_card()

    def _position_plan_choice_card(self) -> None:
        """将 Plan 卡锚在输入框区域上方，高度可覆盖输入区。"""
        card = getattr(self, "plan_choice_card", None)
        composer = getattr(self, "composer", None)
        body = getattr(self, "body", None)
        if card is None or composer is None or body is None:
            return
        if card.isHidden():
            return
        width = max(composer.width(), 320)
        card.apply_available_width(width)
        # 可用高度：几乎整块 body，允许盖住 composer
        max_h = max(220, body.height() - 16)
        card.fit_to_available_height(max_h)
        card.adjustSize()
        h = card.height()
        w = card.width()
        # 水平与 composer 对齐；底边与 composer 底边对齐 → 向上展开覆盖输入区
        composer_tl = composer.mapTo(body, QPoint(0, 0))
        composer_br = composer.mapTo(body, QPoint(composer.width(), composer.height()))
        x = composer_tl.x() + max(0, (composer.width() - w) // 2)
        y = composer_br.y() - h
        y = max(8, y)
        card.setGeometry(x, y, w, h)
        card.raise_()

    def is_tools_panel_expanded(self) -> bool:
        return bool(self._tools_expanded)

    def toggle_tools_panel(self) -> None:
        self.set_tools_panel_expanded(not self._tools_expanded)

    def set_tools_panel_expanded(self, expanded: bool) -> None:
        expanded = bool(expanded)
        self._tools_expanded = expanded
        tools = getattr(self, "tools", None)
        if tools is None:
            return

        transcript = getattr(self, "transcript", None)
        if transcript is not None:
            transcript.setUpdatesEnabled(False)

        if expanded:
            tools.show()
            tools.setMinimumWidth(self._TOOLS_MIN_WIDTH)
            tools.setMaximumWidth(16777215)
            self.content_splitter.setHandleWidth(1)
            self.content_splitter.setStretchFactor(0, 1)
            self.content_splitter.setStretchFactor(1, 1)
        else:
            tools.setMinimumWidth(0)
            tools.setMaximumWidth(0)
            tools.hide()
            self.content_splitter.setHandleWidth(0)
            self.content_splitter.setStretchFactor(0, 1)
            self.content_splitter.setStretchFactor(1, 0)

        self.left.setMinimumWidth(self._left_width)
        self.left.setMaximumWidth(16777215)
        self.left.show()
        # 只 deferred 一次 apply，避免立即+单帧双次布局风暴
        QTimer.singleShot(0, self._finish_tools_expand_layout)
        panel = getattr(self, "tools_panel", None)
        if panel is not None:
            panel.expanded_changed.emit(expanded)
        self._sync_window_controls_panel_btn()

    def _finish_tools_expand_layout(self) -> None:
        self._apply_splitter_sizes()
        self._sync_content_widths()
        transcript = getattr(self, "transcript", None)
        if transcript is not None:
            transcript.setUpdatesEnabled(True)

    def _on_content_splitter_moved(self, *_args) -> None:
        content = getattr(self, "content_splitter", None)
        if content is not None and self._tools_expanded:
            sizes = content.sizes()
            total = sum(int(s) for s in sizes)
            if total > 0 and len(sizes) >= 2:
                self._content_ratio = max(0.25, min(0.75, float(sizes[0]) / float(total)))
        self._sync_content_widths()

    def preview_attachment(self, path: str) -> None:
        """对话附件点击：展开功能区并以附件模式预览（隐藏右树）。"""
        target = str(path or "").strip()
        if not target:
            return
        self.set_tools_panel_expanded(True)
        panel = getattr(self, "tools_panel", None)
        if panel is not None:
            panel.preview_file(target)

    def _on_step_panel_requested(self, tool: str) -> None:
        """步骤条点击：展开功能区并切到对应 Terminal/Browser/Files/Plan。"""
        name = str(tool or "").strip().lower()
        if not name:
            return
        self.set_tools_panel_expanded(True)
        panel = getattr(self, "tools_panel", None)
        if panel is None:
            return
        if name == "shell":
            panel.open_terminal_tab()
            return
        if name.startswith("browser_") or name in {"e2e_run", "e2e_from_trace"}:
            panel.ensure_browser_tab()
            return
        if name in {"todo_write"} or "plan" in name:
            panel.open_plan_tab()
            return
        # 文件类读写 / 默认
        panel.open_file_tab()

    def _on_shell_begin(self, command: str) -> None:
        self.set_tools_panel_expanded(True)
        panel = getattr(self, "tools_panel", None)
        if panel is not None:
            panel.begin_terminal_command(command)

    def _on_shell_chunk(self, stdout: str, stderr: str) -> None:
        panel = getattr(self, "tools_panel", None)
        if panel is not None:
            panel.append_terminal_chunk(stdout, stderr)

    def _on_shell_output(
        self, command: str, stdout: str, stderr: str, exit_code: int
    ) -> None:
        """shell 工具返回后追加终端输出。"""
        self.set_tools_panel_expanded(True)
        panel = getattr(self, "tools_panel", None)
        if panel is not None:
            panel.append_terminal_output(command, stdout, stderr, exit_code)

    def _on_browser_panel_requested(self) -> None:
        # 只展开功能区；页签由后续 run_browser_action 一次创建并直达 URL，
        # 避免这里先 ensure 出欢迎页再 navigate 造成「整程序重载」感。
        self.set_tools_panel_expanded(True)

    def _on_browser_action(self, action: str, arguments: dict) -> dict:
        self.set_tools_panel_expanded(True)
        panel = getattr(self, "tools_panel", None)
        if panel is None:
            return {"ok": False, "tool": action, "error": "功能区不可用"}
        return panel.run_browser_action(action, arguments)

    def _apply_splitter_sizes(self) -> None:
        """外层保左侧宽度；内层展开时对话/功能区各约 50%。"""
        left_w = self._left_width
        outer_avail = max(self.splitter.width(), self.width())
        if outer_avail >= left_w + 200:
            self.splitter.setSizes([left_w, max(280, outer_avail - left_w)])

        content = getattr(self, "content_splitter", None)
        if content is None:
            return
        inner_avail = max(content.width(), 0)
        if inner_avail < 280:
            # 用主栏估算
            inner_avail = max(0, outer_avail - left_w)
        if inner_avail < 280:
            return
        if self._tools_expanded:
            ratio = self._content_ratio if self._content_ratio is not None else 0.5
            chat_w = max(200, int(inner_avail * ratio))
            tools_w = max(self._TOOLS_MIN_WIDTH, inner_avail - chat_w)
            if chat_w + tools_w > inner_avail:
                chat_w = max(200, inner_avail - tools_w)
        else:
            tools_w = 0
            chat_w = max(280, inner_avail)
        content.setSizes([chat_w, tools_w])

    def _divider_line_color(self) -> str:
        """对话 / 功能区分隔线颜色（相对背景高对比）。"""
        if is_app_dark():
            return "rgba(232, 241, 244, 0.38)"
        return "rgba(28, 36, 35, 0.28)"

    def _content_splitter_stylesheet(self) -> str:
        """内容区分割条常显，不使用默认透明 handle。"""
        line = self._divider_line_color()
        return f"""
            QSplitter#TestMgmtContentSplitter::handle {{
                background-color: {line};
                width: 1px;
                margin: 0px;
                padding: 0px;
                border: none;
            }}
            QSplitter#TestMgmtContentSplitter::handle:hover {{
                background-color: {line};
            }}
        """

    def _apply_tools_container_style(self) -> None:
        """功能区背景 + 左侧描边（需 WA_StyledBackground 才会绘制）。"""
        from utils.design_tokens import color as token_color

        bg = token_color("background", dark=is_app_dark())
        line = self._divider_line_color()
        self.tools.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.tools.setStyleSheet(
            f"""
            QWidget#test_mgmt_tools_container {{
                background-color: {bg};
                border: none;
                border-left: 1px solid {line};
            }}
            """
        )

    def _ensure_left_pane_visible(self) -> None:
        """防止布局时左侧会话树宽度被写成 0。"""
        left = getattr(self, "left", None)
        if left is None:
            return
        left.setMinimumWidth(self._left_width)
        left.setMaximumWidth(16777215)
        left.show()
        self._apply_splitter_sizes()

    def _sync_window_controls_panel_btn(self) -> None:
        header = getattr(self, "header", None)
        if header is None:
            return
        for child in header.findChildren(QWidget):
            sync = getattr(child, "sync_sidebar_button", None)
            if callable(sync):
                sync()

    def _sync_tools_project_path(self) -> None:
        panel = getattr(self, "tools_panel", None)
        if panel is None:
            return
        path = self.controller.pending_project_path
        if not path and self.controller.active_session_id:
            session = self._store.get_session(self.controller.active_session_id)
            if session is not None:
                project = self._store.get_project(session.project_id)
                if project is not None:
                    path = project.path
        if not path and self.controller.pending_project_id:
            project = self._store.get_project(self.controller.pending_project_id)
            if project is not None:
                path = project.path
        panel.set_project_path(path)

    def _enter_conversation_mode(self) -> None:
        if self._conversation_active:
            return
        self._conversation_active = True
        self.transcript.show()
        self.composer.set_welcome_chrome_visible(False)
        self._top_spacer.changeSize(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._bottom_spacer.changeSize(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._body_layout.invalidate()
        self.body.updateGeometry()
        self._sync_content_widths()
        self._refresh_status_strip()

    def _enter_welcome_mode(self) -> None:
        self._hide_plan_choice_card()
        if not self._conversation_active:
            self.composer.set_welcome_chrome_visible(True)
            self._refresh_status_strip()
            return
        self._conversation_active = False
        self.transcript.hide()
        self.composer.set_welcome_chrome_visible(True)
        self._top_spacer.changeSize(
            0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding
        )
        self._bottom_spacer.changeSize(
            0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding
        )
        self._body_layout.invalidate()
        self.body.updateGeometry()
        self._sync_content_widths()
        self._refresh_status_strip()

    def _sync_mode_for_messages(self, has_messages: bool) -> None:
        if has_messages:
            self._enter_conversation_mode()
        else:
            self._enter_welcome_mode()

    def _restore_latest_session(self) -> None:
        latest = self._store.latest_session_id()
        if not latest:
            return
        self.left_panel.select_session(latest, emit=False)
        if self.controller.bind_session(latest):
            self._sync_mode_for_messages(bool(self.controller.messages()))
            self._sync_project_chip()

    def _composer_draft_key(self, session_id: str | None = None) -> str:
        sid = str(
            session_id
            if session_id is not None
            else (self.controller.active_session_id or "")
        ).strip()
        return sid or self._DRAFT_KEY

    def _save_composer_draft(self, session_id: str | None = None) -> None:
        key = self._composer_draft_key(session_id)
        try:
            text = self.composer._input.toPlainText()
        except Exception:
            text = self.composer.prompt_text()
        self._composer_drafts[key] = str(text or "")
        sid = key if key != self._DRAFT_KEY else ""
        if sid:
            session = self._store.get_session(sid)
            if session is not None:
                session.composer_draft = str(text or "")
                self._store.save_session(session)

    def _restore_composer_draft(self, session_id: str | None = None) -> None:
        key = self._composer_draft_key(session_id)
        text = self._composer_drafts.get(key)
        if text is None and key != self._DRAFT_KEY:
            session = self._store.get_session(key)
            if session is not None:
                text = str(session.composer_draft or "")
                self._composer_drafts[key] = text
        if text is None:
            text = ""
        try:
            self.composer._input.blockSignals(True)
            self.composer._input.setPlainText(str(text))
            self.composer._input.blockSignals(False)
        except Exception:
            self.composer.set_prompt_text(str(text))

    def _clear_active_composer_draft(self, *_args) -> None:
        key = self._composer_draft_key()
        self._composer_drafts[key] = ""
        sid = key if key != self._DRAFT_KEY else ""
        if sid:
            session = self._store.get_session(sid)
            if session is not None and session.composer_draft:
                session.composer_draft = ""
                self._store.save_session(session)

    def _on_new_task(self) -> None:
        self._save_composer_draft()
        self.controller.begin_draft()
        self._restore_composer_draft(self._DRAFT_KEY)
        self.left_panel.clear_session_selection()
        self.left_panel.refresh_tree(select_session_id="")
        self.composer.set_project_context(None)
        self._enter_welcome_mode()
        self._sync_project_chip()

    def _on_project_new_session(self, project_id: str) -> None:
        """在指定项目下创建新会话并进入欢迎态。"""
        pid = str(project_id or "").strip()
        project = self._store.get_project(pid) if pid else None
        if project is None:
            return
        self._save_composer_draft()
        session = self._store.create_session(
            project.id,
            title="新任务",
            project_name=project.name,
            project_path=project.path,
        )
        if self.controller.bind_session(session.id):
            self._restore_composer_draft(session.id)
            self.left_panel.refresh_tree(select_session_id=session.id)
            self._sync_project_chip()
            self._enter_welcome_mode()

    def _on_project_remove(self, project_id: str) -> None:
        """从列表移除项目及其会话。"""
        pid = str(project_id or "").strip()
        if not pid:
            return
        current = self.controller.active_session_id
        drop_current = False
        if current:
            session = self._store.get_session(current)
            if session is not None and session.project_id == pid:
                drop_current = True
        if drop_current:
            self.controller.detach_session(persist=False)
        self._store.remove_project(pid)
        next_id = self._store.latest_session_id()
        if next_id:
            self.controller.bind_session(next_id)
            self.left_panel.refresh_tree(select_session_id=next_id)
            self._sync_mode_for_messages(bool(self.controller.messages()))
            self._sync_project_chip()
        else:
            self.left_panel.clear_session_selection()
            self.left_panel.refresh_tree()
            self.transcript.clear()
            self.composer.set_active_skill(None)
            self.composer.set_project_context(None)
            self.controller.begin_draft()
            self._enter_welcome_mode()
            self._sync_project_chip()

    def _on_draft_started(self) -> None:
        self.left_panel.clear_session_selection()
        self.composer.set_project_context(
            self.controller.pending_project_id,
            self.controller.pending_project_name,
        )
        self.composer.set_context_bar_visible(True)
        self._restore_composer_draft(self._DRAFT_KEY)

    def _on_left_session_selected(self, session_id: str) -> None:
        self._save_composer_draft()
        if not self.controller.bind_session(session_id):
            return
        self._restore_composer_draft(session_id)
        self._sync_mode_for_messages(bool(self.controller.messages()))
        self._sync_project_chip()

    def _on_session_changed(self, session_id: str) -> None:
        sid = str(session_id or "").strip()
        if not sid:
            self.left_panel.clear_session_selection()
            self._sync_project_chip()
            return
        self.left_panel.select_session(sid, emit=False)
        self._sync_project_chip()

    def _on_busy_sessions_changed(self, session_ids) -> None:
        try:
            ids = set(session_ids or [])
        except TypeError:
            ids = set()
        self.left_panel.set_busy_sessions(ids)

    def _on_session_meta_changed(self, session_id: str) -> None:
        sid = session_id or self.controller.active_session_id
        if not sid:
            return
        session = self._store.get_session(sid)
        if session is None:
            self.left_panel.refresh_tree(select_session_id=sid)
            return
        # 优先定点更新标题/时间；找不到行再整树刷新
        updated = self.left_panel.update_session_row(
            sid, title=session.title, updated_at=session.updated_at
        )
        if not updated:
            self.left_panel.refresh_tree(select_session_id=sid)

    def _on_skill_chosen(self, skill_id) -> None:
        self.composer.set_active_skill(skill_id)
        if self.controller.active_session_id:
            self.controller.persist_active()

    def _on_session_delete(self, session_id: str) -> None:
        sid = str(session_id or "").strip()
        if not sid:
            return
        was_current = sid == self.controller.active_session_id
        if was_current:
            self.controller.detach_session(persist=False)
        next_id = self.left_panel.delete_session_and_reselect(sid)
        if next_id:
            self.controller.bind_session(next_id)
            self._sync_mode_for_messages(bool(self.controller.messages()))
            self._sync_project_chip()
        else:
            self.transcript.clear()
            self.composer.set_active_skill(None)
            self.composer.set_project_context(None)
            self.controller.begin_draft()
            self._enter_welcome_mode()
            self._sync_project_chip()

    def _sync_project_chip(self) -> None:
        pid = self.controller.pending_project_id
        pname = self.controller.pending_project_name
        if self.controller.active_session_id:
            session = self._store.get_session(self.controller.active_session_id)
            if session is not None:
                pid = session.project_id
                project = self._store.get_project(pid)
                pname = project.name if project else pid
        self.composer.set_project_context(pid, pname)
        path = self.controller.pending_project_path
        if not path and pid:
            project = self._store.get_project(pid)
            if project is not None:
                path = project.path
        self.composer.set_project_path(path)
        # 仅新建项目（草稿、无会话）时展示文件夹选择区
        self.composer.set_context_bar_visible(self.controller.is_draft)
        self._sync_tools_project_path()

    def _on_project_required(self) -> None:
        self._open_project_picker()

    def _on_composer_plan_mode(self, enabled: bool) -> None:
        if bool(enabled):
            self.controller.set_agent_mode("plan")
        elif self.controller.agent_mode == "plan":
            self.controller.set_agent_mode("agent")

    def _wire_plan_panel_signals(self) -> None:
        panel = self.tools_panel.plan_panel()
        if panel is None:
            return
        # 避免重复连接：用属性标记
        if getattr(panel, "_tm_plan_wired", False):
            return
        panel.execute_requested.connect(self._on_plan_execute)
        panel.replan_requested.connect(self._on_plan_replan)
        panel.plan_edited.connect(self._on_plan_edited)
        panel._tm_plan_wired = True

    def _show_plan_choice_card(self, plan) -> None:
        card = self.plan_choice_card
        card.set_plan(plan)
        card.apply_theme()
        card.show()
        card.raise_()
        card.setFocus()
        self._enter_conversation_mode()
        self._sync_content_widths()
        self._position_plan_choice_card()

    def _show_ask_choice_card(self, ask) -> None:
        card = self.plan_choice_card
        card.set_ask(ask)
        card.apply_theme()
        card.show()
        card.raise_()
        card.setFocus()
        self._enter_conversation_mode()
        self._sync_content_widths()
        self._position_plan_choice_card()

    def _hide_plan_choice_card(self) -> None:
        card = getattr(self, "plan_choice_card", None)
        if card is not None:
            card.hide()

    def _on_plan_phase_changed(self, phase: str) -> None:
        value = str(phase or "idle")
        if value == "executing":
            plan = self.controller.plan
            has_todos = bool(
                plan and (plan.get("todos") if isinstance(plan, dict) else None)
            )
            if has_todos:
                from components.test_mgmt.test_mgmt_plan_panel import plan_progress_summary

                summary = plan_progress_summary(plan)
                prog = summary.replace(" 完成", "").strip()
                self.composer.set_plan_progress(prog or "0/0")
            else:
                self.composer.set_plan_progress(None)
        elif value not in {"executing", "awaiting_choice"}:
            self.composer.set_plan_progress(None)

    def _on_plan_updated(self, plan) -> None:
        phase = self.controller.plan_phase
        has_todos = bool(plan and (plan.get("todos") if isinstance(plan, dict) else None))
        if has_todos and phase == "executing":
            from components.test_mgmt.test_mgmt_plan_panel import plan_progress_summary

            summary = plan_progress_summary(plan)
            prog = summary.replace(" 完成", "").strip()
            self.composer.set_plan_progress(prog or None)
        elif phase != "executing":
            self.composer.set_plan_progress(None)
        if has_todos and phase == "ready":
            self._show_plan_choice_card(plan)
        elif phase == "awaiting_choice":
            ask = self.controller.pending_ask
            if ask and ask.get("options"):
                self._show_ask_choice_card(ask)
            else:
                self._hide_plan_choice_card()
        else:
            self._hide_plan_choice_card()
        # 右侧计划页签仅被动同步
        self._wire_plan_panel_signals()
        panel = self.tools_panel.plan_panel()
        if panel is not None:
            panel.set_execution_mode(phase == "executing")
            panel.set_plan(plan)

    def _on_user_choice_requested(self, ask) -> None:
        if ask and isinstance(ask, dict) and ask.get("options"):
            self._show_ask_choice_card(ask)

    def _on_choice_execute(self, plan, supplement: str) -> None:
        self.controller.set_plan(plan)
        self._hide_plan_choice_card()
        self._enter_conversation_mode()
        self.controller.execute_plan(supplement or None)
        self.left_panel.refresh_tree(
            select_session_id=self.controller.active_session_id
        )

    def _on_choice_confirmed(self, selection, supplement: str) -> None:
        self._hide_plan_choice_card()
        self._enter_conversation_mode()
        self.controller.resume_after_choice(selection, supplement or None)
        self.left_panel.refresh_tree(
            select_session_id=self.controller.active_session_id
        )

    def _on_choice_dismiss(self) -> None:
        card = self.plan_choice_card
        is_ask = getattr(card, "_mode", "plan") == "ask"
        if is_ask:
            # Ask：跳过本次追问，保留计划与 executing 阶段
            self._hide_plan_choice_card()
            self.controller.dismiss_choice()
            return
        # Plan：放弃前确认
        try:
            from components.confirm_dialog import ConfirmDialog

            if not ConfirmDialog.show_confirm(
                self.window(),
                title="放弃计划",
                message="确定放弃当前计划吗？未执行的步骤将被清除。",
            ):
                return
        except Exception:
            pass
        self._hide_plan_choice_card()
        self.controller.clear_plan()
        self.composer.set_plan_mode(False)

    def _on_plan_execute(self) -> None:
        panel = self.tools_panel.plan_panel()
        if panel is not None:
            self.controller.set_plan(panel.plan())
        self._hide_plan_choice_card()
        self._enter_conversation_mode()
        self.controller.execute_plan()
        self.left_panel.refresh_tree(
            select_session_id=self.controller.active_session_id
        )

    def _on_plan_replan(self) -> None:
        self._hide_plan_choice_card()
        self.controller.request_replan()
        self.composer.set_plan_mode(True)

    def _on_plan_edited(self, plan) -> None:
        self.controller.set_plan(plan)

    def _open_project_picker(self) -> None:
        """调用系统文件夹选择器选择项目目录。"""
        start = os.path.expanduser("~")
        path_hint = self.controller.pending_project_path
        if not path_hint and self.controller.pending_project_id:
            project = self._store.get_project(self.controller.pending_project_id)
            if project is not None and project.path and os.path.isdir(project.path):
                path_hint = project.path
        if path_hint and os.path.isdir(path_hint):
            start = path_hint

        chosen = QFileDialog.getExistingDirectory(
            self.window(),
            "选择项目文件夹",
            start,
            QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks,
        )
        if not chosen:
            return
        folder = Path(chosen).resolve()
        if not folder.is_dir():
            return
        name = folder.name or str(folder)
        pid = SessionStore.make_project_id(str(folder))
        self._apply_project(pid, name, path=str(folder))

    def _apply_project(
        self,
        project_id: str,
        project_name: str,
        *,
        path: str | None = None,
    ) -> None:
        # 草稿态只记录选择；对话开始时 create_session 再写入项目树
        self.controller.set_pending_project(project_id, project_name, path=path)
        self.composer.set_project_context(project_id, project_name)
        self.composer.set_project_path(path)
        if path:
            chip = getattr(self.composer, "_ctx_project", None)
            if chip is not None:
                chip.setToolTip(f"项目路径：{path}")
        self._sync_tools_project_path()
    def _on_composer_submit(self, text: str, paths=None) -> None:
        # 草稿且未选项目：先弹出选择，不发送
        if not self.controller.active_session_id and not self.controller.pending_project_id:
            self._open_project_picker()
            return
        # 在 ensure_session 前清掉当前键（含 __draft__）
        self._clear_active_composer_draft()
        created_id = self.controller.ensure_active_session()
        if not created_id and not self.controller.active_session_id:
            return
        self.left_panel.refresh_tree(
            select_session_id=self.controller.active_session_id
        )
        self._enter_conversation_mode()
        self.controller.submit(text, paths or [])
        self._sync_project_chip()

    def _on_stop_requested(self) -> None:
        self.controller.stop()

    def _on_stop_and_submit_requested(self, text: str, paths=None) -> None:
        if not self.controller.active_session_id and not self.controller.pending_project_id:
            self._open_project_picker()
            return
        self._clear_active_composer_draft()
        created_id = self.controller.ensure_active_session()
        if not created_id and not self.controller.active_session_id:
            return
        self.left_panel.refresh_tree(
            select_session_id=self.controller.active_session_id
        )
        self._enter_conversation_mode()
        self.controller.stop_and_submit(text, paths or [])
        self._sync_project_chip()

    def on_shown(self) -> None:
        mw = getattr(self, "_main_window", None)
        if mw is not None:
            try:
                from utils.theme_applier import catch_up_stale_theme

                catch_up_stale_theme(mw)
            except Exception:
                pass
        self.left_panel.refresh_tree(
            select_session_id=self.controller.active_session_id
        )
        self._sync_tools_project_path()
        self._ensure_left_pane_visible()
        self._sync_content_widths()
        self._sync_window_controls_panel_btn()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._ensure_left_pane_visible()
        self._sync_content_widths()
        # 延迟预热 Chromium，避免首次 Agent 开浏览器时整窗闪白
        if not getattr(self, "_webengine_warm_scheduled", False):
            self._webengine_warm_scheduled = True
            QTimer.singleShot(400, self._warm_webengine_idle)

    def _warm_webengine_idle(self) -> None:
        panel = getattr(self, "tools_panel", None)
        if panel is not None:
            try:
                panel.warm_webengine()
            except Exception:
                pass

    def apply_theme(self) -> None:
        from components.common.app_page_chrome import apply_workspace_page_chrome_theme
        from components.alm.http.alm_surface_styles import workspace_body_style

        sm = global_style_manager
        self.left.setStyleSheet(sm.get_style("window", "left_container"))
        self.right.setStyleSheet(sm.get_style("window", "right_container"))
        if getattr(self, "tools", None) is not None:
            self._apply_tools_container_style()
        self.splitter.setStyleSheet(main_splitter_stylesheet())
        content = getattr(self, "content_splitter", None)
        if content is not None:
            content.setStyleSheet(self._content_splitter_stylesheet())
            content.setHandleWidth(1 if self._tools_expanded else 0)
        hover = getattr(self, "_hover_filter", None)
        if hover is not None and hasattr(hover, "refresh_theme"):
            hover.refresh_theme()
        apply_workspace_page_chrome_theme(self.right)
        # 对话列单层页底：chat/body 同色，transcript 透明透出
        self.body.setStyleSheet(workspace_body_style())
        chat = getattr(self, "chat", None)
        if chat is not None:
            chat.setStyleSheet(workspace_body_style())
        left_panel = getattr(self, "left_panel", None)
        if left_panel is not None:
            left_panel.apply_theme()
        tools_panel = getattr(self, "tools_panel", None)
        if tools_panel is not None:
            tools_panel.apply_theme()
        composer = getattr(self, "composer", None)
        if composer is not None:
            composer.apply_theme()
        card = getattr(self, "plan_choice_card", None)
        if card is not None:
            card.apply_theme()
        transcript = getattr(self, "transcript", None)
        if transcript is not None:
            transcript.apply_theme()
        self._apply_status_strip_theme()
        self._refresh_status_strip()
        self._sync_content_widths()

    def cleanup(self) -> None:
        tools_panel = getattr(self, "tools_panel", None)
        if tools_panel is not None:
            try:
                while getattr(tools_panel, "tabs", None):
                    tools_panel._close_tab(0)
            except Exception:
                pass
        controller = getattr(self, "controller", None)
        if controller is not None:
            controller.cleanup()
