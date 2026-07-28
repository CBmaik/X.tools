"""First-run onboarding preference (packaged EXE only)."""
from __future__ import annotations

import json
import os
import sys
from typing import Optional

_PREF_KEY = "onboarding_completed"
_PAGE_STEMS = (
    "creatives/onboarding/01_auto",
    "creatives/onboarding/02_manual",
    "creatives/onboarding/03_edge_connect",
    "creatives/onboarding/04_app_points",
    "creatives/onboarding/05_welcome",
)
_PAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")

_completed_cache: Optional[bool] = None


def _config_path() -> str:
    from utils.path_manager import global_path_manager

    return os.path.join(global_path_manager.get_config_path(), "app_preferences.json")


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def invalidate_onboarding_pref_cache() -> None:
    global _completed_cache
    _completed_cache = None


def is_onboarding_completed() -> bool:
    global _completed_cache
    if _completed_cache is not None:
        return _completed_cache
    path = _config_path()
    completed = False
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as file:
                data = json.load(file)
            if isinstance(data, dict):
                completed = bool(data.get(_PREF_KEY, False))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            completed = False
    _completed_cache = completed
    return completed


def mark_onboarding_completed() -> None:
    """Merge onboarding_completed=true into app_preferences.json."""
    path = _config_path()
    data: dict = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as file:
                loaded = json.load(file)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, json.JSONDecodeError):
            data = {}
    data[_PREF_KEY] = True
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
    except OSError:
        pass
    invalidate_onboarding_pref_cache()
    global _completed_cache
    _completed_cache = True


def _resolve_page_candidate(stem: str) -> Optional[str]:
    """Prefer lossless PNG, then fall back to JPEG for the same stem."""
    from utils.path_manager import global_path_manager

    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, ".."))
    for ext in _PAGE_EXTENSIONS:
        rel = f"{stem}{ext}"
        candidate = global_path_manager.get_resource_path(rel)
        if candidate and os.path.isfile(candidate):
            return candidate
        fallback = os.path.join(root, *rel.split("/"))
        if os.path.isfile(fallback):
            return fallback
    return None


def resolve_onboarding_page_paths() -> list[str]:
    """Return absolute paths for guide pages that exist on disk."""
    paths: list[str] = []
    try:
        for stem in _PAGE_STEMS:
            resolved = _resolve_page_candidate(stem)
            if resolved:
                paths.append(resolved)
    except Exception:
        return []
    return paths


def should_show_onboarding(*, require_frozen: bool = True) -> bool:
    """True when packaged first-run guide should appear."""
    if require_frozen and not _is_frozen():
        return False
    if is_onboarding_completed():
        return False
    return len(resolve_onboarding_page_paths()) >= 1
