"""Locate and validate the pagePerformance addon directory."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Optional

DEFAULT_PORT = 17890
ADDON_NAME = "pagePerformance"
MANIFEST_NAME = "manifest.json"


@dataclass(frozen=True)
class AddonInfo:
    """Resolved addon root and launch parameters."""

    root: str
    version: str
    entry: str
    node_exe: str
    default_port: int
    browsers_path: str
    source: str  # "addons" | "dev"

    @property
    def entry_abs(self) -> str:
        return os.path.join(self.root, self.entry.replace("/", os.sep))

    @property
    def browsers_path_abs(self) -> str:
        if not self.browsers_path:
            return ""
        if os.path.isabs(self.browsers_path):
            return self.browsers_path
        return os.path.join(self.root, self.browsers_path.replace("/", os.sep))


def browsers_dir_usable(path: str) -> bool:
    """True if path looks like a Playwright browsers cache with chromium*."""
    if not path or not os.path.isdir(path):
        return False
    try:
        for name in os.listdir(path):
            if name.startswith("chromium"):
                return True
    except OSError:
        return False
    return False


def resolve_browsers_env(addon: AddonInfo) -> Optional[str]:
    """
    Absolute PLAYWRIGHT_BROWSERS_PATH to use, or None for Playwright default cache.

    Prefer addon-bundled ms-playwright when it actually contains Chromium; never
    point at an empty directory (that overrides the global cache and breaks launch).
    """
    bundled = addon.browsers_path_abs
    if browsers_dir_usable(bundled):
        return bundled
    existing = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or ""
    if existing and browsers_dir_usable(existing):
        return existing
    return None


def _runtime_base() -> str:
    from utils.path_manager import global_path_manager

    return global_path_manager.get_base_path()


def _read_manifest(root: str) -> Optional[dict]:
    path = os.path.join(root, MANIFEST_NAME)
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        return None
    return data


def _find_node(root: str, node_rel: str) -> Optional[str]:
    candidates = []
    if node_rel:
        candidates.append(os.path.join(root, node_rel.replace("/", os.sep)))
    candidates.append(os.path.join(root, "node", "node.exe"))
    candidates.append(os.path.join(root, "node", "node"))
    for c in candidates:
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    # Dev fallback: system Node on PATH
    for name in ("node.exe", "node"):
        from shutil import which

        found = which(name)
        if found:
            return found
    return None


def _validate_entry(root: str, entry: str) -> bool:
    path = os.path.join(root, entry.replace("/", os.sep))
    return os.path.isfile(path)


def _from_manifest(root: str, source: str, data: dict) -> Optional[AddonInfo]:
    entry = str(data.get("entry") or "bin/perf-server.js")
    if not _validate_entry(root, entry):
        return None
    node_rel = str(data.get("nodeRel") or "node/node.exe")
    node_exe = _find_node(root, node_rel)
    if not node_exe:
        return None
    port = int(data.get("defaultPort") or DEFAULT_PORT)
    browsers = str(data.get("browsersPath") or "ms-playwright")
    version = str(data.get("version") or "0.0.0")
    return AddonInfo(
        root=os.path.abspath(root),
        version=version,
        entry=entry,
        node_exe=node_exe,
        default_port=port,
        browsers_path=browsers,
        source=source,
    )


def _from_dev_tree(root: str) -> Optional[AddonInfo]:
    """Dev convenience: repo pagePerformance/ without full zip layout."""
    entry = "bin/perf-server.js"
    if not _validate_entry(root, entry):
        return None
    node_exe = _find_node(root, "node/node.exe")
    if not node_exe:
        return None
    version = "dev"
    pkg = os.path.join(root, "package.json")
    if os.path.isfile(pkg):
        try:
            with open(pkg, "r", encoding="utf-8") as f:
                version = str(json.load(f).get("version") or "dev")
        except Exception:
            pass
    browsers = "ms-playwright"
    local_browsers = os.path.join(root, "ms-playwright")
    # Only keep relative path when the bundled cache exists and is usable;
    # otherwise leave empty so launcher uses Playwright's default cache.
    if not browsers_dir_usable(local_browsers):
        env_browsers = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or ""
        browsers = env_browsers if browsers_dir_usable(env_browsers) else ""
    return AddonInfo(
        root=os.path.abspath(root),
        version=version,
        entry=entry,
        node_exe=node_exe,
        default_port=DEFAULT_PORT,
        browsers_path=browsers,
        source="dev",
    )


def resolve_addon(runtime_base: Optional[str] = None) -> Optional[AddonInfo]:
    """
    Resolve installed addon.

    Order:
    1. ``{runtime}/addons/pagePerformance`` with manifest (release layout)
    2. ``{runtime}/pagePerformance`` (dev tree next to / inside repo)
    """
    base = runtime_base or _runtime_base()
    release_root = os.path.join(base, "addons", ADDON_NAME)
    if os.path.isdir(release_root):
        data = _read_manifest(release_root)
        if data:
            info = _from_manifest(release_root, "addons", data)
            if info:
                return info
        # Incomplete zip extract: still try if entry + node exist
        info = _from_dev_tree(release_root)
        if info:
            return info

    dev_root = os.path.join(base, ADDON_NAME)
    if os.path.isdir(dev_root):
        data = _read_manifest(dev_root)
        if data:
            info = _from_manifest(dev_root, "dev", data)
            if info:
                return info
        return _from_dev_tree(dev_root)

    return None


def install_hint(runtime_base: Optional[str] = None) -> str:
    base = runtime_base or _runtime_base()
    target = os.path.join(base, "addons", ADDON_NAME)
    return (
        "未检测到页面性能外挂组件。\n\n"
        "请下载 pagePerformance-addon.zip，解压到：\n"
        f"{target}\n\n"
        "解压后应存在 manifest.json 与 bin/perf-server.js。"
    )
