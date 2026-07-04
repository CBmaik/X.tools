# -*- coding: utf-8 -*-
"""获取当前 MQTT 工作区页签管理器与活动页签标题。"""

from utils.logger import global_logger


def get_active_tab_manager(main_window):
    mqtt_tm = getattr(main_window, "mqtt_tab_manager", None)
    if mqtt_tm is not None and mqtt_tm.isVisible():
        return mqtt_tm
    return None


def get_active_tab_page(tab_manager):
    if not tab_manager:
        return None
    active_tab_index = getattr(tab_manager, "active_tab_index", -1)
    tab_pages = getattr(tab_manager, "tab_pages", [])
    if not (0 <= active_tab_index < len(tab_pages)):
        return None
    page_data = tab_pages[active_tab_index]
    return page_data if isinstance(page_data, dict) else None


def get_active_tab_title(tab_manager):
    page_data = get_active_tab_page(tab_manager)
    if page_data:
        return page_data.get("title")
    if tab_manager is not None:
        active_tab_index = getattr(tab_manager, "active_tab_index", -1)
        tab_pages = getattr(tab_manager, "tab_pages", None) or []
        tab_labels = getattr(tab_manager, "tab_labels", None) or []
        if not tab_pages and not tab_labels:
            return None
        global_logger.debug(f"无法获取当前页签标题：无效索引 {active_tab_index}")
    return None

def is_active_tab_title(tab_manager, tab_title):
    return get_active_tab_title(tab_manager) == tab_title
