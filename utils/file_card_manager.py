from components.virtual_file_card_list import VirtualFileCardList

class FileCardManager:
    """
    设备卡片管理器，负责管理设备卡片的生命周期和事件处理
    """
    
    def __init__(self, parent, left_container_manager, main_window=None, tooltip=None, initial_tab_title=None):
        self.parent = parent
        self.left_container_manager = left_container_manager
        self.main_window = main_window
        self.tooltip = tooltip
        self.initial_tab_title = initial_tab_title  # 新增：初始页签标题
        self.file_card_list = None
        self.file_clicked_callback = None

        # 初始化设备卡片列表
        self.init_file_card_list()

    def init_file_card_list(self):
        """
        初始化设备卡片列表
        """
        # 创建设备卡片列表实例，传递tooltip引用和初始tab_title
        self.file_card_list = VirtualFileCardList(
            self.parent,
            main_window=self.main_window,
            tooltip=self.tooltip,
            tab_title=self.initial_tab_title  # 新增：传递初始tab_title
        )
        
        # 连接设备卡片点击信号
        self.file_card_list.file_clicked.connect(self.on_file_card_clicked)
    
    def set_file_clicked_callback(self, callback):
        """
        设置设备卡片点击回调函数
        """
        self.file_clicked_callback = callback
    
    def on_file_card_clicked(self, full_file_name):
        """
        设备卡片点击事件处理
        """
        if self.file_clicked_callback:
            self.file_clicked_callback(full_file_name)
    
    def update_files(self, tab_title):
        """
        更新设备列表
        """
        if self.file_card_list:
            self.file_card_list.update_files(tab_title)
    
    def set_focused_card(self, file_name):
        """
        设置焦点卡片
        """
        if self.file_card_list:
            self.file_card_list.set_focused_card(file_name)

    def clear_focused_card(self):
        """
        清除焦点卡片
        """
        if self.file_card_list:
            self.file_card_list.clear_focused_card()

    def highlight_card_by_dev_key(self, dev_key, blink_total_ms=10000, blink_phase_ms=500):
        """按 devKey 高亮设备卡片（opt=3 闪烁）。"""
        if self.file_card_list:
            self.file_card_list.highlight_card_by_dev_key(
                dev_key, blink_total_ms=blink_total_ms, blink_phase_ms=blink_phase_ms
            )
    
    def get_file_card_list(self):
        """
        获取设备卡片列表实例
        """
        return self.file_card_list
    
    def get_file_count(self):
        """
        获取当前设备数量
        """
        if self.file_card_list:
            return self.file_card_list.get_file_count()
        return 0
    
    def cleanup(self):
        """
        清理资源
        """
        if self.file_card_list:
            if hasattr(self.file_card_list, 'cleanup'):
                self.file_card_list.cleanup()
            self.file_card_list = None
        self.parent = None
        self.left_container_manager = None
        self.main_window = None
