"""顶栏工作区页签：复用内层胶囊指示器的滑动选中动画。"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, QRect, QTimer

from components.page_inner_capsule_tab_bar import CapsuleIndicator

_INDICATOR_INSET = 1


class _TabBarLayoutFilter(QObject):
    """tab_container 尺寸/显示变化时无动画对齐指示器。"""

    def __init__(self, chrome: "WorkspaceTabSlideChrome", parent=None):
        super().__init__(parent)
        self._chrome = chrome

    def eventFilter(self, obj, event):  # noqa: N802
        et = event.type()
        if et in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutRequest):
            try:
                self._chrome.sync_now()
            except Exception:
                pass
        return super().eventFilter(obj, event)


class WorkspaceTabSlideChrome:
    """在 tab_container 下垫一层 CapsuleIndicator，随 active 页签滑动。"""

    def __init__(self) -> None:
        self._manager = None
        self._indicator: CapsuleIndicator | None = None
        self._index = -1
        self._resize_filter: _TabBarLayoutFilter | None = None
        self._attached = False

    def attach(self, tab_manager) -> None:
        """挂到 WorkspaceTabManagerBase.tab_container。"""
        if self._attached and self._manager is tab_manager:
            return
        self.cleanup()
        bar = getattr(tab_manager, "tab_container", None)
        if bar is None:
            return
        self._manager = tab_manager
        self._indicator = CapsuleIndicator(bar, role="workspace")
        self._indicator.hide()
        self._indicator.lower()
        self._resize_filter = _TabBarLayoutFilter(self, bar)
        bar.installEventFilter(self._resize_filter)
        self._attached = True
        idx = int(getattr(tab_manager, "active_tab_index", 0) or 0)
        self.move_to_index(idx, animated=False)
        # 首帧 layout 可能尚未完成，下一拍再对齐一次
        QTimer.singleShot(0, self.sync_now)

    def move_to_index(self, index: int, *, animated: bool = True) -> None:
        """将指示器移到 ``tabs[index]``；首帧或不可见时强制无动画。"""
        if not self._attached or self._indicator is None or self._manager is None:
            return
        tabs = getattr(self._manager, "tabs", None) or []
        if not (0 <= index < len(tabs)):
            self._indicator.hide()
            self._index = -1
            return

        target = self._tab_rect(index)
        if target.isNull() or target.width() <= 0 or target.height() <= 0:
            # geometry 尚未就绪：保留目标索引，等 Show/Resize/单次 deferred sync 再对齐
            self._index = index
            return

        from utils.ui_motion import animate_geometry

        ind = self._indicator
        first = not ind.isVisible() or self._index < 0
        if first:
            ind.setGeometry(target)
            ind.show()
            ind.lower()
            self._raise_tabs()
            self._index = index
            return

        same = index == self._index and ind.geometry() == target
        if same and not animated:
            self._index = index
            return

        animate_geometry(
            ind,
            target,
            owner=self._manager,
            animated=animated and not first,
        )
        ind.show()
        ind.lower()
        self._raise_tabs()
        self._index = index

    def sync_now(self) -> None:
        """布局变化后无动画对齐当前 active 页签。"""
        if self._manager is None:
            return
        idx = int(getattr(self._manager, "active_tab_index", self._index) or 0)
        self.move_to_index(idx, animated=False)

    def cleanup(self) -> None:
        bar = None
        if self._manager is not None:
            bar = getattr(self._manager, "tab_container", None)
        if self._resize_filter is not None and bar is not None:
            try:
                bar.removeEventFilter(self._resize_filter)
            except RuntimeError:
                pass
        self._resize_filter = None
        if self._indicator is not None:
            from utils.ui_motion import stop_geometry_animation

            stop_geometry_animation(self._indicator)
            try:
                self._indicator.hide()
                self._indicator.setParent(None)
                self._indicator.deleteLater()
            except RuntimeError:
                pass
        self._indicator = None
        self._manager = None
        self._index = -1
        self._attached = False

    def _tab_rect(self, index: int) -> QRect:
        tabs = getattr(self._manager, "tabs", None) or []
        if not (0 <= index < len(tabs)):
            return QRect()
        tab = tabs[index]
        try:
            geo = tab.geometry()
        except RuntimeError:
            return QRect()
        inset = _INDICATOR_INSET
        return QRect(
            geo.x() + inset,
            geo.y() + inset,
            max(0, geo.width() - 2 * inset),
            max(0, geo.height() - 2 * inset),
        )

    def _raise_tabs(self) -> None:
        tabs = getattr(self._manager, "tabs", None) or []
        for tab in tabs:
            try:
                tab.raise_()
            except RuntimeError:
                pass
        add_btn = getattr(self._manager, "add_tab_btn", None)
        if add_btn is not None:
            try:
                add_btn.raise_()
            except RuntimeError:
                pass
