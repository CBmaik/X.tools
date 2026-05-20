from PyQt6.QtWidgets import QLineEdit


class TrimmedLineEdit(QLineEdit):
    """自动去除空格的输入框组件
    
    继承自 QLineEdit，自动对输入内容进行 trim 处理：
    - text() 方法返回 trim 后的值
    - displayText() 方法返回 trim 后的值
    - 保持原有功能完全兼容
    """
    
    def __init__(self, parent=None):
        """初始化 TrimmedLineEdit
        
        Args:
            parent: 父窗口
        """
        super().__init__(parent)
        self._last_trimmed_text = ""
        
    def text(self) -> str:
        """获取输入框内容，自动去除首尾空格
        
        Returns:
            trim 后的文本内容
        """
        raw_text = super().text()
        if raw_text is None:
            return ""
        trimmed = raw_text.strip()
        return trimmed
    
    def displayText(self) -> str:
        """获取显示文本，自动去除首尾空格
        
        Returns:
            trim 后的显示文本
        """
        raw_text = super().displayText()
        if raw_text is None:
            return ""
        trimmed = raw_text.strip()
        return trimmed
    
    def trim_and_set(self, text: str) -> None:
        """设置文本，自动去除首尾空格
        
        Args:
            text: 要设置的文本
        """
        trimmed_text = str(text).strip() if text else ""
        self.setText(trimmed_text)
    
    def get_raw_text(self) -> str:
        """获取原始文本（不进行 trim）
        
        Returns:
            原始文本内容
        """
        return super().text()
    
    def insertFromMimeData(self, source):
        """处理粘贴事件
        
        Args:
            source: 粘贴的数据
        """
        # 获取粘贴的文本
        text = source.text()
        if text:
            # 去除空格
            text = text.strip()
            # 检查是否是ProductKey字段
            # 这里通过父控件的字段名来判断
            parent = self.parent()
            if parent and hasattr(parent, 'fields'):
                for field_name, widget in parent.fields.items():
                    if widget == self and field_name == 'product_key':
                        # 限制长度为5位
                        text = text[:5]
                        break
            # 创建新的MimeData
            from PyQt6.QtCore import QMimeData
            new_mime = QMimeData()
            new_mime.setText(text)
            # 调用父类方法
            super().insertFromMimeData(new_mime)
        else:
            super().insertFromMimeData(source)
