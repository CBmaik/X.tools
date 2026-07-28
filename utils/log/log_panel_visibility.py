"""MQTT 页日志面板显隐：状态栏单一 toggle + splitter / 日志启停副作用。"""
from __future__ import annotations

from typing import Any, Callable

from utils.logger import global_logger

TEXT_OFF = "日志"
TEXT_ON = "日志 · 开"
TOOLTIP_OFF = "显示日志面板"
TOOLTIP_ON = "隐藏日志面板"


def sync_log_toggle_ui(toggle, *, visible: bool, ready: bool = True) -> None:
    """同步状态栏日志开关文案、提示与动态属性（供样式选中展开态）。"""
    if toggle is None:
        return
    try:
        toggle.setEnabled(bool(ready))
        if visible:
            toggle.setText(TEXT_ON)
            toggle.setToolTip(TOOLTIP_ON)
            toggle.setProperty("logVisible", True)
        else:
            toggle.setText(TEXT_OFF)
            toggle.setToolTip(TOOLTIP_OFF)
            toggle.setProperty("logVisible", False)
        style = toggle.style()
        if style is not None:
            style.unpolish(toggle)
            style.polish(toggle)
        toggle.update()
    except RuntimeError:
        pass


def attach_log_panel_visibility(
    *,
    page_data: dict,
    log_container,
    main_splitter,
    log_toggle,
    log_split_max_height: int = 16777215,
    sync_mqtt_timers: Callable[[], Any] | None = None,
    display_manager=None,
) -> Callable[[bool], None]:
    """接线日志显隐，返回 ``set_log_visible(visible)``。"""

    def collapse_log_splitter() -> None:
        log_container.setMaximumHeight(0)
        main_splitter.setSizes([100000, 0])

    def expand_log_splitter() -> None:
        log_container.setMaximumHeight(log_split_max_height)
        main_splitter.setSizes([800, 200])

    original_set_visible = log_container.setVisible
    hide_guard = {"active": False}

    def _after_shown() -> None:
        from utils.log.log_memory_guard import register_log_page
        from utils.log.log_refresh_coordinator import on_log_container_shown
        from utils.mqtt.mqtt_message_handler import global_tab_logs_manager

        title = page_data["title"]
        global_tab_logs_manager.enable_logging(title)
        register_log_page(page_data)
        page_data["is_log_container_visible"] = True
        sync_log_toggle_ui(log_toggle, visible=True, ready=True)
        if callable(sync_mqtt_timers):
            sync_mqtt_timers()
        if display_manager is not None:
            on_log_container_shown(page_data, display_manager)
        global_logger.info(f"显示日志容器: {title}")

    def _after_hidden() -> None:
        from utils.log.log_memory_guard import release_tab_log_ui_memory, unregister_log_page
        from utils.log.log_refresh_coordinator import on_log_container_hidden as on_hidden
        from utils.mqtt.mqtt_message_handler import global_tab_logs_manager

        if not page_data.get("is_log_container_visible", False):
            sync_log_toggle_ui(log_toggle, visible=False, ready=True)
            collapse_log_splitter()
            return
        title = page_data["title"]
        on_hidden(page_data)
        global_tab_logs_manager.disable_logging(title)
        release_tab_log_ui_memory(page_data, clear_backing=True)
        unregister_log_page(page_data)
        collapse_log_splitter()
        page_data["is_log_container_visible"] = False
        sync_log_toggle_ui(log_toggle, visible=False, ready=True)
        if callable(sync_mqtt_timers):
            sync_mqtt_timers()
        global_logger.info(f"隐藏日志容器: {title}")

    def hide_log_panel() -> None:
        if hide_guard["active"]:
            return
        # 用 isHidden（自身标志），避免父级未 show 时 isVisible 恒 False 误短路
        if log_container.isHidden() and not page_data.get("is_log_container_visible", False):
            sync_log_toggle_ui(log_toggle, visible=False, ready=True)
            collapse_log_splitter()
            return
        hide_guard["active"] = True
        try:
            original_set_visible(False)
            _after_hidden()
        finally:
            hide_guard["active"] = False

    def set_log_visible(visible: bool) -> None:
        if visible:
            if page_data.get("is_log_container_visible") and not log_container.isHidden():
                sync_log_toggle_ui(log_toggle, visible=True, ready=True)
                return
            log_container.setMaximumHeight(log_split_max_height)
            original_set_visible(True)
            expand_log_splitter()
            _after_shown()
            return
        hide_log_panel()

    def toggle_log_visible() -> None:
        set_log_visible(not page_data.get("is_log_container_visible", False))

    def custom_hide() -> None:
        hide_log_panel()

    def custom_set_visible(visible: bool) -> None:
        if visible:
            original_set_visible(True)
            return
        hide_log_panel()

    log_container.hide = custom_hide
    log_container.setVisible = custom_set_visible
    page_data["log_container_visibility_hooked"] = True
    page_data["set_log_visible"] = set_log_visible
    page_data["toggle_log_visible"] = toggle_log_visible

    if log_toggle is not None:
        try:
            log_toggle.clicked.disconnect()
        except TypeError:
            pass
        log_toggle.clicked.connect(toggle_log_visible)

    sync_log_toggle_ui(log_toggle, visible=False, ready=True)
    return set_log_visible
