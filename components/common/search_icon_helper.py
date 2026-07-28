"""搜索框图标辅助模块 — 在 QLineEdit 内部左侧添加放大镜图标。

使用方式:
    from components.common.search_icon_helper import add_search_icon, refresh_search_icon

    # 创建搜索框后调用
    action = add_search_icon(line_edit)

    # 主题切换时刷新图标颜色
    refresh_search_icon(line_edit)
"""

from PyQt6.QtWidgets import QLineEdit
from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap


def paint_search_icon() -> QIcon:
    """用 QPainter 绘制 16x16 放大镜图标，颜色跟随 muted。"""
    try:
        from utils.design_tokens import color
        from utils.theme_palette import is_app_dark
        muted = QColor(color("muted", dark=is_app_dark()))
    except Exception:
        muted = QColor("#9ca3af")

    size = 16
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(muted, 1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawEllipse(QRectF(2.5, 2.5, 8, 8))
    p.drawLine(QPointF(10.5, 10.5), QPointF(14, 14))
    p.end()
    return QIcon(pm)


class _SearchIconEventFilter(QObject):
    """内部事件过滤器，聚焦时隐藏图标、失焦时显示。"""

    def __init__(self, line_edit: QLineEdit, action: QAction):
        super().__init__(line_edit)
        self._line_edit = line_edit
        self._action = action
        line_edit.installEventFilter(self)

    def eventFilter(self, source, event):
        if source is self._line_edit:
            if event.type() == QEvent.Type.FocusIn:
                self._action.setVisible(False)
                return False
            elif event.type() == QEvent.Type.FocusOut:
                self._action.setVisible(True)
                return False
        return False

    def refresh_icon(self):
        """主题切换后重绘图标。"""
        self._action.setIcon(paint_search_icon())


def add_search_icon(line_edit: QLineEdit) -> QAction:
    """在 QLineEdit 内部左侧添加放大镜图标。

    未聚焦时显示，聚焦时隐藏。

    Args:
        line_edit: 目标搜索输入框

    Returns:
        QAction: 添加的 action，可用于后续刷新
    """
    action = line_edit.addAction(
        paint_search_icon(),
        QLineEdit.ActionPosition.LeadingPosition,
    )
    # 安装焦点事件过滤器
    filter_obj = _SearchIconEventFilter(line_edit, action)
    # 存储过滤器引用，防止被垃圾回收
    line_edit._search_icon_filter = filter_obj
    return action


def refresh_search_icon(line_edit: QLineEdit) -> None:
    """主题切换后刷新搜索图标颜色。"""
    filt = getattr(line_edit, "_search_icon_filter", None)
    if filt is not None:
        filt.refresh_icon()
