"""测试管理右侧：TRAE Work 风格的对话输入框（含 agent 风附件）。"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PyQt6.QtCore import QPoint, QPointF, QSize, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QImageReader,
    QInputMethodEvent,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from components.ai.conversation_history import (
    MAX_CHAT_MESSAGES,
    estimate_agent_context_usage,
)
from components.common.close_x_button import CloseXButton, close_x_centering_qss
from components.test_mgmt.test_mgmt_context_at import (
    ContextAtPopup,
    find_active_at_token,
    list_project_entries,
)
from components.test_mgmt.test_mgmt_skill_slash import (
    SkillInlineChip,
    SkillSlashPopup,
    find_active_slash_token,
)
from utils import design_tokens as tokens
from utils.theme_palette import is_app_dark, text_muted, text_primary

AttachmentKind = Literal["image", "pdf", "word", "excel", "file"]
AgentMode = Literal["agent", "ask", "plan"]

_MODE_LABELS: dict[str, str] = {
    "agent": "Agent",
    "ask": "Ask",
    "plan": "Plan",
}

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
_PDF_EXTS = {".pdf"}
_WORD_EXTS = {".doc", ".docx"}
_EXCEL_EXTS = {".xls", ".xlsx"}
_ALLOWED_EXTS = _IMAGE_EXTS | _PDF_EXTS | _WORD_EXTS | _EXCEL_EXTS

_ATTACH_FILTER = (
    "附件 (*.png *.jpg *.jpeg *.gif *.webp *.bmp *.pdf *.doc *.docx *.xls *.xlsx);;"
    "图片 (*.png *.jpg *.jpeg *.gif *.webp *.bmp);;"
    "PDF (*.pdf);;"
    "Word (*.doc *.docx);;"
    "Excel (*.xls *.xlsx)"
)


@dataclass(frozen=True)
class ComposerAttachment:
    path: str
    kind: AttachmentKind
    name: str

    @classmethod
    def from_path(cls, path: str) -> "ComposerAttachment | None":
        p = Path(path)
        if not p.is_file():
            return None
        ext = p.suffix.lower()
        if ext not in _ALLOWED_EXTS:
            return None
        if ext in _IMAGE_EXTS:
            kind: AttachmentKind = "image"
        elif ext in _PDF_EXTS:
            kind = "pdf"
        elif ext in _WORD_EXTS:
            kind = "word"
        elif ext in _EXCEL_EXTS:
            kind = "excel"
        else:
            kind = "file"
        return cls(path=str(p.resolve()), kind=kind, name=p.name)


class _CircularSendButton(QPushButton):
    """圆形主色发送按钮（↑）；busy 时显示停止方块。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(36, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("发送")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._busy = False

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        primary = QColor(tokens.color("primary"))
        hover = QColor(tokens.color("primary-hover"))
        fill = hover if self.underMouse() and self.isEnabled() else primary
        if not self.isEnabled() and not self._busy:
            fill = QColor(tokens.color("muted"))
            fill.setAlpha(120)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))

        icon = QColor(tokens.color("on-primary"))
        if self._busy:
            painter.setBrush(icon)
            side = 10
            cx, cy = self.width() / 2, self.height() / 2
            painter.drawRoundedRect(int(cx - side / 2), int(cy - side / 2), side, side, 2, 2)
        else:
            painter.setPen(
                QPen(icon, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            )
            cx, cy = self.width() / 2, self.height() / 2
            path = QPainterPath()
            path.moveTo(cx, cy + 6)
            path.lineTo(cx, cy - 6)
            path.moveTo(cx - 5, cy - 1)
            path.lineTo(cx, cy - 6)
            path.lineTo(cx + 5, cy - 1)
            painter.drawPath(path)
        painter.end()


class _CircularPlusButton(QPushButton):
    """圆形描边加号（Cursor 风格细线圆 + 小十字）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(22, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("添加附件 / 选择技能")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFlat(True)

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        enabled = self.isEnabled()
        hovered = self.underMouse() and enabled

        # 默认浅灰细线；悬停略提亮（贴近参考图）
        stroke = QColor(text_muted() if enabled else text_muted())
        if not enabled:
            stroke.setAlpha(90)
        elif hovered:
            stroke = QColor(text_primary())
            stroke.setAlpha(200)
        else:
            stroke.setAlpha(160)

        ring = self.rect().adjusted(1, 1, -1, -1)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(stroke, 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
        )
        painter.drawEllipse(ring)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        arm = 4.0
        painter.setPen(
            QPen(stroke, 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
        )
        painter.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
        painter.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))
        painter.end()


class _ToolIconButton(QToolButton):
    """工具栏轻量图标按钮。"""

    def __init__(self, glyph: str, tooltip: str, parent=None):
        super().__init__(parent)
        self.setText(glyph)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(28, 28)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAutoRaise(True)


class _ContextUsageButton(QAbstractButton):
    """Cursor 风格上下文占用圆环（只读展示）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(28, 28)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self._ratio = 0.0
        self._used = 0
        self._limit = 1
        self._turns = 0
        self._max_turns = MAX_CHAT_MESSAGES
        self.set_usage(0.0, used=0, limit=1, turns=0, max_turns=MAX_CHAT_MESSAGES)

    def set_usage(
        self,
        ratio: float,
        *,
        used: int,
        limit: int,
        turns: int,
        max_turns: int,
        breakdown: dict | None = None,
    ) -> None:
        self._ratio = max(0.0, min(1.0, float(ratio)))
        self._used = max(0, int(used))
        self._limit = max(1, int(limit))
        self._turns = max(0, int(turns))
        self._max_turns = max(1, int(max_turns))
        pct = int(round(self._ratio * 100))
        tip = f"上下文约 {pct}% · 对话窗口 {self._turns}/{self._max_turns}"
        if self._turns >= self._max_turns:
            tip += "\n更早轮次将被裁剪"
        tip += f"\n约 {self._used:,} / {self._limit:,} 字符"
        parts = breakdown if isinstance(breakdown, dict) else {}
        labels = [
            ("history_chars", "历史"),
            ("draft_chars", "草稿"),
            ("system_extra_chars", "系统/规则"),
            ("skill_chars", "Skill"),
            ("prefetch_chars", "预读"),
            ("attachment_chars", "附件"),
            ("context_file_chars", "@上下文"),
            ("tool_result_chars", "工具结果"),
        ]
        detail_lines = []
        for key, label in labels:
            val = int(parts.get(key) or 0)
            if val > 0:
                detail_lines.append(f"{label} {val:,}")
        if detail_lines:
            tip += "\n" + " · ".join(detail_lines)
        self.setToolTip(tip)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        dark = is_app_dark()
        track = QColor(tokens.color("muted", dark=dark))
        track.setAlpha(90)
        if self._ratio >= 0.9:
            fill = QColor(tokens.color("status-danger", dark=dark))
        elif self._ratio >= 0.7:
            fill = QColor(tokens.color("status-warning", dark=dark))
        else:
            fill = QColor(tokens.color("primary", dark=dark))

        pen_w = 2.6
        rect = self.rect().adjusted(4, 4, -4, -4)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(track, pen_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawEllipse(rect)
        if self._ratio > 0.001:
            painter.setPen(QPen(fill, pen_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            # Qt: 0°=3点钟，逆时针；从 12 点开始顺时针填
            span = int(-self._ratio * 360 * 16)
            painter.drawArc(rect, 90 * 16, span)
        painter.end()


def _local_paths_from_mime(mime) -> list[str]:
    if mime is None or not mime.hasUrls():
        return []
    out: list[str] = []
    for url in mime.urls():
        if isinstance(url, QUrl) and url.isLocalFile():
            path = url.toLocalFile()
            if Path(path).suffix.lower() in _ALLOWED_EXTS:
                out.append(path)
    return out


def _mime_has_local_files(mime) -> bool:
    if mime is None or not mime.hasUrls():
        return False
    return any(url.isLocalFile() for url in mime.urls())


def _temp_path_from_mime_image(mime) -> str | None:
    """将剪贴板中的位图保存为临时 PNG，供附件预览。"""
    if mime is None or not mime.hasImage():
        return None
    data = mime.imageData()
    image: QImage | None = None
    if isinstance(data, QImage) and not data.isNull():
        image = data
    elif isinstance(data, QPixmap) and not data.isNull():
        image = data.toImage()
    if image is None or image.isNull():
        return None
    try:
        fd, path = tempfile.mkstemp(prefix="xtools_paste_", suffix=".png")
        os.close(fd)
        if not image.save(path, "PNG"):
            try:
                os.remove(path)
            except OSError:
                pass
            return None
        return path
    except OSError:
        return None


def _attachment_paths_from_mime(mime) -> list[str]:
    """拖放/粘贴统一入口：本地文件路径优先，否则尝试剪贴板图片。"""
    paths = _local_paths_from_mime(mime)
    if paths:
        return paths
    img = _temp_path_from_mime_image(mime)
    return [img] if img else []


class _PlanInlineChip(QFrame):
    """嵌入输入框内的 Plan 模式胶囊。"""

    clear_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TestMgmtPlanInInputChip")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 2, 2)
        layout.setSpacing(4)
        self._icon = QLabel("🧭", self)
        self._name = QLabel("Plan", self)
        self._name.setObjectName("TestMgmtPlanInInputName")
        self._close = QToolButton(self)
        self._close.setObjectName("TestMgmtPlanInInputClose")
        self._close.setText("×")
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close.setToolTip("关闭 Plan 模式")
        self._close.clicked.connect(self.clear_requested.emit)
        layout.addWidget(self._icon)
        layout.addWidget(self._name)
        layout.addWidget(self._close)
        self.setFixedHeight(26)
        self.hide()
        self._active = False

    def set_active(self, active: bool) -> None:
        # 输入框内不再展示 Plan 标签；模式由工具栏 Mode 按钮表达
        self._active = bool(active)
        self.hide()

    def set_progress_label(self, text: str | None) -> None:
        """进度改由工具栏 Mode 按钮展示；芯片始终隐藏。"""
        del text
        self.hide()

    def is_active(self) -> bool:
        return bool(self._active)


class _ContextPathChip(QFrame):
    """@ 选中的项目文件/文件夹上下文芯片。"""

    removed = pyqtSignal(str)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = str(path or "")
        self.setObjectName("TestMgmtContextChip")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 2, 3)
        layout.setSpacing(4)
        p = Path(self.path)
        if p.is_dir():
            name = (p.name or self.path) + "/"
        else:
            name = p.name or self.path
        self._label = QLabel(name, self)
        self._label.setObjectName("TestMgmtContextChipName")
        self._label.setToolTip(self.path)
        close = QToolButton(self)
        close.setText("×")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.setToolTip("移除")
        close.clicked.connect(lambda: self.removed.emit(self.path))
        layout.addWidget(self._label)
        layout.addWidget(close)
        self.setFixedHeight(26)


class _ComposerInput(QPlainTextEdit):
    """输入框：拖入/粘贴本地文件时转为附件预览，不插入 file:/// 文本。"""

    files_dropped = pyqtSignal(list)
    submit_requested = pyqtSignal()
    slash_query_changed = pyqtSignal()  # 文本/光标变化后检测 /
    skill_clear_requested = pyqtSignal()
    plan_clear_requested = pyqtSignal()
    attachment_pop_requested = pyqtSignal()  # 光标在开头时 Backspace 删末个附件
    at_context_requested = pyqtSignal()

    CHIP_GAP = 8
    CHIP_PAD_Y = 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        self._slash_key_handler = None
        self._plan_chip = _PlanInlineChip(self)
        self._plan_chip.clear_requested.connect(self.plan_clear_requested.emit)
        self._skill_chip = SkillInlineChip(self)
        self._skill_chip.clear_requested.connect(self.skill_clear_requested.emit)
        self._placeholder_text = ""
        self._ime_composing = False
        self.textChanged.connect(self.slash_query_changed.emit)
        self.cursorPositionChanged.connect(self.slash_query_changed.emit)

    def setPlaceholderText(self, text: str) -> None:  # noqa: N802
        self._placeholder_text = str(text or "")
        # 组字期间正文仍为空，Qt 会继续画 placeholder；强制清空避免与预编辑叠字
        if self._ime_composing:
            super().setPlaceholderText("")
        else:
            super().setPlaceholderText(self._placeholder_text)

    def placeholderText(self) -> str:  # noqa: N802
        return self._placeholder_text

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:  # noqa: N802
        was_composing = self._ime_composing
        super().inputMethodEvent(event)
        self._ime_composing = bool(event.preeditString())
        if self._ime_composing and not was_composing:
            super().setPlaceholderText("")
        elif was_composing and not self._ime_composing:
            # 恢复占位文案；有正文时 Qt 不会绘制，清空后仍可正常显示
            super().setPlaceholderText(self._placeholder_text)

    def set_slash_key_handler(self, handler) -> None:
        self._slash_key_handler = handler

    def set_inline_skill(self, skill_id: str | None) -> None:
        self._skill_chip.set_skill(skill_id)
        self._relayout_skill_chip()

    def set_inline_plan(self, active: bool) -> None:
        self._plan_chip.set_active(bool(active))
        self._relayout_skill_chip()

    def _relayout_skill_chip(self) -> None:
        plan = self._plan_chip
        skill = self._skill_chip
        plan_vis = plan.is_active()
        skill_vis = skill.is_active()
        if not plan_vis and not skill_vis:
            plan.hide()
            skill.hide()
            self.setViewportMargins(0, 0, 0, 0)
            return
        x = 2
        max_h = 26
        if plan_vis:
            plan.adjustSize()
            pw = max(plan.sizeHint().width(), plan.width(), 1)
            ph = max(plan.sizeHint().height(), plan.height(), 26)
            max_h = max(max_h, ph)
            vr = self.viewport().geometry()
            y = vr.y() + self.CHIP_PAD_Y
            plan.setGeometry(x, y, pw, ph)
            plan.raise_()
            plan.show()
            x += pw + self.CHIP_GAP
        else:
            plan.hide()
        if skill_vis:
            skill.adjustSize()
            sw = max(skill.sizeHint().width(), skill.width(), 1)
            sh = max(skill.sizeHint().height(), skill.height(), 26)
            max_h = max(max_h, sh)
            vr = self.viewport().geometry()
            y = vr.y() + self.CHIP_PAD_Y
            skill.setGeometry(x, y, sw, sh)
            skill.raise_()
            skill.show()
            x += sw + self.CHIP_GAP
        else:
            skill.hide()
        self.setViewportMargins(x, 0, 0, 0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout_skill_chip()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._relayout_skill_chip()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if self._slash_key_handler is not None and self._slash_key_handler(event):
            event.accept()
            return
        key = event.key()
        mods = event.modifiers()
        # Ctrl+V / Shift+Insert：优先粘贴为附件（文件或截图）
        is_paste = (
            (key == Qt.Key.Key_V and mods & Qt.KeyboardModifier.ControlModifier)
            or (key == Qt.Key.Key_Insert and mods & Qt.KeyboardModifier.ShiftModifier)
        )
        if is_paste:
            clipboard = QApplication.clipboard()
            mime = clipboard.mimeData() if clipboard is not None else None
            paths = _attachment_paths_from_mime(mime)
            if paths:
                self.files_dropped.emit(paths)
                event.accept()
                return
        # 光标在开头且无选区：Backspace 依次删除技能芯片 → 计划芯片 → 附件
        if key == Qt.Key.Key_Backspace and not (
            mods
            & (
                Qt.KeyboardModifier.ControlModifier
                | Qt.KeyboardModifier.AltModifier
                | Qt.KeyboardModifier.MetaModifier
            )
        ):
            cursor = self.textCursor()
            if not cursor.hasSelection() and cursor.position() == 0:
                if self._skill_chip.is_active():
                    self.skill_clear_requested.emit()
                    event.accept()
                    return
                if self._plan_chip.is_active():
                    self.plan_clear_requested.emit()
                    event.accept()
                    return
                self.attachment_pop_requested.emit()
                event.accept()
                return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if mods & Qt.KeyboardModifier.ShiftModifier:
                super().keyPressEvent(event)
                return
            # Enter / Ctrl+Enter → 提交
            self.submit_requested.emit()
            event.accept()
            return
        # @ 插入正文，由 Composer 的 textChanged 弹出模糊选择（对齐 / skill）
        super().keyPressEvent(event)

    def canInsertFromMimeData(self, source) -> bool:  # noqa: N802
        if _attachment_paths_from_mime(source):
            return True
        if _mime_has_local_files(source):
            return False
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        paths = _attachment_paths_from_mime(source)
        if paths:
            self.files_dropped.emit(paths)
            return
        if _mime_has_local_files(source):
            return
        super().insertFromMimeData(source)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if _attachment_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            return
        if _mime_has_local_files(event.mimeData()):
            event.ignore()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if _attachment_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            return
        if _mime_has_local_files(event.mimeData()):
            event.ignore()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        paths = _attachment_paths_from_mime(event.mimeData())
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
            return
        if _mime_has_local_files(event.mimeData()):
            event.ignore()
            return
        super().dropEvent(event)


class _AttachmentChip(QFrame):
    """Agent 风格附件卡片：图片缩略图 / 文档类型条 + 右上角移除。"""

    removed = pyqtSignal(str)

    THUMB = 64

    def __init__(self, attachment: ComposerAttachment, parent=None):
        super().__init__(parent)
        self.attachment = attachment
        self.setObjectName("TestMgmtAttachChip")
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setToolTip(attachment.path)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        if attachment.kind == "image":
            self.setFixedSize(self.THUMB, self.THUMB)
            self._build_image(root)
        else:
            self.setFixedHeight(self.THUMB)
            self.setMinimumWidth(148)
            self.setMaximumWidth(220)
            self._build_file(root)

        self._close = CloseXButton(self)
        self._close.setObjectName("TestMgmtAttachClose")
        self._close.setFixedSize(18, 18)
        self._close.setToolTip("移除附件")
        self._close.clicked.connect(lambda: self.removed.emit(self.attachment.path))

    def _build_image(self, root: QHBoxLayout) -> None:
        self._thumb = QLabel(self)
        self._thumb.setObjectName("TestMgmtAttachThumb")
        self._thumb.setFixedSize(self.THUMB, self.THUMB)
        self._thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._thumb.setScaledContents(False)
        pix = self._load_thumb(self.attachment.path, self.THUMB)
        if pix is not None:
            self._thumb.setPixmap(pix)
        else:
            self._thumb.setText("IMG")
        root.addWidget(self._thumb)

    def _build_file(self, root: QHBoxLayout) -> None:
        body = QHBoxLayout()
        body.setContentsMargins(10, 8, 28, 8)
        body.setSpacing(8)

        badge = QLabel(self._badge_text(), self)
        badge.setObjectName("TestMgmtAttachBadge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(36, 36)
        badge.setProperty("kind", self.attachment.kind)

        meta = QVBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(2)
        name = QLabel(self._elide(self.attachment.name, 18), self)
        name.setObjectName("TestMgmtAttachName")
        name.setToolTip(self.attachment.name)
        sub = QLabel(self._size_label(), self)
        sub.setObjectName("TestMgmtAttachMeta")
        meta.addWidget(name)
        meta.addWidget(sub)

        body.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        body.addLayout(meta, 1)
        root.addLayout(body)

    @staticmethod
    def _elide(text: str, max_chars: int) -> str:
        if len(text) <= max_chars:
            return text
        stem, ext = os.path.splitext(text)
        keep = max(4, max_chars - len(ext) - 1)
        return f"{stem[:keep]}…{ext}"

    def _badge_text(self) -> str:
        if self.attachment.kind == "pdf":
            return "PDF"
        if self.attachment.kind == "word":
            return "W"
        if self.attachment.kind == "excel":
            return "XLS"
        return "FILE"

    def _size_label(self) -> str:
        try:
            size = os.path.getsize(self.attachment.path)
        except OSError:
            return self.attachment.kind.upper()
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.1f} MB"

    @staticmethod
    def _load_thumb(path: str, side: int) -> QPixmap | None:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            return None
        pix = QPixmap.fromImage(image)
        scaled = pix.scaled(
            QSize(side, side),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = max(0, (scaled.width() - side) // 2)
        y = max(0, (scaled.height() - side) // 2)
        return scaled.copy(x, y, side, side)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._close.move(self.width() - self._close.width() - 3, 3)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._close.raise_()
        self._close.move(self.width() - self._close.width() - 3, 3)


def preferred_composer_width(available: int) -> int:
    """按可用内容宽度计算对话卡片目标宽度。"""
    min_w = 360
    max_w = 1040
    if available <= 0:
        return min_w
    if available < 560:
        gutter = 8
    elif available < 800:
        gutter = 20
    elif available < 1100:
        gutter = max(32, int(available * 0.06))
    else:
        gutter = max(48, int(available * 0.09))
    by_gutter = available - 2 * gutter
    by_ratio = int(available * 0.86)
    return max(min_w, min(max_w, by_gutter, by_ratio))


class TestMgmtComposer(QWidget):
    """居中对话卡片：多行输入 + agent 风附件 + 工具栏。"""

    submitted = pyqtSignal(str, object)  # text, list[str] paths
    attachments_changed = pyqtSignal()
    stop_requested = pyqtSignal()
    stop_and_submit_requested = pyqtSignal(str, object)  # text, paths — 停当前并立即发送
    skill_changed = pyqtSignal(object)  # skill_id or None
    project_picker_requested = pyqtSignal()
    plan_mode_changed = pyqtSignal(bool)
    model_selected = pyqtSignal(str)
    agent_mode_changed = pyqtSignal(str)

    PLACEHOLDER = "帮你整理测试用例；输入 / 调用技能，可拖入或粘贴附件。"
    PLACEHOLDER_PLAN = "描述目标，先生成可审阅计划…"
    QUICK_ACTIONS: tuple[tuple[str, str], ...] = (
        ("生成用例", "请根据需求文档生成测试用例。"),
        ("用例评审", "请评审当前测试用例的完整性与风险。"),
        ("覆盖分析", "请分析功能覆盖缺口并给出补测建议。"),
        ("生成报告", "请汇总测试结果并生成测试报告。"),
    )
    MAX_ATTACHMENTS = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TestMgmtComposerHost")
        self._applied_width = 0
        self._attachments: list[ComposerAttachment] = []
        self._chips: dict[str, _AttachmentChip] = {}
        self._busy = False
        self._welcome_visible = True
        self._actions_host: QWidget | None = None
        self._active_skill_id: str | None = None
        self._project_id: str | None = None
        self._project_name: str | None = None
        self._plan_mode = False
        self._plan_exec_progress: str | None = None
        self._agent_mode: AgentMode = "agent"
        self._project_path: str | None = None
        self._context_paths: list[str] = []
        self._context_chips: dict[str, _ContextPathChip] = {}
        self._usage_extras: dict[str, int] = {
            "system_extra_chars": 0,
            "prefetch_chars": 0,
            "attachment_chars": 0,
            "skill_chars": 0,
            "tool_result_chars": 0,
            "context_file_chars": 0,
        }
        self._skill_menu = None
        self._slash_popup: SkillSlashPopup | None = None
        self._slash_token = None
        self._at_popup: ContextAtPopup | None = None
        self._at_token = None
        self._at_entries_cache: list[tuple[str, str]] = []
        self._at_entries_root: str | None = None
        self._context_history: list[dict[str, str]] = []
        self.setMinimumWidth(360)
        self.setMaximumWidth(1040)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Maximum)
        self.setAcceptDrops(True)
        self._build_ui()
        self._input.textChanged.connect(self._refresh_context_usage_from_draft)
        self._input.textChanged.connect(self._sync_send_tooltip)
        self.attachments_changed.connect(self._sync_send_tooltip)
        self.apply_theme()
        self._sync_skill_chip()
        self._sync_project_chip()
        self._sync_plan_chip()
        self._refresh_context_usage_from_draft()

    def apply_available_width(self, available: int) -> None:
        """根据父容器可用宽度更新卡片固定宽度。"""
        target = preferred_composer_width(int(available))
        if target == self._applied_width and self.width() == target:
            return
        self._applied_width = target
        self.setFixedWidth(target)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        self._title = QLabel("测试管理", self)
        self._title.setObjectName("TestMgmtComposerTitle")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self._title)

        self._subtitle = QLabel(
            "选择项目，开始对话；输入 / 调用技能",
            self,
        )
        self._subtitle.setObjectName("TestMgmtComposerSubtitle")
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle.setWordWrap(True)
        root.addWidget(self._subtitle)

        self._card = QFrame(self)
        self._card.setObjectName("TestMgmtComposerCard")
        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(16, 14, 16, 10)
        card_layout.setSpacing(8)

        self._attach_scroll = QScrollArea(self._card)
        self._attach_scroll.setObjectName("TestMgmtAttachScroll")
        self._attach_scroll.setWidgetResizable(True)
        self._attach_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._attach_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._attach_scroll.setFixedHeight(76)
        self._attach_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._attach_scroll.hide()

        self._attach_row = QWidget(self._attach_scroll)
        self._attach_row.setObjectName("TestMgmtAttachRow")
        self._attach_layout = QHBoxLayout(self._attach_row)
        self._attach_layout.setContentsMargins(0, 2, 0, 2)
        self._attach_layout.setSpacing(8)
        self._attach_layout.addStretch(1)
        self._attach_scroll.setWidget(self._attach_row)
        card_layout.addWidget(self._attach_scroll)

        self._context_scroll = QScrollArea(self._card)
        self._context_scroll.setObjectName("TestMgmtContextScroll")
        self._context_scroll.setWidgetResizable(True)
        self._context_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._context_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._context_scroll.setFixedHeight(34)
        self._context_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._context_scroll.hide()

        self._context_row = QWidget(self._context_scroll)
        self._context_row.setObjectName("TestMgmtContextRow")
        self._context_layout = QHBoxLayout(self._context_row)
        self._context_layout.setContentsMargins(0, 0, 0, 0)
        self._context_layout.setSpacing(6)
        self._context_layout.addStretch(1)
        self._context_scroll.setWidget(self._context_row)
        card_layout.addWidget(self._context_scroll)

        self._input = _ComposerInput(self._card)
        self._input.setObjectName("TestMgmtComposerInput")
        self._input.setPlaceholderText(self.PLACEHOLDER)
        self._input.setFixedHeight(48)  # ~两行（14px 字号）
        self._input.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._input.setTabChangesFocus(True)
        self._input.files_dropped.connect(self.add_attachments)
        self._input.submit_requested.connect(self._emit_submit)
        self._input.set_slash_key_handler(self._handle_popup_key)
        self._input.slash_query_changed.connect(self._on_slash_query_changed)
        self._input.slash_query_changed.connect(self._on_at_query_changed)
        self._input.skill_clear_requested.connect(lambda: self.set_active_skill(None))
        self._input.plan_clear_requested.connect(lambda: self.set_agent_mode("agent"))
        self._input.attachment_pop_requested.connect(self._pop_last_attachment)
        card_layout.addWidget(self._input)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(4)

        self._btn_plus = _CircularPlusButton(self._card)
        self._btn_plus.clicked.connect(self._open_composer_menu)
        toolbar.addWidget(self._btn_plus)

        self._mode_btn = QToolButton(self._card)
        self._mode_btn.setObjectName("TestMgmtComposerMode")
        self._mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mode_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._mode_btn.setToolTip("切换 Agent / Ask / Plan 模式")
        self._mode_btn.clicked.connect(self._open_mode_menu)
        toolbar.addWidget(self._mode_btn)
        self._sync_mode_btn()

        self._busy_hint = QLabel("", self._card)
        self._busy_hint.setObjectName("TestMgmtComposerBusyHint")
        self._busy_hint.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._busy_hint.hide()
        toolbar.addWidget(self._busy_hint)

        toolbar.addStretch(1)

        self._context_usage = _ContextUsageButton(self._card)
        toolbar.addWidget(self._context_usage)

        self._model_btn = QToolButton(self._card)
        self._model_btn.setObjectName("TestMgmtComposerModel")
        self._model_btn.setText("GLM-5.2")
        self._model_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._model_btn.setToolTip("选择模型")
        self._model_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._model_btn.clicked.connect(self._open_model_menu)
        toolbar.addWidget(self._model_btn)

        # 语音能力尚未接线：隐藏避免空操作
        self._btn_mic = _ToolIconButton("🎤", "语音输入", self._card)
        self._btn_voice = _ToolIconButton("〰", "语音模式", self._card)
        self._btn_mic.hide()
        self._btn_voice.hide()
        toolbar.addWidget(self._btn_mic)
        toolbar.addWidget(self._btn_voice)

        self._send_btn = _CircularSendButton(self._card)
        self._send_btn.clicked.connect(self._on_send_or_stop)
        self._send_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._send_btn.customContextMenuRequested.connect(self._open_send_context_menu)
        toolbar.addWidget(self._send_btn)
        card_layout.addLayout(toolbar)

        self._context_bar = QFrame(self._card)
        self._context_bar.setObjectName("TestMgmtComposerContext")
        context_layout = QHBoxLayout(self._context_bar)
        context_layout.setContentsMargins(0, 8, 0, 2)
        context_layout.setSpacing(8)

        self._ctx_local = QToolButton(self._context_bar)
        self._ctx_local.setObjectName("TestMgmtComposerChip")
        self._ctx_local.setText("💻  本地")
        self._ctx_local.setCursor(Qt.CursorShape.ArrowCursor)
        self._ctx_local.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._ctx_local.setToolTip("工作区：本地")
        self._ctx_local.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._ctx_project = QToolButton(self._context_bar)
        self._ctx_project.setObjectName("TestMgmtComposerChip")
        self._ctx_project.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ctx_project.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._ctx_project.setToolTip("选择项目文件夹")
        self._ctx_project.clicked.connect(self.project_picker_requested.emit)

        context_layout.addWidget(self._ctx_local)
        context_layout.addWidget(self._ctx_project)
        context_layout.addStretch(1)
        card_layout.addWidget(self._context_bar)
        # 仅「新建项目」草稿态显示；已有会话中隐藏（与 agent 一致）
        self._context_bar.hide()

        root.addWidget(self._card)

        self._actions_host = QWidget(self)
        self._actions_host.setObjectName("TestMgmtQuickActionsHost")
        actions = QHBoxLayout(self._actions_host)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(10)
        actions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._quick_buttons: list[QPushButton] = []
        for label, prompt in self.QUICK_ACTIONS:
            btn = QPushButton(label, self._actions_host)
            btn.setObjectName("TestMgmtQuickAction")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(lambda _=False, p=prompt: self._fill_quick(p))
            self._quick_buttons.append(btn)
            actions.addWidget(btn)
        root.addWidget(self._actions_host)

    def active_skill_id(self) -> str | None:
        return self._active_skill_id

    def is_plan_mode(self) -> bool:
        return bool(self._plan_mode)

    def agent_mode(self) -> str:
        return str(self._agent_mode or "agent")

    def set_agent_mode(self, mode: str) -> None:
        value = str(mode or "agent").strip().lower()
        if value not in {"agent", "ask", "plan"}:
            value = "agent"
        if value == self._agent_mode:
            self._sync_plan_chip()
            self._sync_mode_btn()
            return
        if self._busy and value == "plan":
            return
        old_plan = bool(self._plan_mode)
        self._agent_mode = value  # type: ignore[assignment]
        self._plan_mode = value == "plan"
        self._sync_plan_chip()
        self._sync_mode_btn()
        self.agent_mode_changed.emit(self._agent_mode)
        if old_plan != self._plan_mode:
            self.plan_mode_changed.emit(self._plan_mode)

    def set_plan_mode(self, enabled: bool) -> None:
        if bool(enabled):
            self.set_agent_mode("plan")
            return
        if self._agent_mode == "plan":
            self.set_agent_mode("agent")

    def _sync_mode_btn(self) -> None:
        btn = getattr(self, "_mode_btn", None)
        if btn is None:
            return
        label = _MODE_LABELS.get(self._agent_mode, "Agent")
        prog = str(getattr(self, "_plan_exec_progress", None) or "").strip()
        if prog:
            btn.setText(f"Plan · {prog} ▾")
            btn.setToolTip("计划执行中")
        else:
            btn.setText(f"{label} ▾")
            tips = {
                "agent": "Agent：可读写项目、调用工具",
                "ask": "Ask：只读，禁止写文件/删除/shell",
                "plan": "Plan：先生成可审阅计划",
            }
            btn.setToolTip(tips.get(self._agent_mode, label))
        btn.setEnabled(not self._busy)

    def _open_mode_menu(self) -> None:
        from components.common.floating_menu_style import (
            floating_menu_border_css,
            floating_menu_fill_css,
            floating_menu_item_hover_css,
            floating_menu_muted_css,
            floating_menu_text_css,
            floating_menu_radius_px,
        )
        from components.common.menu_support import install_fusion_menu_style
        from utils.design_tokens import radius as token_radius

        r = floating_menu_radius_px()
        r_item = token_radius("sm")
        sheet = f"""
            QMenu {{
                background-color: {floating_menu_fill_css()};
                border: 1px solid {floating_menu_border_css()};
                border-radius: {r}px;
                padding: 6px;
                font-size: 10pt;
            }}
            QMenu::item {{
                padding: 8px 28px 8px 14px;
                color: {floating_menu_text_css()};
                border-radius: {r_item}px;
                font-size: 10pt;
            }}
            QMenu::item:selected {{
                background-color: {floating_menu_item_hover_css()};
            }}
            QMenu::item:disabled {{
                color: {floating_menu_muted_css()};
            }}
        """
        menu = QMenu(self)
        install_fusion_menu_style(menu)
        menu.setStyleSheet(sheet)
        for mode, label in _MODE_LABELS.items():
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self._agent_mode == mode)
            act.setEnabled(not self._busy)
            act.triggered.connect(lambda _checked=False, m=mode: self.set_agent_mode(m))
        anchor = self._mode_btn
        menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))

    def set_project_path(self, path: str | None) -> None:
        self._project_path = str(path or "").strip() or None

    def context_paths(self) -> list[str]:
        return list(self._context_paths)

    def add_context_path(self, path: str) -> None:
        raw = str(path or "").strip()
        if not raw:
            return
        try:
            resolved = str(Path(raw).resolve())
        except OSError:
            resolved = raw
        if resolved in self._context_paths:
            return
        self._context_paths.append(resolved)
        chip = _ContextPathChip(resolved, self._context_row)
        chip.removed.connect(self._remove_context_path)
        self._context_chips[resolved] = chip
        self._context_layout.insertWidget(self._context_layout.count() - 1, chip)
        self._sync_context_strip()
        self._refresh_context_usage_from_draft()
        self.apply_theme()

    def clear_context_paths(self) -> None:
        for path in list(self._context_chips):
            self._remove_context_path(path, emit=False)
        self._refresh_context_usage_from_draft()

    def _remove_context_path(self, path: str, *, emit: bool = True) -> None:
        self._context_paths = [p for p in self._context_paths if p != path]
        chip = self._context_chips.pop(path, None)
        if chip is not None:
            self._context_layout.removeWidget(chip)
            chip.deleteLater()
        self._sync_context_strip()
        if emit:
            self._refresh_context_usage_from_draft()

    def _sync_context_strip(self) -> None:
        self._context_scroll.setVisible(bool(self._context_paths))

    def _pick_context_file(self) -> None:
        """菜单兜底：系统文件对话框（@ 弹层无项目根时可用）。"""
        from PyQt6.QtWidgets import QFileDialog, QMenu

        start = self._project_path or os.path.expanduser("~")
        menu = QMenu(self)
        act_file = menu.addAction("文件…")
        act_dir = menu.addAction("文件夹…")
        chosen = menu.exec(self.mapToGlobal(self.rect().center()))
        if chosen is act_file:
            path, _ = QFileDialog.getOpenFileName(
                self.window(),
                "选择上下文文件",
                start,
                "All Files (*.*)",
            )
            if path:
                self.add_context_path(path)
        elif chosen is act_dir:
            path = QFileDialog.getExistingDirectory(
                self.window(),
                "选择上下文文件夹",
                start,
            )
            if path:
                self.add_context_path(path)

    def _ensure_at_popup(self) -> ContextAtPopup:
        if self._at_popup is None:
            popup = ContextAtPopup(self)
            popup.path_chosen.connect(self._on_at_path_chosen)
            popup.dismissed.connect(self._on_at_dismissed)
            self._at_popup = popup
        return self._at_popup

    def _at_entries_for_project(self) -> list[tuple[str, str]]:
        root = str(self._project_path or "").strip() or None
        if root != self._at_entries_root:
            self._at_entries_root = root
            self._at_entries_cache = list_project_entries(root) if root else []
        return self._at_entries_cache

    def _on_at_query_changed(self) -> None:
        if self._busy:
            self._hide_at_popup()
            return
        # 与 / 互斥：slash 优先
        slash_popup = self._slash_popup
        if slash_popup is not None and slash_popup.isVisible():
            self._hide_at_popup()
            return
        text = self._input.toPlainText()
        cursor = self._input.textCursor().position()
        token = find_active_at_token(text, cursor)
        self._at_token = token
        if token is None:
            self._hide_at_popup()
            return
        entries = self._at_entries_for_project()
        if not entries:
            # 无项目根时回退系统选择
            self._hide_at_popup()
            return
        popup = self._ensure_at_popup()
        popup.apply_theme()
        popup.set_entries(entries, token.query)
        self._position_at_popup()
        if not popup.isVisible():
            popup.show()
        popup.raise_()

    def _position_at_popup(self) -> None:
        popup = self._at_popup
        if popup is None:
            return
        global_tl = self._input.mapToGlobal(QPoint(0, 0))
        width = max(360, min(self._card.width() - 24, 520))
        popup.setFixedWidth(width)
        popup.adjustSize()
        x = global_tl.x()
        y = global_tl.y() - popup.height() - 6
        if y < 8:
            y = self._input.mapToGlobal(QPoint(0, self._input.height())).y() + 6
        popup.move(x, y)

    def _hide_at_popup(self) -> None:
        popup = self._at_popup
        if popup is not None and popup.isVisible():
            popup.hide()
        self._at_token = None

    def _on_at_dismissed(self) -> None:
        self._at_token = None

    def _on_at_path_chosen(self, path: str) -> None:
        token = self._at_token
        self.add_context_path(path)
        if token is not None:
            text = self._input.toPlainText()
            start, end = token.start, token.end
            if 0 <= start <= end <= len(text):
                new_text = text[:start] + text[end:]
                self._input.blockSignals(True)
                self._input.setPlainText(new_text)
                cursor = self._input.textCursor()
                cursor.setPosition(min(start, len(new_text)))
                self._input.setTextCursor(cursor)
                self._input.blockSignals(False)
        self._at_token = None
        self._input.setFocus()

    def _sync_plan_chip(self) -> None:
        """同步 Plan 占位符；输入框内不再展示 Plan 标签。"""
        inp = getattr(self, "_input", None)
        if inp is not None:
            # 始终隐藏内联芯片，仅保留占位文案切换
            inp.set_inline_plan(False)
        if self._plan_mode:
            self._input.setPlaceholderText(self.PLACEHOLDER_PLAN)
        else:
            self._input.setPlaceholderText(self.PLACEHOLDER)
        self._sync_mode_btn()

    def set_plan_progress(self, text: str | None) -> None:
        """执行期进度显示在 Mode 按钮（Plan · N/M），不在输入框显示芯片。"""
        prog = str(text or "").strip()
        self._plan_exec_progress = prog or None
        chip = getattr(self._input, "_plan_chip", None)
        if chip is not None:
            chip.set_active(False)
            chip.set_progress_label(None)
        if hasattr(self._input, "_relayout_skill_chip"):
            self._input._relayout_skill_chip()
        self._sync_mode_btn()

    def _open_model_menu(self) -> None:
        from components.ai.deepseek_config_store import (
            MODEL_KEY,
            VISION_MODEL_KEY,
            load_deepseek_config,
        )
        from components.common.floating_menu_style import (
            floating_menu_border_css,
            floating_menu_fill_css,
            floating_menu_item_hover_css,
            floating_menu_radius_px,
            floating_menu_text_css,
        )
        from components.common.menu_support import install_fusion_menu_style
        from utils.design_tokens import radius as token_radius

        config = load_deepseek_config()
        menu = QMenu(self)
        install_fusion_menu_style(menu)
        r = floating_menu_radius_px()
        r_item = token_radius("sm")
        menu.setStyleSheet(
            f"""
            QMenu {{
                background-color: {floating_menu_fill_css()};
                border: 1px solid {floating_menu_border_css()};
                border-radius: {r}px;
                padding: 6px;
                font-size: 10pt;
            }}
            QMenu::item {{
                padding: 8px 18px 8px 14px;
                color: {floating_menu_text_css()};
                border-radius: {r_item}px;
            }}
            QMenu::item:selected {{
                background-color: {floating_menu_item_hover_css()};
            }}
            """
        )
        main_model = str(config.get(MODEL_KEY, "") or "").strip()
        vision_model = str(config.get(VISION_MODEL_KEY, "") or "").strip()
        if main_model:
            act = menu.addAction(f"主模型 · {main_model}")
            act.triggered.connect(lambda _=False, m=main_model: self.model_selected.emit(m))
        if vision_model and vision_model != main_model:
            act = menu.addAction(f"视觉 · {vision_model}")
            act.triggered.connect(
                lambda _=False, m=vision_model: self.model_selected.emit(m)
            )
        if menu.isEmpty():
            empty = menu.addAction("未配置模型")
            empty.setEnabled(False)
        menu.exec(
            self._model_btn.mapToGlobal(
                QPoint(0, self._model_btn.height())
            )
        )

    def active_project_id(self) -> str | None:
        return self._project_id

    def active_project_name(self) -> str | None:
        return self._project_name

    def set_project_context(
        self,
        project_id: str | None,
        project_name: str | None = None,
    ) -> None:
        self._project_id = str(project_id or "").strip() or None
        self._project_name = str(project_name or "").strip() or None
        self._sync_project_chip()

    def set_context_bar_visible(self, visible: bool) -> None:
        """草稿/新建项目时显示工作区选择条；进入会话后隐藏。"""
        bar = getattr(self, "_context_bar", None)
        if bar is None:
            return
        bar.setVisible(bool(visible))

    def _sync_project_chip(self) -> None:
        chip = getattr(self, "_ctx_project", None)
        if chip is None:
            return
        if self._project_id and self._project_name:
            chip.setText(f"📁  {self._project_name} ▾")
            chip.setToolTip(f"项目：{self._project_name}")
            chip.setObjectName("TestMgmtComposerChip")
        elif self._project_id:
            chip.setText(f"📁  {self._project_id} ▾")
            chip.setToolTip(f"项目：{self._project_id}")
            chip.setObjectName("TestMgmtComposerChip")
        else:
            # Welcome：无项目时强化「选择项目」主 CTA
            chip.setText("📁  选择项目")
            chip.setToolTip("请先选择本地项目文件夹")
            chip.setObjectName("TestMgmtComposerProjectCta")
        style = chip.style()
        if style is not None:
            style.unpolish(chip)
            style.polish(chip)

    def consumes_escape(self) -> bool:
        """slash / @ 弹层可见时由输入框处理 Esc，全局快捷键应让路。"""
        for name in ("_slash_popup", "_at_popup"):
            popup = getattr(self, name, None)
            if popup is not None and popup.isVisible():
                return True
        return False

    def context_usage_ratio(self) -> float:
        btn = getattr(self, "_context_usage", None)
        if btn is None:
            return 0.0
        return float(getattr(btn, "_ratio", 0.0) or 0.0)

    def set_active_skill(self, skill_id: str | None) -> None:
        value = str(skill_id or "").strip() or None
        if value == self._active_skill_id:
            self._sync_skill_chip()
            self._update_skill_chars()
            return
        self._active_skill_id = value
        self._sync_skill_chip()
        self._update_skill_chars()
        self.skill_changed.emit(self._active_skill_id)

    def _update_skill_chars(self) -> None:
        """按当前 Active Skill 打包长度更新上下文圆环 skill_chars。"""
        n = 0
        sid = self._active_skill_id
        if sid:
            try:
                from components.test_mgmt.test_mgmt_skill_registry import (
                    pack_skill_context,
                )

                n = len(pack_skill_context(str(sid)) or "")
            except Exception:
                n = 0
        self._usage_extras["skill_chars"] = max(0, int(n))
        self._refresh_context_usage_from_draft()

    def _sync_skill_chip(self) -> None:
        skill_id = self._active_skill_id
        inp = getattr(self, "_input", None)
        if inp is not None:
            inp.set_inline_skill(skill_id)

    def _ensure_slash_popup(self) -> SkillSlashPopup:
        if self._slash_popup is None:
            popup = SkillSlashPopup(self)
            popup.skill_chosen.connect(self._on_slash_skill_chosen)
            popup.dismissed.connect(self._on_slash_dismissed)
            self._slash_popup = popup
        return self._slash_popup

    def _on_slash_query_changed(self) -> None:
        if self._busy:
            self._hide_slash_popup()
            return
        text = self._input.toPlainText()
        cursor = self._input.textCursor().position()
        token = find_active_slash_token(text, cursor)
        self._slash_token = token
        if token is None:
            self._hide_slash_popup()
            return
        from components.test_mgmt.test_mgmt_skill_registry import discover_skills

        popup = self._ensure_slash_popup()
        popup.apply_theme()
        popup.set_skills(discover_skills(), token.query)
        self._position_slash_popup()
        if not popup.isVisible():
            popup.show()
        popup.raise_()

    def _position_slash_popup(self) -> None:
        popup = self._slash_popup
        if popup is None:
            return
        # 锚定在输入框上方
        global_tl = self._input.mapToGlobal(QPoint(0, 0))
        width = max(360, min(self._card.width() - 24, 520))
        popup.setFixedWidth(width)
        popup.adjustSize()
        x = global_tl.x()
        y = global_tl.y() - popup.height() - 6
        if y < 8:
            y = self._input.mapToGlobal(QPoint(0, self._input.height())).y() + 6
        popup.move(x, y)

    def _hide_slash_popup(self) -> None:
        popup = self._slash_popup
        if popup is not None and popup.isVisible():
            popup.hide()
        self._slash_token = None

    def _on_slash_dismissed(self) -> None:
        self._slash_token = None

    def _on_slash_skill_chosen(self, skill_id: str) -> None:
        token = self._slash_token
        self.set_active_skill(skill_id)
        # 从输入中移除 /query
        if token is not None:
            text = self._input.toPlainText()
            start, end = token.start, token.end
            if 0 <= start <= end <= len(text):
                new_text = text[:start] + text[end:]
                self._input.blockSignals(True)
                self._input.setPlainText(new_text)
                cursor = self._input.textCursor()
                cursor.setPosition(min(start, len(new_text)))
                self._input.setTextCursor(cursor)
                self._input.blockSignals(False)
        self._slash_token = None
        self._input.setFocus()

    def _handle_slash_key(self, event: QKeyEvent) -> bool:
        popup = self._slash_popup
        if popup is None or not popup.isVisible():
            return False
        key = event.key()
        if key == Qt.Key.Key_Up:
            popup.move_selection(-1)
            return True
        if key == Qt.Key.Key_Down:
            popup.move_selection(1)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
            return popup.accept_current()
        if key == Qt.Key.Key_Escape:
            self._hide_slash_popup()
            return True
        return False

    def _handle_at_key(self, event: QKeyEvent) -> bool:
        popup = self._at_popup
        if popup is None or not popup.isVisible():
            return False
        key = event.key()
        if key == Qt.Key.Key_Up:
            popup.move_selection(-1)
            return True
        if key == Qt.Key.Key_Down:
            popup.move_selection(1)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
            return popup.accept_current()
        if key == Qt.Key.Key_Escape:
            self._hide_at_popup()
            return True
        return False

    def _handle_popup_key(self, event: QKeyEvent) -> bool:
        if self._handle_slash_key(event):
            return True
        return self._handle_at_key(event)

    def _open_composer_menu(self) -> None:
        from components.common.floating_menu_style import (
            floating_menu_border_css,
            floating_menu_fill_css,
            floating_menu_item_hover_css,
            floating_menu_muted_css,
            floating_menu_radius_px,
            floating_menu_text_css,
        )
        from components.common.menu_support import install_fusion_menu_style
        from components.test_mgmt.test_mgmt_skill_registry import (
            discover_skills,
            short_description,
        )
        from utils.design_tokens import radius as token_radius

        r = floating_menu_radius_px()
        r_item = token_radius("sm")
        sheet = f"""
            QMenu {{
                background-color: {floating_menu_fill_css()};
                border: 1px solid {floating_menu_border_css()};
                border-radius: {r}px;
                padding: 6px;
                font-size: 10pt;
            }}
            QMenu::item {{
                padding: 8px 28px 8px 14px;
                color: {floating_menu_text_css()};
                border-radius: {r_item}px;
                font-size: 10pt;
            }}
            QMenu::item:selected {{
                background-color: {floating_menu_item_hover_css()};
            }}
            QMenu::item:disabled {{
                color: {floating_menu_muted_css()};
            }}
            QMenu::separator {{
                height: 1px;
                margin: 4px 10px;
                background: {floating_menu_border_css()};
            }}
        """
        menu = QMenu(self)
        install_fusion_menu_style(menu)
        menu.setStyleSheet(sheet)

        plan_act = menu.addAction("🧭  Plan")
        plan_act.setCheckable(True)
        plan_act.setChecked(self._agent_mode == "plan")
        plan_act.setEnabled(not self._busy)
        plan_act.triggered.connect(lambda _checked=False: self.set_agent_mode("plan"))
        menu.addSeparator()

        attach_act = menu.addAction("📎  添加文件")
        attach_act.triggered.connect(self._pick_attachments)

        skill_menu = menu.addMenu("🔨  技能")
        install_fusion_menu_style(skill_menu)
        skill_menu.setStyleSheet(sheet)

        if self._active_skill_id:
            clear_act = skill_menu.addAction("清除技能")
            clear_act.triggered.connect(lambda: self.set_active_skill(None))
            skill_menu.addSeparator()

        skills = discover_skills()
        if not skills:
            empty = skill_menu.addAction("暂无可用技能")
            empty.setEnabled(False)
        else:
            for spec in skills:
                label = spec.name
                desc = short_description(spec.description, 42)
                if desc:
                    label = f"{spec.name}  ·  {desc}"
                act = skill_menu.addAction(label)
                act.triggered.connect(
                    lambda _checked=False, sid=spec.id: self.set_active_skill(sid)
                )

        self._skill_menu = menu
        anchor = self._btn_plus
        menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))

    def attachment_paths(self) -> list[str]:
        return [item.path for item in self._attachments]

    def clear_attachments(self) -> None:
        for path in list(self._chips):
            self._remove_attachment(path, emit=False)
        self.attachments_changed.emit()

    def _pick_attachments(self) -> None:
        from PyQt6.QtWidgets import QFileDialog

        start = os.path.expanduser("~")
        paths, _ = QFileDialog.getOpenFileNames(
            self.window(),
            "添加附件",
            start,
            _ATTACH_FILTER,
        )
        if paths:
            self.add_attachments(paths)

    def add_attachments(self, paths: list[str]) -> None:
        added = False
        for raw in paths:
            if len(self._attachments) >= self.MAX_ATTACHMENTS:
                break
            item = ComposerAttachment.from_path(raw)
            if item is None:
                continue
            if any(existing.path == item.path for existing in self._attachments):
                continue
            self._attachments.append(item)
            chip = _AttachmentChip(item, self._attach_row)
            chip.removed.connect(self._remove_attachment)
            self._chips[item.path] = chip
            self._attach_layout.insertWidget(self._attach_layout.count() - 1, chip)
            added = True
        if added:
            self._sync_attach_strip()
            self.attachments_changed.emit()
            self.apply_theme()

    def _remove_attachment(self, path: str, *, emit: bool = True) -> None:
        self._attachments = [a for a in self._attachments if a.path != path]
        chip = self._chips.pop(path, None)
        if chip is not None:
            self._attach_layout.removeWidget(chip)
            chip.deleteLater()
        self._sync_attach_strip()
        if emit:
            self.attachments_changed.emit()

    def _pop_last_attachment(self) -> None:
        """输入区光标在开头时 Backspace：删除最后一个附件。"""
        if not self._attachments:
            return
        self._remove_attachment(self._attachments[-1].path)

    def _sync_attach_strip(self) -> None:
        self._attach_scroll.setVisible(bool(self._attachments))

    def set_welcome_chrome_visible(self, visible: bool) -> None:
        self._welcome_visible = bool(visible)
        self._title.setVisible(self._welcome_visible)
        subtitle = getattr(self, "_subtitle", None)
        if subtitle is not None:
            subtitle.setVisible(self._welcome_visible)
        if self._actions_host is not None:
            self._actions_host.setVisible(self._welcome_visible)

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        # Wave1：生成中仍可编辑草稿/附件；仅禁用模式切换
        self._input.setEnabled(True)
        self._btn_plus.setEnabled(True)
        for btn in self._quick_buttons:
            btn.setEnabled(not self._busy)
        hint = getattr(self, "_busy_hint", None)
        if hint is not None:
            if self._busy:
                hint.setText("生成中…")
                hint.show()
            else:
                hint.clear()
                hint.hide()
        if self._busy:
            self._hide_slash_popup()
        self._sync_send_tooltip()
        self._send_btn.set_busy(self._busy)
        self._sync_mode_btn()
        self._send_btn.update()

    def _sync_send_tooltip(self) -> None:
        btn = getattr(self, "_send_btn", None)
        if btn is None:
            return
        if not self._busy:
            btn.setToolTip("发送")
            return
        has_draft = bool(self._input.toPlainText().strip() or self.attachment_paths())
        if has_draft:
            btn.setToolTip("排队下一条（Shift+点击：停止并发送）")
        else:
            btn.setToolTip("停止生成（Shift+点击：停止并发送）")

    def set_model_label(self, model: str) -> None:
        name = str(model or "").strip() or "模型"
        if len(name) > 18:
            name = name[:16] + "…"
        self._model_btn.setText(name)
        self._model_btn.setToolTip(str(model or "当前模型"))

    def set_context_usage(
        self,
        ratio: float | None = None,
        *,
        used: int = 0,
        limit: int = 1,
        turns: int = 0,
        max_turns: int = MAX_CHAT_MESSAGES,
        history: list[dict[str, str]] | None = None,
        system_extra_chars: int | None = None,
        prefetch_chars: int | None = None,
        attachment_chars: int | None = None,
        skill_chars: int | None = None,
    ) -> None:
        """更新上下文圆环。传入 history 时用 history+草稿重算；否则直接套用数值。"""
        if system_extra_chars is not None:
            self._usage_extras["system_extra_chars"] = max(0, int(system_extra_chars))
        if prefetch_chars is not None:
            self._usage_extras["prefetch_chars"] = max(0, int(prefetch_chars))
        if attachment_chars is not None:
            self._usage_extras["attachment_chars"] = max(0, int(attachment_chars))
        if skill_chars is not None:
            self._usage_extras["skill_chars"] = max(0, int(skill_chars))
        if history is not None:
            self._context_history = [
                {
                    "role": str(m.get("role") or ""),
                    "content": str(m.get("content") or ""),
                }
                for m in history
                if isinstance(m, dict)
            ]
            self._refresh_context_usage_from_draft()
            return
        btn = getattr(self, "_context_usage", None)
        if btn is None:
            return
        btn.set_usage(
            0.0 if ratio is None else float(ratio),
            used=used,
            limit=limit,
            turns=turns,
            max_turns=max_turns,
        )

    def _refresh_context_usage_from_draft(self) -> None:
        btn = getattr(self, "_context_usage", None)
        if btn is None:
            return
        draft = ""
        try:
            draft = self._input.toPlainText()
        except Exception:
            draft = ""
        # @ 路径：优先用已估算的正文占用，否则至少计路径长度
        context_file_chars = int(self._usage_extras.get("context_file_chars") or 0)
        if context_file_chars <= 0:
            context_file_chars = sum(len(p) for p in self._context_paths)
        usage = estimate_agent_context_usage(
            self._context_history,
            draft,
            system_extra_chars=self._usage_extras.get("system_extra_chars", 0),
            prefetch_chars=self._usage_extras.get("prefetch_chars", 0),
            attachment_chars=self._usage_extras.get("attachment_chars", 0),
            skill_chars=self._usage_extras.get("skill_chars", 0),
            tool_result_chars=self._usage_extras.get("tool_result_chars", 0),
            context_file_chars=context_file_chars,
        )
        btn.set_usage(
            float(usage["ratio"]),
            used=int(usage["used"]),
            limit=int(usage["limit"]),
            turns=int(usage["message_count"]),
            max_turns=int(usage["max_messages"]),
            breakdown=usage,
        )

    def clear_after_submit(self) -> None:
        self.clear_prompt()
        self.clear_attachments()
        self.clear_context_paths()

    def _has_draft(self) -> bool:
        return bool(self._input.toPlainText().strip() or self.attachment_paths())

    def _on_send_or_stop(self) -> None:
        mods = QApplication.keyboardModifiers()
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        if self._busy and shift:
            self._emit_stop_and_submit()
            return
        if self._busy:
            if self._has_draft():
                self._emit_submit()
            else:
                self.stop_requested.emit()
            return
        self._emit_submit()

    def _emit_stop_and_submit(self) -> None:
        text = self._input.toPlainText().strip()
        paths = self.attachment_paths()
        self.stop_and_submit_requested.emit(text, paths)

    def _open_send_context_menu(self, pos) -> None:
        if not self._busy:
            return
        from components.common.floating_menu_style import (
            floating_menu_border_css,
            floating_menu_fill_css,
            floating_menu_item_hover_css,
            floating_menu_radius_px,
            floating_menu_text_css,
        )
        from components.common.menu_support import install_fusion_menu_style
        from utils.design_tokens import radius as token_radius

        menu = QMenu(self)
        install_fusion_menu_style(menu)
        r = floating_menu_radius_px()
        r_item = token_radius("sm")
        menu.setStyleSheet(
            f"""
            QMenu {{
                background-color: {floating_menu_fill_css()};
                border: 1px solid {floating_menu_border_css()};
                border-radius: {r}px;
                padding: 6px;
                font-size: 10pt;
            }}
            QMenu::item {{
                padding: 8px 18px 8px 14px;
                color: {floating_menu_text_css()};
                border-radius: {r_item}px;
            }}
            QMenu::item:selected {{
                background-color: {floating_menu_item_hover_css()};
            }}
            """
        )
        act_stop = menu.addAction("停止生成")
        act_stop.triggered.connect(self.stop_requested.emit)
        act_both = menu.addAction("停止并发送")
        act_both.setEnabled(self._has_draft())
        act_both.triggered.connect(self._emit_stop_and_submit)
        menu.exec(self._send_btn.mapToGlobal(pos))

    def _fill_quick(self, prompt: str) -> None:
        self._input.setPlainText(prompt)
        self._input.setFocus()
        cursor = self._input.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self._input.setTextCursor(cursor)

    def _emit_submit(self) -> None:
        text = self._input.toPlainText().strip()
        paths = self.attachment_paths()
        if not text and not paths:
            return
        self.submitted.emit(text, paths)

    def prompt_text(self) -> str:
        return self._input.toPlainText().strip()

    def set_prompt_text(self, text: str) -> None:
        self._input.setPlainText(str(text or ""))
        self._input.setFocus()
        cursor = self._input.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self._input.setTextCursor(cursor)

    def clear_prompt(self) -> None:
        self._input.clear()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if _attachment_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if _attachment_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        paths = _attachment_paths_from_mime(event.mimeData())
        if paths:
            self.add_attachments(paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    def apply_theme(self) -> None:
        dark = is_app_dark()
        # 与对话页同底：仅描边界定输入区，避免灰板再叠一层
        page = tokens.color("surface", dark=dark)
        fg = text_primary()
        muted = text_muted()
        border = tokens.color("border-subtle", dark=dark)
        chip_bg = "transparent"
        r = tokens.radius("lg")
        chip_r = tokens.radius("md")
        hover = tokens.state_layer_hover(dark=dark)

        self.setStyleSheet(
            f"""
            QWidget#TestMgmtComposerHost {{
                background: transparent;
            }}
            QLabel#TestMgmtComposerTitle {{
                color: {fg};
                font-family: {tokens.font_stack("ui")};
                font-size: 22px;
                font-weight: 600;
                background: transparent;
                border: none;
                padding: 4px 0 2px 0;
            }}
            QLabel#TestMgmtComposerSubtitle {{
                color: {muted};
                font-family: {tokens.font_stack("ui")};
                font-size: 13px;
                font-weight: 400;
                background: transparent;
                border: none;
                padding: 0 12px 10px 12px;
            }}
            QFrame#TestMgmtComposerCard {{
                background: {page};
                border: 1px solid {border};
                border-radius: {r}px;
            }}
            QScrollArea#TestMgmtAttachScroll {{
                background: transparent;
                border: none;
            }}
            QScrollArea#TestMgmtContextScroll {{
                background: transparent;
                border: none;
            }}
            QWidget#TestMgmtAttachRow {{
                background: transparent;
            }}
            QWidget#TestMgmtContextRow {{
                background: transparent;
            }}
            QFrame#TestMgmtContextChip {{
                background: {chip_bg};
                border: 1px solid {border};
                border-radius: 6px;
            }}
            QLabel#TestMgmtContextChipName {{
                color: {fg};
                font-size: 12px;
                background: transparent;
                border: none;
            }}
            QFrame#TestMgmtAttachChip {{
                background: {chip_bg};
                border: 1px solid {border};
                border-radius: {chip_r}px;
            }}
            QLabel#TestMgmtAttachThumb {{
                background: {chip_bg};
                border-radius: {chip_r}px;
            }}
            QLabel#TestMgmtAttachBadge {{
                color: {muted};
                font-size: 10px;
                font-weight: 600;
                border-radius: 4px;
                background: transparent;
                border: 1px solid {border};
            }}
            QLabel#TestMgmtAttachName {{
                color: {fg};
                font-size: 12px;
                font-weight: 600;
                background: transparent;
                border: none;
            }}
            QLabel#TestMgmtAttachMeta {{
                color: {muted};
                font-size: 11px;
                background: transparent;
                border: none;
            }}
            QPushButton#TestMgmtAttachClose {{
                background: rgba(0, 0, 0, 0.40);
                color: #FFFFFF;
                border: none;
                border-radius: 9px;
                {close_x_centering_qss()}
            }}
            QPushButton#TestMgmtAttachClose:hover {{
                background: rgba(0, 0, 0, 0.65);
            }}
            QPlainTextEdit#TestMgmtComposerInput {{
                background: transparent;
                color: {fg};
                border: none;
                font-family: {tokens.font_stack("ui")};
                font-size: 14px;
                line-height: 1.55;
                padding: 2px 0;
                selection-background-color: {tokens.primary_rgba(0.35, dark=dark)};
            }}
            QFrame#TestMgmtSkillInInputChip {{
                background: {chip_bg};
                border: 1px solid {border};
                border-radius: 6px;
            }}
            QLabel#TestMgmtSkillInInputIcon {{
                color: {fg};
                font-size: 12px;
                background: transparent;
                border: none;
            }}
            QLabel#TestMgmtSkillInInputName {{
                color: {fg};
                font-size: 12px;
                font-weight: 600;
                background: transparent;
                border: none;
            }}
            QLabel#TestMgmtSkillInInputClose,
            QToolButton#TestMgmtSkillInInputClose {{
                color: {muted};
                font-size: 14px;
                padding: 0 4px;
                background: transparent;
                border: none;
            }}
            QToolButton#TestMgmtSkillInInputClose:hover {{
                color: {fg};
            }}
            QFrame#TestMgmtPlanInInputChip {{
                background: {chip_bg};
                border: 1px solid {border};
                border-radius: 6px;
            }}
            QLabel#TestMgmtPlanInInputName {{
                color: {fg};
                font-size: 12px;
                font-weight: 600;
                background: transparent;
                border: none;
            }}
            QToolButton#TestMgmtPlanInInputClose {{
                color: {muted};
                font-size: 14px;
                padding: 0 4px;
                background: transparent;
                border: none;
            }}
            QToolButton#TestMgmtPlanInInputClose:hover {{
                color: {fg};
            }}
            QFrame#TestMgmtComposerContext {{
                background: transparent;
                border-top: 1px solid {border};
            }}
            QToolButton#TestMgmtComposerModel {{
                background: transparent;
                color: {fg};
                border: none;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 12px;
                font-weight: 600;
            }}
            QToolButton#TestMgmtComposerModel:hover {{
                background: {hover};
            }}
            QToolButton#TestMgmtComposerChip {{
                background: {chip_bg};
                color: {muted};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12px;
            }}
            QToolButton#TestMgmtComposerChip:hover {{
                color: {fg};
                background: {hover};
            }}
            QToolButton#TestMgmtComposerProjectCta {{
                background: {tokens.color("primary", dark=dark)};
                color: #FFFFFF;
                border: 1px solid {tokens.color("primary", dark=dark)};
                border-radius: 6px;
                padding: 5px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QToolButton#TestMgmtComposerProjectCta:hover {{
                background: {tokens.color("primary-hover", dark=dark)};
                border-color: {tokens.color("primary-hover", dark=dark)};
                color: #FFFFFF;
            }}
            QToolButton#TestMgmtComposerMode {{
                background: transparent;
                color: {muted};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 12px;
                font-weight: 600;
            }}
            QToolButton#TestMgmtComposerMode:hover {{
                color: {fg};
                background: {hover};
            }}
            QLabel#TestMgmtComposerBusyHint {{
                color: {muted};
                font-size: 11px;
                background: transparent;
                border: none;
                padding: 0 4px;
            }}
            QToolButton {{
                background: transparent;
                color: {muted};
                border: none;
                border-radius: 6px;
                font-size: 13px;
            }}
            QToolButton:hover {{
                background: {hover};
                color: {fg};
            }}
            QPushButton#TestMgmtQuickAction {{
                background: {tokens.color("surface", dark=dark)};
                color: {muted};
                border: 1px solid transparent;
                border-radius: {chip_r}px;
                padding: 7px 14px;
                font-size: 13px;
            }}
            QPushButton#TestMgmtQuickAction:hover {{
                background: {hover};
                color: {fg};
                border-color: transparent;
            }}
            """
        )
        from utils.qt_font_utils import make_ui_font

        self._input.setFont(make_ui_font(point_size=10.5))
        self._send_btn.update()
        self._sync_project_chip()
        for chip in self._chips.values():
            badge = chip.findChild(QLabel, "TestMgmtAttachBadge")
            if badge is not None:
                badge.style().unpolish(badge)
                badge.style().polish(badge)
