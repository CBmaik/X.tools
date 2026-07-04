"""Per-tab disabled_files persistence in config/{tab_title}.yaml."""

from __future__ import annotations

import os
from typing import Dict

from utils.config_manager import global_config_manager

_LEGACY_CONFIG_KEY = "disabled_files"
_DISABLED_FILES_FIELD = "disabled_files"


def _legacy_config_path() -> str:
    return global_config_manager.get_config_path(_LEGACY_CONFIG_KEY)


def _tab_config_path(tab_title: str) -> str:
    return global_config_manager.get_config_path(tab_title)


def _tab_config_exists(tab_title: str) -> bool:
    return os.path.exists(_tab_config_path(tab_title))


def _normalize_mapping(mapping) -> Dict[str, bool]:
    if not isinstance(mapping, dict):
        return {}
    result: Dict[str, bool] = {}
    for key, value in mapping.items():
        if key is None:
            continue
        name = str(key).strip()
        if not name:
            continue
        if value:
            result[name] = True
    return result


def _load_legacy_all() -> dict:
    path = _legacy_config_path()
    if not os.path.exists(path):
        return {}
    legacy = global_config_manager.load_config(_LEGACY_CONFIG_KEY, default_config={})
    if not isinstance(legacy, dict):
        return {}
    return legacy


def _write_disabled_files_to_tab(tab_title: str, mapping: Dict[str, bool]) -> bool:
    """写入页签 yaml 的 disabled_files。必须整表替换，不能 patch 递归合并（否则启用删不掉旧键）。"""
    if not tab_title:
        return False
    from utils.tab_config_store import load_tab_config

    normalized = _normalize_mapping(mapping)
    tab_config = load_tab_config(tab_title)
    if normalized:
        tab_config[_DISABLED_FILES_FIELD] = normalized
    elif _DISABLED_FILES_FIELD in tab_config:
        del tab_config[_DISABLED_FILES_FIELD]
    else:
        return True
    global_config_manager.invalidate_cache(tab_title)
    return global_config_manager.save_config(tab_title, tab_config)


def _remove_legacy_keys(keys) -> None:
    if not keys:
        return
    legacy = _load_legacy_all()
    if not legacy:
        return
    changed = False
    for key in keys:
        if key in legacy:
            del legacy[key]
            changed = True
    if not changed:
        return
    if legacy:
        global_config_manager.save_config(_LEGACY_CONFIG_KEY, legacy)
    else:
        try:
            path = _legacy_config_path()
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass


def load_disabled_files(tab_title: str) -> Dict[str, bool]:
    """Load disabled file map from tab yaml, with lazy migration from legacy disabled_files.yaml."""
    if not tab_title:
        return {}

    from utils.tab_config_store import load_tab_config

    tab_config = load_tab_config(tab_title)
    if _DISABLED_FILES_FIELD in tab_config:
        return _normalize_mapping(tab_config.get(_DISABLED_FILES_FIELD))

    legacy = _load_legacy_all()
    legacy_mapping = _normalize_mapping(legacy.get(tab_title)) if legacy else {}
    if legacy_mapping:
        if _tab_config_exists(tab_title):
            _write_disabled_files_to_tab(tab_title, legacy_mapping)
        _remove_legacy_keys([tab_title])
        return legacy_mapping

    return {}


def save_disabled_files(tab_title: str, disabled_files: Dict[str, bool]) -> None:
    """Persist disabled file map into config/{tab_title}.yaml without overwriting other fields."""
    if not tab_title:
        return
    _write_disabled_files_to_tab(tab_title, disabled_files)
    _remove_legacy_keys([tab_title])
    from utils.tab_config_store import invalidate_tab_config_cache

    invalidate_tab_config_cache(tab_title)


def is_file_disabled(tab_title: str, file_name: str) -> bool:
    """Return whether file_name is disabled under tab_title."""
    if not tab_title or not file_name:
        return False
    return load_disabled_files(tab_title).get(file_name, False)


def rename_disabled_file(tab_title: str, old_file_name: str, new_file_name: str) -> None:
    """Update disabled map key when a device file is renamed."""
    if not tab_title or not old_file_name or not new_file_name:
        return
    if old_file_name == new_file_name:
        return
    mapping = load_disabled_files(tab_title)
    if old_file_name not in mapping:
        return
    mapping.pop(old_file_name, None)
    mapping[new_file_name] = True
    save_disabled_files(tab_title, mapping)
