"""QSplitter handle 延迟高亮过滤器：光标停留 500ms 后高亮分割线。"""

from PyQt6.QtCore import QTimer, QEvent, QObject
from PyQt6.QtWidgets import QSplitter


class SplitterHandleHoverFilter(QObject):
    """可复用的分割线 handle 延迟高亮控制器。

    安装到 QSplitter 后，光标进入 handle 区域等待 500ms
    即切换为高亮样式；鼠标离开立即恢复默认。
    """

    HOVER_DELAY_MS = 500

    def __init__(self, splitter: QSplitter, *, vertical: bool = False):
        super().__init__(splitter)
        self._splitter = splitter
        self._vertical = vertical
        self._highlighted = False

        self._timer = QTimer(splitter)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._apply_highlight)

        # 为所有 handle 安装事件过滤
        for i in range(splitter.count() - 1):
            handle = splitter.handle(i + 1)
            if handle is not None:
                handle.setMouseTracking(True)
                handle.installEventFilter(self)

    # ── 事件过滤 ──────────────────────────────────────────

    def eventFilter(self, obj, event):
        et = event.type()
        if et == QEvent.Type.Enter:
            self._timer.start(self.HOVER_DELAY_MS)
        elif et == QEvent.Type.Leave:
            self._timer.stop()
            self._reset_highlight()
        return False  # 不拦截，继续传播

    # ── 高亮 / 重置 ──────────────────────────────────────

    def _apply_highlight(self):
        """延迟到达，切换分割线为高亮样式。"""
        from utils.theme_palette import splitter_handle_highlighted_stylesheet
        self._splitter.setStyleSheet(
            splitter_handle_highlighted_stylesheet(vertical=self._vertical)
        )
        self._highlighted = True

    def _reset_highlight(self):
        """恢复分割线默认样式。"""
        if not self._highlighted:
            return
        from utils.theme_palette import splitter_handle_stylesheet
        self._splitter.setStyleSheet(
            splitter_handle_stylesheet(vertical=self._vertical)
        )
        self._highlighted = False

    # ── 主题刷新 ──────────────────────────────────────────

    def refresh_theme(self):
        """主题切换后由外部调用，重置为当前主题的默认样式。"""
        self._highlighted = False
        from utils.theme_palette import splitter_handle_stylesheet
        self._splitter.setStyleSheet(
            splitter_handle_stylesheet(vertical=self._vertical)
        )
