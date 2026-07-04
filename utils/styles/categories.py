"""样式分类常量：玻璃层 / 浅色补丁 / 重刷范围的单一来源。"""

from __future__ import annotations

from utils.theme_palette import STYLE_CATEGORIES

# 浅色模式：手工不透明补丁会覆盖玻璃，需局部重刷玻璃的分类
LIGHT_REGLASS_CATEGORIES: frozenset[str] = frozenset()

# 浅色模式：最终由不透明补丁定稿，跳过中间玻璃重刷
LIGHT_OPAQUE_FINAL_CATEGORIES: frozenset[str] = frozenset({"mqtt_page"})

# 浅色模式：滚动条在 window 补丁中已设为不透明，不再重刷玻璃
LIGHT_SKIP_REGLASS_CATEGORIES: frozenset[str] = frozenset({"scrollbar"})

__all__ = [
    "STYLE_CATEGORIES",
    "LIGHT_REGLASS_CATEGORIES",
    "LIGHT_OPAQUE_FINAL_CATEGORIES",
    "LIGHT_SKIP_REGLASS_CATEGORIES",
]
