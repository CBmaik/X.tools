"""服务 Tab 测点 key 多选：只读摘要 + 可搜索下拉（入参/出参共用）。"""

from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from components.common.edit_widget_styles import EDIT_CELL_WIDGET_HEIGHT_PX
from components.common.service_input_keys import (
    format_service_input_keys_for_table,
    join_service_input_keys,
    parse_service_input_keys,
)

_FF = "'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif"

_SHELL_STYLE = f"""
    QFrame#serviceInputComboShell {{
        background: rgba(32,34,38,.96);
        border: 1px solid rgba(255,255,255,.12);
        border-radius: 4px;
        min-height: 28px;
        max-height: 28px;
    }}
    QFrame#serviceInputComboShell:hover {{
        border-color: rgba(255,255,255,.16);
        background: rgba(36,39,46,.95);
    }}
    QFrame#serviceInputComboShell:focus {{
        border: 1px solid #0098ff;
        background: rgba(36,39,46,.98);
    }}
    QFrame#serviceInputComboShell QLineEdit#serviceInputLine {{
        border: none !important;
        outline: none;
        background: transparent !important;
        color: #e8eaed;
        padding: 1px 4px 1px 10px !important;
        min-height: 18px;
        font-size: 13px;
        font-family: {_FF};
        selection-background-color: rgba(0,122,204,.45);
        selection-color: #fff;
    }}
    QFrame#serviceInputComboShell QLineEdit#serviceInputLine:focus {{
        border: none !important;
        background: transparent !important;
    }}
    QFrame#serviceInputComboShell QToolButton#serviceInputChevron {{
        border: none;
        border-left: 1px solid rgba(255,255,255,.10);
        border-top-right-radius: 4px;
        border-bottom-right-radius: 4px;
        background: transparent;
        color: #9aa3af;
        font-size: 12px;
        font-weight: 600;
        padding: 0;
        margin: 0;
        min-width: 28px;
        max-width: 28px;
        min-height: 20px;
        max-height: 20px;
    }}
    QFrame#serviceInputComboShell QToolButton#serviceInputChevron:hover {{
        color: #e8eaed;
        background: rgba(0,152,255,.14);
    }}
    QFrame#serviceInputComboShell QToolButton#serviceInputChevron:pressed {{
        background: rgba(0,152,255,.26);
    }}
"""
_POPUP = """
    QFrame#serviceInputPointsPopup {
        background: #1a1c20; border: 1px solid rgba(255,255,255,.10); border-radius: 8px;
    }
"""
_SEARCH = f"""
    QLineEdit {{
        background: rgba(24,26,30,.98); color: #e8eaed; border: none; border-radius: 6px;
        padding: 6px 10px; min-height: 30px; font-size: 13px; font-family: {_FF};
        selection-background-color: rgba(0,122,204,.55); selection-color: #fff;
    }}
    QLineEdit:focus {{ background: rgba(28,30,36,.98); }}
"""
_LIST = f"""
    QListWidget {{
        background: transparent; color: #e8eaed; border: none; font-size: 13px;
        font-family: {_FF}; outline: none; padding: 2px 0 0 0;
    }}
    QListWidget::item {{ padding: 6px 10px; min-height: 20px; border-radius: 4px; }}
    QListWidget::item:hover {{ background: rgba(255,255,255,.06); }}
    QListWidget::item:selected {{ background: rgba(0,122,204,.28); }}
"""
# 弹层列表专用垂直滚动条（与系统默认样式区分，细轨道 + 分层滑块）
_LIST_VSCROLL = """
    QScrollBar#servicePointsMultiListVScroll:vertical {
        background: rgba(22, 24, 28, 0.92);
        width: 9px;
        margin: 0 1px 0 0;
        border: none;
        border-radius: 5px;
    }
    QScrollBar#servicePointsMultiListVScroll::sub-page:vertical,
    QScrollBar#servicePointsMultiListVScroll::add-page:vertical {
        background: rgba(255, 255, 255, 0.035);
        border-radius: 4px;
    }
    QScrollBar#servicePointsMultiListVScroll::groove:vertical {
        background: transparent;
        border: none;
        border-radius: 4px;
        width: 9px;
    }
    QScrollBar#servicePointsMultiListVScroll::handle:vertical {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 rgba(58, 62, 70, 0.98),
            stop:0.42 rgba(105, 112, 126, 0.98),
            stop:0.58 rgba(105, 112, 126, 0.98),
            stop:1 rgba(58, 62, 70, 0.98));
        border: 1px solid rgba(0, 0, 0, 0.5);
        min-height: 28px;
        margin: 2px 1px 2px 1px;
        border-radius: 4px;
    }
    QScrollBar#servicePointsMultiListVScroll::handle:vertical:hover {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 rgba(78, 84, 94, 1),
            stop:0.5 rgba(128, 136, 152, 1),
            stop:1 rgba(78, 84, 94, 1));
        border-color: rgba(0, 152, 255, 0.4);
    }
    QScrollBar#servicePointsMultiListVScroll::handle:vertical:pressed {
        background: rgba(0, 100, 168, 0.75);
        border-color: rgba(0, 180, 255, 0.55);
    }
    QScrollBar#servicePointsMultiListVScroll::add-line:vertical,
    QScrollBar#servicePointsMultiListVScroll::sub-line:vertical {
        height: 0px;
        width: 0px;
        border: none;
        background: transparent;
    }
    QScrollBar#servicePointsMultiListVScroll::up-arrow:vertical,
    QScrollBar#servicePointsMultiListVScroll::down-arrow:vertical {
        height: 0px;
        width: 0px;
        background: transparent;
        border: none;
    }
"""
_MENU = "QMenu { background: transparent; border: none; padding: 0; }"


