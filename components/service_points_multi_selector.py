"""服务 Tab 测点 key 多选：只读摘要 + 可搜索下拉（入参/出参共用）。"""

from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtGui import QMouseEvent
from components.common.inline_search_field import setup_inline_search_field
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
from utils.theme_styles import (
    chip_border,
    edit_field_bg,
    edit_field_border,
    edit_popup_bg,
    edit_popup_border,
    edit_popup_item_hover_bg,
    edit_popup_item_selected_bg,
)

_FF = "'Segoe UI', 'Microsoft YaHei UI', Arial, sans-serif"
_MENU = "QMenu { background: transparent; border: none; padding: 0; }"


def _shell_style() -> str:
    from utils.theme_palette import is_app_dark, text_muted, text_primary

    focus_border = "#0098ff" if is_app_dark() else "#0D9488"
    chevron_hover_bg = "rgba(0,152,255,.14)" if is_app_dark() else "rgba(0,120,212,.12)"
    return f"""
    QFrame#serviceInputComboShell {{
        background: {edit_field_bg()};
        border: 1px solid {edit_field_border()};
        border-radius: 4px;
        min-height: 28px;
        max-height: 28px;
    }}
    QFrame#serviceInputComboShell:hover {{
        border-color: {chip_border()};
    }}
    QFrame#serviceInputComboShell:focus {{
        border: 1px solid {focus_border};
    }}
    QFrame#serviceInputComboShell QLineEdit#serviceInputLine {{
        border: none !important;
        outline: none;
        background: transparent !important;
        color: {text_primary()};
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
        border-left: 1px solid {chip_border()};
        border-top-right-radius: 4px;
        border-bottom-right-radius: 4px;
        background: transparent;
        color: {text_muted()};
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
        color: {text_primary()};
        background: {chevron_hover_bg};
    }}
    QFrame#serviceInputComboShell QToolButton#serviceInputChevron:pressed {{
        background: rgba(0,152,255,.26);
    }}
"""


def _popup_style() -> str:
    return f"""
    QFrame#serviceInputPointsPopup {{
        background: {edit_popup_bg()};
        border: 1px solid {edit_popup_border()};
        border-radius: 8px;
    }}
"""


def _search_style() -> str:
    from utils.theme_palette import text_primary

    return f"""
    QLineEdit {{
        background: {edit_field_bg()};
        color: {text_primary()};
        border: none;
        border-radius: 6px;
        text-align: left;
        padding: 6px 28px 6px 34px;
        min-height: 30px;
        font-size: 13px;
        font-family: {_FF};
        selection-background-color: rgba(0,122,204,.55);
        selection-color: #fff;
    }}
    QLineEdit::placeholder {{
        text-align: left;
    }}
    """


def _list_style() -> str:
    from utils.theme_palette import text_primary

    hover = edit_popup_item_hover_bg()
    selected = edit_popup_item_selected_bg()
    return f"""
    QListWidget {{
        background: transparent;
        color: {text_primary()};
        border: none;
        font-size: 13px;
        font-family: {_FF};
        outline: none;
        padding: 2px 0 0 0;
    }}
    QListWidget::item {{ padding: 6px 10px; min-height: 20px; border-radius: 4px; }}
    QListWidget::item:hover {{ background: {hover}; }}
    QListWidget::item:selected {{ background: {selected}; }}
"""


def _dedupe(seq):
    seen, out = set(), []
    for x in seq or []:
        t = str(x).strip() if x is not None else ""
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


