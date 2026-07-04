from datetime import datetime

from PyQt6.QtWidgets import (
    QTableView,
    QVBoxLayout,
    QWidget,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QHeaderView,
)
from PyQt6.QtCore import Qt, pyqtSlot

from components.custom_scrollbar import CustomScrollBar
from components.table.history_table_model import HistoryTableModel
from components.table_core_abstract import apply_table_view_chrome
from utils.qt_font_utils import bold_header_font_for_widget
from utils.left_container.layout_constants import PAGE_TABLE_PAD_H
from utils.async_task import global_task_manager


class PointHistoryTable(QWidget):
    """测点历史数据表格组件"""

    def __init__(self, parent=None, tab_title=None, file_name=None, point_key=None, point_name=None):
        super().__init__(parent)
        self.parent = parent
        self.tab_title = tab_title
        self.file_name = file_name
        self.point_key = point_key
        self.point_name = point_name

        self.search_text = ""
        self.start_time = None
        self.end_time = None

        self.page = 1
        self.page_size = 100
        self.total_count = 0
        self.total_pages = 0

        self.history_data = []
        self._full_series = None
        self._expected_key = None

        self.init_ui()
        self.init_signals()
        self.load_history_data_async()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 20)
        main_layout.setSpacing(8)

        self.table = QTableView(self)
        self._history_model = HistoryTableModel(["序号", "时间", "数值"], self.table)
        self.table.setModel(self._history_model)
        self._apply_table_chrome()
        main_layout.addWidget(self.table)

        self.loading_label = QLabel("加载中...", self)
        from utils.theme_styles import apply_themed_style

        apply_themed_style(self.loading_label, "caption_label")
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loading_label.hide()
        main_layout.addWidget(self.loading_label)

        self.init_pagination()
        main_layout.addLayout(self.pagination_layout)

    def _apply_table_chrome(self) -> None:
        apply_table_view_chrome(self.table)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)

        header = self.table.horizontalHeader()
        header.setFont(bold_header_font_for_widget(self.table, min_pt=10, fallback_pt=12))
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        vbar = CustomScrollBar(Qt.Orientation.Vertical, self.table)
        hbar = CustomScrollBar(Qt.Orientation.Horizontal, self.table)
        self.table.setVerticalScrollBar(vbar)
        self.table.setHorizontalScrollBar(hbar)

    def init_pagination(self):
        self.pagination_layout = QHBoxLayout()
        self.pagination_layout.setContentsMargins(PAGE_TABLE_PAD_H, 4, PAGE_TABLE_PAD_H, 0)
        self.pagination_layout.setSpacing(10)

        self.pagination_layout.addStretch(1)

        self.prev_btn = QPushButton("上一页", self)
        from utils.theme_styles import apply_themed_style

        apply_themed_style(self.prev_btn, "pagination_button")
        self.prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prev_btn.clicked.connect(self.on_prev_page)
        self.pagination_layout.addWidget(self.prev_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.page_label = QLabel(f"第 {self.page} 页 / 共 -- 页", self)
        self.page_label.setObjectName("HistoryPaginationStatus")
        apply_themed_style(self.page_label, "caption_label")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pagination_layout.addWidget(self.page_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.next_btn = QPushButton("下一页", self)
        apply_themed_style(self.next_btn, "pagination_button")
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.clicked.connect(self.on_next_page)
        self.pagination_layout.addWidget(self.next_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.total_label = QLabel("共 -- 条记录", self)
        self.total_label.setObjectName("HistoryPaginationTotal")
        apply_themed_style(self.total_label, "caption_label")
        self.total_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.pagination_layout.addWidget(self.total_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.pagination_layout.addStretch(1)

    def apply_theme(self) -> None:
        from utils.theme_styles import caption_label_stylesheet, refresh_themed_widgets, themed_stylesheet

        apply_table_view_chrome(self.table)
        if hasattr(self, "_history_model"):
            self._history_model.apply_theme()
        caption = caption_label_stylesheet()
        self.loading_label.setStyleSheet(caption)
        self.page_label.setStyleSheet(caption)
        self.total_label.setStyleSheet(caption)
        pagination = themed_stylesheet("pagination_button")
        self.prev_btn.setStyleSheet(pagination)
        self.next_btn.setStyleSheet(pagination)
        refresh_themed_widgets(self)

    def init_signals(self):
        global_task_manager.signal.history_loaded.connect(self.on_history_loaded)

    def _slice_from_full_series(self):
        if not self._full_series:
            return
        off = (self.page - 1) * self.page_size
        self.history_data = self._full_series[off : off + self.page_size]
        self.fill_history_data()
        self.update_pagination_info()

    @staticmethod
    def format_timestamp(timestamp):
        if not timestamp:
            return ""

        try:
            if isinstance(timestamp, str):
                ts = float(timestamp.strip())
            else:
                ts = float(timestamp)
            if ts > 10**12:
                ts = ts / 1000.0
            return datetime.fromtimestamp(ts).strftime("%m-%d %H:%M:%S")
        except Exception:
            return ""

    def load_history_data_async(self):
        self._expected_key = (
            self.tab_title,
            self.file_name,
            self.point_key,
            self.search_text or "",
            self.start_time,
            self.end_time,
        )
        self._full_series = None

        self.prev_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        self.loading_label.show()

        global_task_manager.load_history_data(
            self.tab_title,
            self.file_name,
            self.point_key,
            self.page,
            self.page_size,
            self.search_text,
            self.start_time,
            self.end_time,
        )

    def set_search_text(self, search_text):
        self.search_text = search_text
        self.page = 1
        self.load_history_data_async()

    def set_time_range(self, start_time, end_time):
        self.start_time = start_time
        self.end_time = end_time
        self.page = 1
        self.load_history_data_async()

    @pyqtSlot(dict, int, int)
    def on_history_loaded(self, data, page, total_count):
        self.loading_label.hide()

        if data.get("_filter_key") != self._expected_key:
            return
        if page != self.page:
            return

        self.total_count = total_count
        self.total_pages = (self.total_count + self.page_size - 1) // self.page_size if self.page_size else 0

        series = data.get("full_series")
        if series is not None:
            self._full_series = series
        self.history_data = data.get("history_data", [])

        self.fill_history_data()
        self.update_pagination_info()

    def fill_history_data(self):
        rows = []
        base_index = (self.page - 1) * self.page_size
        for offset, data in enumerate(self.history_data):
            rows.append(
                [
                    str(base_index + offset + 1),
                    self.format_timestamp(data.get("ts")),
                    str(data.get("val", "")),
                ]
            )
        self._history_model.set_rows(rows)

    def on_prev_page(self):
        if self.page > 1:
            self.page -= 1
            if self._full_series is not None:
                self._slice_from_full_series()
            else:
                self.load_history_data_async()

    def on_next_page(self):
        if self.page < self.total_pages:
            self.page += 1
            if self._full_series is not None:
                self._slice_from_full_series()
            else:
                self.load_history_data_async()

    def update_pagination_info(self):
        self.page_label.setText(f"第 {self.page} 页 / 共 {self.total_pages} 页")
        self.total_label.setText(f"共 {self.total_count} 条记录")
        self.prev_btn.setEnabled(self.page > 1)
        self.next_btn.setEnabled(self.page < self.total_pages)

    def cleanup(self):
        try:
            from utils.logger import global_logger

            global_logger.debug("开始清理测点历史数据表格资源")

            try:
                global_task_manager.signal.history_loaded.disconnect(self.on_history_loaded)
            except TypeError:
                pass

            for btn in (getattr(self, "prev_btn", None), getattr(self, "next_btn", None)):
                if btn is not None:
                    try:
                        btn.clicked.disconnect()
                    except TypeError:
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
