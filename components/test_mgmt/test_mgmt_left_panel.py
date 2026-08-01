"""测试管理左侧：新建项目 / 技能 / 空间扁平列表（WorkBuddy 风）。"""

from __future__ import annotations

from PyQt6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QIcon,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from components.common.floating_menu_style import (
    floating_menu_border_css,
    floating_menu_fill_css,
    floating_menu_item_hover_css,
    floating_menu_muted_css,
    floating_menu_radius_px,
    floating_menu_text_css,
)
from components.common.menu_support import install_fusion_menu_style
from components.test_mgmt.test_mgmt_session_store import (
    SessionStore,
    format_relative_time,
)
from components.test_mgmt.test_mgmt_skill_registry import (
    discover_skills,
    short_description,
    skills_root,
)
from components.test_mgmt.test_mgmt_thinking_block import (
    BREATH_TICK_MS,
    breath_advance,
    breath_g,
)
from utils import design_tokens as tokens
from utils.design_tokens import radius as token_radius
from utils.theme_palette import is_app_dark, text_muted, text_primary


_FOLDER_YELLOW = QColor("#E8B84A")
_FOLDER_YELLOW_EDGE = QColor("#D4A63C")

_ROLE_KIND = int(Qt.ItemDataRole.UserRole)
_ROLE_ID = int(Qt.ItemDataRole.UserRole) + 1
_ROLE_TIME = int(Qt.ItemDataRole.UserRole) + 2
_ROLE_PATH = int(Qt.ItemDataRole.UserRole) + 3

_KIND_PROJECT = "project"
_KIND_SESSION = "session"

_ROW_H = 36
_ICON_BTN = 22
_ACTION_GAP = 2
_SESSION_INDENT = 18
# 操作图标亮度：接近正文，避免发灰发糊
_ACTION_ICON = QColor("#D8DCE1")
_ACTION_ICON_HOT = QColor("#F2F4F6")


def _hi_dpi_pixmap(logical: int, paint_fn) -> QPixmap:
    dpr = 2.0
    px = int(logical * dpr)
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(dpr, dpr)
    paint_fn(p, logical)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def _paint_folder_pixmap(size: int = 14) -> QPixmap:
    def _draw(p: QPainter, s: int) -> None:
        p.setPen(QPen(_FOLDER_YELLOW_EDGE, 0.9))
        p.setBrush(_FOLDER_YELLOW)
        tab = QPainterPath()
        tab.moveTo(1.2, 4.2)
        tab.lineTo(1.2, 2.8)
        tab.quadTo(1.2, 2.0, 2.0, 2.0)
        tab.lineTo(5.6, 2.0)
        tab.lineTo(6.8, 4.2)
        tab.closeSubpath()
        p.drawPath(tab)
        p.drawRoundedRect(QRect(1, 4, s - 2, s - 5), 1.6, 1.6)

    return _hi_dpi_pixmap(size, _draw)


def _paint_chat_plus_pixmap(size: int = 16, color: QColor | None = None) -> QPixmap:
    """WorkBuddy 风：描边气泡 + 中心加号。"""
    c = QColor(color) if color is not None else QColor(_ACTION_ICON)

    def _draw(p: QPainter, s: int) -> None:
        pen = QPen(c, 1.35)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        # 气泡主体
        bubble = QRectF(1.5, 1.2, s - 4.5, s - 5.2)
        p.drawRoundedRect(bubble, 3.2, 3.2)
        # 小尾巴
        path = QPainterPath()
        path.moveTo(3.2, s - 3.6)
        path.lineTo(5.0, s - 5.4)
        path.lineTo(6.6, s - 3.8)
        p.drawPath(path)
        # 加号
        cx, cy = s / 2 - 0.4, s / 2 - 0.8
        arm = 2.6
        p.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
        p.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))

    return _hi_dpi_pixmap(size, _draw)


def _paint_ellipsis_pixmap(size: int = 16, color: QColor | None = None) -> QPixmap:
    """水平三点，描边清晰。"""
    c = QColor(color) if color is not None else QColor(_ACTION_ICON)

    def _draw(p: QPainter, s: int) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        y = s / 2
        r = 1.35
        gap = 4.2
        mid = s / 2
        for dx in (-gap, 0.0, gap):
            p.drawEllipse(QPointF(mid + dx, y), r, r)

    return _hi_dpi_pixmap(size, _draw)


