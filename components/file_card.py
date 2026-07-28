import os

from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QHBoxLayout, QSizePolicy
from PyQt6.QtCore import Qt, pyqtSignal, QPoint, QTimer
from utils.safe_logger import safe_debug, safe_error
from components.card_edit_menu import CardEditMenu
from components.card_metric_row import CardMetricRow, _AccentDot
from components.file_card_highlight import FileCardHighlightMixin
from utils import file_card_styles as fcs
from utils.display_text import truncate_card_title
from utils.file_card_styles import FILE_CARD_HEIGHT_PX
from utils.left_container.layout_constants import LEFT_CONTENT_PAD_H, LEFT_MARGIN_H

_CARD_OUTER_H = LEFT_MARGIN_H
_CARD_INNER_TOP = 10
_CARD_INNER_BOTTOM = 10


def _card_inner_horizontal(*, compact: bool = False) -> tuple[int, int]:
    pad = LEFT_CONTENT_PAD_H - (2 if compact else 0)
    return pad, pad


def _apply_background_margins(layout, *, compact: bool = False) -> None:
    inner_left, inner_right = _card_inner_horizontal(compact=compact)
    layout.setContentsMargins(
        inner_left, _CARD_INNER_TOP, inner_right, _CARD_INNER_BOTTOM
    )


def _make_metric_row(parent: QWidget, colors_fn) -> CardMetricRow:
    row = CardMetricRow(parent)
    palette = colors_fn()
    row.set_palette(
        accent=palette.accent, label_fg=palette.label_fg, value_fg=palette.value_fg
    )
    return row


