from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QApplication,
    QComboBox,
    QHeaderView,
    QScrollBar,
    QTableView,
    QWidget,
)

from components.custom_scrollbar import CustomScrollBar
from components.alm.support.color_utils import qss_color
from components.alm.support.scrollbar_styles import get_scroll_area_corner_style

try:
    import shiboken6
except ImportError:  # pragma: no cover
    shiboken6 = None  # type: ignore[assignment]


def _qt_object_alive(obj: object | None) -> bool:
    if obj is None:
        return False
    if shiboken6 is not None:
        try:
            return bool(shiboken6.isValid(obj))
        except Exception:
            pass
    try:
        if isinstance(obj, QWidget):
            obj.objectName()
        else:
            obj.metaObject()  # type: ignore[attr-defined]
        return True
    except RuntimeError:
        return False


def _already_installed(host: QAbstractScrollArea) -> bool:
    if not _qt_object_alive(host):
        return False
    try:
        return isinstance(host.verticalScrollBar(), CustomScrollBar) or isinstance(
            host.horizontalScrollBar(), CustomScrollBar
        )
    except RuntimeError:
        return False


def _should_skip_host(host: QAbstractScrollArea) -> bool:
    if isinstance(host, QHeaderView):
        return True
    try:
        v_off = host.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        h_off = host.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    except RuntimeError:
        return True
    return v_off and h_off


def _disable_scrollbar_widget(bar: QScrollBar) -> None:
    if not _qt_object_alive(bar):
        return
    try:
        bar.hide()
        bar.setEnabled(False)
        bar.setFixedSize(0, 0)
        bar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    except RuntimeError:
        pass


def suppress_extra_scrollbars(host: QAbstractScrollArea) -> None:
    """隐藏表体/表头内 Qt 遗留的原生 QScrollBar，仅保留 CustomScrollBar。"""
    if not _qt_object_alive(host):
        return
    try:
        active = {host.verticalScrollBar(), host.horizontalScrollBar()}
    except RuntimeError:
        return

    for bar in host.findChildren(QScrollBar):
        if bar in active or isinstance(bar, CustomScrollBar):
            continue
        _disable_scrollbar_widget(bar)


def suppress_related_scrollbars(host: QAbstractScrollArea) -> None:
    """清理表体/表头等所有非 CustomScrollBar 的遗留滚动条。"""
    suppress_extra_scrollbars(host)
    suppress_scroll_area_corner(host)
    if isinstance(host, QTableView):
        try:
            suppress_header_view_scrollbars(host.horizontalHeader())
        except RuntimeError:
            pass


def _deferred_suppress_related_scrollbars(host: QAbstractScrollArea) -> None:
    if not _qt_object_alive(host):
        return
    suppress_related_scrollbars(host)


class ScrollAreaCornerWidget(QWidget):
    """横纵滚动条交汇处填充块（QSS ::corner 在 Fusion 下浅色模式易露黑底）。"""

    def __init__(self, parent: QAbstractScrollArea | None = None) -> None:
        super().__init__(parent)
        self._table_viewport = False
        self.setAutoFillBackground(True)

    def configure(self, *, table_viewport: bool = False) -> None:
        from components.alm.theme_bridge import global_theme_manager

        self._table_viewport = table_viewport
        tokens = global_theme_manager.tokens
        bg = tokens.alm_table_bg if table_viewport else tokens.left_container_bg
        self.setStyleSheet(
            f"background-color: {qss_color(bg)}; border: none;"
        )


def suppress_scroll_area_corner(host: QAbstractScrollArea) -> None:
    """去除横纵滚动条交汇处的默认 corner 方块。"""
    if not _qt_object_alive(host):
        return
    try:
        is_table = isinstance(host, QTableView)
        corner = host.cornerWidget()
        if not isinstance(corner, ScrollAreaCornerWidget):
            if corner is not None:
                corner.deleteLater()
            corner = ScrollAreaCornerWidget(host)
            host.setCornerWidget(corner)
        corner.configure(table_viewport=is_table)
        corner_qss = get_scroll_area_corner_style(table_viewport=is_table)
        marker = "/*scroll-area-corner*/"
        base = host.styleSheet() or ""
        if marker in base:
            base = base[: base.index(marker)].rstrip()
        host.setStyleSheet(f"{base}\n{marker}\n{corner_qss}")
    except RuntimeError:
        pass


def suppress_header_view_scrollbars(header: QHeaderView | None) -> None:
    """表头内部用于列同步的 QScrollBar 不展示（仅保留表体底部/右侧自定义条）。"""
    if not _qt_object_alive(header):
        return
    try:
        header.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for bar in header.findChildren(QScrollBar):
            _disable_scrollbar_widget(bar)
    except RuntimeError:
        pass


