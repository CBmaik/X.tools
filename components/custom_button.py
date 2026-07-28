from PyQt6.QtWidgets import QGraphicsOpacityEffect, QPushButton, QHBoxLayout
from PyQt6.QtCore import Qt, QSize
from collections import OrderedDict

from components.ui_core_abstract import UiCoreAbstract, IconCoreAbstract

_ICON_CACHE_MAX = 128
_icon_cache: OrderedDict[str, object] = OrderedDict()


def _icon_cache_key(icon_path: str, size: QSize) -> str:
    return f"{icon_path}_{size.width()}x{size.height()}"


def _store_icon_cache(key: str, value: object) -> None:
    _icon_cache[key] = value
    _icon_cache.move_to_end(key)
    while len(_icon_cache) > _ICON_CACHE_MAX:
        _icon_cache.popitem(last=False)


class CustomButton(QPushButton, UiCoreAbstract):
    """自定义按钮基类，封装按钮的通用功能"""
    
    def __init__(self, parent=None, text="", style_category="button", style_name="default"):
        QPushButton.__init__(self, text, parent)
        UiCoreAbstract.__init__(self, parent)
        self.style_category = style_category
        self.style_name = style_name
        
        # 初始化默认属性
        self.set_cursor(self)
        self.set_focus_policy(self)
        self.apply_style(self, style_category, style_name)
    
    def apply_theme(self):
        """主题切换后重新应用按钮样式与 SVG 图标色。"""
        self.apply_style(self, self.style_category, self.style_name)
        icon_path = getattr(self, "icon_path", None)
        if icon_path and str(icon_path).lower().endswith(".svg"):
            if hasattr(self, "svg_widget") and self.svg_widget is not None:
                from utils.svg_theme import load_themed_svg_widget

                load_themed_svg_widget(self.svg_widget, icon_path)
            elif icon_path:
                self._icon_loaded = False
                from PyQt6.QtCore import QTimer

                QTimer.singleShot(0, self._lazy_load_icon)
    
    def set_min_size(self, width, height):
        """设置按钮最小大小"""
        self.setMinimumSize(width, height)

