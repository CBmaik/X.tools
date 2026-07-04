"""Per-tab EdgeSync list format and gateway device file identity for card/tab prefix tags."""

from __future__ import annotations

import os
from typing import Optional

from utils.config_manager import global_config_manager

_FORMAT_LEGACY_KEY = "gateway_edgesync_format"
_DEVICE_FILE_LEGACY_KEY = "gateway_device_file"
_FORMAT_FIELD = "gateway_edgesync_format"
_MODEL_FIELD = "gateway_model"
_DEVICE_FILE_FIELD = "gateway_device_file"
_VALID_FORMATS = frozenset({"json", "chintm"})
_FORMAT_TO_TAG = {"json": "vega", "chintm": "echo"}
_TAG_TO_FORMAT = {"vega": "json", "echo": "chintm"}
_TAG_TO_LABEL = {"vega": "Vega", "echo": "Echo"}
_DEFAULT_GATEWAY_DB_FILENAME = "网关.db"

_MODEL_LABEL_STYLES_DARK = {
    "vega": (
        "background-color: rgba(56, 189, 248, 0.12);"
        "color: rgba(186, 230, 253, 0.95);"
        "font-size: 8px;"
        "font-weight: 600;"
        "margin: 0;"
        "margin-right: 3px;"
        "padding: 0px 4px;"
        "border-radius: 3px;"
        "border: 1px solid rgba(56, 189, 248, 0.55);"
    ),
    "echo": (
        "background-color: rgba(167, 139, 250, 0.12);"
        "color: rgba(221, 214, 254, 0.95);"
        "font-size: 8px;"
        "font-weight: 600;"
        "margin: 0;"
        "margin-right: 3px;"
        "padding: 0px 4px;"
        "border-radius: 3px;"
        "border: 1px solid rgba(167, 139, 250, 0.55);"
    ),
}

_MODEL_LABEL_STYLES_LIGHT = {
    "vega": (
        "background-color: rgba(2, 132, 199, 0.12);"
        "color: #0369a1;"
        "font-size: 8px;"
        "font-weight: 600;"
        "margin: 0;"
        "margin-right: 3px;"
        "padding: 0px 4px;"
        "border-radius: 3px;"
        "border: 1px solid rgba(2, 132, 199, 0.40);"
    ),
    "echo": (
        "background-color: rgba(109, 40, 217, 0.10);"
        "color: #6d28d9;"
        "font-size: 8px;"
        "font-weight: 600;"
        "margin: 0;"
        "margin-right: 3px;"
        "padding: 0px 4px;"
        "border-radius: 3px;"
        "border: 1px solid rgba(109, 40, 217, 0.35);"
    ),
}

# 兼容旧引用
_MODEL_LABEL_STYLES = _MODEL_LABEL_STYLES_DARK


def _legacy_path(legacy_key: str) -> str:
    return global_config_manager.get_config_path(legacy_key)


def _tab_config_path(tab_title: str) -> str:
    return global_config_manager.get_config_path(tab_title)


def _tab_config_exists(tab_title: str) -> bool:
    return os.path.exists(_tab_config_path(tab_title))


def _load_legacy_all(legacy_key: str) -> dict:
    path = _legacy_path(legacy_key)
    if not os.path.exists(path):
        return {}
    legacy = global_config_manager.load_config(legacy_key, default_config={})
    if not isinstance(legacy, dict):
        return {}
    return legacy


def _remove_legacy_keys(legacy_key: str, keys) -> None:
    if not keys:
        return
    legacy = _load_legacy_all(legacy_key)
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
        global_config_manager.save_config(legacy_key, legacy)
    else:
        try:
            path = _legacy_path(legacy_key)
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass


def _normalize_format(fmt) -> Optional[str]:
    if isinstance(fmt, str) and fmt in _VALID_FORMATS:
        return fmt
    return None


def _format_from_tab_config(tab_config: dict) -> Optional[str]:
    if not isinstance(tab_config, dict):
        return None
    fmt = _normalize_format(tab_config.get(_FORMAT_FIELD))
    if fmt:
        return fmt
    tag = tab_config.get(_MODEL_FIELD)
    if isinstance(tag, str) and tag in _TAG_TO_FORMAT:
        return _TAG_TO_FORMAT[tag]
    return None


def _load_tab_config(tab_title: str) -> dict:
    from utils.tab_config_store import load_tab_config

    return load_tab_config(tab_title)


def _write_format_to_tab(tab_title: str, fmt: str) -> bool:
    if not tab_title or fmt not in _VALID_FORMATS:
        return False
    from utils.tab_config_store import patch_tab_config

    updates = {_FORMAT_FIELD: fmt}
    tag = _FORMAT_TO_TAG.get(fmt)
    if tag:
        updates[_MODEL_FIELD] = tag
    return patch_tab_config(tab_title, updates)


def _write_device_file_to_tab(tab_title: str, filename: Optional[str]) -> bool:
    if not tab_title:
        return False
    from utils.tab_config_store import load_tab_config, patch_tab_config

    name = str(filename).strip() if filename else ""
    if name:
        return patch_tab_config(tab_title, {_DEVICE_FILE_FIELD: name})
    tab_config = load_tab_config(tab_title)
    if _DEVICE_FILE_FIELD in tab_config:
        del tab_config[_DEVICE_FILE_FIELD]
        global_config_manager.invalidate_cache(tab_title)
        return global_config_manager.save_config(tab_title, tab_config)
    return True


