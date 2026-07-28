from __future__ import annotations

from PyQt6.QtCore import QEvent, QTimer

from components.ai.xiaotai_autonomous import XiaotaiAutonomousController
from components.ai.xiaotai_chat_controller import XiaotaiChatController
from components.common.xiaotai_floating_preferences import (
    is_xiaotai_enabled,
    set_xiaotai_enabled,
)


class AiPageMixin:
    def _init_ai_page_state(self) -> None:
        self._xiaotai_chat = XiaotaiChatController(self, self.ai_floating_icon)
        self._xiaotai_autonomous = XiaotaiAutonomousController(self)
        self.ai_floating_icon.floating_mode_changed.connect(self._on_xiaotai_floating_mode_changed)

    def _maybe_start_ai_autonomous(self) -> None:
        if not is_xiaotai_enabled():
            return
        auto = getattr(self, "_xiaotai_autonomous", None)
        if auto is None or getattr(self, "_ai_autonomous_started", False):
            return
        self._ai_autonomous_started = True
        auto.start()

    def set_xiaotai_feature_enabled(self, enabled: bool) -> None:
        """设置菜单开关：持久化并立即加载/卸载小泰。"""
        enabled = bool(enabled)
        set_xiaotai_enabled(enabled)
        if enabled:
            self._load_xiaotai_runtime()
        else:
            self._unload_xiaotai_runtime()

    def _load_xiaotai_runtime(self) -> None:
        ensure = getattr(self, "_ensure_xiaotai_chrome", None)
        if callable(ensure):
            ensure(force=True)
        self._ai_autonomous_started = False
        QTimer.singleShot(200, self._maybe_start_ai_autonomous)

    def _unload_xiaotai_runtime(self) -> None:
        auto = getattr(self, "_xiaotai_autonomous", None)
        if auto is not None:
            try:
                auto.stop()
            except Exception:
                pass
        self._xiaotai_autonomous = None
        self._ai_autonomous_started = False

        chat = getattr(self, "_xiaotai_chat", None)
        if chat is not None:
            try:
                chat.close_all()
                chat.shutdown()
            except Exception:
                pass
        self._xiaotai_chat = None

        icon = getattr(self, "ai_floating_icon", None)
        self.ai_floating_icon = None
        if icon is not None:
            try:
                icon.floating_mode_changed.disconnect(self._on_xiaotai_floating_mode_changed)
            except (TypeError, RuntimeError):
                pass
            try:
                icon.clicked.disconnect(self._toggle_xiaotai_chat)
            except (TypeError, RuntimeError):
                pass
            cleanup = getattr(icon, "cleanup", None)
            if callable(cleanup):
                try:
                    cleanup()
                except RuntimeError:
                    pass
            try:
                icon.deleteLater()
            except RuntimeError:
                pass

        from components.common.xiaotai_speech_bubble import (
            hide_xiaotai_hover_bubble,
            hide_xiaotai_speech,
        )

        hide_xiaotai_speech(restore_hover=False)
        hide_xiaotai_hover_bubble()

    def _on_xiaotai_floating_mode_changed(self, _mode: str) -> None:
        chat = getattr(self, "_xiaotai_chat", None)
        if chat is None:
            return
        chat.on_floating_mode_changed()
        icon = getattr(self, "ai_floating_icon", None)
        if icon is not None and getattr(icon, "is_alive", lambda: True)():
            try:
                icon.raise_()
            except RuntimeError:
                pass
        chat._raise_ai_chrome()

    def _toggle_xiaotai_chat(self) -> None:
        if not is_xiaotai_enabled():
            return
        chat = getattr(self, "_xiaotai_chat", None)
        if chat is None:
            return
        icon = getattr(self, "ai_floating_icon", None)
        try:
            needs_host = icon is None or not icon.is_desktop_floating()
        except RuntimeError:
            needs_host = True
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
        try:
            if icon is not None and icon.is_desktop_floating():
                icon.show()
                icon.raise_()
        except RuntimeError:
            pass

    def _shutdown_ai_runtime_resources(self) -> None:
        auto = getattr(self, "_xiaotai_autonomous", None)
        if auto is not None:
            try:
                auto.stop()
            except Exception:
                pass
        self._xiaotai_autonomous = None
        chat = getattr(self, "_xiaotai_chat", None)
        if chat is not None:
            try:
                chat.close_all()
                chat.shutdown()
            except Exception:
                pass
        self._xiaotai_chat = None
        icon = getattr(self, "ai_floating_icon", None)
        self.ai_floating_icon = None
        if icon is not None:
            cleanup = getattr(icon, "cleanup", None)
            if callable(cleanup):
                try:
                    cleanup()
                except RuntimeError:
                    pass
            try:
                icon.deleteLater()
            except RuntimeError:
                pass

    def _shutdown_runtime_resources(self) -> None:
        if getattr(self, "_runtime_resources_shutdown", False):
            return
        self._runtime_resources_shutdown = True
        # ALM / 工作区挂在独立 widget 上，需委托清理（完整退出优先走 MainWindow.cleanup）
        alm = getattr(self, "alm_workspace", None)
        if alm is not None:
            for method_name in (
                "_shutdown_alm_runtime_resources",
                "_shutdown_workspace_runtime_resources",
            ):
                method = getattr(alm, method_name, None)
                if callable(method):
                    try:
                        method()
                    except Exception:
                        pass
        for attr in ("bi_workspace", "perf_workspace", "perf_panel"):
            ws = getattr(self, attr, None)
            if ws is None:
                continue
            cleanup = getattr(ws, "cleanup", None)
            if callable(cleanup):
                try:
                    cleanup()
                except Exception:
                    pass
        self._shutdown_ai_runtime_resources()
        try:
            from components.alm.theme_bridge import global_theme_manager

            global_theme_manager.theme_changed.disconnect(self._on_theme_changed)
        except (TypeError, RuntimeError, AttributeError):
            pass

    def _xiaotai_autonomous_on_alm_refresh_done(self) -> None:
        auto = getattr(self, "_xiaotai_autonomous", None)
        if auto is not None:
            auto.on_alm_data_changed()

    def _apply_ai_page_theme(self) -> None:
        icon = getattr(self, "ai_floating_icon", None)
        if icon is not None:
            try:
                icon.apply_theme()
            except RuntimeError:
                pass
        chat = getattr(self, "_xiaotai_chat", None)
        if chat is not None:
            chat.apply_theme()

    def _relayout_xiaotai_popups(self) -> None:
        if getattr(self, "_xiaotai_chat", None) is not None:
            self._xiaotai_chat.relayout_popups()

    def _xiaotai_chat_handles_key(self, watched, event) -> bool:
        if event.type() != QEvent.Type.KeyPress:
            return False
        chat = getattr(self, "_xiaotai_chat", None)
        if chat is None:
            return False
        return chat.handle_input_key(watched, event)
