"""QPlainTextEdit 日志搜索高亮 + PUB/SUB 前缀着色。"""

from __future__ import annotations

import re

from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat

from utils.log.config import config

_PREFIX_RE = re.compile(r"^(\[[^\]]+\])\s+(PUB|SUB)\s+")


class PlainLogSearchHighlighter(QSyntaxHighlighter):
    """轻量高亮：行首时间/PUB/SUB 着色 + 搜索关键词背景。"""

    def __init__(self, document, parent=None):
        super().__init__(document)
        self._search_keyword = ""
        self._search_format = QTextCharFormat()
        self._ts_format = QTextCharFormat()
        self._pub_format = QTextCharFormat()
        self._sub_format = QTextCharFormat()
        self._last_match_count = 0
        self._prefix_enabled = True
        self._editor = parent
        self.apply_theme()

    @property
    def search_keyword(self) -> str:
        return self._search_keyword

    @property
    def last_match_count(self) -> int:
        return self._last_match_count

    def set_prefix_highlight_enabled(self, enabled: bool) -> None:
        self._prefix_enabled = bool(enabled)

    def apply_theme(self) -> None:
        from utils.theme_palette import is_app_dark

        if is_app_dark():
            search_bg = QColor(255, 215, 0, 90)
            search_fg = QColor("#ffffff")
        else:
            search_bg = QColor(255, 235, 59, 140)
            search_fg = QColor("#000000")

        self._search_format.setBackground(search_bg)
        self._search_format.setForeground(search_fg)

        self._ts_format.setForeground(QColor(config.log_timestamp_color()))
        self._pub_format.setForeground(QColor(config.log_publish_color()))
        self._sub_format.setForeground(QColor(config.log_subscribe_color()))

    def set_search_keyword(self, keyword: str, *, schedule: bool = True) -> None:
        kw = (keyword or "").strip().lower()
        if kw == self._search_keyword:
            return
        self._search_keyword = kw
        self._last_match_count = 0
        if schedule:
            self.rehighlight_all()

    def count_in_text(self, text: str) -> int:
        return self._count_in_text(text)

    def add_match_count(self, delta: int) -> None:
        if delta:
            self._last_match_count += int(delta)

    def set_match_count(self, count: int) -> None:
        self._last_match_count = max(0, int(count))

    def count_matches_in_document(self) -> int:
        if not self._search_keyword:
            return 0
        doc = self.document()
        if doc is None:
            return 0
        return self._count_in_text(doc.toPlainText())

    def _count_in_text(self, text: str) -> int:
        kw = self._search_keyword
        if not kw or not text:
            return 0
        low = text.lower()
        count = 0
        start = 0
        while True:
            idx = low.find(kw, start)
            if idx < 0:
                break
            count += 1
            start = idx + len(kw)
        return count

    def highlightBlock(self, text: str) -> None:
        if not text:
            return

        body_start = 0
        if self._prefix_enabled:
            m = _PREFIX_RE.match(text)
            if m:
                self.setFormat(m.start(1), len(m.group(1)), self._ts_format)
                kind = m.group(2)
                self.setFormat(
                    m.start(2),
                    len(kind),
                    self._pub_format if kind == "PUB" else self._sub_format,
                )
                body_start = m.end()

        kw = self._search_keyword
        if not kw:
            return

        low = text.lower()
        start = body_start
        while start < len(text):
            idx = low.find(kw, start)
            if idx < 0:
                break
            self.setFormat(idx, len(kw), self._search_format)
            start = idx + len(kw)

    def rehighlight_all(self) -> None:
        super().rehighlight()
        self._last_match_count = self.count_matches_in_document()

    def rehighlight(self) -> None:
        """兼容旧调用：全量高亮并计数。"""
        self.rehighlight_all()

    def rehighlight_blocks(self, lo: int, hi: int) -> None:
        doc = self.document()
        if doc is None:
            return
        block = doc.findBlockByNumber(max(0, lo))
        end_num = max(lo, hi)
        while block.isValid() and block.blockNumber() <= end_num:
            self.rehighlightBlock(block)
            block = block.next()

    def rehighlight_visible(self, editor) -> None:
        if editor is None:
            return
        try:
            viewport = editor.viewport()
        except RuntimeError:
            return
        if viewport is None:
            return
        try:
            h = max(0, viewport.height() - 1)
            top_block = editor.cursorForPosition(QPoint(0, 0)).block()
            bottom_block = editor.cursorForPosition(QPoint(0, h)).block()
        except RuntimeError:
            return
        if top_block.position() > bottom_block.position():
            top_block, bottom_block = bottom_block, top_block
        lo = top_block.blockNumber()
        hi = bottom_block.blockNumber()
        self.rehighlight_blocks(lo, hi)