class IconButton(CustomButton, IconCoreAbstract):
    """图标按钮类，支持PNG和SVG图标"""
    
    def __init__(self, parent=None, icon_path="", style_category="button", style_name="default"):
        # 使用路径管理器获取图标文件的绝对路径
        if icon_path:
            icon_path = self.get_icon_path(icon_path)
        
        CustomButton.__init__(self, parent, "", style_category, style_name)
        IconCoreAbstract.__init__(self, parent)
        self.icon_path = icon_path
        self.icon_size = QSize(16, 16)
        self._icon_loaded = False
        self._nav_active = True

        # 延迟加载图标
        if icon_path:
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self._lazy_load_icon)

    def set_nav_emphasis(self, active: bool) -> None:
        """Sidebar nav: active=full color, inactive=grey/muted."""
        self._nav_active = bool(active)
        if self._icon_loaded:
            self._apply_nav_emphasis()

    def _nav_opacity(self) -> float:
        if self._nav_active and self.isEnabled():
            return 1.0
        if not self.isEnabled():
            return 0.32
        return 0.52

    def _apply_nav_emphasis(self) -> None:
        if not self.icon_path:
            return
        if str(self.icon_path).lower().endswith(".svg"):
            widget = getattr(self, "svg_widget", None)
            if widget is None:
                return
            effect = widget.graphicsEffect()
            if not isinstance(effect, QGraphicsOpacityEffect):
                effect = QGraphicsOpacityEffect(widget)
                widget.setGraphicsEffect(effect)
            effect.setOpacity(self._nav_opacity())
            return

        from utils.icon_emphasis import nav_png_icon

        active = bool(self._nav_active and self.isEnabled())
        icon = nav_png_icon(
            self.icon_path,
            self.icon_size,
            active=active,
            disabled=not self.isEnabled(),
        )
        if icon is not None:
            self.setIcon(icon)
            self.setIconSize(self.icon_size)

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        if self._icon_loaded:
            self._apply_nav_emphasis()

    def apply_theme(self):
        super().apply_theme()
        if self._icon_loaded:
            self._apply_nav_emphasis()

    def _lazy_load_icon(self):
        """延迟加载图标"""
        if self._icon_loaded or not self.icon_path:
            return
        
        # 检查缓存
        cache_key = _icon_cache_key(self.icon_path, self.icon_size)
        if cache_key in _icon_cache:
            if self.icon_path.endswith(".svg"):
                self._init_svg_icon()
            else:
                icon = _icon_cache[cache_key]
                self.setIcon(icon)
                self.setIconSize(self.icon_size)
            self._icon_loaded = True
            self._apply_nav_emphasis()
            return
        
        # 加载图标
        if self.icon_path.endswith(".svg"):
            self._init_svg_icon()
        else:
            self._init_png_icon()
        self._icon_loaded = True
        self._apply_nav_emphasis()

    def _init_png_icon(self):
        """初始化PNG图标"""
        try:
            icon = self.create_png_icon(self.icon_path, self.icon_size)
            if icon:
                cache_key = _icon_cache_key(self.icon_path, self.icon_size)
                _store_icon_cache(cache_key, icon)
                self.setIcon(icon)
                self.setIconSize(self.icon_size)
        except Exception as e:
            print(f"Failed to load PNG icon: {self.icon_path}, error: {e}")

    def _init_svg_icon(self):
        """初始化SVG图标"""
        try:
            # 检查是否已经有布局
            if not hasattr(self, 'icon_layout'):
                # 创建一个新的布局来放置SVG图标
                self.icon_layout = QHBoxLayout(self)
                self.icon_layout.setSpacing(0)
                self.icon_layout.setContentsMargins(0, 0, 0, 0)
            else:
                # 清空布局
                while self.icon_layout.count() > 0:
                    item = self.icon_layout.takeAt(0)
                    if item.widget():
                        item.widget().deleteLater()
            
            # 创建SVG组件
            self.svg_widget, _ = self.create_svg_icon(self.icon_path, self.icon_size)
            if self.svg_widget:
                cache_key = _icon_cache_key(self.icon_path, self.icon_size)
                _store_icon_cache(cache_key, (self.icon_path, self.icon_size))
                # 将SVG组件添加到布局
                self.icon_layout.addWidget(self.svg_widget, 0, Qt.AlignmentFlag.AlignCenter)
                self._apply_nav_emphasis()
        except Exception as e:
            print(f"Failed to load SVG icon: {self.icon_path}, error: {e}")

    def set_icon_size(self, width, height):
        """设置图标大小"""
        self.icon_size = QSize(width, height)
        
        if hasattr(self, 'icon_path') and self.icon_path:
            if self.icon_path.endswith(".svg") and hasattr(self, 'svg_widget'):
                self.svg_widget.setFixedSize(self.icon_size)
            else:
                self.setIconSize(self.icon_size)
            if self._icon_loaded:
                self._apply_nav_emphasis()

    def update_icon(self, icon_path):
        """更新图标"""
        # 使用路径管理器获取图标文件的绝对路径
        icon_path = self.get_icon_path(icon_path)
        
        self.icon_path = icon_path
        
        if icon_path.endswith(".svg"):
            if hasattr(self, 'svg_widget'):
                try:
                    from utils.svg_theme import load_themed_svg_widget

                    load_themed_svg_widget(self.svg_widget, icon_path)
                except Exception as e:
                    print(f"Failed to load SVG icon: {self.icon_path}, error: {e}")
            else:
                self._init_svg_icon()
        else:
            if hasattr(self, 'svg_widget'):
                # 如果之前是SVG图标，移除SVG组件并切换到PNG图标
                self.svg_widget.deleteLater()
                delattr(self, 'svg_widget')
            self._init_png_icon()

class TextIconButton(CustomButton, IconCoreAbstract):
    """带文本和图标的按钮类，图标显示在文本左侧"""
    
    def __init__(self, parent=None, text="", icon_path="", style_category="button", style_name="default"):
        # 使用路径管理器获取图标文件的绝对路径
        if icon_path:
            icon_path = self.get_icon_path(icon_path)
        
        CustomButton.__init__(self, parent, text, style_category, style_name)
        IconCoreAbstract.__init__(self, parent)
        self.icon_path = icon_path
        self.icon_size = QSize(16, 16)
        self._icon_loaded = False
        
        # 延迟加载图标
        if icon_path:
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self._lazy_load_icon)
    
    def set_icon_size(self, width, height):
        """设置图标大小"""
        self.icon_size = QSize(width, height)
        self.setIconSize(self.icon_size)
    
    def _lazy_load_icon(self):
        """延迟加载图标"""
        if self._icon_loaded or not self.icon_path:
            return
        
        # 检查缓存
        cache_key = _icon_cache_key(self.icon_path, self.icon_size)
        if cache_key in _icon_cache:
            icon = _icon_cache[cache_key]
            self.setIcon(icon)
            self.setIconSize(self.icon_size)
            self._icon_loaded = True
            return
        
        # 加载图标
        try:
            icon = self.create_png_icon(self.icon_path, self.icon_size)
            if icon:
                cache_key = _icon_cache_key(self.icon_path, self.icon_size)
                _store_icon_cache(cache_key, icon)
                self.setIcon(icon)
                self.setIconSize(self.icon_size)
        except Exception as e:
            print(f"Failed to load icon: {self.icon_path}, error: {e}")
        self._icon_loaded = True

    def update_icon(self, icon_path):
        """更新图标"""
        # 使用路径管理器获取图标文件的绝对路径
        icon_path = self.get_icon_path(icon_path)
        
        self.icon_path = icon_path
        self._icon_loaded = False
        
        # 延迟加载图标
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, self._lazy_load_icon)