def _project_action_rects(row: QRect) -> tuple[QRect, QRect]:
    """返回 (new_session_rect, more_rect)。顺序：… 在左，新建会话在右。"""
    new_sess = QRect(
        row.right() - _ICON_BTN - 2,
        row.center().y() - _ICON_BTN // 2,
        _ICON_BTN,
        _ICON_BTN,
    )
    more = QRect(
        new_sess.left() - _ACTION_GAP - _ICON_BTN,
        new_sess.top(),
        _ICON_BTN,
        _ICON_BTN,
    )
    return new_sess, more


def _session_stop_rect(row: QRect) -> QRect:
    """busy 会话行右侧停止按钮区域。"""
    return QRect(
        row.right() - _ICON_BTN - 2,
        row.center().y() - _ICON_BTN // 2,
        _ICON_BTN,
        _ICON_BTN,
    )


def _paint_stop_pixmap(size: int = 14, color: QColor | None = None) -> QPixmap:
    """实心方块停止图标。"""
    c = QColor(color) if color is not None else QColor(_ACTION_ICON)

    def _draw(p: QPainter, s: int) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        m = s * 0.28
        p.drawRoundedRect(QRectF(m, m, s - 2 * m, s - 2 * m), 1.6, 1.6)

    return _hi_dpi_pixmap(size, _draw)


