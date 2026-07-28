"""更新日志管理器：以弹窗展示 update_log.txt。"""

from __future__ import annotations

from utils.logger import global_logger
from utils.path_manager import global_path_manager


class UpdateLogManager:
    """负责更新日志弹窗的打开/关闭。"""

    def __init__(self, main_window):
        self.main_window = main_window
        self.is_update_log_showing = False
        self._dialog = None

    def show_update_log(self):
        """打开更新日志弹窗（已打开则前置）。"""
        if self._dialog is not None:
            try:
                if self._dialog.isVisible():
                    self._dialog.raise_()
                    self._dialog.activateWindow()
                    self.is_update_log_showing = True
                    return
            except RuntimeError:
                self._dialog = None

        markdown = None
        error_text = None
        update_log_path = global_path_manager.resolve_data_file("update_log.txt")
        try:
            with open(update_log_path, "r", encoding="utf-8") as f:
                markdown = f.read()
        except Exception as e:
            global_logger.error(f"读取更新日志失败: {e}")
            error_text = "无法读取更新日志文件"

        from components.dialogs.update_log_dialog import UpdateLogDialog

        parent = self.main_window
        self._dialog = UpdateLogDialog(
            parent, markdown=markdown, error_text=error_text
        )
        self.is_update_log_showing = True
        try:
            self._dialog.exec()
        finally:
            self.is_update_log_showing = False
            self._dialog = None

    def hide_update_log(self):
        """关闭更新日志弹窗。"""
        dlg = self._dialog
        if dlg is None:
            self.is_update_log_showing = False
            return
        try:
            if dlg.isVisible():
                dlg.reject()
            else:
                self.is_update_log_showing = False
                self._dialog = None
        except RuntimeError:
            self.is_update_log_showing = False
            self._dialog = None

    def cleanup(self):
        """清理资源。"""
        try:
            self.hide_update_log()
        except Exception:
            pass
        self._dialog = None
        self.main_window = None
        self.is_update_log_showing = False