class FileCard(FileCardHighlightMixin, QWidget):
    """设备卡片组件，用于显示单个设备文件信息"""

    # 添加点击信号，传递文件名
    clicked = pyqtSignal(str)
    # 添加菜单操作信号，传递文件名和操作类型
    menu_clicked = pyqtSignal(str, str)
    # 头像点击：更换图标（不切换设备）
    avatar_clicked = pyqtSignal(str)
    # 添加拖拽相关信号
    drag_started = pyqtSignal(QPoint)
    drag_moved = pyqtSignal(QPoint)
    drag_ended = pyqtSignal()

    AVATAR_SIZE = 48
    AVATAR_RADIUS = 8

    def __init__(self, parent=None, file_name=None, points_count=0, events_count=0, services_count=0, dev_key="", dev_sn="", is_disabled=False, opt=1, tooltip=None, full_file_name=None, gateway_prefix_tag=None, tab_title=None):
        super().__init__(parent)
        self.parent = parent
        self.file_name = file_name
        self.full_file_name = full_file_name or file_name
        self.gateway_prefix_tag = gateway_prefix_tag
        self.tab_title = tab_title or ""
        self.points_count = points_count
        self.events_count = events_count
        self.services_count = services_count
        self.dev_key = dev_key
        self.dev_sn = dev_sn
        self.is_focused = False
        self.is_disabled = is_disabled
        self.opt = opt

        self.is_dragging = False
        self.is_long_press = False
        self.drag_start_pos = QPoint()

        self.long_press_timer = QTimer(self)
        self.long_press_timer.setSingleShot(True)
        self.long_press_timer.timeout.connect(self.on_long_press)

        self._highlight_timer = None  # 高亮定时器引用（用于取消）
        self._opt3_blink_timer = None
        self._opt3_blink_active = False
        self._is_cleanup_scheduled = False

        self.setFixedHeight(FILE_CARD_HEIGHT_PX)
        self.setStyleSheet("background: transparent; border: none;")
        self.setAutoFillBackground(False)
        # 外层水平间距走 layout，避免虚拟滚动绝对定位下 QSS margin 左侧被裁切
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        
        # 设置鼠标跟踪和光标样式
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 获取tooltip引用
        self.tooltip = tooltip
        if not self.tooltip and parent:
            grandparent = parent.parent()
            self.tooltip = getattr(parent, "tooltip", None) or (
                getattr(grandparent, "tooltip", None) if grandparent else None
            )
        
        # 初始化UI
        self.init_ui()

        # 初始化卡片编辑菜单（根据文件类型动态生成选项）
        menu_options = self._build_menu_options()
        self.card_edit_menu = CardEditMenu(self.background_widget, options=menu_options)
        self.card_edit_menu.option_clicked.connect(self.on_menu_option_clicked)
        dots_btn = self.card_edit_menu.get_dots_button()
        dots_btn.raise_()

    def _is_alive(self) -> bool:
        """卡片是否仍可用于 UI 更新（虚拟滚动回收后可能仍收到 Qt 事件）。"""
        if getattr(self, "_is_cleanup_scheduled", False):
            return False
        return self.background_widget is not None

    def _build_menu_options(self):
        """根据文件类型构建菜单选项列表"""
        base_options = ["编辑", "更换图标", "复制"]

        if self.is_disabled:
            base_options.append("启用")
        else:
            base_options.append("禁用")

        base_options.append("删除")
        return base_options
    
    def init_ui(self):
        """初始化UI组件"""
        # 创建主布局
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(_CARD_OUTER_H, 0, _CARD_OUTER_H, 0)
        
        # 创建背景widget，确保背景色覆盖整个卡片
        self.background_widget = QWidget(self)
        self.background_widget.setObjectName("FileCardSurface")
        self.background_widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.background_widget.setStyleSheet(fcs.card_background_stylesheet())
        
        # 背景widget布局 - 使用水平布局嵌套垂直布局，以便在右上角放置标签
        self.background_layout = QVBoxLayout(self.background_widget)
        self.background_layout.setSpacing(0)
        inner_left, inner_right = _card_inner_horizontal()
        self.background_layout.setContentsMargins(
            inner_left, _CARD_INNER_TOP, inner_right, _CARD_INNER_BOTTOM
        )

        # 左右列用 QWidget 承载，确保垂直 Expanding，stretch 才能真正居中
        self._left_column = QWidget(self.background_widget)
        self._left_column.setObjectName("FileCardLeftColumn")
        self._left_column.setStyleSheet("background: transparent; border: none;")
        self._left_column.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.left_content_layout = QVBoxLayout(self._left_column)
        self.left_content_layout.setSpacing(3)  # 标题突出、次行紧凑，利于四行垂直居中
        self.left_content_layout.setContentsMargins(0, 0, 0, 0)

        self.avatar_label = QLabel(self.background_widget)
        self.avatar_label.setObjectName("FileCardAvatar")
        self.avatar_label.setFixedSize(self.AVATAR_SIZE, self.AVATAR_SIZE)
        self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.avatar_label.setToolTip("更换图标")
        self.avatar_label.setStyleSheet("background: transparent; border: none;")
        self.refresh_avatar()

        # 网关 EdgeSync 格式前缀（Vega / Echo）
        self.gateway_prefix_label = QLabel(self.background_widget)
        self.gateway_prefix_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.gateway_prefix_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.gateway_prefix_label.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self.title_row_layout = QHBoxLayout()
        self.title_row_layout.setSpacing(2)
        self.title_row_layout.setContentsMargins(0, 0, 0, 0)
        self.title_row_layout.addWidget(self.gateway_prefix_label, 0)

        self.file_name_label = QLabel(self.background_widget)
        self.file_name_label.setObjectName("FileCardTitle")
        self.file_name_label.setStyleSheet(fcs.file_name_label_stylesheet(focused=self.is_focused))
        self.file_name_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.file_name_label.setWordWrap(False)
        self.file_name_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._apply_file_name_label_text(self.file_name)
        self.title_row_layout.addWidget(self.file_name_label, 1)

        self.set_gateway_prefix_tag(self.gateway_prefix_tag)

        # devKey标签 - 添加文本截断支持
        self.dev_key_label = QLabel(self.background_widget)
        self.dev_key_label.setObjectName("FileCardMeta")
        self.dev_key_label.setStyleSheet(fcs.meta_label_stylesheet())
        self.dev_key_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.dev_key_label.setWordWrap(False)
        self.dev_key_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        # devSn标签 - 添加文本截断支持
        self.dev_sn_label = QLabel(self.background_widget)
        self.dev_sn_label.setObjectName("FileCardMeta")
        self.dev_sn_label.setStyleSheet(fcs.meta_label_stylesheet())
        self.dev_sn_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.dev_sn_label.setWordWrap(False)
        self.dev_sn_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        
        # 发布时间 + 新鲜度圆点（展开/收起均展示）
        self._online_publish_ts = 0
        self._online_publish_period_ms = 60000
        self._online_publish_mode = True
        self._online_publish_level = None
        self._online_publish_dot_hex = ""
        self.online_publish_row = QWidget(self._left_column)
        self.online_publish_row.setObjectName("FileCardOnlinePublishRow")
        self.online_publish_row.setStyleSheet("background: transparent; border: none;")
        self.online_publish_row.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        _pub_layout = QHBoxLayout(self.online_publish_row)
        _pub_layout.setContentsMargins(0, 0, 0, 0)
        _pub_layout.setSpacing(6)
        self._online_publish_dot = _AccentDot(self.online_publish_row)
        self.online_publish_label = QLabel(self.online_publish_row)
        self.online_publish_label.setObjectName("FileCardOnlinePublish")
        self.online_publish_label.setStyleSheet(fcs.meta_label_stylesheet())
        self.online_publish_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.online_publish_label.setWordWrap(False)
        self.online_publish_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        _pub_layout.addWidget(
            self._online_publish_dot, 0, Qt.AlignmentFlag.AlignVCenter
        )
        _pub_layout.addWidget(self.online_publish_label, 1)
        self.online_publish_row.hide()

        # 文案块上下 stretch：标题 + 次要字段整体垂直居中
        self.left_content_layout.addStretch(1)
        self.left_content_layout.addLayout(self.title_row_layout)
        self.left_content_layout.addWidget(self.dev_key_label)
        self.left_content_layout.addWidget(self.dev_sn_label)
        self.left_content_layout.addWidget(self.online_publish_row)
        self.left_content_layout.addStretch(1)

        # 主行容器撑满内容区高度，才能让左右列 stretch 垂直居中生效
        self._main_row = QWidget(self.background_widget)
        self._main_row.setObjectName("FileCardMainRow")
        self._main_row.setStyleSheet("background: transparent; border: none;")
        self._main_row.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        top_layout = QHBoxLayout(self._main_row)
        top_layout.setSpacing(10)
        top_layout.setContentsMargins(0, 0, 0, 0)

        self._right_column = QWidget(self._main_row)
        self._right_column.setObjectName("FileCardRightColumn")
        self._right_column.setStyleSheet("background: transparent; border: none;")
        # Fixed 水平策略：宽度由指标行内容决定，防止主行把右栏压窄裁字
        self._right_column.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding
        )
        self.right_layout = QVBoxLayout(self._right_column)
        self.right_layout.setSpacing(6)  # 静默指标行间距
        self.right_layout.setContentsMargins(0, 0, 0, 0)
        self.right_layout.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        
        # 测点/事件/服务：轻量静默指标行（色点 + 弱标签 + 数字）
        self.points_tag = _make_metric_row(self._right_column, fcs.points_metric_colors)
        self.points_tag.setObjectName("FileCardPointsTag")
        
        # 事件标签（延迟创建）
        self.event_tag = None
        
        # 服务标签（延迟创建）
        self.services_tag = None
        
        # 禁用行
        self.disabled_tag = _make_metric_row(self._right_column, fcs.disabled_metric_colors)
        self.disabled_tag.setObjectName("FileCardDisabledTag")
        self.disabled_tag.set_metric("禁用", None)
        self.disabled_tag.hide()  # 默认隐藏

        # 上下 stretch 夹住标签组，整体垂直居中
        self.right_layout.addStretch(1)
        if self.is_disabled:
            self.right_layout.addWidget(self.disabled_tag)
        self.right_layout.addWidget(self.points_tag)
        self.right_layout.addStretch(1)
        # 事件和服务标签延迟创建，按需插入到测点之后、底 stretch 之前
        
        # 左列挂到主行下，避免仍挂在 background 上导致高度未展开
        self._left_column.setParent(self._main_row)
        top_layout.addWidget(self.avatar_label, 0, Qt.AlignmentFlag.AlignVCenter)
        top_layout.addWidget(self._left_column, 1)
        top_layout.addWidget(self._right_column, 0)

        self.background_layout.addWidget(self._main_row, 1)
        
        # 设置devKey标签内容
        self.set_dev_key(self.dev_key)
        
        # 设置devSn标签内容
        self.set_dev_sn(self.dev_sn)

        # 创建拖拽提示文字标签（绝对定位，不占用布局空间）
        self.drag_hint_label = QLabel("长按拖动排序", self.background_widget)
        self.drag_hint_label.setStyleSheet(fcs.drag_hint_stylesheet())
        self.drag_hint_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.drag_hint_label.hide()  # 默认隐藏

        # 将背景widget添加到主布局
        main_layout.addWidget(self.background_widget)
        
        # 设置标签内容
        self.set_tag(self.points_count, self.events_count, self.services_count)
    
    def update_tags_text(self):
        """更新静默指标文案与数字。"""
        if self.points_count > 0:
            self.points_tag.set_metric("测点", self.points_count)
        if self.events_count > 0 and self.event_tag:
            self.event_tag.set_metric("事件", self.events_count)
        if self.services_count > 0 and self.services_tag:
            self.services_tag.set_metric("服务", self.services_count)
        self._sync_right_column_width()

    def _sync_right_column_width(self) -> None:
        """按可见指标行最宽内容锁定右栏宽度，避免 AlignRight 时左侧中文被裁切。"""
        widths = []
        for tag in (
            self.disabled_tag,
            self.points_tag,
            self.event_tag,
            self.services_tag,
        ):
            if tag is None or tag.isHidden():
                continue
            widths.append(max(tag.minimumWidth(), tag.sizeHint().width()))
        # 无可见行时仍预留「测点 999」量级，避免后续 show 时抖动
        if not widths:
            widths.append(max(self.points_tag.minimumWidth(), self.points_tag.sizeHint().width()))
        w = max(widths)
        self._right_column.setFixedWidth(w)
    
    def show_tags(self):
        """显示标签（支持延迟创建）"""
        self.points_tag.hide()
        self.disabled_tag.hide()
        
        if self.event_tag:
            self.event_tag.hide()
        if self.services_tag:
            self.services_tag.hide()
        
        if self.is_disabled:
            if self.right_layout.indexOf(self.disabled_tag) < 0:
                self._insert_tag_before(self.points_tag, self.disabled_tag)
            self.disabled_tag.set_metric("禁用", None)
            self.disabled_tag.show()
        else:
            if self.points_count > 0:
                self.points_tag.show()
            
            # 延迟创建事件标签
            if self.events_count > 0 and not self.event_tag:
                self._create_event_tag()
            if self.events_count > 0 and self.event_tag:
                self.event_tag.show()
            
            # 延迟创建服务标签
            if self.services_count > 0 and not self.services_tag:
                self._create_services_tag()
            if self.services_count > 0 and self.services_tag:
                self.services_tag.show()
        self._sync_right_column_width()

    def _insert_tag_after(self, anchor, tag) -> None:
        """在锚点控件后插入指标行（保持上下 stretch 居中结构）。"""
        idx = self.right_layout.indexOf(anchor)
        if idx < 0:
            # 回退：插到底部 stretch 之前
            self.right_layout.insertWidget(max(0, self.right_layout.count() - 1), tag)
            return
        self.right_layout.insertWidget(idx + 1, tag)

    def _insert_tag_before(self, anchor, tag) -> None:
        idx = self.right_layout.indexOf(anchor)
        if idx < 0:
            self.right_layout.insertWidget(1, tag)
            return
        self.right_layout.insertWidget(idx, tag)
    
    def _create_event_tag(self):
        """延迟创建事件指标行"""
        try:
            self.event_tag = _make_metric_row(self._right_column, fcs.event_metric_colors)
            self.event_tag.setObjectName("FileCardEventTag")
            self._insert_tag_after(self.points_tag, self.event_tag)
            self.update_tags_text()
        except Exception as e:
            safe_error(f"创建事件标签失败: {e}")
    
    def _create_services_tag(self):
        """延迟创建服务指标行"""
        try:
            self.services_tag = _make_metric_row(self._right_column, fcs.services_metric_colors)
            self.services_tag.setObjectName("FileCardServicesTag")
            anchor = self.event_tag if self.event_tag is not None else self.points_tag
            self._insert_tag_after(anchor, self.services_tag)
            self.update_tags_text()
        except Exception as e:
            safe_error(f"创建服务标签失败: {e}")
    
    def set_tag(self, points_count, events_count=None, services_count=None):
        """设置标签内容，根据opt值显示不同的标签"""
        self.points_count = points_count
        if events_count is not None:
            self.events_count = events_count
        if services_count is not None:
            self.services_count = services_count
        
        # 更新标签文本
        self.update_tags_text()
        
        # 只有当鼠标不在卡片上时才显示标签
        if not self.underMouse():
            self.show_tags()
    
    def set_gateway_prefix_tag(self, tag):
        """设置网关卡片标题前的 Vega/Echo 胶囊标签（tag: 'vega' | 'echo' | None）。"""
        self.gateway_prefix_tag = tag
        style = fcs.gateway_prefix_styles(tag)
        if style:
            label_text = "Vega" if tag == "vega" else "Echo"
            self.gateway_prefix_label.setText(label_text)
            self.gateway_prefix_label.setStyleSheet(f"QLabel {{ {style} }}")
            self.gateway_prefix_label.show()
        else:
            self.gateway_prefix_label.hide()

    def refresh_gateway_prefix_for_tab(self, tab_title):
        """重命名或列表增量刷新后，按页签网关设备身份恢复 Vega/Echo 前缀。"""
        if not tab_title or not getattr(self, "full_file_name", None):
            self.set_gateway_prefix_tag(None)
            return
        from utils.gateway_edgesync_format import (
            gateway_prefix_tag_for_tab,
            is_gateway_device_file,
        )

        if is_gateway_device_file(tab_title, self.full_file_name):
            self.set_gateway_prefix_tag(gateway_prefix_tag_for_tab(tab_title))
        else:
            self.set_gateway_prefix_tag(None)

    def refresh_avatar(self) -> None:
        """按 tab/file 配置刷新头像（无配置则默认图）。"""
        if not getattr(self, "avatar_label", None):
            return
        from utils.card_avatar_pixmap import load_avatar_pixmap
        from utils.card_avatar_store import resolve_avatar_image_path

        path = resolve_avatar_image_path(
            getattr(self, "tab_title", "") or "",
            getattr(self, "full_file_name", None) or getattr(self, "file_name", "") or "",
        )
        self.avatar_label.setPixmap(
            load_avatar_pixmap(
                path, size=self.AVATAR_SIZE, radius=self.AVATAR_RADIUS
            )
        )

    def _is_avatar_click(self, event) -> bool:
        avatar = getattr(self, "avatar_label", None)
        if avatar is None or not avatar.isVisible():
            return False
        try:
            local = avatar.mapFrom(self, event.pos())
            return avatar.rect().contains(local)
        except RuntimeError:
            return False

    def bind_item_data(self, *, tab_title, item, focused=False):
        """绑定列表项数据（对象池复用 / 增量刷新统一入口）。"""
        values = tuple(item or ()) + ("", 0, 0, 0, "", "", False, 1)
        file_name, points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt = values[:8]
        display = os.path.splitext(file_name)[0]
        self.tab_title = tab_title or ""
        self.apply_item_identity(display, file_name)
        self.opt = opt
        self.refresh_gateway_prefix_for_tab(tab_title)
        self.set_tag(points_count, events_count, services_count)
        self.set_dev_key(dev_key)
        self.set_dev_sn(dev_sn)
        self.set_disabled(bool(is_disabled))
        self.set_focused(focused)
        self.refresh_avatar()

    def _apply_file_name_label_text(self, display_name) -> None:
        """标题按中文约 13 / 英文约 31 截断；超长时 tooltip 保留全名。"""
        full = display_name or ""
        shown = truncate_card_title(full)
        self.file_name_label.setText(shown)
        self.file_name_label.setToolTip(full if shown != full else "")

    def apply_item_identity(self, display_name_without_ext, full_file_name):
        """与列表数据元组同步：重命名后更新显示名、物理文件名及标题标签。"""
        old_display = getattr(self, "file_name", None)
        if (
            self.file_name == display_name_without_ext
            and getattr(self, "full_file_name", None) == full_file_name
        ):
            return
        self.file_name = display_name_without_ext
        self.full_file_name = full_file_name or display_name_without_ext
        self._apply_file_name_label_text(display_name_without_ext)
        if old_display and old_display in FileCardHighlightMixin._active_highlights:
            FileCardHighlightMixin._active_highlights.discard(old_display)
            FileCardHighlightMixin._active_highlights.add(display_name_without_ext)

    def set_dev_key(self, dev_key):
        """设置devKey标签内容"""
        self.dev_key = dev_key
        if dev_key:
            self.dev_key_label.setText(f"devKey: {dev_key}")
            self.dev_key_label.show()
        else:
            self.dev_key_label.hide()
    
    def set_dev_sn(self, dev_sn):
        """设置devSn标签内容"""
        self.dev_sn = dev_sn
        if dev_sn:
            self.dev_sn_label.setText(f"devSn: {dev_sn}")
            self.dev_sn_label.show()
        else:
            self.dev_sn_label.hide()

    def set_online_publish_mode(self, enabled: bool) -> None:
        """同步总开关；False 时强制隐藏（例如 tear-down）。"""
        self._online_publish_mode = bool(enabled)
        self._refresh_online_publish_label()

    def set_online_publish_ts(self, ts, period_ms=None) -> None:
        """写入 @online_status 发布时间戳与上报周期（秒或毫秒）。"""
        try:
            self._online_publish_ts = int(float(ts or 0))
        except (TypeError, ValueError):
            self._online_publish_ts = 0
        try:
            pm = int(float(period_ms)) if period_ms is not None else 0
        except (TypeError, ValueError):
            pm = 0
        from utils.publish_freshness import DEFAULT_PERIOD_MS

        self._online_publish_period_ms = pm if pm > 0 else DEFAULT_PERIOD_MS
        self._refresh_online_publish_label()

    def refresh_online_publish_freshness(self) -> None:
        """同一 ts 随墙钟重算圆点色；等级未变则跳过 UI 写入。"""
        if not self._is_alive():
            return
        row = getattr(self, "online_publish_row", None)
        dot = getattr(self, "_online_publish_dot", None)
        if row is None:
            return
        if not self._online_publish_mode or self._online_publish_ts <= 0:
            return
        from utils.publish_freshness import (
            FRESHNESS_NODATA,
            freshness_dot_hex,
            freshness_level_from_ts,
        )
        from PyQt6.QtGui import QColor

        level = freshness_level_from_ts(
            self._online_publish_ts,
            period_ms=self._online_publish_period_ms,
        )
        if level == self._online_publish_level:
            return
        if level == FRESHNESS_NODATA:
            self._online_publish_level = level
            self._online_publish_dot_hex = ""
            row.hide()
            self._sync_text_block_spacing()
            return
        hex_color = freshness_dot_hex(level)
        self._online_publish_level = level
        self._online_publish_dot_hex = hex_color
        if dot is not None:
            dot.set_color(QColor(hex_color))
            dot.show()
        if not row.isVisible():
            row.show()
            self._sync_text_block_spacing()

    def _sync_text_block_spacing(self) -> None:
        """四行时略收紧行距，保证文案块仍能垂直居中。"""
        online = getattr(self, "online_publish_row", None)
        four_lines = online is not None and online.isVisible()
        self.left_content_layout.setSpacing(2 if four_lines else 3)

    def _refresh_online_publish_label(self) -> None:
        """完整刷新：文案 + 圆点（ts/mode 变更时）。"""
        if not self._is_alive():
            return
        row = getattr(self, "online_publish_row", None)
        label = getattr(self, "online_publish_label", None)
        dot = getattr(self, "_online_publish_dot", None)
        if row is None or label is None:
            return
        if not self._online_publish_mode or self._online_publish_ts <= 0:
            self._online_publish_level = None
            self._online_publish_dot_hex = ""
            row.hide()
            self._sync_text_block_spacing()
            return
        from components.common.data_formatter import format_timestamp
        from utils.publish_freshness import (
            FRESHNESS_NODATA,
            freshness_dot_hex,
            freshness_level_from_ts,
        )
        from PyQt6.QtGui import QColor

        formatted = format_timestamp(self._online_publish_ts, with_ms=True)
        if not formatted:
            self._online_publish_level = None
            self._online_publish_dot_hex = ""
            row.hide()
            self._sync_text_block_spacing()
            return
        level = freshness_level_from_ts(
            self._online_publish_ts,
            period_ms=self._online_publish_period_ms,
        )
        if level == FRESHNESS_NODATA:
            self._online_publish_level = level
            self._online_publish_dot_hex = ""
            row.hide()
            self._sync_text_block_spacing()
            return
        hex_color = freshness_dot_hex(level)
        self._online_publish_level = level
        self._online_publish_dot_hex = hex_color
        if dot is not None:
            dot.set_color(QColor(hex_color))
            dot.show()
        full = f"发布时间：{formatted}"
        label.setToolTip(full)
        label.setText(full)
        row.show()
        self._sync_text_block_spacing()

    def set_focused(self, focused):
        """设置卡片焦点状态"""
        self.is_focused = focused
        self.update_background_color()

    def set_disabled(self, disabled):
        """设置卡片禁用状态 - 支持动态切换（增强版：同步更新菜单）"""
        self.is_disabled = disabled
        self._update_menu_option()

        if disabled:
            if self.right_layout.indexOf(self.disabled_tag) < 0:
                self._insert_tag_before(self.points_tag, self.disabled_tag)
            self.disabled_tag.set_metric("禁用", None)
            self.disabled_tag.show()
            self.points_tag.hide()
            if self.event_tag:
                self.event_tag.hide()
            if self.services_tag:
                self.services_tag.hide()
            self._sync_right_column_width()

            if self.is_focused:
                self.set_focused(False)

            self.setCursor(Qt.CursorShape.ForbiddenCursor)
        else:
            self.disabled_tag.hide()
            self.show_tags()
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        safe_debug(f"FileCard {self.file_name} 禁用状态更新为: {self.is_disabled}")

    def _update_menu_option(self):
        """动态更新菜单中的禁用/启用选项文字"""
        try:
            new_options = self._build_menu_options()
            self.card_edit_menu.update_options(new_options)
            safe_debug(f"FileCard {self.file_name} 菜单选项已同步更新")
        except Exception as e:
            safe_error(f"更新菜单选项失败: {e}")

    def update_background_color(self):
        """更新背景色，根据焦点状态和鼠标状态"""
        if not self._is_alive():
            return
        hovered = self.underMouse()
        self.background_widget.setStyleSheet(
            fcs.card_background_stylesheet(focused=self.is_focused, hovered=hovered)
        )
        self.file_name_label.setStyleSheet(
            fcs.file_name_label_stylesheet(focused=self.is_focused)
        )

    def apply_theme(self) -> None:
        """主题切换后刷新卡片样式。"""
        if not self._is_alive():
            return
        if getattr(self, "_opt3_blink_active", False):
            return
        self.update_background_color()
        self.dev_key_label.setStyleSheet(fcs.meta_label_stylesheet())
        self.dev_sn_label.setStyleSheet(fcs.meta_label_stylesheet())
        if getattr(self, "online_publish_label", None) is not None:
            self.online_publish_label.setStyleSheet(fcs.meta_label_stylesheet())
        if getattr(self, "_online_publish_ts", 0) > 0 and getattr(
            self, "_online_publish_mode", True
        ):
            self._refresh_online_publish_label()
        self.card_edit_menu.apply_theme()
        self.drag_hint_label.setStyleSheet(fcs.drag_hint_stylesheet())
        def _apply_metric_palette(row, colors_fn) -> None:
            if row is None:
                return
            palette = colors_fn()
            row.set_palette(
                accent=palette.accent,
                label_fg=palette.label_fg,
                value_fg=palette.value_fg,
            )

        _apply_metric_palette(self.points_tag, fcs.points_metric_colors)
        _apply_metric_palette(self.disabled_tag, fcs.disabled_metric_colors)
        _apply_metric_palette(self.event_tag, fcs.event_metric_colors)
        _apply_metric_palette(self.services_tag, fcs.services_metric_colors)
        self.set_gateway_prefix_tag(self.gateway_prefix_tag)
        self.refresh_avatar()
        _apply_background_margins(self.background_layout)

    def enterEvent(self, event):
        """鼠标进入事件，改变背景色和显示三个点"""
        if not self._is_alive():
            super().enterEvent(event)
            return
        self.update_background_color()
        # 隐藏所有标签，显示三个点
        self.points_tag.hide()
        if self.event_tag:
            self.event_tag.hide()
        if self.services_tag:
            self.services_tag.hide()
        self.disabled_tag.hide()
        self.card_edit_menu.show_dots(True)
        # 显示拖拽提示文字
        self.drag_hint_label.show()

        # 动态调整内边距以腾出更多空间给文件名
        _apply_background_margins(self.background_layout, compact=True)
        self._sync_text_block_spacing()

        # 立即更新绝对定位组件位置（确保三点按钮和拖拽提示文字正确定位）
        self.update_absolute_positions()

        super().enterEvent(event)

    def leaveEvent(self, event):
        """鼠标离开事件，恢复背景色和显示标签"""
        if not self._is_alive():
            super().leaveEvent(event)
            return
        self.update_background_color()

        # 更新标签文本并显示
        self.update_tags_text()
        self.show_tags()

        self.card_edit_menu.show_dots(False)
        # 隐藏拖拽提示文字
        self.drag_hint_label.hide()

        # 恢复原始内边距和间距
        _apply_background_margins(self.background_layout)
        self._sync_text_block_spacing()

        self.update_absolute_positions()
        super().leaveEvent(event)

    def _position_bottom_right(self, widget, *, right_margin: int, bottom_margin: int) -> int:
        """将 widget 锚定到右下角，返回占用宽度（含间距）供左侧重叠避让。"""
        if widget is None or not widget.isVisible():
            return 0
        w = widget.width()
        h = widget.height()
        if w <= 0 or h <= 0:
            return 0
        bg_width = self.background_widget.width()
        bg_height = self.background_widget.height()
        widget.move(bg_width - w - right_margin, bg_height - h - bottom_margin)
        return w + right_margin + 4

    def _position_bottom_left(
        self,
        widget,
        *,
        left_x: int,
        bottom_margin: int,
        max_width: int | None = None,
    ) -> None:
        """将 widget 锚定到左下；可选按 max_width 右侧省略。"""
        if widget is None or not widget.isVisible():
            return
        bg_height = self.background_widget.height()
        if max_width is not None and max_width > 0:
            from PyQt6.QtGui import QFontMetrics

            from utils.qt_font_utils import ensure_positive_point_size

            full = widget.toolTip() or widget.text()
            metrics = QFontMetrics(
                ensure_positive_point_size(widget.font(), default_pt=10)
            )
            elided = metrics.elidedText(full, Qt.TextElideMode.ElideRight, max_width)
            widget.setText(elided)
            widget.adjustSize()
            widget.setFixedWidth(min(widget.sizeHint().width(), max_width))
        widget.move(left_x, bg_height - widget.height() - bottom_margin)

    def update_absolute_positions(self):
        """更新绝对定位组件的位置（三点按钮、拖拽提示）。发布时间已在文案列布局内。"""
        if not self._is_alive():
            return
        bg_width = self.background_widget.width()

        # 更新三点按钮位置（右上角）
        dots_btn = self.card_edit_menu.get_dots_button()
        if dots_btn.isVisible():
            btn_width = dots_btn.width()
            if btn_width > 0:  # 确保宽度有效
                dots_btn.move(bg_width - btn_width - 8, 8)  # 距右边距8px，距上边距8px

        self._position_bottom_right(
            self.drag_hint_label, right_margin=12, bottom_margin=8
        )

    def resizeEvent(self, event):
        """窗口大小改变事件，更新绝对定位组件的位置"""
        super().resizeEvent(event)
        self.update_absolute_positions()  # 调用统一定位方法

    def showEvent(self, event):
        """组件显示事件，确保绝对定位组件位置正确（保险机制）"""
        super().showEvent(event)
        # 使用 QTimer.singleShot 延迟一帧，确保布局完成后再定位
        QTimer.singleShot(0, self.update_absolute_positions)

    def on_menu_option_clicked(self, option):
        """菜单选项点击处理"""
        # 发射菜单操作信号，传递文件名和操作类型
        self.menu_clicked.emit(self.file_name, option)
    
    def on_long_press(self):
        """长按事件处理，开始拖拽"""
        if not self._is_alive():
            return
        if not self.is_disabled:
            self.is_long_press = True
            self.is_dragging = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            # 发射拖拽开始信号
            self.drag_started.emit(self.drag_start_pos)
            # 改变背景色表示拖拽状态
            self.background_widget.setStyleSheet(fcs.drag_background_stylesheet())
    
    def mousePressEvent(self, event):
        """鼠标按下事件，启动长按定时器"""
        if not self._is_alive():
            super().mousePressEvent(event)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            # 头像 / 三点：不启动拖拽长按
            if self._is_avatar_click(event) or self.card_edit_menu.check_dots_click(event):
                super().mousePressEvent(event)
                return
            self.drag_start_pos = event.pos()
            self.long_press_timer.start(500)
            self.background_widget.setStyleSheet(fcs.press_background_stylesheet())
        super().mousePressEvent(event)
    
    def mouseMoveEvent(self, event):
        """鼠标移动事件，处理拖拽"""
        if self.is_dragging:
            # 发射拖拽移动信号
            self.drag_moved.emit(event.pos())
        super().mouseMoveEvent(event)
    
    def mouseReleaseEvent(self, event):
        """鼠标释放事件，结束拖拽或发射点击信号"""
        if not self._is_alive():
            super().mouseReleaseEvent(event)
            return
        # 停止长按定时器
        self.long_press_timer.stop()
        
        if event.button() == Qt.MouseButton.LeftButton:
            if self.is_dragging:
                # 结束拖拽状态
                self.is_dragging = False
                self.is_long_press = False
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                self.update_background_color()
                # 发射拖拽结束信号
                self.drag_ended.emit()
            else:
                # 普通点击
                self.update_background_color()
                if self._is_avatar_click(event):
                    self.avatar_clicked.emit(self.full_file_name or self.file_name)
                elif self.card_edit_menu.check_dots_click(event):
                    self.card_edit_menu.show_menu()
                else:
                    self.clicked.emit(self.file_name)
        super().mouseReleaseEvent(event)
    

    
    def cleanup(self):
        """
        清理所有资源（增强版：标记待销毁状态 + 幂等性保护）
        """
        try:
            if getattr(self, '_is_cleanup_scheduled', False):
                return
        except RuntimeError:
            return

        try:
            self._is_cleanup_scheduled = True
        except RuntimeError:
            return

        try:
            file_name = getattr(self, 'file_name', 'unknown')

            for signal_name in (
                "clicked",
                "menu_clicked",
                "drag_started",
                "drag_moved",
                "drag_ended",
            ):
                try:
                    getattr(self, signal_name).disconnect()
                except Exception:
                    pass

            if self.long_press_timer:
                try:
                    self.long_press_timer.stop()
                except Exception:
                    pass
                try:
                    self.long_press_timer.timeout.disconnect()
                except Exception:
                    pass
                self.long_press_timer = None

            if self._highlight_timer is not None:
                try:
                    self._highlight_timer.stop()
                except Exception:
                    pass
                self._highlight_timer = None

            try:
                self._cancel_opt3_blink(force=True)
            except Exception:
                pass

            self.tooltip = None

            if self.card_edit_menu:
                try:
                    self.card_edit_menu.option_clicked.disconnect()
                except Exception:
                    pass
                try:
                    self.card_edit_menu.cleanup()
                except Exception:
                    pass
                self.card_edit_menu = None

            for attr in (
                'file_name', 'points_count', 'events_count', 'services_count',
                'dev_key', 'dev_sn', 'is_focused', 'is_disabled', 'opt',
                'is_dragging', 'is_long_press', 'drag_start_pos',
                'background_widget', 'gateway_prefix_label', 'title_row_layout',
                'file_name_label', 'dev_key_label', 'dev_sn_label',
                'points_tag', 'event_tag', 'services_tag', 'disabled_tag', 'right_layout',
                '_signal_connections',
            ):
                try:
                    setattr(self, attr, None)
                except Exception:
                    pass

            safe_debug(f"FileCard {file_name} 资源已清理（含信号断开）")
        except Exception as e:
            safe_debug(f"清理FileCard资源时发生异常: {e}")
