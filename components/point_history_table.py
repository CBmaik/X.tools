from PyQt6.QtWidgets import QTableWidgetItem, QVBoxLayout, QWidget, QHBoxLayout, QPushButton, QLabel
from PyQt6.QtCore import Qt, pyqtSlot
from utils.qt_font_utils import bold_header_font_for_widget
from utils.async_task import global_task_manager
from components.table_base import TableBase

class PointHistoryTable(QWidget):
    """测点历史数据表格组件"""
    
    def __init__(self, parent=None, tab_title=None, file_name=None, point_key=None, point_name=None):
        super().__init__(parent)
        self.parent = parent
        self.tab_title = tab_title
        self.file_name = file_name
        self.point_key = point_key
        self.point_name = point_name
        
        # 搜索相关属性
        self.search_text = ""
        
        # 时间区间相关属性
        self.start_time = None
        self.end_time = None
        
        # 分页相关属性
        self.page = 1
        self.page_size = 100
        self.total_count = 0
        self.total_pages = 0
        
        # 虚拟滚动相关属性
        self.history_data = []  # 历史数据缓存
        # 当前筛选条件下的全量测点历史（用于翻页，避免每页重复扫库）
        self._full_series = None
        self._expected_key = None

        # 初始化UI
        self.init_ui()
        
        # 初始化信号连接
        self.init_signals()
        
        # 异步填充历史数据
        self.load_history_data_async()
    
    def init_ui(self):
        """初始化UI布局"""
        # 创建主垂直布局
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(10)
        
        # 初始化表格，使用TableBase
        self.table = TableBase(self, points_data=[], columns_count=3)
        # 设置表头
        self.table.setHorizontalHeaderLabels(['序号', '时间', '数值'])
        header = self.table.horizontalHeader()
        header.setFont(bold_header_font_for_widget(self.table, min_pt=10, fallback_pt=12))
        main_layout.addWidget(self.table)
        
        # 初始化加载状态标签
        self.loading_label = QLabel("加载中...", self)
        self.loading_label.setStyleSheet("color: white; font-size: 12px; padding: 5px;")
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loading_label.hide()  # 默认隐藏
        main_layout.addWidget(self.loading_label)
        
        # 初始化分页控件
        self.init_pagination()
        main_layout.addLayout(self.pagination_layout)
    
    def init_pagination(self):
        """初始化分页控件"""
        self.pagination_layout = QHBoxLayout()
        self.pagination_layout.setContentsMargins(0, 0, 0, 0)
        self.pagination_layout.setSpacing(8)
        
        # 添加左侧伸缩项，实现分页器居中
        self.pagination_layout.addStretch(1)
        
        # 上一页按钮
        self.prev_btn = QPushButton("上一页", self)
        self.prev_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: white;
                border: none;
                padding: 4px 8px;
                font-size: 12px;
                min-height: 20px;
            }
            QPushButton:hover {
                color: rgba(255, 255, 255, 0.8);
            }
            QPushButton:disabled {
                color: rgba(255, 255, 255, 0.4);
            }
        """)
        self.prev_btn.clicked.connect(self.on_prev_page)
        self.pagination_layout.addWidget(self.prev_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        
        # 页码显示
        self.page_label = QLabel(f"第 {self.page} 页 / 共 -- 页", self)
        self.page_label.setStyleSheet("color: white; font-size: 12px;")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pagination_layout.addWidget(self.page_label, 0, Qt.AlignmentFlag.AlignVCenter)
        
        # 下一页按钮
        self.next_btn = QPushButton("下一页", self)
        self.next_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: white;
                border: none;
                padding: 4px 8px;
                font-size: 12px;
                min-height: 20px;
            }
            QPushButton:hover {
                color: rgba(255, 255, 255, 0.8);
            }
            QPushButton:disabled {
                color: rgba(255, 255, 255, 0.4);
            }
        """)
        self.next_btn.clicked.connect(self.on_next_page)
        self.pagination_layout.addWidget(self.next_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        
        # 总记录数显示
        self.total_label = QLabel(f"共 -- 条记录", self)
        self.total_label.setStyleSheet("color: white; font-size: 12px;")
        self.total_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.pagination_layout.addWidget(self.total_label, 0, Qt.AlignmentFlag.AlignVCenter)
        
        # 添加右侧伸缩项，实现分页器居中
        self.pagination_layout.addStretch(1)
    
    def init_signals(self):
        """初始化信号连接"""
        # 连接异步任务完成信号
        global_task_manager.signal.history_loaded.connect(self.on_history_loaded)

    def _slice_from_full_series(self):
        """从已缓存的全量序列中切当前页。"""
        if not self._full_series:
            return
        off = (self.page - 1) * self.page_size
        self.history_data = self._full_series[off : off + self.page_size]
        self.fill_history_data()
        self.update_pagination_info()
    
    def format_timestamp(self, timestamp):
        """将时间戳转换为年月日时分秒格式，使用TableBase提供的方法"""
        return self.table.format_timestamp(timestamp)
    
    def load_history_data_async(self):
        """异步加载历史数据"""
        self._expected_key = (
            self.tab_title,
            self.file_name,
            self.point_key,
            self.search_text or "",
            self.start_time,
            self.end_time,
        )
        self._full_series = None

        # 禁用分页按钮，防止重复点击
        self.prev_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        
        # 显示加载状态
        self.loading_label.show()
        
        # 发送异步加载请求
        global_task_manager.load_history_data(
            self.tab_title, 
            self.file_name, 
            self.point_key,
            self.page,
            self.page_size,
            self.search_text,
            self.start_time,
            self.end_time
        )
        

    
    def set_search_text(self, search_text):
        """设置搜索文本并重新加载数据
        
        Args:
            search_text: 搜索文本
        """
        self.search_text = search_text
        self.page = 1  # 搜索时重置到第一页
        self.load_history_data_async()
    
    def set_time_range(self, start_time, end_time):
        """设置时间区间并重新加载数据
        
        Args:
            start_time: 开始时间，类型为float（时间戳）
            end_time: 结束时间，类型为float（时间戳）
        """
        self.start_time = start_time
        self.end_time = end_time
        self.page = 1  # 时间区间变化时重置到第一页
        self.load_history_data_async()
    
    @pyqtSlot(dict, int, int)
    def on_history_loaded(self, data, page, total_count):
        """历史数据加载完成回调"""
        # 隐藏加载状态
        self.loading_label.hide()

        if data.get("_filter_key") != self._expected_key:
            return

        # 确保是当前页面的数据（快速切换筛选时丢弃过期结果）
        if page != self.page:
            return

        # 更新总记录数和总页数
        self.total_count = total_count
        self.total_pages = (self.total_count + self.page_size - 1) // self.page_size if self.page_size else 0

        # 全量序列 + 当前页数据
        series = data.get("full_series")
        if series is not None:
            self._full_series = series
        self.history_data = data.get("history_data", [])

        # 填充历史数据到表格
        self.fill_history_data()

        # 更新分页信息
        self.update_pagination_info()
    
    def fill_history_data(self):
        """填充历史数据到表格（每页最多 page_size 条，直接全量填充避免 rowAt 误判导致空白行）"""
        n = len(self.history_data)
        self.table.setRowCount(n)
        if n == 0:
            return
        for row in range(n):
            self._fill_row_data(row, self.history_data[row])
        self.table.set_row_heights(40)
    
    def _fill_row_data(self, row, data):
        """填充单行数据"""
        # 序号列
        index_item = QTableWidgetItem(str(row + 1 + (self.page - 1) * self.page_size))
        index_item.setFlags(index_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 0, index_item)
        
        # 时间列
        formatted_time = self.format_timestamp(data['ts'])
        time_item = QTableWidgetItem(formatted_time)
        time_item.setFlags(time_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 1, time_item)
        
        # 数值列
        val_item = QTableWidgetItem(str(data['val']))
        val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 2, val_item)

    def on_prev_page(self):
        """上一页按钮点击事件"""
        if self.page > 1:
            self.page -= 1
            if self._full_series is not None:
                self._slice_from_full_series()
            else:
                self.load_history_data_async()

    def on_next_page(self):
        """下一页按钮点击事件"""
        if self.page < self.total_pages:
            self.page += 1
            if self._full_series is not None:
                self._slice_from_full_series()
            else:
                self.load_history_data_async()

    def update_pagination_info(self):
        """更新分页信息显示"""
        # 更新页码显示
        self.page_label.setText(f"第 {self.page} 页 / 共 {self.total_pages} 页")

        # 更新总记录数显示
        self.total_label.setText(f"共 {self.total_count} 条记录")

        # 更新按钮状态
        self.prev_btn.setEnabled(self.page > 1)
        self.next_btn.setEnabled(self.page < self.total_pages)

    def cleanup(self):
        """
        清理所有资源
        """
        try:
            from utils.logger import global_logger
            global_logger.debug("开始清理测点历史数据表格资源")
            
            try:
                global_task_manager.signal.history_loaded.disconnect(self.on_history_loaded)
            except TypeError:
                pass
            
            if hasattr(self, 'prev_btn') and self.prev_btn is not None:
                try:
                    self.prev_btn.clicked.disconnect()
                except TypeError:
                    pass
            
            if hasattr(self, 'next_btn') and self.next_btn is not None:
                try:
                    self.next_btn.clicked.disconnect()
                except TypeError:
                    pass
            
            if hasattr(self, 'table') and self.table is not None:
                try:
                    self.table.cleanup_custom_scrollbars()
                except Exception:
                    pass
                try:
                    self.table.clear()
                except Exception:
                    pass
            
            self.parent = None
            self.tab_title = None
            self.file_name = None
            self.point_key = None
            self.point_name = None

            global_logger.debug("测点历史数据表格资源清理完成")
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"清理测点历史数据表格资源失败: {e}")
