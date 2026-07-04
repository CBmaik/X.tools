"""按分类拆分的 QSS 样式模块（按需加载）。"""

from __future__ import annotations

from importlib import import_module

from utils.theme_palette import STYLE_CATEGORIES


def load_category_styles(
    category: str,
    *,
    down_arrow_path: str,
    calendar_path: str,
) -> dict[str, str]:
    if category not in STYLE_CATEGORIES:
        raise KeyError(f"Unknown style category: {category}")
    module = import_module(f"utils.styles.{category}")
    builder = getattr(module, "build_styles")
    return builder(down_arrow_path=down_arrow_path, calendar_path=calendar_path)
