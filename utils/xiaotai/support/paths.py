"""路径管理模块"""
from __future__ import annotations

import os
from pathlib import Path

_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config")
_ASSET_PATH = os.path.join(os.path.dirname(__file__), "..", "assets")


def get_config_path() -> str:
    """获取配置目录路径"""
    os.makedirs(_CONFIG_PATH, exist_ok=True)
    return _CONFIG_PATH


def get_asset_path(name: str) -> str:
    """获取资源文件路径"""
    return os.path.join(_ASSET_PATH, name)
