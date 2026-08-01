"""测试管理终端页签：展示 shell 工具输出。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from utils import design_tokens as tokens
from utils.theme_palette import is_app_dark, text_muted, text_primary


class TestMgmtTerminalPanel(QWidget):
    """只读终端输出区 + 清空 / Stop。"""

    stop_requested = pyqtSignal()
    CHUNK_FLUSH_MS = 80

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtTerminalPanel")
        self._running = False
        self._live_started = False
        self._pending_out = ""
        self._pending_err = ""
        self._chunk_timer = QTimer(self)
        self._chunk_timer.setSingleShot(True)
        self._chunk_timer.setInterval(self.CHUNK_FLUSH_MS)
        self._chunk_timer.timeout.connect(self._flush_pending_chunks)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addStretch(1)
        self._stop_btn = QPushButton("Stop", self)
        self._stop_btn.setObjectName("TestMgmtTerminalStop")
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._stop_btn.setEnabled(False)
        self._stop_btn.setToolTip("停止正在运行的 shell 命令")
        self._stop_btn.clicked.connect(self._on_stop)
        bar.addWidget(self._stop_btn)
        self._clear_btn = QPushButton("清空", self)
        self._clear_btn.setObjectName("TestMgmtTerminalClear")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._clear_btn.clicked.connect(self.clear)
        bar.addWidget(self._clear_btn)
        layout.addLayout(bar)

        self._output = QPlainTextEdit(self)
        self._output.setObjectName("TestMgmtTerminalOutput")
        self._output.setReadOnly(True)
        self._output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._output.setPlaceholderText("shell 工具输出将显示在这里…")
        layout.addWidget(self._output, 1)

        self.apply_theme()

    def _on_stop(self) -> None:
        self.stop_requested.emit()
        try:
            from components.test_mgmt.test_mgmt_agent_tools import request_shell_kill

            request_shell_kill()
        except Exception:
            pass

    def set_running(self, running: bool) -> None:
        self._running = bool(running)
        self._stop_btn.setEnabled(self._running)

    def clear(self) -> None:
        self._chunk_timer.stop()
        self._pending_out = ""
        self._pending_err = ""
        self._output.clear()
        self._live_started = False

    def begin_shell_command(self, command: str) -> None:
        """开始一次 shell：写入提示符，进入运行态。"""
        self._flush_pending_chunks()
        cmd = str(command or "").strip() or "(空命令)"
        if self._output.toPlainText().strip():
            self._output.appendPlainText("")
        self._output.appendPlainText(f"$ {cmd}")
        self._live_started = True
        self.set_running(True)
        self._scroll_end()

    def append_live_chunk(self, stdout: str = "", stderr: str = "") -> None:
        """增量追加 stdout/stderr（80ms 合并，避免刷屏卡 UI）。"""
        out = str(stdout or "")
        err = str(stderr or "")
        if not out and not err:
            return
        self._pending_out += out
        self._pending_err += err
        if not self._chunk_timer.isActive():
            self._chunk_timer.start()

    def _flush_pending_chunks(self) -> None:
        out = self._pending_out
        err = self._pending_err
        self._pending_out = ""
        self._pending_err = ""
        if not out and not err:
            return
        if out:
            cursor = self._output.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self._output.setTextCursor(cursor)
            self._output.insertPlainText(out)
        if err:
            cursor = self._output.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self._output.setTextCursor(cursor)
            self._output.insertPlainText(err)
        self._scroll_end()

    def end_shell_command(self, exit_code: int | None) -> None:
        self._flush_pending_chunks()
        code = int(exit_code) if exit_code is not None else -1
        self._output.appendPlainText(f"[exit {code}]")
        self.set_running(False)
        self._live_started = False
        self._scroll_end()

    def append_shell_output(
        self,
        command: str,
        stdout: str,
        stderr: str,
        exit_code: int,
    ) -> None:
        """追加一次完整 shell 执行记录（兼容非流式）。"""
        self._flush_pending_chunks()
        if self._live_started:
            # 已 begin 过：只补尾部与 exit
            out = str(stdout or "")
            err = str(stderr or "")
            # 若实时已刷过，避免整块重复；仍保证 stderr 标记与 exit
            if err.strip() and "[stderr]" not in self._output.toPlainText()[-2000:]:
                self._output.appendPlainText(f"[stderr]\n{err.rstrip()}")
            self.end_shell_command(exit_code)
            return

        cmd = str(command or "").strip() or "(空命令)"
        out = str(stdout or "")
        err = str(stderr or "")
        code = int(exit_code) if exit_code is not None else -1

        parts: list[str] = []
        if self._output.toPlainText().strip():
            parts.append("")
        parts.append(f"$ {cmd}")
        if out.strip():
            parts.append(out.rstrip())
        if err.strip():
            parts.append(f"[stderr]\n{err.rstrip()}")
        parts.append(f"[exit {code}]")
        self._output.appendPlainText("\n".join(parts))
        self.set_running(False)
        self._scroll_end()

    def _scroll_end(self) -> None:
        cursor = self._output.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self._output.setTextCursor(cursor)

    def apply_theme(self) -> None:
        dark = is_app_dark()
        fg = text_primary()
        muted = text_muted()
        bg = tokens.color("surface-publish", dark=dark)
        border = tokens.color("border-subtle", dark=dark)
        hover = tokens.state_layer_hover(dark=dark)
        danger = "#c44"
        try:
            danger = tokens.color("status-error", dark=dark)
        except Exception:
            try:
                danger = tokens.color("accent-danger", dark=dark)
            except Exception:
                danger = "#c44"
        mono = tokens.font_stack("mono")

        self.setStyleSheet(
            f"""
            QWidget#TestMgmtTerminalPanel {{
                background: {bg};
            }}
            QPlainTextEdit#TestMgmtTerminalOutput {{
                background: {tokens.color("surface-elevated", dark=dark)};
                color: {fg};
                border: 1px solid {border};
                border-radius: {tokens.radius("md")}px;
                padding: 8px;
                font-family: {mono};
                font-size: 12px;
            }}
            QPushButton#TestMgmtTerminalClear,
            QPushButton#TestMgmtTerminalStop {{
                background: transparent;
                color: {muted};
                border: 1px solid {border};
                border-radius: {tokens.radius("sm")}px;
                padding: 4px 12px;
                font-size: 12px;
            }}
            QPushButton#TestMgmtTerminalClear:hover,
            QPushButton#TestMgmtTerminalStop:hover {{
                background: {hover};
                color: {fg};
            }}
            QPushButton#TestMgmtTerminalStop:enabled {{
                color: {danger};
            }}
            """
        )
        font = QFont()
        font.setFamilies([mono.split(",")[0].strip().strip('"')])
        font.setPointSize(9)
        self._output.setFont(font)
