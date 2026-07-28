"""Per-tab card_avatars persistence in config/{tab_title}.yaml."""

from __future__ import annotations

import os
import re
import shutil
from typing import Any, Dict, List, Optional, Tuple

from utils.config_manager import global_config_manager
from utils.path_manager import global_path_manager

_CARD_AVATARS_FIELD = "card_avatars"
_BUILTIN_IDS = (
    "default",
    "mcb",
    "mcb_4p",
    "inverter",
    "meter",
    "module",
    "th_tx",
    "smoke",
    "acb",
    "motor",
    "mccb",
    "gateway",
    "plc",
)
_ALLOWED_EXT = {".png", ".jpg", ".jpeg", ".webp"}
_MAX_UPLOAD_BYTES = 2 * 1024 * 1024


def builtin_ids() -> List[str]:
    return list(_BUILTIN_IDS)


def builtin_picker_ids() -> List[str]:
    """内置图标选择器展示列表（不含 default，默认态走「使用默认」）。"""
    return [aid for aid in _BUILTIN_IDS if aid != "default"]


def builtin_dir() -> str:
    return os.path.join(global_path_manager.get_creatives_path(), "device_avatars")


def builtin_path(avatar_id: str) -> str:
    """Resolve built-in avatar file; prefer png then svg (default 使用 default.png)."""
    aid = str(avatar_id or "default").strip() or "default"
    base = builtin_dir()
    for ext in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
        path = os.path.join(base, f"{aid}{ext}")
        if os.path.isfile(path):
            return path
    for ext in (".png", ".svg"):
        fallback = os.path.join(base, f"default{ext}")
        if os.path.isfile(fallback):
            return fallback
    return global_path_manager.get_icon_path("X.tools.png")


def custom_avatars_dir(tab_title: str) -> str:
    root = os.path.join(global_path_manager.get_config_path(), "card_avatars", tab_title or "_")
    os.makedirs(root, exist_ok=True)
    return root


def _normalize_entry(raw: Any) -> Optional[Dict[str, str]]:
    if not isinstance(raw, dict):
        return None
    source = str(raw.get("source") or "").strip().lower()
    value = str(raw.get("value") or "").strip()
    if source not in ("builtin", "custom", "default"):
        return None
    if source == "default":
        return {"source": "default", "value": ""}
    if source == "builtin":
        aid = value or "default"
        if aid not in _BUILTIN_IDS:
            aid = "default"
        return {"source": "builtin", "value": aid}
    if not value:
        return None
    return {"source": "custom", "value": value.replace("\\", "/")}


def _normalize_mapping(mapping: Any) -> Dict[str, Dict[str, str]]:
    if not isinstance(mapping, dict):
        return {}
    result: Dict[str, Dict[str, str]] = {}
    for key, value in mapping.items():
        if key is None:
            continue
        name = str(key).strip()
        if not name:
            continue
        entry = _normalize_entry(value)
        if entry is not None:
            result[name] = entry
    return result


def _write_card_avatars_to_tab(tab_title: str, mapping: Dict[str, Dict[str, str]]) -> bool:
    if not tab_title:
        return False
    from utils.tab_config_store import load_tab_config

    normalized = _normalize_mapping(mapping)
    tab_config = load_tab_config(tab_title)
    if normalized:
        tab_config[_CARD_AVATARS_FIELD] = normalized
    elif _CARD_AVATARS_FIELD in tab_config:
        del tab_config[_CARD_AVATARS_FIELD]
    else:
        return True
    global_config_manager.invalidate_cache(tab_title)
    return global_config_manager.save_config(tab_title, tab_config)


def load_card_avatars(tab_title: str) -> Dict[str, Dict[str, str]]:
    if not tab_title:
        return {}
    from utils.tab_config_store import load_tab_config

    tab_config = load_tab_config(tab_title)
    return _normalize_mapping(tab_config.get(_CARD_AVATARS_FIELD))


def get_card_avatar(tab_title: str, file_name: str) -> Dict[str, str]:
    """Return avatar config; missing → default."""
    if not tab_title or not file_name:
        return {"source": "default", "value": ""}
    entry = load_card_avatars(tab_title).get(file_name)
    if entry is None:
        return {"source": "default", "value": ""}
    return entry


def set_card_avatar(tab_title: str, file_name: str, source: str, value: str = "") -> bool:
    if not tab_title or not file_name:
        return False
    mapping = load_card_avatars(tab_title)
    entry = _normalize_entry({"source": source, "value": value})
    if entry is None or entry["source"] == "default":
        mapping.pop(file_name, None)
        remove_custom_avatar_file(tab_title, file_name)
        return _write_card_avatars_to_tab(tab_title, mapping)
    if entry["source"] != "custom":
        remove_custom_avatar_file(tab_title, file_name)
    mapping[file_name] = entry
    return _write_card_avatars_to_tab(tab_title, mapping)


