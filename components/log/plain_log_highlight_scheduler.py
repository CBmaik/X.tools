"""PlainText 日志高亮合帧调度：可见区 rehighlight + 增量 match 计数。"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, Iterator

from PyQt6.QtCore import QTimer

from utils.log.config import config

if TYPE_CHECKING:
    from components.log.plain_log_search_highlighter import PlainLogSearchHighlighter
    from components.log.qt_virtual_log_list import VirtualLogList


def _widget_alive(vlist: VirtualLogList) -> bool:
    try:
        from sip import isdeleted
    except ImportError:
        return True
    try:
        if isdeleted(vlist):
            return False
        editor = getattr(vlist, "_editor", None)
        if editor is not None and isdeleted(editor):
            return False
    except RuntimeError:
        return False
    return True


class PlainLogHighlightScheduler:
    def __init__(
        self,
        vlist: VirtualLogList,
        highlighter: PlainLogSearchHighlighter,
    ) -> None:
        self._vlist = vlist
        self._highlighter = highlighter
        self._burst = False
        self._pending_full = False
        self._paused = 0
        self._last_highlight_ms = 0.0

        self._timer = QTimer(vlist)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._run)

    def set_burst_mode(self, burst: bool) -> None:
        self._burst = bool(burst)
        self._highlighter.set_prefix_highlight_enabled(not self._burst)

    def cancel(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
        self._pending_full = False

    @contextmanager
    def paused(self) -> Iterator[None]:
        self._paused += 1
        self.cancel()
        try:
            yield
        finally:
            self._paused = max(0, self._paused - 1)

    def schedule(self, *, full: bool = False) -> None:
        if self._paused or not _widget_alive(self._vlist):
            return
        if full:
            self._pending_full = True
        interval = (
            int(getattr(config, "LOG_HIGHLIGHT_BURST_COALESCE_MS", 300) or 300)
            if self._burst
            else int(getattr(config, "LOG_HIGHLIGHT_COALESCE_MS", 120) or 120)
        )
        if not self._timer.isActive():
            self._timer.start(interval)

    def flush(self) -> None:
        if self._paused or not _widget_alive(self._vlist):
            return
        if self._timer.isActive():
            self._timer.stop()
        self._run()

    @property
    def last_highlight_ms(self) -> float:
        return self._last_highlight_ms

    def _run(self) -> None:
        if self._paused or not _widget_alive(self._vlist):
            return

        start = time.perf_counter()
        editor = self._vlist._editor
        try:
            doc = editor.document()
        except RuntimeError:
            return
        if doc is None:
            return

        try:
            char_count = doc.characterCount()
        except RuntimeError:
            return

        full_max = int(getattr(config, "LOG_HIGHLIGHT_FULL_MAX_CHARS", 300000) or 300000)
        want_full = self._pending_full and char_count <= full_max
        self._pending_full = False

        try:
            if want_full:
                self._highlighter.rehighlight_all()
            else:
                self._highlighter.rehighlight_visible(editor)
                if self._highlighter.search_keyword and char_count <= full_max:
                    self._highlighter.set_match_count(
                        self._highlighter.count_matches_in_document()
                    )
        except RuntimeError:
            return

        self._last_highlight_ms = (time.perf_counter() - start) * 1000.0
        try:
            self._vlist._update_search_field_hint()
        except RuntimeError:
            pass

    def on_append_text(self, text: str) -> None:
        """增量维护 match 计数（append 路径）。"""
        if self._paused:
            return
        kw = self._highlighter.search_keyword
        if not kw or not text:
            return
        added = self._highlighter.count_in_text(text)
        if added:
            self._highlighter.add_match_count(added)
