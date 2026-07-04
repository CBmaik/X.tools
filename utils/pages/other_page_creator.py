from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt6.QtCore import Qt

class OtherPageCreator:
    """其他页面创建器"""
    
    @staticmethod
    def create_other_page(parent, title):
        """创建其他页面，作为空容器用于显示测点列表"""
        from utils.theme_palette import page_surface_stylesheet, text_muted

        other_page = QWidget(parent)
        other_page.setStyleSheet(page_surface_stylesheet(
            radius="border-top-left-radius: 4px; border-top-right-radius: 4px; "
                   "border-bottom-left-radius: 4px; border-bottom-right-radius: 4px;"
        ))
        
        other_page.tab_title = title
        
        other_page_layout = QVBoxLayout(other_page)
        other_page_layout.setSpacing(0)
        other_page_layout.setContentsMargins(0, 0, 0, 0)
        
        other_page.layout = other_page_layout
        
        def clear_content():
            """清空其他页面的所有内容"""
            while other_page_layout.count() > 0:
                item = other_page_layout.takeAt(0)
                widget = item.widget()
                if widget:
                    widget.deleteLater()
                else:
                    layout = item.layout()
                    if layout:
                        while layout.count() > 0:
                            sub_item = layout.takeAt(0)
                            sub_widget = sub_item.widget()
                            if sub_widget:
                                sub_widget.deleteLater()
        
        def update_content(content_widget):
            """更新其他页面的内容，先清空现有内容"""
            clear_content()
            other_page_layout.addWidget(content_widget)
        
        other_page.clear_content = clear_content
        other_page.update_content = update_content
        
        return other_page
