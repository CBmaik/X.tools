from PyQt6.QtWidgets import QWidget

class BackgroundBlurMixin:
    """背景模糊层混入类，封装背景模糊层的创建和管理逻辑"""
    
    def init_background_blur(self, parent=None, background_style=None, border_radius=4):
        """初始化背景模糊层
        
        Args:
            parent: 父组件
            background_style: 背景样式字符串，如果为None则使用默认样式
            border_radius: 背景圆角半径
        """
        self.parent = parent
        
        # 创建背景层
        self.background_blur = QWidget(self)
        self.background_blur.setGeometry(self.rect())
        
        # 设置背景样式
        if background_style:
            self.background_style = background_style
        else:
            # 默认样式
            self.background_style = f"""
                background: #0c0c0c;
                border-radius: {border_radius}px;
            """
        
        self.background_blur.setStyleSheet(self.background_style)
        
        # 将背景层置于底层，确保不影响按钮点击事件
        self.background_blur.lower()
    

    
    def resizeEvent(self, event):
        """窗口大小变化时调整背景模糊层大小
        
        注意：如果子类重写了resizeEvent，需要调用super().resizeEvent(event)
        """
        # 检查super()是否有resizeEvent方法
        if hasattr(super(), 'resizeEvent'):
            super().resizeEvent(event)
        if hasattr(self, 'background_blur'):
            self.background_blur.setGeometry(self.rect())