class _ViewportScrollbarHoverFilter(QObject):
    """视口悬停时常显自定义滚动条（与 CustomScrollArea 一致）。"""

    def __init__(
        self,
        *,
        vertical: CustomScrollBar | None,
        horizontal: CustomScrollBar | None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._vertical = vertical
        self._horizontal = horizontal

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        et = event.type()
        if et == QEvent.Type.Enter:
            if self._vertical is not None:
                self._vertical.set_container_has_cursor(True)
            if self._horizontal is not None:
                self._horizontal.set_container_has_cursor(True)
        elif et == QEvent.Type.Leave:
            if self._vertical is not None:
                self._vertical.set_container_has_cursor(False)
            if self._horizontal is not None:
                self._horizontal.set_container_has_cursor(False)
        return False


def _install_viewport_hover_filter(
    host: QAbstractScrollArea,
    *,
    vertical: CustomScrollBar | None,
    horizontal: CustomScrollBar | None,
) -> None:
    if vertical is None and horizontal is None:
        return
    try:
        viewport = host.viewport()
    except RuntimeError:
        return
    if viewport is None:
        return
    existing = getattr(host, "_custom_scrollbar_hover_filter", None)
    if existing is not None:
        try:
            viewport.removeEventFilter(existing)
        except RuntimeError:
            pass
    hover = _ViewportScrollbarHoverFilter(
        vertical=vertical,
        horizontal=horizontal,
        parent=host,
    )
    host._custom_scrollbar_hover_filter = hover
    viewport.installEventFilter(hover)


def install_custom_scrollbars(host: QAbstractScrollArea) -> bool:
    """为任意 QAbstractScrollArea 安装项目 CustomScrollBar（幂等）。"""
    if not _qt_object_alive(host):
        return False
    if _should_skip_host(host):
        return False
    if getattr(host, "_custom_scrollbars_installed", False) or _already_installed(host):
        host._custom_scrollbars_installed = True
        suppress_related_scrollbars(host)
        QTimer.singleShot(0, lambda h=host: _deferred_suppress_related_scrollbars(h))
        return False

    try:
        v_policy = host.verticalScrollBarPolicy()
        h_policy = host.horizontalScrollBarPolicy()
    except RuntimeError:
        return False

    vertical = None
    if v_policy != Qt.ScrollBarPolicy.ScrollBarAlwaysOff:
        vertical = CustomScrollBar(Qt.Orientation.Vertical, host)
        host.setVerticalScrollBar(vertical)

    horizontal = None
    if h_policy != Qt.ScrollBarPolicy.ScrollBarAlwaysOff:
        horizontal = CustomScrollBar(Qt.Orientation.Horizontal, host)
        host.setHorizontalScrollBar(horizontal)

    host._custom_vertical_scrollbar = vertical
    host._custom_horizontal_scrollbar = horizontal
    host._custom_scrollbars_installed = True
    _install_viewport_hover_filter(host, vertical=vertical, horizontal=horizontal)

    suppress_related_scrollbars(host)
    QTimer.singleShot(0, lambda h=host: _deferred_suppress_related_scrollbars(h))
    return True


def install_combo_scrollbars(combo: QComboBox | None) -> bool:
    """为 QComboBox 下拉视图安装 CustomScrollBar。"""
    if not _qt_object_alive(combo):
        return False
    view = combo.view()
    if view is None or not isinstance(view, QAbstractScrollArea):
        return False
    if isinstance(view, QAbstractItemView):
        try:
            view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        except RuntimeError:
            pass
    return install_custom_scrollbars(view)


def cleanup_custom_scrollbars(host: QAbstractScrollArea) -> None:
    if not _qt_object_alive(host):
        return

    for attr in ("_custom_vertical_scrollbar", "_custom_horizontal_scrollbar"):
        scrollbar = getattr(host, attr, None)
        if scrollbar is not None and hasattr(scrollbar, "cleanup"):
            try:
                scrollbar.cleanup()
            except (RuntimeError, TypeError):
                pass
        setattr(host, attr, None)
    host._custom_scrollbars_installed = False
    host._custom_scrollbar_hover_filter = None


def _install_custom_scrollbars_safe(widget: QAbstractScrollArea) -> None:
    if not _qt_object_alive(widget):
        return
    try:
        install_custom_scrollbars(widget)
    except RuntimeError:
        pass


def _install_combo_scrollbars_safe(combo: QComboBox) -> None:
    if not _qt_object_alive(combo):
        return
    try:
        install_combo_scrollbars(combo)
    except RuntimeError:
        pass


class GlobalScrollbarInstaller(QObject):
    """应用级：新建/显示的滚动区域与 Combo 下拉统一换上 CustomScrollBar。"""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        et = event.type()
        if et == QEvent.Type.ChildAdded:
            child = event.child()
            if isinstance(child, QHeaderView):
                return False
            if isinstance(child, QAbstractScrollArea):
                QTimer.singleShot(0, lambda widget=child: _install_custom_scrollbars_safe(widget))
            elif isinstance(child, QComboBox):
                QTimer.singleShot(0, lambda c=child: _install_combo_scrollbars_safe(c))
        elif et == QEvent.Type.Show:
            if isinstance(watched, QHeaderView):
                return False
            if isinstance(watched, QAbstractScrollArea):
                _install_custom_scrollbars_safe(watched)
            elif isinstance(watched, QComboBox):
                _install_combo_scrollbars_safe(watched)
        return False


def install_global_scrollbars(app: QApplication) -> GlobalScrollbarInstaller:
    installer = GlobalScrollbarInstaller(app)
    app.installEventFilter(installer)
    app._global_scrollbar_installer = installer  # type: ignore[attr-defined]
    return installer
