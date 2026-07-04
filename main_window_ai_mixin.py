from __future__ import annotations

from PyQt6.QtCore import QEvent

from components.ai.xiaotai_autonomous import XiaotaiAutonomousController
from components.ai.xiaotai_chat_controller import XiaotaiChatController


class AiPageMixin:
    def _init_ai_page_state(self) -> None:
        self._xiaotai_chat = XiaotaiChatController(self, self.ai_floating_icon)
        self._xiaotai_autonomous = XiaotaiAutonomousController(self)
        self.ai_floating_icon.floating_mode_changed.connect(self._on_xiaotai_floating_mode_changed)

    def _maybe_start_ai_autonomous(self) -> None:
        auto = getattr(self, "_xiaotai_autonomous", None)
        if auto is None or getattr(self, "_ai_autonomous_started", False):
            return
        self._ai_autonomous_started = True
        auto.start()

    def _on_xiaotai_floating_mode_changed(self, _mode: str) -> None:
        self._xiaotai_chat.on_floating_mode_changed()
        if getattr(self, "ai_floating_icon", None) is not None:
            self.ai_floating_icon.raise_()
        self._xiaotai_chat._raise_ai_chrome()

    def _toggle_xiaotai_chat(self) -> None:
        chat = self._xiaotai_chat
        icon = getattr(self, "ai_floating_icon", None)
        needs_host = icon is None or not icon.is_desktop_floating()
        if not chat.is_open and (not self.isVisible() or self.isMinimized()) and needs_host:
            tray = getattr(self, "_tray_manager", None)
            if tray is not None:
                tray.show_main_window()
            else:
                self.showNormal()
                self.raise_()
                self.activateWindow()
        chat.toggle()

    def _on_hidden_to_tray(self) -> None:
        """缩到托盘：保留桌面级小泰，仅收起对话与话术。"""
        chat = getattr(self, "_xiaotai_chat", None)
        if chat is not None:
            chat.close_all()
        from components.common.xiaotai_speech_bubble import (
            hide_xiaotai_hover_bubble,
            hide_xiaotai_speech,
        )

        hide_xiaotai_speech(restore_hover=False)
        hide_xiaotai_hover_bubble()
        icon = getattr(self, "ai_floating_icon", None)
        if icon is not None and icon.is_desktop_floating():
            icon.show()
            icon.raise_()

    def _shutdown_ai_runtime_resources(self) -> None:
        auto = getattr(self, "_xiaotai_autonomous", None)
        if auto is not None:
            auto.stop()
        chat = getattr(self, "_xiaotai_chat", None)
        if chat is not None:
            chat.shutdown()
        icon = getattr(self, "ai_floating_icon", None)
        if icon is not None:
            icon.hide()

    def _shutdown_runtime_resources(self) -> None:
        if getattr(self, "_runtime_resources_shutdown", False):
            return
        self._runtime_resources_shutdown = True
        if hasattr(self, "_shutdown_alm_runtime_resources"):
            self._shutdown_alm_runtime_resources()
        if hasattr(self, "_shutdown_workspace_runtime_resources"):
            self._shutdown_workspace_runtime_resources()
        self._shutdown_ai_runtime_resources()
        try:
            from utils.theme_manager import global_theme_manager

            global_theme_manager.theme_changed.disconnect(self._on_theme_changed)
        except (TypeError, RuntimeError):
            pass

    def _xiaotai_autonomous_on_alm_refresh_done(self) -> None:
        auto = getattr(self, "_xiaotai_autonomous", None)
        if auto is not None:
            auto.on_alm_data_changed()

    def _apply_ai_page_theme(self) -> None:
        if getattr(self, "ai_floating_icon", None) is not None:
            self.ai_floating_icon.apply_theme()
        self._xiaotai_chat.apply_theme()

    def _relayout_xiaotai_popups(self) -> None:
        if getattr(self, "_xiaotai_chat", None) is not None:
            self._xiaotai_chat.relayout_popups()

    def _xiaotai_chat_handles_key(self, watched, event) -> bool:
        if event.type() != QEvent.Type.KeyPress:
            return False
        return self._xiaotai_chat.handle_input_key(watched, event)