class _WorkBuddyListDelegate(QStyledItemDelegate):
    """扁平两级：项目头 + 缩进会话；选中行为 elevated 圆角块。"""

    _RADIUS = 8
    _PAD_X = 8
    _ICON = 14
    _TIME_GAP = 8

    def __init__(self, list_widget: QListWidget) -> None:
        super().__init__(list_widget)
        self._list = list_widget
        self._folder_icon = QIcon(_paint_folder_pixmap(self._ICON))
        self._chat_icon = QIcon(_paint_chat_plus_pixmap(15, _ACTION_ICON))
        self._more_icon = QIcon(_paint_ellipsis_pixmap(15, _ACTION_ICON))
        self._chat_icon_hot = QIcon(_paint_chat_plus_pixmap(15, _ACTION_ICON_HOT))
        self._more_icon_hot = QIcon(_paint_ellipsis_pixmap(15, _ACTION_ICON_HOT))
        self._fg = QColor("#E8EAED")
        self._muted = QColor("#8B9198")
        self._hover = QColor(255, 255, 255, 14)
        self._selected = QColor("#242B33")
        self._action_btn_bg = QColor(255, 255, 255, 18)
        self._hovered_row: int = -1
        self._hovered_action: str | None = None  # "new" | "more" | "stop"
        self._collapsed: set[str] = set()
        self._busy_session_ids: set[str] = set()
        self._finished_session_ids: set[str] = set()
        self._breath_phase: float = 0.0
        self._primary = QColor(tokens.color("primary"))
        self._success = QColor(tokens.color("status-success"))
        self._stop_icon = QIcon(_paint_stop_pixmap(14, _ACTION_ICON))
        self._stop_icon_hot = QIcon(_paint_stop_pixmap(14, _ACTION_ICON_HOT))

    def set_busy_sessions(self, session_ids: set[str]) -> None:
        self._busy_session_ids = {str(s) for s in (session_ids or set()) if str(s)}

    def set_finished_sessions(self, session_ids: set[str]) -> None:
        self._finished_session_ids = {
            str(s) for s in (session_ids or set()) if str(s)
        }

    def set_breath_phase(self, phase: float) -> None:
        self._breath_phase = float(phase)

    def set_palette_colors(
        self,
        *,
        fg: QColor,
        muted: QColor,
        hover: QColor,
        selected: QColor,
    ) -> None:
        self._fg = fg
        self._muted = muted
        self._hover = hover
        self._selected = selected
        # 操作图标略亮于 muted，贴近正文可读性
        icon = QColor(fg)
        icon.setAlpha(210)
        hot = QColor(fg)
        self._folder_icon = QIcon(_paint_folder_pixmap(self._ICON))
        self._chat_icon = QIcon(_paint_chat_plus_pixmap(15, icon))
        self._more_icon = QIcon(_paint_ellipsis_pixmap(15, icon))
        self._chat_icon_hot = QIcon(_paint_chat_plus_pixmap(15, hot))
        self._more_icon_hot = QIcon(_paint_ellipsis_pixmap(15, hot))
        self._stop_icon = QIcon(_paint_stop_pixmap(14, icon))
        self._stop_icon_hot = QIcon(_paint_stop_pixmap(14, hot))
        self._primary = QColor(tokens.color("primary"))
        try:
            self._success = QColor(tokens.color("status-success"))
        except Exception:
            self._success = QColor("#22C55E")

    def set_hovered_row(self, row: int, action: str | None = None) -> None:
        if row == self._hovered_row and action == self._hovered_action:
            return
        prev = self._hovered_row
        self._hovered_row = row
        self._hovered_action = action
        if prev >= 0:
            self._list.update(self._list.model().index(prev, 0))
        if row >= 0:
            self._list.update(self._list.model().index(row, 0))

    def set_collapsed(self, collapsed: set[str]) -> None:
        self._collapsed = set(collapsed)

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802
        _ = option, index
        return QSize(120, _ROW_H)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:  # noqa: N802
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        kind = str(index.data(_ROLE_KIND) or "")
        is_project = kind == _KIND_PROJECT
        is_session = kind == _KIND_SESSION
        selected = bool(opt.state & QStyle.StateFlag.State_Selected) and is_session
        hovered = index.row() == self._hovered_row

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        row = opt.rect.adjusted(2, 1, -2, -1)

        if selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._selected)
            painter.drawRoundedRect(row, self._RADIUS, self._RADIUS)
        elif hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._hover)
            painter.drawRoundedRect(row, self._RADIUS, self._RADIUS)

        time_text = str(index.data(_ROLE_TIME) or "") if is_session else ""
        time_font = QFont(opt.font)
        time_font.setPointSize(max(9, time_font.pointSize() - 1))
        time_fm = QFontMetrics(time_font)
        time_w = time_fm.horizontalAdvance(time_text) if time_text else 0

        sid = str(index.data(_ROLE_ID) or "") if is_session else ""
        show_busy = bool(is_session and sid and sid in self._busy_session_ids)
        show_finished = bool(
            is_session
            and sid
            and sid in self._finished_session_ids
            and not show_busy
        )

        action_reserve = 0
        if is_project and hovered:
            action_reserve = _ICON_BTN * 2 + _ACTION_GAP + 10
        elif show_busy:
            action_reserve = _ICON_BTN + 8

        right_reserve = self._PAD_X
        if time_text and not show_busy:
            right_reserve = time_w + self._TIME_GAP + 4
        if action_reserve:
            right_reserve = max(right_reserve, action_reserve)

        x = row.left() + self._PAD_X
        if is_session:
            x += _SESSION_INDENT
        y_mid = row.center().y()

        if is_project:
            icon_rect = QRect(x, y_mid - self._ICON // 2, self._ICON, self._ICON)
            self._folder_icon.paint(painter, icon_rect)
            x = icon_rect.right() + 6
            # chevron（文件夹右侧小三角）
            pid = str(index.data(_ROLE_ID) or "")
            collapsed = pid in self._collapsed
            chev = QColor(self._muted)
            chev.setAlpha(200)
            painter.setPen(QPen(chev, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            cx = x + 2
            if collapsed:
                painter.drawLine(QPointF(cx, y_mid - 3.2), QPointF(cx + 4.2, y_mid))
                painter.drawLine(QPointF(cx + 4.2, y_mid), QPointF(cx, y_mid + 3.2))
            else:
                painter.drawLine(QPointF(cx - 0.5, y_mid - 1.5), QPointF(cx + 3.5, y_mid + 2.5))
                painter.drawLine(QPointF(cx + 3.5, y_mid + 2.5), QPointF(cx + 7.5, y_mid - 1.5))
            x += 12

        if show_busy:
            g = breath_g(self._breath_phase)
            dot = QColor(self._primary)
            # 呼吸：透明度 + 轻微尺寸
            alpha = int(110 + 145 * g)
            dot.setAlpha(alpha)
            r = 2.4 + 0.55 * g
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dot)
            painter.drawEllipse(QPointF(x + 3.0, float(y_mid)), r, r)
            x += 10
        elif show_finished:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._success)
            painter.drawEllipse(QPointF(x + 3.0, float(y_mid)), 2.8, 2.8)
            x += 10

        title = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        title_font = QFont(opt.font)
        if is_project:
            title_font.setWeight(QFont.Weight.Medium)
        title_fm = QFontMetrics(title_font)
        title_max = max(24, row.right() - right_reserve - x)
        elided = title_fm.elidedText(title, Qt.TextElideMode.ElideRight, title_max)
        painter.setFont(title_font)
        painter.setPen(self._fg)
        painter.drawText(
            QRect(x, row.top(), title_max, row.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            elided,
        )

        if is_project and hovered:
            new_r, more_r = _project_action_rects(row)
            for key, rect, icon, icon_hot in (
                ("more", more_r, self._more_icon, self._more_icon_hot),
                ("new", new_r, self._chat_icon, self._chat_icon_hot),
            ):
                hot = self._hovered_action == key
                if hot:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(self._action_btn_bg)
                    painter.drawRoundedRect(rect, 5, 5)
                (icon_hot if hot else icon).paint(
                    painter, rect.adjusted(3, 3, -3, -3)
                )

        if show_busy:
            stop_r = _session_stop_rect(row)
            hot = self._hovered_action == "stop"
            if hot:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._action_btn_bg)
                painter.drawRoundedRect(stop_r, 5, 5)
            (self._stop_icon_hot if hot else self._stop_icon).paint(
                painter, stop_r.adjusted(4, 4, -4, -4)
            )
        elif time_text:
            trect = QRect(
                row.right() - time_w - 6,
                row.top(),
                time_w,
                row.height(),
            )
            painter.setFont(time_font)
            painter.setPen(self._muted)
            painter.drawText(
                trect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                time_text,
            )

        painter.restore()


class _SpaceListWidget(QListWidget):
    """拦截项目行操作按钮 / busy 会话停止点击。"""

    action_new_session = pyqtSignal(str)
    action_more = pyqtSignal(str, QPoint)
    action_stop_session = pyqtSignal(str)
    project_toggle = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self._delegate: _WorkBuddyListDelegate | None = None

    def set_buddy_delegate(self, delegate: _WorkBuddyListDelegate) -> None:
        self._delegate = delegate
        self.setItemDelegate(delegate)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        row = self.row(item) if item is not None else -1
        action: str | None = None
        kind = str(item.data(_ROLE_KIND) or "") if item is not None else ""
        if item is not None and self._delegate is not None:
            visual = self.visualItemRect(item).adjusted(2, 1, -2, -1)
            if kind == _KIND_PROJECT:
                new_r, more_r = _project_action_rects(visual)
                if new_r.contains(pos):
                    action = "new"
                elif more_r.contains(pos):
                    action = "more"
            elif kind == _KIND_SESSION:
                sid = str(item.data(_ROLE_ID) or "")
                if sid and sid in self._delegate._busy_session_ids:
                    stop_r = _session_stop_rect(visual)
                    if stop_r.contains(pos):
                        action = "stop"
        if self._delegate is not None:
            self._delegate.set_hovered_row(row, action)
        if action:
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        if self._delegate is not None:
            self._delegate.set_hovered_row(-1, None)
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        if item is None:
            super().mousePressEvent(event)
            return
        kind = str(item.data(_ROLE_KIND) or "")
        visual = self.visualItemRect(item).adjusted(2, 1, -2, -1)

        if kind == _KIND_SESSION:
            sid = str(item.data(_ROLE_ID) or "")
            if (
                sid
                and self._delegate is not None
                and sid in self._delegate._busy_session_ids
            ):
                stop_r = _session_stop_rect(visual)
                if stop_r.contains(pos):
                    self.action_stop_session.emit(sid)
                    event.accept()
                    return
            super().mousePressEvent(event)
            return

        if kind != _KIND_PROJECT:
            super().mousePressEvent(event)
            return

        pid = str(item.data(_ROLE_ID) or "")
        hovered = (
            self._delegate is not None
            and self._delegate._hovered_row == self.row(item)
        )
        if hovered:
            new_r, more_r = _project_action_rects(visual)
            if new_r.contains(pos):
                self.action_new_session.emit(pid)
                event.accept()
                return
            if more_r.contains(pos):
                self.action_more.emit(pid, self.viewport().mapToGlobal(pos))
                event.accept()
                return
        self.project_toggle.emit(pid)
        event.accept()


class TestMgmtLeftPanel(QWidget):
    """WorkBuddy 风格左侧：顶栏入口 + 空间扁平列表。"""

    session_selected = pyqtSignal(str)
    new_task_requested = pyqtSignal()
    skill_chosen = pyqtSignal(object)  # str | None
    session_delete_requested = pyqtSignal(str)
    session_stop_requested = pyqtSignal(str)
    project_new_session_requested = pyqtSignal(str)
    project_remove_requested = pyqtSignal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        store: SessionStore | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtLeftPanel")
        self._store = store if store is not None else SessionStore()
        self._selected_session_id: str | None = None
        self._suppress_selection = False
        self._skill_menu: QMenu | None = None
        self._collapsed_project_ids: set[str] = set()
        self._busy_session_ids: set[str] = set()
        self._finished_session_ids: set[str] = set()
        self._breath_phase: float = 0.0
        self._breath_timer = QTimer(self)
        self._breath_timer.setInterval(BREATH_TICK_MS)
        self._breath_timer.timeout.connect(self._on_breath_tick)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 与 MQTT / ALM / BI 左侧顶栏同高，预留按钮扩展位（收起侧栏展开钮让位）
        from utils.left_container.layout_constants import (
            LEFT_TOP_BAR_GAP_BELOW,
            LEFT_TOP_BAR_HEIGHT,
            left_top_bar_margins,
        )

        self._top_bar = QWidget(self)
        self._top_bar.setObjectName("TestMgmtLeftTopBar")
        self._top_bar.setFixedHeight(LEFT_TOP_BAR_HEIGHT)
        top_row = QHBoxLayout(self._top_bar)
        top_row.setContentsMargins(*left_top_bar_margins())
        top_row.setSpacing(5)

        self._top_actions = QWidget(self._top_bar)
        self._top_actions.setObjectName("TestMgmtLeftTopActions")
        self._top_actions_layout = QHBoxLayout(self._top_actions)
        self._top_actions_layout.setContentsMargins(0, 0, 0, 0)
        self._top_actions_layout.setSpacing(5)
        self._top_actions_layout.addStretch(1)
        top_row.addWidget(self._top_actions, 1)
        root.addWidget(self._top_bar)

        gap = QWidget(self)
        gap.setObjectName("TestMgmtLeftTopGap")
        gap.setFixedHeight(LEFT_TOP_BAR_GAP_BELOW)
        gap.setStyleSheet("background: transparent;")
        root.addWidget(gap)

        body = QWidget(self)
        body.setObjectName("TestMgmtLeftBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(10, 0, 8, 10)
        body_layout.setSpacing(1)

        self._btn_new_task = QPushButton("＋  新建项目", body)
        self._btn_new_task.setObjectName("TestMgmtLeftNavBtn")
        self._btn_new_task.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_new_task.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_new_task.clicked.connect(self.new_task_requested.emit)
        body_layout.addWidget(self._btn_new_task)

        self._btn_skills = QPushButton("技能", body)
        self._btn_skills.setObjectName("TestMgmtLeftNavBtn")
        self._btn_skills.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_skills.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_skills.clicked.connect(self._open_skills_menu)
        body_layout.addWidget(self._btn_skills)

        self._space_label = QLabel("空间", body)
        self._space_label.setObjectName("TestMgmtLeftSectionLabel")
        body_layout.addWidget(self._space_label)

        self._tree_empty = QLabel(
            "暂无对话。点击上方「＋ 新建项目」开始任务", body
        )
        self._tree_empty.setObjectName("TestMgmtLeftTreeEmpty")
        self._tree_empty.setWordWrap(True)
        self._tree_empty.hide()
        body_layout.addWidget(self._tree_empty)

        self._list = _SpaceListWidget(body)
        self._list.setObjectName("TestMgmtProjectList")
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setSpacing(0)
        self._list.setUniformItemSizes(True)
        self._list.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._list.customContextMenuRequested.connect(self._on_list_context_menu)
        self._list.itemSelectionChanged.connect(self._on_selection_changed)
        self._list.action_new_session.connect(self.project_new_session_requested.emit)
        self._list.action_more.connect(self._on_project_more)
        self._list.action_stop_session.connect(self.session_stop_requested.emit)
        self._list.project_toggle.connect(self._toggle_project)

        self._delegate = _WorkBuddyListDelegate(self._list)
        self._list.set_buddy_delegate(self._delegate)
        # 兼容旧测试属性名
        self._tree = self._list

        body_layout.addWidget(self._list, 1)
        root.addWidget(body, 1)

        try:
            from components.scrollbar_helper import install_custom_scrollbars

            install_custom_scrollbars(self._list)
        except Exception:
            pass

        self.apply_theme()
        self.refresh_tree()

    @property
    def store(self) -> SessionStore:
        return self._store

    @property
    def selected_session_id(self) -> str | None:
        return self._selected_session_id

    def set_busy_sessions(self, session_ids: set[str] | list[str]) -> None:
        """更新正在生成的会话集合；多行可同时显示呼吸点。"""
        nxt = {str(s).strip() for s in (session_ids or []) if str(s).strip()}
        if nxt == self._busy_session_ids:
            return
        self._busy_session_ids = nxt
        # busy 优先生效：从完成角标中剔除
        if self._finished_session_ids & nxt:
            self._finished_session_ids -= nxt
            self._delegate.set_finished_sessions(self._finished_session_ids)
        self._delegate.set_busy_sessions(nxt)
        if nxt:
            if not self._breath_timer.isActive():
                self._breath_timer.start()
        else:
            self._breath_timer.stop()
            self._breath_phase = 0.0
            self._delegate.set_breath_phase(0.0)
        self._list.viewport().update()

    def mark_session_finished(self, session_id: str) -> None:
        """后台 run 完成后标记角标（当前选中会话不标）。"""
        sid = str(session_id or "").strip()
        if not sid or sid == self._selected_session_id:
            return
        if sid in self._busy_session_ids:
            return
        if sid in self._finished_session_ids:
            return
        self._finished_session_ids.add(sid)
        self._delegate.set_finished_sessions(self._finished_session_ids)
        self._list.viewport().update()

    def clear_finished_session(self, session_id: str) -> None:
        sid = str(session_id or "").strip()
        if not sid or sid not in self._finished_session_ids:
            return
        self._finished_session_ids.discard(sid)
        self._delegate.set_finished_sessions(self._finished_session_ids)
        self._list.viewport().update()

    def finished_session_ids(self) -> set[str]:
        return set(self._finished_session_ids)

    def set_session_activity(self, session_id: str, *, busy: bool = True) -> None:
        """兼容：增删单个会话的 busy 状态。"""
        sid = str(session_id or "").strip()
        if not sid:
            return
        ids = set(self._busy_session_ids)
        if busy:
            ids.add(sid)
        else:
            ids.discard(sid)
        self.set_busy_sessions(ids)

    def _on_breath_tick(self) -> None:
        if not self._busy_session_ids:
            self._breath_timer.stop()
            return
        self._breath_phase = breath_advance(self._breath_phase)
        self._delegate.set_breath_phase(self._breath_phase)
        # 只刷新 busy 会话行，禁止整 viewport 重绘
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item is None:
                continue
            if str(item.data(_ROLE_KIND) or "") != _KIND_SESSION:
                continue
            if str(item.data(_ROLE_ID) or "") not in self._busy_session_ids:
                continue
            idx = self._list.indexFromItem(item)
            if idx.isValid():
                self._list.update(idx)

    def clear_session_selection(self) -> None:
        self._suppress_selection = True
        self._selected_session_id = None
        self._list.clearSelection()
        self._suppress_selection = False

    def update_session_row(
        self,
        session_id: str,
        *,
        title: str | None = None,
        updated_at: str | None = None,
    ) -> bool:
        """定点更新会话行，避免整树重建。"""
        sid = str(session_id or "").strip()
        if not sid:
            return False
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item is None:
                continue
            if str(item.data(_ROLE_KIND) or "") != _KIND_SESSION:
                continue
            if str(item.data(_ROLE_ID) or "") != sid:
                continue
            if title is not None:
                item.setText(str(title))
                item.setToolTip(str(title))
            if updated_at is not None:
                item.setData(_ROLE_TIME, format_relative_time(updated_at))
            self._list.viewport().update()
            return True
        return False

    def refresh_tree(self, select_session_id: str | None = None) -> None:
        target = (
            select_session_id
            if select_session_id is not None
            else self._selected_session_id
        )
        self._suppress_selection = True
        self._list.clear()

        projects = self._store.list_projects(only_with_sessions=True)
        session_count = sum(len(self._store.list_sessions(p.id)) for p in projects)
        self._space_label.setText(
            f"空间 ({session_count})" if session_count else "空间"
        )

        if not projects:
            self._list.hide()
            self._tree_empty.show()
            if select_session_id is not None:
                self._selected_session_id = None
            self._suppress_selection = False
            return

        self._tree_empty.hide()
        self._list.show()
        self._delegate.set_collapsed(self._collapsed_project_ids)
        self._delegate.set_busy_sessions(self._busy_session_ids)
        self._delegate.set_finished_sessions(self._finished_session_ids)
        self._delegate.set_breath_phase(self._breath_phase)

        select_item: QListWidgetItem | None = None
        for project in projects:
            header = QListWidgetItem(project.name)
            header.setData(_ROLE_KIND, _KIND_PROJECT)
            header.setData(_ROLE_ID, project.id)
            header.setData(_ROLE_PATH, project.path or "")
            header.setFlags(Qt.ItemFlag.ItemIsEnabled)
            header.setSizeHint(QSize(0, _ROW_H))
            self._list.addItem(header)

            if project.id in self._collapsed_project_ids:
                continue
            for session in self._store.list_sessions(project.id):
                row = QListWidgetItem(session.title)
                row.setData(_ROLE_KIND, _KIND_SESSION)
                row.setData(_ROLE_ID, session.id)
                row.setData(_ROLE_TIME, format_relative_time(session.updated_at))
                row.setToolTip(session.title)
                row.setFlags(
                    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                )
                row.setSizeHint(QSize(0, _ROW_H))
                self._list.addItem(row)
                if target and session.id == target:
                    select_item = row

        if select_item is not None:
            self._list.setCurrentItem(select_item)
            self._selected_session_id = str(select_item.data(_ROLE_ID) or "")
        elif target:
            # 目标会话可能在折叠项目下：展开后重刷
            session = self._store.get_session(str(target))
            if session is not None and session.project_id in self._collapsed_project_ids:
                self._collapsed_project_ids.discard(session.project_id)
                self._suppress_selection = False
                self.refresh_tree(select_session_id=target)
                return
            self._selected_session_id = None
            self._list.clearSelection()
        self._suppress_selection = False

    def select_session(self, session_id: str | None, *, emit: bool = False) -> None:
        sid = str(session_id or "").strip() or None
        if not sid:
            self.clear_session_selection()
            self.refresh_tree(select_session_id="")
            return
        self.clear_finished_session(sid)
        self.refresh_tree(select_session_id=sid)
        if emit and sid:
            self.session_selected.emit(sid)

    def _toggle_project(self, project_id: str) -> None:
        pid = str(project_id or "").strip()
        if not pid:
            return
        if pid in self._collapsed_project_ids:
            self._collapsed_project_ids.discard(pid)
        else:
            self._collapsed_project_ids.add(pid)
        self.refresh_tree(select_session_id=self._selected_session_id)

    def _on_project_more(self, project_id: str, global_pos: QPoint) -> None:
        pid = str(project_id or "").strip()
        if not pid:
            return
        project = self._store.get_project(pid)
        path = (project.path if project else None) or ""

        menu = QMenu(self)
        install_fusion_menu_style(menu)
        menu.setStyleSheet(self._solid_menu_stylesheet())
        open_act = menu.addAction("打开文件夹")
        remove_act = menu.addAction("从列表中移除")
        chosen = menu.exec(global_pos)
        if chosen == open_act:
            self._open_project_folder(path)
        elif chosen == remove_act:
            self.project_remove_requested.emit(pid)

    def _open_project_folder(self, path: str) -> None:
        folder = str(path or "").strip()
        if not folder:
            return
        from pathlib import Path

        p = Path(folder)
        if not p.is_dir():
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.resolve())))

    def _on_selection_changed(self) -> None:
        if self._suppress_selection:
            return
        items = self._list.selectedItems()
        if not items:
            return
        item = items[0]
        kind = str(item.data(_ROLE_KIND) or "")
        item_id = str(item.data(_ROLE_ID) or "")
        if kind == _KIND_SESSION and item_id:
            if item_id == self._selected_session_id:
                return
            self._selected_session_id = item_id
            self.clear_finished_session(item_id)
            self.session_selected.emit(item_id)

    def _on_list_context_menu(self, pos) -> None:
        item = self._list.itemAt(pos)
        if item is None:
            return
        kind = str(item.data(_ROLE_KIND) or "")
        sid = str(item.data(_ROLE_ID) or "")
        if kind != _KIND_SESSION or not sid:
            return
        menu = QMenu(self)
        install_fusion_menu_style(menu)
        menu.setStyleSheet(self._solid_menu_stylesheet())
        rename = menu.addAction("重命名")
        delete = menu.addAction("删除任务")
        chosen = menu.exec(self._list.viewport().mapToGlobal(pos))
        if chosen == rename:
            self._rename_session(sid, str(item.toolTip() or item.text()))
        elif chosen == delete:
            self.session_delete_requested.emit(sid)

    def _rename_session(self, session_id: str, current_title: str) -> None:
        text, ok = QInputDialog.getText(
            self.window(),
            "重命名任务",
            "任务名称：",
            text=current_title,
        )
        if not ok:
            return
        title = str(text or "").strip()
        if not title:
            return
        self._store.rename_session(session_id, title)
        self.refresh_tree(select_session_id=session_id)

    def delete_session_and_reselect(self, session_id: str) -> str | None:
        sid = str(session_id or "").strip()
        if not sid:
            return self._selected_session_id
        was_current = sid == self._selected_session_id
        self._store.delete_session(sid)
        next_id = self._store.latest_session_id()
        if was_current:
            self._selected_session_id = next_id
        self.refresh_tree(select_session_id=self._selected_session_id)
        return self._selected_session_id

    def _open_skills_menu(self) -> None:
        sheet = self._solid_menu_stylesheet()
        menu = QMenu(self)
        install_fusion_menu_style(menu)
        menu.setStyleSheet(sheet)

        clear_act = menu.addAction("清除技能")
        clear_act.triggered.connect(lambda: self.skill_chosen.emit(None))
        menu.addSeparator()

        skills = discover_skills()
        if not skills:
            empty = menu.addAction("暂无可用技能")
            empty.setEnabled(False)
        else:
            for spec in skills:
                label = spec.name
                desc = short_description(spec.description, 36)
                if desc:
                    label = f"{spec.name}  ·  {desc}"
                act = menu.addAction(label)
                act.triggered.connect(
                    lambda _checked=False, sid=spec.id: self.skill_chosen.emit(sid)
                )

        menu.addSeparator()
        open_dir = menu.addAction("打开技能目录")
        open_dir.triggered.connect(self._open_skills_dir)

        self._skill_menu = menu
        menu.exec(self._btn_skills.mapToGlobal(self._btn_skills.rect().bottomLeft()))

    def _open_skills_dir(self) -> None:
        root = skills_root()
        root.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(root)))

    def _solid_menu_stylesheet(self) -> str:
        r = floating_menu_radius_px()
        r_item = token_radius("sm")
        return f"""
            QMenu {{
                background-color: {floating_menu_fill_css()};
                border: 1px solid {floating_menu_border_css()};
                border-radius: {r}px;
                padding: 6px;
                font-size: 10pt;
            }}
            QMenu::item {{
                padding: 8px 18px 8px 14px;
                color: {floating_menu_text_css()};
                border-radius: {r_item}px;
            }}
            QMenu::item:selected {{
                background-color: {floating_menu_item_hover_css()};
            }}
            QMenu::item:disabled {{
                color: {floating_menu_muted_css()};
            }}
            QMenu::separator {{
                height: 1px;
                margin: 4px 10px;
                background: {floating_menu_border_css()};
            }}
        """

    def apply_theme(self) -> None:
        dark = is_app_dark()
        fg = QColor(text_primary())
        muted = QColor(text_muted())
        # 相对左侧容器 surface 抬一层，贴近 WorkBuddy 选中块对比度
        elevated = QColor(tokens.color("surface-elevated", dark=dark))
        selected = QColor(elevated)
        selected.setAlpha(90 if dark else 110)
        hover = QColor(elevated)
        hover.setAlpha(55 if dark else 80)
        hover_css = (
            f"rgba({hover.red()},{hover.green()},{hover.blue()},{hover.alphaF():.3f})"
        )
        r = 8

        self._delegate.set_palette_colors(
            fg=fg,
            muted=muted,
            hover=hover,
            selected=selected,
        )

        self.setStyleSheet(
            f"""
            QWidget#TestMgmtLeftPanel {{
                background: transparent;
                border: none;
            }}
            QWidget#TestMgmtLeftTopBar,
            QWidget#TestMgmtLeftTopActions,
            QWidget#TestMgmtLeftBody {{
                background: transparent;
                border: none;
            }}
            QPushButton#TestMgmtLeftNavBtn {{
                background: transparent;
                border: none;
                border-radius: {r}px;
                color: {fg.name()};
                text-align: left;
                padding: 8px 10px;
                font-size: 13px;
            }}
            QPushButton#TestMgmtLeftNavBtn:hover {{
                background: {hover_css};
            }}
            QLabel#TestMgmtLeftSectionLabel {{
                color: {muted.name()};
                font-size: 12px;
                font-weight: 500;
                padding: 12px 10px 6px 10px;
                background: transparent;
                border: none;
            }}
            QLabel#TestMgmtLeftTreeEmpty {{
                color: {muted.name()};
                font-size: 12px;
                padding: 8px 10px;
                background: transparent;
                border: none;
            }}
            QListWidget#TestMgmtProjectList {{
                background: transparent;
                border: none;
                outline: none;
                color: {fg.name()};
                font-size: 13px;
                padding: 0 4px;
            }}
            QListWidget#TestMgmtProjectList::item {{
                min-height: {_ROW_H}px;
                padding: 0;
                margin: 0;
                border: none;
                background: transparent;
            }}
            QListWidget#TestMgmtProjectList::item:hover,
            QListWidget#TestMgmtProjectList::item:selected,
            QListWidget#TestMgmtProjectList::item:selected:active,
            QListWidget#TestMgmtProjectList::item:selected:!active {{
                background: transparent;
                color: {fg.name()};
                border: none;
            }}
            """
        )
        pal = self._list.palette()
        pal.setColor(pal.ColorRole.Highlight, QColor(0, 0, 0, 0))
        pal.setColor(pal.ColorRole.HighlightedText, fg)
        self._list.setPalette(pal)
        self._list.viewport().update()
