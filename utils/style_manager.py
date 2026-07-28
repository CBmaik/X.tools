"""样式管理：按分类懒加载 QSS，支持深/浅主题切换。"""

from __future__ import annotations

from utils.path_manager import global_path_manager
from utils.styles import load_category_styles
from utils.styles.light_patches import apply_light_patches
from utils.theme_palette import STYLE_CATEGORIES, transform_style_dict


class StyleManager:
    """集中管理 UI 样式；各分类在首次 get_style 时加载。"""

    def __init__(self) -> None:
        self._down_arrow_path = global_path_manager.get_icon_path("down_arrow.svg").replace("\\", "/")
        self._dark_palettes: dict[str, dict[str, str]] = {}
        self._light_palettes: dict[str, dict[str, str]] = {}
        self._is_dark_mode = True
        self._light_patches_applied = False

    def _ensure_category(self, category: str) -> None:
        if category in self._dark_palettes:
            return
        dark = load_category_styles(
            category,
            down_arrow_path=self._down_arrow_path,
            calendar_path=self._down_arrow_path,
        )
        self._dark_palettes[category] = dark
        light = transform_style_dict(dark)
        self._light_palettes[category] = light
        self._sync_category_attr(category)

    def _ensure_all_categories(self) -> None:
        for category in STYLE_CATEGORIES:
            self._ensure_category(category)

    def _sync_category_attr(self, category: str) -> None:
        palette = self._dark_palettes if self._is_dark_mode else self._light_palettes
        styles = palette.get(category)
        if styles is not None:
            setattr(self, f"{category}_styles", styles)

    def _apply_loaded_palette(self) -> None:
        for category in self._dark_palettes:
            self._sync_category_attr(category)

    @property
    def is_dark_mode(self) -> bool:
        return self._is_dark_mode

    def preload_light_palettes(self) -> None:
        """空闲时预计算浅色样式，避免首次切换卡顿。

        在启动后延迟调用（QTimer.singleShot），使 set_dark_mode(False)
        时无需再做 transform_style_to_light + apply_light_patches 的重计算。
        """
        if self._light_patches_applied:
            return
        try:
            self._ensure_all_categories()
            apply_light_patches(self._light_palettes, self._down_arrow_path)
            self._light_patches_applied = True
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("预计算浅色样式失败")

    def invalidate_light_patches(self) -> None:
        """重置浅色 patch 标记，下次切到浅色时会重新应用 patch。

        在开发或运行时修改 design_tokens / light_patches 后调用，
        再执行 set_dark_mode(False) 或主题切换即可重刷浅色 QSS。
        """
        self._light_patches_applied = False
        if self._light_palettes:
            for category in STYLE_CATEGORIES:
                if category in self._dark_palettes:
                    self._light_palettes[category] = transform_style_dict(
                        self._dark_palettes[category]
                    )

    def set_dark_mode(self, is_dark: bool) -> None:
        if is_dark == self._is_dark_mode:
            return
        try:
            if not is_dark:
                self._ensure_all_categories()
                if not self._light_patches_applied:
                    apply_light_patches(self._light_palettes, self._down_arrow_path)
                    self._light_patches_applied = True
            self._is_dark_mode = is_dark
            self._apply_loaded_palette()
        except Exception as e:
            from utils.logger import global_logger
            global_logger.exception("切换主题失败: %s", e)

    def get_style(self, category: str, style_name: str, default: str = "") -> str:
        if category not in STYLE_CATEGORIES:
            return default
        self._ensure_category(category)
        palette = self._dark_palettes if self._is_dark_mode else self._light_palettes
        return palette.get(category, {}).get(style_name, default)


try:
    global_style_manager = StyleManager()
except Exception as e:
    print(f"[ERROR] Failed to initialize StyleManager: {e}")

    class FallbackStyleManager:
        def get_style(self, category, style_name, default=""):
            return default

        @property
        def is_dark_mode(self) -> bool:
            return True

        def set_dark_mode(self, is_dark: bool) -> None:
            pass

    global_style_manager = FallbackStyleManager()
