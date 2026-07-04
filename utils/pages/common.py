from PyQt6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QFrame
from PyQt6.QtCore import Qt
from components.custom_button import IconButton
from utils.left_container.layout_constants import PAGE_TABLE_PAD_H
from utils.theme_styles import apply_themed_style

class PageCreatorCommon:
    """页面创建器公共功能"""
    
    @staticmethod
    def create_title_layout(parent, title, show_batch_icon=True, show_search=True):
        """创建标题布局"""
        # 创建标题区域布局（水平布局）
        title_layout = QHBoxLayout()
        title_layout.setContentsMargins(PAGE_TABLE_PAD_H, 4, PAGE_TABLE_PAD_H, 0)
        title_layout.setSpacing(8)
        
        # 添加左侧伸缩项
        title_layout.addStretch(1)
        
        # 创建文件名标签（去除扩展名）
        file_name_label = QLabel(title, parent)
        file_name_label.setObjectName("PageTitleLabel")
        apply_themed_style(file_name_label, "page_title")
        file_name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_layout.addWidget(file_name_label)
        
        # 添加右侧伸缩项
        title_layout.addStretch(1)
        
        # 添加Batch图标
        if show_batch_icon:
            batch_icon = IconButton(parent, "creatives/Batch.svg", "points_list", "batch_icon")
            batch_icon.set_min_size(24, 24)  # 设置按钮尺寸
            batch_icon.set_icon_size(16, 16)  # 设置图标大小
            batch_icon.setCursor(Qt.CursorShape.PointingHandCursor)  # 设置小手图标
            batch_icon.setToolTip("批量操作按钮")  # 添加批量操作按钮备注
            # 不添加点击事件
            title_layout.addWidget(batch_icon)
        
        # 添加搜索图标按钮
        search_btn = None
        if show_search:
            search_btn = IconButton(parent, "creatives/Search.svg", "points_list", "search_button")
            search_btn.set_min_size(24, 24)  # 设置按钮尺寸
            search_btn.set_icon_size(16, 16)  # 设置图标大小
            search_btn.setToolTip("搜索")
            title_layout.addWidget(search_btn)
        
        return title_layout, search_btn
    
    @staticmethod
    def create_divider(parent):
        """创建分割线"""
        # 添加标题与表格之间的分割线
        divider = QFrame(parent)
        divider.setObjectName("PageDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFrameShadow(QFrame.Shadow.Sunken)
        apply_themed_style(divider, "page_divider")
        divider.setFixedHeight(1)
        
        # 分割线横向铺满，上下留出与标题/内容区的呼吸间距
        divider_layout = QHBoxLayout()
        divider_layout.setContentsMargins(0, 4, 0, 8)
        divider_layout.setSpacing(0)
        divider_layout.addWidget(divider)
        
        return divider_layout
    
    @staticmethod
    def create_tab_container(parent, tab_names, initial_index=0):
        """创建标签页容器"""
        # 创建TAB页容器
        tab_container = QWidget(parent)
        tab_container.setObjectName("PageInnerTabBar")
        apply_themed_style(tab_container, "page_inner_tab_bar")
        tab_layout = QHBoxLayout(tab_container)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.setSpacing(0)
        
        # 创建TAB页按钮
        tab_buttons = []
        
        # 创建居中布局
        center_layout = QHBoxLayout()
        center_layout.addStretch(1)
        
        for i, tab_name in enumerate(tab_names):
            tab_btn = QPushButton(tab_name, tab_container)
            apply_themed_style(tab_btn, "page_inner_tab")
            tab_btn.setCheckable(True)
            tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            tab_buttons.append(tab_btn)
            center_layout.addWidget(tab_btn)
        
        center_layout.addStretch(1)
        tab_layout.addLayout(center_layout)
        
        # 默认选中对应的数据类型tab页
        if tab_buttons and 0 <= initial_index < len(tab_buttons):
            tab_buttons[initial_index].setChecked(True)
        
        return tab_container, tab_buttons
    
    @staticmethod
    def create_content_container(parent):
        """创建内容容器"""
        # 创建内容容器
        content_container = QWidget(parent)
        content_container.setObjectName("PageContentInner")
        content_container.setStyleSheet("background: transparent; border: none;")
        content_layout = QVBoxLayout(content_container)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        
        return content_container, content_layout