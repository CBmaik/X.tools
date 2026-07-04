from PyQt6.QtCore import QObject, QEvent, QTimer
from utils.log.config import config


class UnifiedScrollManager:
    """统一滚动管理器（Plaintext / JSON 共用一套 valueChanged、回底定时器与焦点语义）。"""

    def __init__(self, editor, page_data, editor_type='plaintext'):
        """
        Args:
            editor: QTextEdit 或 JsonEditorWidget
            page_data: 页签数据字典（含 is_user_scrolled / is_log_focused）
            editor_type: 'plaintext' 或 'json'
        """
        self.editor = editor
        self.page_data = page_data
        self.editor_type = editor_type

        self.auto_reset_delay = config.AUTO_SCROLL_DELAY
        self.enabled = True

        self._reset_timer = QTimer()
        self._reset_timer.setSingleShot(True)
        self._reset_timer.setInterval(self.auto_reset_delay)
        self._reset_timer.timeout.connect(self._auto_reset_scroll)

        self._focus_filter = None
        self._focus_filter_target = None

    def _get_scrollbar(self):
        try:
            if self.editor_type == 'json' and hasattr(self.editor, 'json_editor'):
                return self.editor.json_editor.verticalScrollBar()
            return self.editor.verticalScrollBar()
        except Exception:
            return None

    def _get_event_filter_target(self):
        if self.editor_type == 'json' and self.editor and hasattr(self.editor, 'json_editor'):
            return self.editor.json_editor
        return self.editor

    def _connect_scroll_signal(self):
        scrollbar = self._get_scrollbar()
        if scrollbar:
            scrollbar.valueChanged.connect(self._on_scroll_changed)

    def _disconnect_scroll_signal(self):
        scrollbar = self._get_scrollbar()
        if scrollbar:
            try:
                scrollbar.valueChanged.disconnect(self._on_scroll_changed)
            except (TypeError, RuntimeError):
                pass

    def _remove_focus_filter(self):
        if self._focus_filter is not None and self._focus_filter_target is not None:
            try:
                self._focus_filter_target.removeEventFilter(self._focus_filter)
            except (RuntimeError, Exception):
                pass
        self._focus_filter = None
        self._focus_filter_target = None

    def _install_focus_filter(self):
        self._remove_focus_filter()
        target = self._get_event_filter_target()
        if target is None or self.page_data is None:
            return

        mgr = self

        class _FocusFilter(QObject):
            def __init__(self, parent_widget):
                super().__init__(parent_widget)

            def eventFilter(self, obj, event):
                if mgr.page_data is None:
                    return False
                et = event.type()
                if et == QEvent.Type.FocusIn:
                    mgr._reset_timer.stop()
                    mgr.page_data['is_log_focused'] = True
                elif et == QEvent.Type.FocusOut:
                    mgr.page_data['is_log_focused'] = False
                    if mgr.enabled:
                        try:
                            mgr._reset_timer.start()
                        except RuntimeError:
                            pass
                elif et == QEvent.Type.MouseMove:
                    if (
                        not mgr.page_data.get('is_user_scrolled')
                        and mgr.enabled
                    ):
                        try:
                            mgr._reset_timer.start()
                        except RuntimeError:
                            pass
                return False

        self._focus_filter = _FocusFilter(target)
        self._focus_filter_target = target
        target.installEventFilter(self._focus_filter)

    def _on_scroll_changed(self, value):
        scrollbar = self._get_scrollbar()
        if not scrollbar or self.page_data is None:
            return

        max_val = scrollbar.maximum()

        if value < max_val - config.SCROLL_BOTTOM_SLACK_PX:
            self.page_data['is_user_scrolled'] = True
            self._reset_timer.stop()
        else:
            self.page_data['is_user_scrolled'] = False
            if not self.page_data.get('is_log_focused', False) and self.enabled:
                self._reset_timer.start()

    def _auto_reset_scroll(self):
        if not self.enabled or getattr(self, '_cleaned_up', False):
            return
        if not self.page_data or self.page_data.get('is_log_focused', False):
            return

        scrollbar = self._get_scrollbar()
        if scrollbar and hasattr(scrollbar, 'setValue'):
            try:
                scrollbar.setValue(scrollbar.maximum())
                if self.page_data:
                    self.page_data['is_user_scrolled'] = False
            except (RuntimeError, Exception):
                pass

    def start(self):
        self.enabled = True
        self._connect_scroll_signal()
        self._install_focus_filter()

    def stop(self):
        self.enabled = False
        self._reset_timer.stop()
        self._disconnect_scroll_signal()
        self._remove_focus_filter()

    def cleanup(self):
        self.enabled = False
        self._reset_timer.stop()
        self._disconnect_scroll_signal()
        self._remove_focus_filter()
        self._cleaned_up = True
        self._reset_timer.deleteLater()
        self.editor = None
        self.page_data = None
