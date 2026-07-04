"""日志区 CustomScrollBar 安装与悬停显隐（覆盖 viewport + 滚动条轨道）。"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtWidgets import QAbstractScrollArea, QPlainTextEdit, QTextEdit, QWidget

from components.custom_scrollbar import CustomScrollBar


class _LogScrollbarHoverFilter(QObject):
    """在整块滚动面上保持滚动条可交互（含 viewport → 轨道 的移动路径）。"""

    def __init__(
        self,
        vertical: CustomScrollBar,
        scroll_surface: QWidget,
        *,
        resize_viewport: QWidget | None = None,
        on_viewport_resize=None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._vertical = vertical
        self._scroll_surface = scroll_surface
        self._resize_viewport = resize_viewport
        self._on_viewport_resize = on_viewport_resize

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        et = event.type()
        if watched is self._scroll_surface:
            if et == QEvent.Type.Enter:
                self._vertical.set_container_has_cursor(True)
            elif et == QEvent.Type.Leave:
                self._vertical.set_container_has_cursor(False)
            elif et == QEvent.Type.Wheel:
                self._vertical._show_scrollbar()
        elif self._resize_viewport is not None and watched is self._resize_viewport:
            if et == QEvent.Type.Resize and callable(self._on_viewport_resize):
                self._on_viewport_resize()
        return False


def install_log_text_scrollbar(text_edit: QTextEdit) -> CustomScrollBar:
    """为 Plaintext 日志 QTextEdit 替换为项目 CustomScrollBar。"""
    if getattr(text_edit, "_log_v_scroll", None) is not None:
        return text_edit._log_v_scroll  # type: ignore[attr-defined]

    vbar = CustomScrollBar(Qt.Orientation.Vertical, text_edit)
    text_edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    text_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    text_edit.setVerticalScrollBar(vbar)

    hover_filter = _LogScrollbarHoverFilter(vbar, text_edit, parent=text_edit)
    text_edit._log_v_scroll = vbar  # type: ignore[attr-defined]
    text_edit._log_scroll_filter = hover_filter  # type: ignore[attr-defined]
    text_edit.installEventFilter(hover_filter)
    return vbar


def install_log_plain_scrollbar(plain_edit: QPlainTextEdit) -> CustomScrollBar:
    """为 Tab 日志 QPlainTextEdit 替换为项目 CustomScrollBar。"""
    if getattr(plain_edit, "_log_v_scroll", None) is not None:
        return plain_edit._log_v_scroll  # type: ignore[attr-defined]

    vbar = CustomScrollBar(Qt.Orientation.Vertical, plain_edit)
    plain_edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    plain_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    plain_edit.setVerticalScrollBar(vbar)

    hover_filter = _LogScrollbarHoverFilter(vbar, plain_edit, parent=plain_edit)
    plain_edit._log_v_scroll = vbar  # type: ignore[attr-defined]
    plain_edit._log_scroll_filter = hover_filter  # type: ignore[attr-defined]
    plain_edit.installEventFilter(hover_filter)
    return vbar


def wire_list_scrollbar_hover(
    list_view: QWidget,
    vertical: CustomScrollBar,
    *,
    resize_viewport: QWidget | None = None,
    on_viewport_resize=None,
    owner: QWidget | None = None,
) -> _LogScrollbarHoverFilter:
    """为 QListView 日志列表绑定悬停显隐（监听 list_view 而非 viewport）。"""
    host = owner or list_view
    existing = getattr(host, "_log_scroll_filter", None)
    if existing is not None:
        return existing

    hover_filter = _LogScrollbarHoverFilter(
        vertical,
        list_view,
        resize_viewport=resize_viewport,
        on_viewport_resize=on_viewport_resize,
        parent=host,
    )
    host._log_scroll_filter = hover_filter  # type: ignore[attr-defined]
    list_view.installEventFilter(hover_filter)
    if resize_viewport is not None:
        resize_viewport.installEventFilter(hover_filter)
    return hover_filter


def refresh_log_scrollbar(widget: QWidget | None) -> None:
    """主题切换后刷新日志区自定义滚动条。"""
    if widget is None:
        return
    for attr in ("_log_v_scroll", "vertical_scrollbar"):
        bar = getattr(widget, attr, None)
        if bar is not None:
            try:
                bar.apply_theme()
            except RuntimeError:
                pass


def cleanup_log_scrollbar(widget: QWidget | None) -> None:
    """移除日志区滚动条事件过滤器并清理资源。"""
    if widget is None:
        return
    hover_filter = getattr(widget, "_log_scroll_filter", None)
    if hover_filter is not None:
        if isinstance(widget, (QTextEdit, QPlainTextEdit, QAbstractScrollArea)):
            widget.removeEventFilter(hover_filter)
        elif hasattr(widget, "scroll_area"):
            sa = widget.scroll_area  # type: ignore[attr-defined]
            sa.removeEventFilter(hover_filter)
            vp = sa.viewport() if hasattr(sa, "viewport") else None
            if vp is not None:
                vp.removeEventFilter(hover_filter)
        widget._log_scroll_filter = None  # type: ignore[attr-defined]

    for attr in ("_log_v_scroll", "vertical_scrollbar"):
        bar = getattr(widget, attr, None)
        if bar is not None:
            try:
                bar.cleanup()
            except Exception:
                pass
