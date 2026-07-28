"""小泰悬浮入口：支持窗口内 / 窗口外（桌面）两种悬浮模式。"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QContextMenuEvent, QCursor, QMouseEvent
from PyQt6.QtWidgets import QApplication, QFrame, QVBoxLayout, QWidget

from components.common.xiaotai_floating_preferences import (
    FLOATING_MODE_DESKTOP,
    FLOATING_MODE_IN_WINDOW,
    is_desktop_mode,
    load_floating_preferences,
    save_floating_preferences,
)
from components.common.xiaotai_mascot_avatar import MascotVisualState, XiaotaiMascotAvatar
from components.common.xiaotai_speech_bubble import (
    hide_xiaotai_hover_bubble,
    hide_xiaotai_speech,
    show_xiaotai_hover_bubble,
)
from components.common_menu import CommonMenu
from components.alm.theme_bridge import global_theme_manager
from utils.win_no_taskbar import apply_no_taskbar

try:
    from PyQt6 import sip
except Exception:  # pragma: no cover
    sip = None  # type: ignore[assignment]


def _qt_alive(obj) -> bool:
    if obj is None:
        return False
    if sip is not None:
        try:
            return not sip.isdeleted(obj)
        except Exception:
            pass
    try:
        obj.objectName()
    except RuntimeError:
        return False
    return True


class XiaotaiFloatingIcon(QFrame):
    """悬浮入口：透明外框 + 动效小泰，可窗口内或桌面级拖动。"""

    ICON_SIZE = 90
    DRAG_THRESHOLD_PX = 5
    EDGE_MARGIN = 8

    clicked = pyqtSignal()
    floating_mode_changed = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None, *, host: QWidget | None = None) -> None:
        super().__init__(parent)
        self._host = host or parent
        self._floating_mode = FLOATING_MODE_IN_WINDOW
        self._disposed = False
        self.setObjectName("XiaotaiFloatingIcon")
        self.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("")
        self._skip_pointed_tooltip = True
        self._mascot_state = MascotVisualState.IDLE
        self._dragging = False
        self._press_global = QPoint()
        self._drag_offset = QPoint()
        self._moved = False
        self._hover_leave_token = 0
        self._context_menu: CommonMenu | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._avatar = XiaotaiMascotAvatar.for_floating(self)
        self._avatar._skip_pointed_tooltip = True
        layout.addWidget(self._avatar, 0, Qt.AlignmentFlag.AlignCenter)
        self._avatar.installEventFilter(self)

        global_theme_manager.theme_changed.connect(self.apply_theme)
        self.apply_theme()

    def is_alive(self) -> bool:
        return (not self._disposed) and _qt_alive(self)

    def cleanup(self) -> None:
        """断开外部信号并作废延迟回调，供 deleteLater 前调用。"""
        if self._disposed:
            return
        self._disposed = True
        self._hover_leave_token += 1
        try:
            global_theme_manager.theme_changed.disconnect(self.apply_theme)
        except (TypeError, RuntimeError):
            pass
        try:
            self._avatar.removeEventFilter(self)
        except RuntimeError:
            pass
        hide_xiaotai_hover_bubble()
        hide_xiaotai_speech(restore_hover=False)
        try:
            self.hide()
        except RuntimeError:
            pass

    def host_widget(self) -> QWidget | None:
        return self._host

    def floating_mode(self) -> str:
        return self._floating_mode

    def is_desktop_floating(self) -> bool:
        return is_desktop_mode(self._floating_mode)

    def apply_theme(self, _theme: str = "") -> None:
        if not self.is_alive():
            return
        self.setStyleSheet(
            """
            QFrame#XiaotaiFloatingIcon {
                background: transparent;
                border: none;
            }
            """
        )
        if self._context_menu is not None and _qt_alive(self._context_menu):
            self._context_menu.apply_theme()

    def apply_saved_placement(self) -> None:
        """启动时恢复上次悬浮模式与位置。"""
        if not self.is_alive():
            return
        prefs = load_floating_preferences()
        if is_desktop_mode(str(prefs.get("mode", ""))):
            saved = QPoint(int(prefs.get("desktop_global_x", 0)), int(prefs.get("desktop_global_y", 0)))
            self.switch_to_desktop_floating(saved_global=saved)
            return
        self.place_default()

    def place_default(self) -> None:
        if not self.is_alive() or self.is_desktop_floating():
            return
        host = self._host
        if host is None or not _qt_alive(host):
            return
        pos = self._default_position(host)
        self.move(self._clamp_in_host(pos))
        self.raise_()

    def set_mascot_state(self, state: str | MascotVisualState) -> None:
        if not self.is_alive():
            return
        self._mascot_state = (
            state
            if isinstance(state, MascotVisualState)
            else MascotVisualState(str(state))
        )
        if not self._dragging and _qt_alive(self._avatar):
            self._avatar.set_visual_state(self._mascot_state)

    def set_active(self, active: bool) -> None:
        if self._mascot_state == MascotVisualState.BUSY:
            return
        self.set_mascot_state(
            MascotVisualState.ACTIVE if active else MascotVisualState.IDLE
        )

    def is_active(self) -> bool:
        return self._mascot_state in (
            MascotVisualState.ACTIVE,
            MascotVisualState.BUSY,
        )

    def switch_to_desktop_floating(self, *, saved_global: QPoint | None = None) -> None:
        if not self.is_alive() or self.is_desktop_floating():
            return
        hide_xiaotai_hover_bubble()
        hide_xiaotai_speech(restore_hover=False)

        global_pos = saved_global if saved_global is not None else self.mapToGlobal(QPoint(0, 0))

        self.hide()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setParent(None)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._floating_mode = FLOATING_MODE_DESKTOP
        self.move(self._clamp_on_screen(global_pos))
        self.show()
        self.raise_()
        QTimer.singleShot(0, self._apply_desktop_taskbar_policy)
        self._persist_mode_and_position()
        self.floating_mode_changed.emit(self._floating_mode)

    def switch_to_in_window_floating(self) -> None:
        if not self.is_alive() or not self.is_desktop_floating():
            return
        host = self._host
        if host is None or not _qt_alive(host):
            return
        hide_xiaotai_hover_bubble()
        hide_xiaotai_speech(restore_hover=False)

        global_pos = self.mapToGlobal(QPoint(0, 0))
        self.hide()
        self.setWindowFlags(Qt.WindowType.Widget)
        self.setParent(host)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self._floating_mode = FLOATING_MODE_IN_WINDOW
        local = host.mapFromGlobal(global_pos)
        self.move(self._clamp_in_host(local))
        self.show()
        self.raise_()
        save_floating_preferences(mode=FLOATING_MODE_IN_WINDOW)
        self.floating_mode_changed.emit(self._floating_mode)

    def _apply_desktop_taskbar_policy(self) -> None:
        if not self.is_alive() or not self.is_desktop_floating():
            return
        apply_no_taskbar(self, owner=self._host)

    def clamp_in_parent(self) -> None:
        if not self.is_alive():
            return
        if self.is_desktop_floating():
            self.move(self._clamp_on_screen(self.mapToGlobal(QPoint(0, 0))))
            return
        self.move(self._clamp_in_host(self.pos()))

    def _persist_mode_and_position(self) -> None:
        if self.is_desktop_floating():
            top_left = self.mapToGlobal(QPoint(0, 0))
            save_floating_preferences(
                mode=FLOATING_MODE_DESKTOP,
                desktop_global_x=top_left.x(),
                desktop_global_y=top_left.y(),
            )
        else:
            save_floating_preferences(mode=FLOATING_MODE_IN_WINDOW)

    def _screen_available_rect(self, *, at_global: QPoint | None = None) -> QRect:
        anchor = at_global or self.mapToGlobal(QPoint(self.width() // 2, self.height() // 2))
        screen = QApplication.screenAt(anchor)
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return QRect(0, 0, 1920, 1080)
        return screen.availableGeometry()

    def _clamp_on_screen(self, global_pos: QPoint) -> QPoint:
        geo = self._screen_available_rect(at_global=global_pos)
        margin = self.EDGE_MARGIN
        max_x = geo.x() + geo.width() - self.width() - margin
        max_y = geo.y() + geo.height() - self.height() - margin
        return QPoint(
            max(geo.x() + margin, min(global_pos.x(), max_x)),
            max(geo.y() + margin, min(global_pos.y(), max_y)),
        )

    def _clamp_in_host(self, pos: QPoint) -> QPoint:
        host = self._host
        if host is None:
            return pos
        margin = self.EDGE_MARGIN
        max_x = max(margin, host.width() - self.width() - margin)
        max_y = max(margin, host.height() - self.height() - margin)
        return QPoint(
            max(margin, min(pos.x(), max_x)),
            max(margin, min(pos.y(), max_y)),
        )

    def _member_cards_anchor(self, host: QWidget) -> QWidget | None:
        cards_host = getattr(host, "_alm_left_cards_host", None)
        if cards_host is not None:
            widget = cards_host.parentWidget()
            while widget is not None:
                if hasattr(widget, "viewport"):
                    return widget.viewport()
                widget = widget.parentWidget()
        left_stack = getattr(host, "left_stack", None)
        if left_stack is not None and left_stack.count() > 0:
            return left_stack.widget(0)
        return None

    def _default_position(self, host: QWidget) -> QPoint:
        inset_x = 12
        inset_y = 12
        anchor = self._member_cards_anchor(host)
        if anchor is not None and anchor.width() > 0 and anchor.height() > 0:
            bottom_left = anchor.mapTo(
                host,
                QPoint(inset_x, anchor.height() - inset_y),
            )
            return QPoint(bottom_left.x(), bottom_left.y() - self.height())

        sidebar_w = 72
        if hasattr(host, "sidebar"):
            sidebar_w = max(sidebar_w, host.sidebar.width())
        x = sidebar_w + 16
        y = max(80, (host.height() - self.height()) * 2 // 3)
        return QPoint(x, y)

    def _contains_global(self, global_pos: QPoint) -> bool:
        if self.is_desktop_floating():
            return self.frameGeometry().contains(global_pos)
        target = QApplication.widgetAt(global_pos)
        current: QWidget | None = target
        while current is not None:
            if current is self:
                return True
            current = current.parentWidget()
        return False

    def _schedule_hover_leave_check(self) -> None:
        self._hover_leave_token += 1
        token = self._hover_leave_token

        def check() -> None:
            if not self.is_alive() or token != self._hover_leave_token:
                return
            self._check_hover_pointer_left()

        QTimer.singleShot(40, check)

    def _on_hover_enter(self) -> None:
        if not self.is_alive() or self._dragging or not self.isVisible():
            return
        self._hover_leave_token += 1
        show_xiaotai_hover_bubble(self)

    def _on_hover_leave(self) -> None:
        if not self.is_alive():
            return
        self._schedule_hover_leave_check()

    def _check_hover_pointer_left(self) -> None:
        if not self.is_alive():
            return
        from components.common.xiaotai_speech_bubble import (
            xiaotai_bubble_mode,
            xiaotai_bubble_sync_pointer_state,
        )

        if xiaotai_bubble_mode() == "hover":
            xiaotai_bubble_sync_pointer_state()

    def _show_context_menu(self, event: QContextMenuEvent) -> None:
        hide_xiaotai_hover_bubble()
        hide_xiaotai_speech(restore_hover=False)
        menu = CommonMenu(self)
        menu.apply_theme()
        if self.is_desktop_floating():
            menu.add_option("切换到窗口内悬浮", self.switch_to_in_window_floating)
        else:
            menu.add_option("切换至窗口外悬浮", self.switch_to_desktop_floating)
        self._context_menu = menu
        menu.show_at(event.globalPos())

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._avatar:
            if event.type() == QEvent.Type.Enter:
                self._on_hover_enter()
            elif event.type() == QEvent.Type.Leave:
                self._on_hover_leave()
        return super().eventFilter(watched, event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._show_context_menu(event)

    def enterEvent(self, event) -> None:
        self._on_hover_enter()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._on_hover_leave()
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:
        hide_xiaotai_hover_bubble()
        super().hideEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.is_alive() and self.is_desktop_floating():
            QTimer.singleShot(0, self._apply_desktop_taskbar_policy)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.mapToGlobal(QPoint(0, 0))
            self._dragging = True
            self._moved = False
            self._avatar.set_dragging(True)
            hide_xiaotai_hover_bubble()
            hide_xiaotai_speech(restore_hover=False)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.buttons() & Qt.MouseButton.LeftButton:
            global_pos = event.globalPosition().toPoint()
            if not self._moved and (
                global_pos - self._press_global
            ).manhattanLength() >= self.DRAG_THRESHOLD_PX:
                self._moved = True
            if self._moved:
                if self.is_desktop_floating():
                    self.move(self._clamp_on_screen(global_pos - self._drag_offset))
                else:
                    host = self._host
                    if host is not None:
                        local = host.mapFromGlobal(global_pos - self._drag_offset)
                        self.move(self._clamp_in_host(local))
                self.raise_()
                host = self._host
                chat = getattr(host, "_xiaotai_chat", None) if host is not None else None
                if (
                    self.is_desktop_floating()
                    and chat is not None
                    and chat.is_open
                ):
                    chat.relayout_popups()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            return
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self._avatar.set_dragging(False)
            self._avatar.set_visual_state(self._mascot_state)
            if self._contains_global(QCursor.pos()):
                self._on_hover_enter()
            if self._moved:
                self._persist_mode_and_position()
                host = self._host
                chat = getattr(host, "_xiaotai_chat", None) if host is not None else None
                if chat is not None and chat.is_open:
                    chat.relayout_popups()
            elif not self._moved:
                self.clicked.emit()
        super().mouseReleaseEvent(event)
