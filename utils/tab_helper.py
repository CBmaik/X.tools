# -*- coding: utf-8 -*-
"""获取当前 MQTT 工作区页签管理器与活动页签标题。"""

import os

import yaml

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


def get_tab_title(tab_manager, tab_index: int) -> str | None:
    """页签 canonical 标题（用于 MessageBody 路径），不受标签栏省略号影响。"""
    if tab_manager is None:
        return None
    tab_pages = getattr(tab_manager, "tab_pages", None) or []
    if 0 <= tab_index < len(tab_pages):
        page = tab_pages[tab_index]
        if isinstance(page, dict):
            title = page.get("title")
            if title:
                return str(title)
    tab_labels = getattr(tab_manager, "tab_labels", None) or []
    if 0 <= tab_index < len(tab_labels):
        label = tab_labels[tab_index]
        full_text = label.property("fullText")
        if full_text:
            return str(full_text)
        text = label.text()
        return str(text) if text else None
    return None


def get_tab_title_for_save(page_data, label) -> str:
    """页签持久化标题，不受标签栏省略号影响。"""
    if isinstance(page_data, dict):
        title = page_data.get("title")
        if title:
            return str(title).strip()
    if label is not None:
        full_text = label.property("fullText")
        if full_text:
            return str(full_text).strip()
        text = label.text()
        if text:
            return str(text).strip()
    return ""


def resolve_truncated_tab_title(title: str, config_dir: str) -> str:
    """尝试从 config/*.yaml 恢复以 ... 结尾的损坏页签名。"""
    clean = (title or "").strip()
    if not clean.endswith("..."):
        return clean
    prefix = clean[:-3]
    if not prefix or not os.path.isdir(config_dir):
        return clean
    skip_names = {
        "mqtt_tabs",
        "app_settings",
        "gateway_config",
        "points_table_sort_state",
    }
    matches: list[str] = []
    for filename in os.listdir(config_dir):
        if not filename.endswith(".yaml"):
            continue
        stem = filename[:-5]
        if stem in skip_names:
            continue
        if stem.startswith(prefix):
            matches.append(stem)
    if len(matches) != 1:
        return clean
    resolved = matches[0]
    yaml_path = os.path.join(config_dir, f"{resolved}.yaml")
    try:
        with open(yaml_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if isinstance(data, dict):
            name = data.get("name")
            if name and isinstance(name, str) and name.strip():
                return name.strip()
    except OSError:
        pass
    except yaml.YAMLError as e:
        global_logger.debug("恢复页签标题时解析 YAML 失败: %s", e)
    return resolved


def is_active_tab_title(tab_manager, tab_title):
    return get_active_tab_title(tab_manager) == tab_title