class ServicePointsMultiSelector(QWidget):
    """只读摘要 + 下拉：左键打开弹层；默认多选，可切换单选。"""

    def apply_detail_dialog_shell_style(self, style: str) -> None:
        self._shell_style_override = style or None
        if style and hasattr(self, "_shell"):
            self._shell.setStyleSheet(style)
            h = max(32, EDIT_CELL_WIDGET_HEIGHT_PX)
            self._shell.setMinimumHeight(h)
            self._shell.setMaximumHeight(h)
            self.setFixedHeight(h + 4)

    def apply_theme(self) -> None:
        if not hasattr(self, "_shell"):
            return
        override = getattr(self, "_shell_style_override", None)
        if override:
            self._shell.setStyleSheet(override)
        else:
            self._shell.setStyleSheet(_shell_style())

    def __init__(
        self,
        parent=None,
        *,
        chevron_tooltip=None,
        search_placeholder=None,
        single_select: bool = False,
    ):
        super().__init__(parent)
        self._shell_style_override = None
        self._single_select = bool(single_select)
        if self._single_select:
            self._chevron_tooltip = chevron_tooltip or "选择测点标识符"
            self._search_placeholder = search_placeholder or "搜索标识符"
        else:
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
        self._shell.setStyleSheet(_shell_style())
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
        if self._single_select:
            key = str(raw or "").strip()
            self._storage_order = [key] if key else []
        else:
            self._storage_order = _dedupe(parse_service_input_keys(raw))
        self._update_display()

    def get_value(self):
        if self._single_select:
            return self._storage_order[0] if self._storage_order else ""
        return join_service_input_keys(_dedupe(self._storage_order))

    def _update_display(self):
        if self._single_select:
            self._line.setText(self._storage_order[0] if self._storage_order else "")
            self._line.setPlaceholderText("请选择标识符")
            return
        self._line.setText(
            format_service_input_keys_for_table(join_service_input_keys(self._storage_order))
        )

    def _open_popup(self):
        menu = QMenu(self)
        menu.setStyleSheet(_MENU)

        panel = QFrame(menu)
        panel.setObjectName("serviceInputPointsPopup")
        panel.setStyleSheet(_popup_style())
        root = QVBoxLayout(panel)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        search = QLineEdit(panel)
        search.setStyleSheet(_search_style())
        setup_inline_search_field(
            search,
            placeholder=self._search_placeholder,
            height=None,
            min_width=None,
            apply_style=False,
            add_icon=True,
            clear=True,
        )

        lw = QListWidget(panel)
        lw.setObjectName("servicePointsMultiList")
        lw.setStyleSheet(_list_style())
        lw.setMinimumWidth(max(280, self._shell.width() + 24))
        lw.setMaximumHeight(220)
        lw.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lw.setUniformItemSizes(True)
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(lw)

        if self._single_select:
            lw.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            current = self._storage_order[0] if self._storage_order else ""
            lw.blockSignals(True)
            for k in self._options:
                it = QListWidgetItem(k)
                it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                lw.addItem(it)
                if k == current:
                    it.setSelected(True)
                    lw.setCurrentItem(it)
            lw.blockSignals(False)
        else:
            lw.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
            sel = set(self._storage_order)
            lw.blockSignals(True)
            for k in self._options:
                it = QListWidgetItem(k)
                it.setFlags(
                    it.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled
                )
                it.setCheckState(
                    Qt.CheckState.Checked if k in sel else Qt.CheckState.Unchecked
                )
                lw.addItem(it)
            lw.blockSignals(False)

        root.addWidget(search)
        root.addWidget(lw, 1)

        def apply_multi():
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

        def pick_single(item):
            if item is None or item.isHidden():
                return
            key = (item.text() or "").strip()
            self._storage_order = [key] if key else []
            self._update_display()
            menu.close()

        def refilter(t=""):
            q = (t or "").strip().lower()
            for i in range(lw.count()):
                it = lw.item(i)
                k = (it.text() or "").strip()
                it.setHidden(bool(q) and q not in k.lower())

        search.textChanged.connect(refilter)
        refilter(search.text())
        if self._single_select:
            lw.itemClicked.connect(pick_single)
        else:
            lw.itemChanged.connect(lambda *_: apply_multi())

        act = QWidgetAction(menu)
        act.setDefaultWidget(panel)
        menu.addAction(act)
        search.setFocus()
        menu.exec(self._shell.mapToGlobal(QPoint(0, self._shell.height())))
        if not self._single_select:
            apply_multi()