def _dedupe(seq):
    seen, out = set(), []
    for x in seq or []:
        t = str(x).strip() if x is not None else ""
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


class ServicePointsMultiSelector(QWidget):
    """只读摘要 + 下拉：左键打开弹层；支持搜索与多选。"""

    def apply_detail_dialog_shell_style(self, style: str) -> None:
        if style and hasattr(self, "_shell"):
            self._shell.setStyleSheet(style)
            h = max(32, EDIT_CELL_WIDGET_HEIGHT_PX)
            self._shell.setMinimumHeight(h)
            self._shell.setMaximumHeight(h)
            self.setFixedHeight(h + 4)

    def __init__(
        self,
        parent=None,
        *,
        chevron_tooltip=None,
        search_placeholder=None,
    ):
        super().__init__(parent)
        self._chevron_tooltip = chevron_tooltip or "选择测点（可多选）"
        self._search_placeholder = search_placeholder or "搜索标识符（可多选）"
        self._options, self._storage_order = [], []
        cur = Qt.CursorShape.PointingHandCursor

        lay = QHBoxLayout(self)
        lay.setContentsMargins(1, 2, 1, 2)
        lay.setSpacing(0)
        self.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

        self._shell = QFrame(self)
        self._shell.setObjectName("serviceInputComboShell")
        self._shell.setStyleSheet(_SHELL_STYLE)
        self._shell.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._shell.setMinimumHeight(28)
        self._shell.setMaximumHeight(28)
        self._shell.setCursor(cur)
        self._shell.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

        inner = QHBoxLayout(self._shell)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(0)

        self._line = QLineEdit(self._shell)
        self._line.setObjectName("serviceInputLine")
        self._line.setReadOnly(True)
        self._line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._line.setMinimumHeight(18)
        self._line.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._line.setCursor(cur)

        self._btn = QToolButton(self._shell)
        self._btn.setObjectName("serviceInputChevron")
        self._btn.setText("▾")
        self._btn.setToolTip(self._chevron_tooltip)
        self._btn.setFixedSize(28, 20)
        self._btn.setAutoRaise(True)
        self._btn.setCursor(cur)
        self._btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        inner.addWidget(self._line, 1, Qt.AlignmentFlag.AlignVCenter)
        inner.addWidget(self._btn, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self._shell, 1)
        self.setFocusProxy(self._shell)
        self.setCursor(cur)
        self._shell.installEventFilter(self)
        self._line.installEventFilter(self)
        self._btn.installEventFilter(self)

    def _open_on_left(self, event) -> bool:
        if not isinstance(event, QMouseEvent) or event.button() != Qt.MouseButton.LeftButton:
            return False
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self._open_popup()
        return True

    def eventFilter(self, obj, event):
        line, btn, shell = getattr(self, "_line", None), getattr(self, "_btn", None), getattr(self, "_shell", None)
        if line is None or btn is None or shell is None:
            return super().eventFilter(obj, event)
        if (
            obj in (line, btn, shell)
            and event.type() == QEvent.Type.MouseButtonPress
            and self._open_on_left(event)
        ):
            return True
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event):
        if self._open_on_left(event):
            event.accept()
        else:
            super().mousePressEvent(event)

    def set_options(self, point_keys):
        self._options = [str(k).strip() for k in (point_keys or []) if str(k).strip()]
        self._update_display()

    def set_value(self, raw):
        self._storage_order = _dedupe(parse_service_input_keys(raw))
        self._update_display()

    def get_value(self):
        return join_service_input_keys(_dedupe(self._storage_order))

    def _update_display(self):
        self._line.setText(
            format_service_input_keys_for_table(join_service_input_keys(self._storage_order))
        )

    def _open_popup(self):
        menu = QMenu(self)
        menu.setStyleSheet(_MENU)

        panel = QFrame(menu)
        panel.setObjectName("serviceInputPointsPopup")
        panel.setStyleSheet(_POPUP)
        root = QVBoxLayout(panel)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        search = QLineEdit(panel)
        search.setPlaceholderText(self._search_placeholder)
        search.setClearButtonEnabled(True)
        search.setStyleSheet(_SEARCH)

        lw = QListWidget(panel)
        lw.setObjectName("servicePointsMultiList")
        lw.verticalScrollBar().setObjectName("servicePointsMultiListVScroll")
        lw.setStyleSheet(_LIST + _LIST_VSCROLL)
        lw.setMinimumWidth(max(280, self._shell.width() + 24))
        lw.setMaximumHeight(220)
        lw.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lw.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        lw.setUniformItemSizes(True)

        sel = set(self._storage_order)
        lw.blockSignals(True)
        for k in self._options:
            it = QListWidgetItem(k)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            it.setCheckState(Qt.CheckState.Checked if k in sel else Qt.CheckState.Unchecked)
            lw.addItem(it)
        lw.blockSignals(False)

        root.addWidget(search)
        root.addWidget(lw, 1)

        def apply():
            vis, hid = [], []
            for i in range(lw.count()):
                it = lw.item(i)
                if it.checkState() != Qt.CheckState.Checked:
                    continue
                t = (it.text() or "").strip()
                if not t:
                    continue
                (hid if it.isHidden() else vis).append(t)
            chk = _dedupe(vis)
            for t in hid:
                if t not in chk:
                    chk.append(t)
            opts = set(self._options)
            orphans = [x for x in self._storage_order if x not in opts]
            self._storage_order = _dedupe(chk + [x for x in orphans if x not in chk])
            self._update_display()

        def refilter(t=""):
            q = (t or "").strip().lower()
            for i in range(lw.count()):
                it = lw.item(i)
                k = (it.text() or "").strip()
                it.setHidden(bool(q) and q not in k.lower())

        search.textChanged.connect(refilter)
        refilter(search.text())
        lw.itemChanged.connect(lambda *_: apply())

        act = QWidgetAction(menu)
        act.setDefaultWidget(panel)
        menu.addAction(act)
        search.setFocus()
        menu.exec(self._shell.mapToGlobal(QPoint(0, self._shell.height())))
        apply()
