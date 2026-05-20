import re

from PyQt6.QtWidgets import QWidget, QLabel, QHBoxLayout, QApplication, QMenu
from PyQt6.QtCore import Qt, pyqtSignal
from utils.logger import global_logger
from utils.log.config import config


class LogLineWidget(QWidget):
    """日志行Widget（统一实现）

    ✅ 减法优化：合并PlaintextLogLineWidget和JsonLogLineWidget为单一类

    职责：
    - 单条日志的渲染容器（支持Plaintext和JSON两种格式）
    - 统一的样式和布局
    - 支持文本选择和复制
    - 右键菜单交互
    """

    _HTML_TAG_RE = re.compile(r"<[^<]+?>")

    clicked = pyqtSignal(dict)
    copy_requested = pyqtSignal(str)

    def __init__(self, parent, log_data, formatted_content, format_type="Plaintext"):
        """
        初始化日志行widget

        Args:
            parent: 父widget（scroll_content）
            log_data: 日志数据字典
            formatted_content: 预格式化的HTML/文本内容
            format_type: 显示格式类型（"Plaintext" 或 "JSON"）
        """
        super().__init__(parent)
        self.log_data = log_data
        self.formatted_content = formatted_content
        self.format_type = format_type  # ✅ 新增：统一管理格式类型

        self._setup_ui()
        self._apply_styles()
        self._setup_context_menu()
        
        # ✅ 统一设置内容（移除子类的重复setText调用）
        self.content_label.setText(formatted_content)

    def _setup_ui(self):
        """设置UI布局"""
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(8, 2, 8, 2)
        self.layout.setSpacing(0)

        self.content_label = QLabel(self)
        self.content_label.setTextFormat(Qt.TextFormat.RichText)
        self.content_label.setWordWrap(True)
        self.content_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse |
            Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.content_label.setOpenExternalLinks(False)

        self.layout.addWidget(self.content_label)

    def _apply_styles(self):
        """应用统一样式（与 LogConfig 色板对齐，发/收左侧色条区分）"""
        accent = (
            config.COLOR_PUBLISH
            if self.log_data.get("type") == "publish"
            else config.COLOR_SUBSCRIBE
        )
        text_color = getattr(config, "COLOR_TEXT", "#c7c7c7")
        self.setStyleSheet(f"""
            LogLineWidget {{
                background-color: transparent;
                border: none;
                border-left: 3px solid {accent};
                border-bottom: 1px solid #2c3034;
                margin: 0;
                padding: 0;
            }}
            LogLineWidget:hover {{
                background-color: #282b2f;
            }}
        """)
        self.content_label.setStyleSheet(f"""
            QLabel {{
                background-color: transparent;
                color: {text_color};
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 12px;
                line-height: 1.3;
                padding: 2px 0;
            }}
        """)

    def _setup_context_menu(self):
        """
        设置右键菜单（预创建优化）
        """
        self._context_menu = QMenu(self)
        self._copy_action = self._context_menu.addAction("📋 复制日志内容")
        self._context_menu.addSeparator()
        self._copy_raw_action = self._context_menu.addAction("📄 复制原始消息")

        # 预连接信号（只连接一次）
        self._copy_action.triggered.connect(self._copy_log_content)
        self._copy_raw_action.triggered.connect(self._copy_raw_message)

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def _show_context_menu(self, position):
        """显示预创建的右键菜单"""
        try:
            self._context_menu.exec(self.mapToGlobal(position))
        except Exception as e:
            global_logger.warning(f"[LogLineWidget] 显示右键菜单失败: {e}")

    def _copy_log_content(self):
        """复制格式化后的日志内容到剪贴板"""
        try:
            clipboard = QApplication.clipboard()
            text = self._strip_html_tags(self.formatted_content)
            clipboard.setText(text)
            global_logger.debug("[LogLineWidget] 已复制日志内容到剪贴板")
            self.copy_requested.emit(text)
        except Exception as e:
            global_logger.error(f"[LogLineWidget] 复制日志内容失败: {e}")

    def _copy_raw_message(self):
        """复制原始日志消息到剪贴板"""
        try:
            clipboard = QApplication.clipboard()
            raw_message = self.log_data.get('message', '')
            clipboard.setText(raw_message)
            global_logger.debug("[LogLineWidget] 已复制原始消息到剪贴板")
            self.copy_requested.emit(raw_message)
        except Exception as e:
            global_logger.error(f"[LogLineWidget] 复制原始消息失败: {e}")

    @classmethod
    def _strip_html_tags(cls, html_text):
        """移除HTML标签，提取纯文本"""
        clean = cls._HTML_TAG_RE.sub("", html_text)
        clean = clean.replace('&nbsp;', ' ')
        clean = clean.replace('&amp;', '&')
        clean = clean.replace('&lt;', '<')
        clean = clean.replace('&gt;', '>')
        clean = clean.replace('&quot;', '"')
        return clean.strip()

    def mousePressEvent(self, event):
        """鼠标点击事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.log_data)
        super().mousePressEvent(event)

    def update_content(self, new_formatted_content):
        """
        更新显示内容（用于搜索关键词变化等场景）

        Args:
            new_formatted_content: 新的格式化内容
        """
        self.formatted_content = new_formatted_content
        self.content_label.setText(new_formatted_content)


# ✅ 减法优化：删除PlaintextLogLineWidget和JsonLogLineWidget子类
# 原因：两个子类的__init__几乎完全相同，仅差一行setText()
# 现在通过LogLineWidget的format_type参数统一管理