def remove_card_avatar(tab_title: str, file_name: str) -> None:
    if not tab_title or not file_name:
        return
    mapping = load_card_avatars(tab_title)
    if file_name not in mapping:
        remove_custom_avatar_file(tab_title, file_name)
        return
    mapping.pop(file_name, None)
    remove_custom_avatar_file(tab_title, file_name)
    _write_card_avatars_to_tab(tab_title, mapping)


def rename_card_avatar(tab_title: str, old_file_name: str, new_file_name: str) -> None:
    if not tab_title or not old_file_name or not new_file_name:
        return
    if old_file_name == new_file_name:
        return
    mapping = load_card_avatars(tab_title)
    entry = mapping.pop(old_file_name, None)
    if entry is None:
        return
    if entry.get("source") == "custom":
        old_abs = resolve_custom_abs_path(tab_title, entry.get("value") or "")
        new_rel = _custom_rel_name(new_file_name, os.path.splitext(old_abs)[1] or ".png")
        new_abs = os.path.join(custom_avatars_dir(tab_title), os.path.basename(new_rel))
        try:
            if old_abs and os.path.isfile(old_abs):
                if os.path.abspath(old_abs) != os.path.abspath(new_abs):
                    if os.path.isfile(new_abs):
                        os.remove(new_abs)
                    os.rename(old_abs, new_abs)
                entry = {"source": "custom", "value": new_rel}
        except OSError:
            pass
    mapping[new_file_name] = entry
    _write_card_avatars_to_tab(tab_title, mapping)


def _safe_stem(file_name: str) -> str:
    stem = os.path.splitext(os.path.basename(file_name or "device"))[0]
    stem = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", stem).strip("._") or "device"
    return stem[:80]


def _custom_rel_name(file_name: str, ext: str) -> str:
    ext = (ext or ".png").lower()
    if ext not in _ALLOWED_EXT:
        ext = ".png"
    return f"{_safe_stem(file_name)}{ext}"


def resolve_custom_abs_path(tab_title: str, rel_value: str) -> str:
    rel = str(rel_value or "").replace("\\", "/").lstrip("/")
    if not rel:
        return ""
    return os.path.abspath(os.path.join(custom_avatars_dir(tab_title), os.path.basename(rel)))


def remove_custom_avatar_file(tab_title: str, file_name: str) -> None:
    if not tab_title or not file_name:
        return
    directory = custom_avatars_dir(tab_title)
    stem = _safe_stem(file_name)
    try:
        for name in os.listdir(directory):
            base, ext = os.path.splitext(name)
            if base == stem and ext.lower() in _ALLOWED_EXT:
                try:
                    os.remove(os.path.join(directory, name))
                except OSError:
                    pass
    except OSError:
        pass


def validate_upload_file(path: str) -> Tuple[bool, str]:
    if not path or not os.path.isfile(path):
        return False, "文件不存在"
    ext = os.path.splitext(path)[1].lower()
    if ext not in _ALLOWED_EXT:
        return False, "仅支持 png / jpg / jpeg / webp"
    try:
        size = os.path.getsize(path)
    except OSError:
        return False, "无法读取文件"
    if size <= 0:
        return False, "文件为空"
    if size > _MAX_UPLOAD_BYTES:
        return False, "图片不能超过 2MB"
    return True, ""


def save_custom_avatar(tab_title: str, file_name: str, source_path: str) -> Tuple[bool, str]:
    """Copy upload into config/card_avatars and persist yaml. Returns (ok, error_or_rel)."""
    ok, err = validate_upload_file(source_path)
    if not ok:
        return False, err
    if not tab_title or not file_name:
        return False, "参数无效"
    ext = os.path.splitext(source_path)[1].lower()
    rel = _custom_rel_name(file_name, ext)
    dest = os.path.join(custom_avatars_dir(tab_title), os.path.basename(rel))
    try:
        remove_custom_avatar_file(tab_title, file_name)
        shutil.copy2(source_path, dest)
    except OSError as exc:
        return False, f"保存失败: {exc}"
    if not set_card_avatar(tab_title, file_name, "custom", rel):
        return False, "写入配置失败"
    return True, rel


def resolve_avatar_image_path(tab_title: str, file_name: str) -> str:
    """Absolute path used to paint the card avatar."""
    entry = get_card_avatar(tab_title, file_name)
    source = entry.get("source", "default")
    if source == "custom":
        abs_path = resolve_custom_abs_path(tab_title, entry.get("value") or "")
        if abs_path and os.path.isfile(abs_path):
            return abs_path
        return builtin_path("default")
    if source == "builtin":
        return builtin_path(entry.get("value") or "default")
    return builtin_path("default")
