"""浅色 palette 构建管线：手工补丁 → 定向玻璃重刷 → 不透明定稿。"""

from __future__ import annotations

from utils.styles.categories import (
    LIGHT_OPAQUE_FINAL_CATEGORIES,
    LIGHT_REGLASS_CATEGORIES,
    LIGHT_SKIP_REGLASS_CATEGORIES,
)
from utils.styles.glass_patches import apply_glass_for_category


def reglass_light_categories(light_palettes: dict) -> None:
    """扁平主题下不再重刷玻璃层。"""
    _ = light_palettes
    return


def finalize_light_palettes(light_palettes: dict, down_arrow_path: str) -> None:
    """浅色主题一次性定稿（顺序固定，避免三层互相覆盖）。"""
    from utils.styles.light_patches import (
        _patch_light_dialog_styles,
        _patch_light_file_list_styles,
        _patch_light_mode_toggle_buttons,
        _patch_light_mqtt_page_styles,
        _patch_light_publish_panel,
        _patch_light_tab_bar_styles,
        _patch_light_toolbar_buttons,
        _patch_light_window_surfaces,
    )

    down = down_arrow_path.replace("\\", "/")
    _patch_light_dialog_styles(light_palettes, down)
    _patch_light_toolbar_buttons(light_palettes)
    _patch_light_window_surfaces(light_palettes)
    _patch_light_file_list_styles(light_palettes)
    _patch_light_publish_panel(light_palettes)
    _patch_light_mode_toggle_buttons(light_palettes)
    reglass_light_categories(light_palettes)
    _patch_light_mqtt_page_styles(light_palettes, down)
    _patch_light_tab_bar_styles(light_palettes)
