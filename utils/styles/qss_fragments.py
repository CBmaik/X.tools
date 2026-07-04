"""可复用 QSS 片段与样式 dict 辅助（玻璃/浅色补丁共用）。"""

from __future__ import annotations

import re


def down_arrow_from_styles(styles: dict, key: str) -> str:
    """从已有 QSS 条目中提取 url(...) 箭头资源路径。"""
    match = re.search(r"url\(([^)]+)\)", styles.get(key, ""))
    if not match:
        return ""
    return match.group(1).strip().strip("'\"")