def _lazy_migrate_format_from_legacy(tab_title: str) -> Optional[str]:
    legacy = _load_legacy_all(_FORMAT_LEGACY_KEY)
    fmt = _normalize_format(legacy.get(tab_title)) if legacy else None
    if fmt is None:
        return None
    if _tab_config_exists(tab_title):
        _write_format_to_tab(tab_title, fmt)
    _remove_legacy_keys(_FORMAT_LEGACY_KEY, [tab_title])
    return fmt


def _lazy_migrate_device_file_from_legacy(tab_title: str) -> Optional[str]:
    legacy = _load_legacy_all(_DEVICE_FILE_LEGACY_KEY)
    name = legacy.get(tab_title) if legacy else None
    if not name or not isinstance(name, str) or not name.strip():
        return None
    stripped = name.strip()
    if _tab_config_exists(tab_title):
        _write_device_file_to_tab(tab_title, stripped)
    _remove_legacy_keys(_DEVICE_FILE_LEGACY_KEY, [tab_title])
    return stripped


def get_gateway_list_format(tab_title):
    """Return 'json' or 'chintm' for tab, or None if unset."""
    if not tab_title:
        return None

    tab_config = _load_tab_config(tab_title)
    fmt = _format_from_tab_config(tab_config)
    if fmt:
        return fmt

    return _lazy_migrate_format_from_legacy(tab_title)


def set_gateway_list_format(tab_title, fmt):
    """Persist EdgeSync list format for tab ('json' or 'chintm') in per-tab yaml only."""
    if not tab_title or fmt not in _VALID_FORMATS:
        return
    _write_format_to_tab(tab_title, fmt)
    _remove_legacy_keys(_FORMAT_LEGACY_KEY, [tab_title])


def get_gateway_device_file(tab_title):
    """Return persisted gateway device physical filename, or None."""
    if not tab_title:
        return None

    tab_config = _load_tab_config(tab_title)
    name = tab_config.get(_DEVICE_FILE_FIELD)
    if name and isinstance(name, str) and name.strip():
        return name.strip()

    return _lazy_migrate_device_file_from_legacy(tab_title)


def set_gateway_device_file(tab_title, filename):
    """Register the gateway device physical filename for a tab in per-tab yaml only."""
    if not tab_title or not filename or not str(filename).strip():
        return
    _write_device_file_to_tab(tab_title, str(filename).strip())
    _remove_legacy_keys(_DEVICE_FILE_LEGACY_KEY, [tab_title])


def rename_gateway_device_file(tab_title, old_name, new_name):
    """Update gateway device filename after device file rename."""
    if not tab_title:
        return
    registered = get_gateway_device_file(tab_title)
    if registered and registered == old_name:
        set_gateway_device_file(tab_title, new_name)
    elif not registered and old_name == _DEFAULT_GATEWAY_DB_FILENAME:
        set_gateway_device_file(tab_title, new_name)


def clear_gateway_device_file(tab_title):
    """Clear gateway device file registration for a tab."""
    if not tab_title:
        return
    _write_device_file_to_tab(tab_title, None)
    _remove_legacy_keys(_DEVICE_FILE_LEGACY_KEY, [tab_title])


def is_gateway_device_file(tab_title, file_name):
    """Whether file_name is the gateway device file for this tab."""
    if not file_name:
        return False
    registered = get_gateway_device_file(tab_title)
    if registered:
        return file_name == registered
    return file_name == _DEFAULT_GATEWAY_DB_FILENAME


def resolve_gateway_filename_for_tab(tab_title, files_in_folder=None):
    """Gateway filename to pin/sort: registered if present in folder, else 网关.db."""
    registered = get_gateway_device_file(tab_title)
    if registered:
        if files_in_folder is None or registered in files_in_folder:
            return registered
    if files_in_folder is None or _DEFAULT_GATEWAY_DB_FILENAME in files_in_folder:
        return _DEFAULT_GATEWAY_DB_FILENAME
    return registered


def gateway_model_tag_for_tab(tab_title):
    """Return style key 'vega' | 'echo' | None."""
    return gateway_prefix_tag_for_tab(tab_title)


def gateway_model_label_for_tab(tab_title):
    """Return display text 'Vega' | 'Echo' | None."""
    tag = gateway_model_tag_for_tab(tab_title)
    if tag:
        return _TAG_TO_LABEL.get(tag)
    return None


def get_model_label_stylesheet(tag):
    """QLabel stylesheet inner CSS for gateway model pill."""
    try:
        from utils.theme_palette import is_app_dark
        styles = _MODEL_LABEL_STYLES_DARK if is_app_dark() else _MODEL_LABEL_STYLES_LIGHT
    except Exception:
        styles = _MODEL_LABEL_STYLES_DARK
    return styles.get(tag, "")


def gateway_prefix_tag_for_tab(tab_title):
    """Map stored format to FileCard gateway_prefix_tag: 'vega' | 'echo' | None."""
    fmt = get_gateway_list_format(tab_title)
    return _FORMAT_TO_TAG.get(fmt)
