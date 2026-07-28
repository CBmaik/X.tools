import math
from PyQt6 import sip
from PyQt6.QtWidgets import (
    QWidget,
    QComboBox,
    QHBoxLayout,
    QSizePolicy,
    QStyle,
    QStyleOptionComboBox,
    QApplication,
    QPushButton,
    QWIDGETSIZE_MAX,
)
from PyQt6.QtGui import QFont, QFontMetrics, QResizeEvent
from PyQt6.QtCore import QSize, QTimer, Qt, QEvent, pyqtSignal
from components.trimmed_line_edit import TrimmedLineEdit
from utils.qt_font_utils import ensure_positive_point_size
from components.common.edit_widget_styles import (
    EDIT_CELL_WIDGET_HEIGHT_PX,
    EDIT_INNER_CONTROL_HEIGHT_PX,
    VALUE_EDIT_COMBO_PAD_LEFT,
    VALUE_EDIT_COMBO_TAIL_CHROME,
    build_value_edit_widget_stylesheet,
)
from components.common.value_edit_config import (
    BATCH_TOOLBAR_DUAL_MIN_WIDTH_PX,
    PLACEHOLDER_BY_VALUE_TYPE,
    STANDARD_VALUE_TYPES,
    STRING_LIKE_DATA_TYPES,
    TOOLTIP_BY_VALUE_TYPE,
    TYPES_WITH_INPUT,
    TYPES_RANGE_INPUT,
    build_type_mappings,
    value_type_needs_input,
)

_COMBO_LABEL_POINT_SIZE = 13
_COMBO_WIDTH_EXTRA_SLACK = 6
_COMBO_MIN_WIDTH = 108

CPU_PROCESS_TOP10_POINT_KEY = "CPUProcessTop10"
CPU_TOP10_DEFAULT_RANGE = "0-400"
CPU_TOP10_DEFAULT_STORED = "${cputop10}(" + CPU_TOP10_DEFAULT_RANGE + ")"
V_UNIT_DEFAULT_RANGE = "220-240"
V_UNIT_DEFAULT_STORED = "${randominterval}(" + V_UNIT_DEFAULT_RANGE + ")"
PERCENT_UNIT_DEFAULT_RANGE = "0-100"
PERCENT_UNIT_DEFAULT_STORED = "${randominterval}(" + PERCENT_UNIT_DEFAULT_RANGE + ")"
A_UNIT_DEFAULT_RANGE = "10-40"
A_UNIT_DEFAULT_STORED = "${randominterval}(" + A_UNIT_DEFAULT_RANGE + ")"
HZ_UNIT_DEFAULT_RANGE = "50-60"
HZ_UNIT_DEFAULT_STORED = "${randominterval}(" + HZ_UNIT_DEFAULT_RANGE + ")"
MA_UNIT_DEFAULT_RANGE = "30-50"
MA_UNIT_DEFAULT_STORED = "${randominterval}(" + MA_UNIT_DEFAULT_RANGE + ")"
CELSIUS_UNIT_DEFAULT_RANGE = "-20-80"
CELSIUS_UNIT_DEFAULT_STORED = "${randominterval}(" + CELSIUS_UNIT_DEFAULT_RANGE + ")"
KW_UNIT_DEFAULT_RANGE = "0.1-5"
KW_UNIT_DEFAULT_STORED = "${randominterval}(" + KW_UNIT_DEFAULT_RANGE + ")"
W_UNIT_DEFAULT_RANGE = "800-2400"
W_UNIT_DEFAULT_STORED = "${randominterval}(" + W_UNIT_DEFAULT_RANGE + ")"
KVAR_UNIT_DEFAULT_RANGE = "0.04-0.5"
KVAR_UNIT_DEFAULT_STORED = "${randominterval}(" + KVAR_UNIT_DEFAULT_RANGE + ")"
KVA_UNIT_DEFAULT_RANGE = "0.01-0.1"
KVA_UNIT_DEFAULT_STORED = "${randominterval}(" + KVA_UNIT_DEFAULT_RANGE + ")"
KWH_UNIT_DEFAULT_STORED = "${increment}"


def is_volt_unit(unit) -> bool:
    return str(unit or "").strip().upper() == "V"


def is_percent_unit(unit) -> bool:
    u = str(unit or "").strip()
    return u == "%" or u == "％"


def is_ampere_unit(unit) -> bool:
    return str(unit or "").strip().upper() == "A"


def is_hertz_unit(unit) -> bool:
    return str(unit or "").strip().lower() == "hz"


def is_milliampere_unit(unit) -> bool:
    return str(unit or "").strip().lower() == "ma"


def is_celsius_unit(unit) -> bool:
    u = str(unit or "").strip()
    return u in ("℃", "°C", "°c")


def is_kilowatt_unit(unit) -> bool:
    return str(unit or "").strip().lower() == "kw"


def is_watt_unit(unit) -> bool:
    return str(unit or "").strip().upper() == "W"


def is_kvar_unit(unit) -> bool:
    return str(unit or "").strip().lower() == "kvar"


def is_kva_unit(unit) -> bool:
    return str(unit or "").strip().lower() == "kva"


def is_kwh_unit(unit) -> bool:
    return str(unit or "").strip().lower() == "kwh"


def default_stored_val_for_import(point_key: str = "", unit: str = "") -> str:
    key = str(point_key or "").strip()
    if key == CPU_PROCESS_TOP10_POINT_KEY:
        return CPU_TOP10_DEFAULT_STORED
    if is_volt_unit(unit):
        return V_UNIT_DEFAULT_STORED
    if is_percent_unit(unit):
        return PERCENT_UNIT_DEFAULT_STORED
    if is_ampere_unit(unit):
        return A_UNIT_DEFAULT_STORED
    if is_hertz_unit(unit):
        return HZ_UNIT_DEFAULT_STORED
    if is_milliampere_unit(unit):
        return MA_UNIT_DEFAULT_STORED
    if is_celsius_unit(unit):
        return CELSIUS_UNIT_DEFAULT_STORED
    if is_kilowatt_unit(unit):
        return KW_UNIT_DEFAULT_STORED
    if is_watt_unit(unit):
        return W_UNIT_DEFAULT_STORED
    if is_kvar_unit(unit):
        return KVAR_UNIT_DEFAULT_STORED
    if is_kva_unit(unit):
        return KVA_UNIT_DEFAULT_STORED
    if is_kwh_unit(unit):
        return KWH_UNIT_DEFAULT_STORED
    return "${fixed}:0"


class ValueEditWidget(QWidget):
    """值编辑组件：类型下拉 + 可选参数输入（融合胶囊样式）。"""

    solo_mode_changed = pyqtSignal(bool)

    def __init__(self, parent=None, value_type='固定', value='', data_type=None, point_key=None):
        try:
            super().__init__(parent)
            self._init_state(data_type, point_key)
            self._build_ui(value_type, value)
            self._wire_signals()
            self.adjust_combo_width()
            self._refresh_for_type(self._current_type(), initial=True)
            self.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
            self.setProperty("editFocus", False)
            self._combo_view_filter_installed = False
            self.value_type_combo.installEventFilter(self)
            self.value_input.installEventFilter(self)
            self.destroyed.connect(self._cleanup_timers)
            QTimer.singleShot(0, self._attach_combo_view_filter)
            QTimer.singleShot(0, self._update_edit_focus_property)
        except Exception:
            self._build_fallback_ui(parent, value)

    # --- 初始化 ---

    def _init_state(self, data_type, point_key) -> None:
        self.setObjectName("valueEditRoot")
        self._point_data_type = str(data_type if data_type is not None else "").strip().upper()
        self._point_key = str(point_key or "").strip()
        self._batch_toolbar_mode = False
        self.type_mapping, self.reverse_mapping = build_type_mappings(self._point_key)

    def _build_ui(self, value_type: str, value: str) -> None:
        root = QHBoxLayout(self)
        root.setSpacing(0)
        root.setContentsMargins(0, 0, 0, 0)
        root.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.layout = root

        self.value_hint_btn = self._create_hint_icon()
        self._hint_wrap = QWidget(self)
        hint_lay = QHBoxLayout(self._hint_wrap)
        hint_lay.setContentsMargins(0, 0, 6, 0)
        hint_lay.setSpacing(0)
        hint_lay.addWidget(self.value_hint_btn)

        self.value_edit_fused = QWidget(self)
        self.value_edit_fused.setObjectName("valueEditFused")
        self.value_edit_fused.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.value_edit_fused.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.fused_layout = QHBoxLayout(self.value_edit_fused)
        self.fused_layout.setSpacing(0)
        self.fused_layout.setContentsMargins(0, 0, 0, 0)
        self.fused_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.value_type_combo = QComboBox(self.value_edit_fused)
        self.value_type_combo.addItems(list(STANDARD_VALUE_TYPES))
        if self._point_key == CPU_PROCESS_TOP10_POINT_KEY:
            idx = self.value_type_combo.findText("时间戳")
            if idx >= 0:
                self.value_type_combo.insertItem(idx, "CPUtop10")
            else:
                self.value_type_combo.addItem("CPUtop10")
        self.value_type_combo.setCurrentText(value_type)
        self.value_type_combo.setFixedHeight(EDIT_INNER_CONTROL_HEIGHT_PX)
        self.value_type_combo.setFrame(False)
        self.value_type_combo.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred
        )
        self.value_type_combo.setMinimumWidth(0)

        try:
            from utils.surface_styles import combo_down_arrow_path

            path = combo_down_arrow_path()
        except Exception:
            path = ""
        self._arrow_rule = self._arrow_stylesheet_rule(path)

        self.value_input = TrimmedLineEdit(self.value_edit_fused)
        self.value_input.setText(value)
        self.value_input.setFixedHeight(EDIT_INNER_CONTROL_HEIGHT_PX)
        self.value_input.setMinimumWidth(72)
        self.value_input.setFrame(False)

        self.fused_layout.addWidget(self.value_type_combo)
        self.fused_layout.addWidget(self.value_input, 1)
        self.fused_layout.setStretch(0, 0)
        self.fused_layout.setStretch(1, 1)

        root.addWidget(self._hint_wrap, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(self.value_edit_fused, 1)
        root.setStretch(0, 0)
        root.setStretch(1, 1)

    def _build_fallback_ui(self, parent, value: str) -> None:
        super().__init__(parent)
        self._init_state(None, "")
        self.layout = QHBoxLayout(self)
        self.value_type_combo = None
        self._arrow_rule = ""
        self.value_input = TrimmedLineEdit(self)
        self.value_input.setText(value)
        self.value_input.setFixedHeight(EDIT_INNER_CONTROL_HEIGHT_PX)
        self.value_edit_fused = QWidget(self)
        self.value_edit_fused.setObjectName("valueEditFused")
        self.value_edit_fused.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(self.value_edit_fused)
        lay.setContentsMargins(0, 0, 0, 0)
        self.value_input.setParent(self.value_edit_fused)
        self.value_input.setFrame(False)
        lay.addWidget(self.value_input, 1)
        self.layout.addWidget(self.value_edit_fused, 1)
        self.value_input.installEventFilter(self)
        self.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
        self.setProperty("editFocus", False)
        self._apply_styles(show_divider=False)
        QTimer.singleShot(0, self._update_edit_focus_property)

    def _wire_signals(self) -> None:
        self.value_type_combo.currentTextChanged.connect(self._on_type_changed)

    def _on_type_changed(self, text: str) -> None:
        self.adjust_combo_width()
        self._coerce_input_for_type(text)
        self._refresh_for_type(text)

    # --- 类型 / 布局 ---

    def _current_type(self) -> str:
        if getattr(self, "value_type_combo", None):
            return self.value_type_combo.currentText()
        return ""

    @staticmethod
    def _value_type_needs_input(value_type: str) -> bool:
        return value_type_needs_input(value_type)

    def _is_solo_value_type(self, value_type: str | None = None) -> bool:
        return not self._value_type_needs_input(
            value_type if value_type is not None else self._current_type()
        )

    def _refresh_for_type(self, value_type: str, *, initial: bool = False) -> None:
        needs_input = self._value_type_needs_input(value_type)
        self.value_input.setVisible(needs_input)
        self.fused_layout.setStretch(0, 0)
        self.fused_layout.setStretch(1, 1 if needs_input else 0)
        self._clear_fused_spacers()
        self._apply_styles(show_divider=needs_input)
        self.value_hint_btn.setToolTip(
            TOOLTIP_BY_VALUE_TYPE.get(
                value_type,
                "配置值类型\n• 选择左侧类型并填写右侧参数（如需要）",
            )
        )
        self.value_input.setPlaceholderText(PLACEHOLDER_BY_VALUE_TYPE.get(value_type, ""))
        self._sync_solo_compact_layout()
        if initial:
            self._sync_subcontrol_heights()

    def _clear_fused_spacers(self) -> None:
        while self.fused_layout.count() > 2:
            item = self.fused_layout.takeAt(2)
            if item.spacerItem():
                del item

    def _clear_root_trailing_stretch(self) -> None:
        while self.layout.count() > 2:
            item = self.layout.takeAt(2)
            if item.widget():
                item.widget().setParent(None)
            del item

    def set_batch_toolbar_mode(self, enabled: bool = True) -> None:
        self._batch_toolbar_mode = bool(enabled)
        self._sync_solo_compact_layout()

    def _sync_solo_compact_layout(self) -> None:
        if not getattr(self, "value_edit_fused", None) or not getattr(
            self, "value_type_combo", None
        ):
            return
        solo = self._is_solo_value_type()
        self.setProperty("editSolo", solo)
        combo_w = max(self.value_type_combo.width(), _COMBO_MIN_WIDTH)
        align_v = Qt.AlignmentFlag.AlignVCenter
        if solo:
            self._clear_root_trailing_stretch()
            self.layout.setAlignment(align_v | Qt.AlignmentFlag.AlignLeft)
            self.layout.setStretch(0, 0)
            self.layout.setStretch(1, 0)
            self.layout.addStretch(1)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.value_edit_fused.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )
            self.value_edit_fused.setFixedWidth(combo_w)
        else:
            self._clear_root_trailing_stretch()
            self.layout.setAlignment(align_v)
            self.layout.setStretch(0, 0)
            self.layout.setStretch(1, 1)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.value_edit_fused.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
            )
            self.value_edit_fused.setMinimumWidth(0)
            self.value_edit_fused.setMaximumWidth(QWIDGETSIZE_MAX)
        if self._batch_toolbar_mode:
            self.setMinimumWidth(0 if solo else BATCH_TOOLBAR_DUAL_MIN_WIDTH_PX)
            self.setMaximumWidth(QWIDGETSIZE_MAX)
        self._repolish_root()
        self.solo_mode_changed.emit(solo)

    def _repolish_root(self) -> None:
        self.style().unpolish(self)
        self.style().polish(self)
        self.updateGeometry()

    def _apply_styles(self, show_divider: bool | None = None) -> None:
        if show_divider is None:
            show_divider = self._value_type_needs_input(self._current_type())
        self.setStyleSheet(
            build_value_edit_widget_stylesheet(self._arrow_rule, show_divider=show_divider)
        )

    def apply_theme(self) -> None:
        try:
            from utils.surface_styles import combo_down_arrow_path

            self._arrow_rule = self._arrow_stylesheet_rule(combo_down_arrow_path())
        except Exception:
            pass
        self._apply_styles()
        self._repolish_root()

    # --- 下拉宽度 ---

    @staticmethod
    def _arrow_stylesheet_rule(down_arrow_path: str) -> str:
        if down_arrow_path:
            return f"""
                QComboBox::down-arrow {{
                    image: url({down_arrow_path});
                    width: 14px;
                    height: 14px;
                }}"""
        return """
                QComboBox::down-arrow {
                    width: 0px;
                    height: 0px;
                }"""

    @staticmethod
    def _combo_item_text_width(font_metrics: QFontMetrics, text: str) -> int:
        return max(
            font_metrics.horizontalAdvance(text),
            font_metrics.boundingRect(text).width(),
        )

    @staticmethod
    def _font_metrics_for_combo_labels() -> QFontMetrics:
        return QFontMetrics(QFont("Microsoft YaHei UI", _COMBO_LABEL_POINT_SIZE))

    def _style_combo_width_hint(self, text: str) -> int:
        combo = self.value_type_combo
        opt = QStyleOptionComboBox()
        opt.initFrom(combo)
        opt.currentText = text
        opt.editable = False
        opt.frame = combo.hasFrame()
        try:
            return max(
                0,
                combo.style()
                .sizeFromContents(
                    QStyle.ContentsType.CT_ComboBox, opt, QSize(-1, -1), combo
                )
                .width(),
            )
        except Exception:
            return 0

    def _compute_content_driven_combo_width(self) -> tuple[int, str]:
        if sip.isdeleted(self.value_type_combo):
            return _COMBO_MIN_WIDTH, ""
        fm_static = self._font_metrics_for_combo_labels()
        fm_resolved = QFontMetrics(
            ensure_positive_point_size(
                self.value_type_combo.font(), default_pt=_COMBO_LABEL_POINT_SIZE
            )
        )
        longest, max_text_width = "", 0
        for i in range(self.value_type_combo.count()):
            text = self.value_type_combo.itemText(i)
            tw = max(
                self._combo_item_text_width(fm_static, text),
                self._combo_item_text_width(fm_resolved, text),
            )
            if tw > max_text_width:
                max_text_width, longest = tw, text
        if not longest:
            longest = self._current_type() or "固定"
        metrics_ideal = int(
            math.ceil(
                max_text_width
                + VALUE_EDIT_COMBO_PAD_LEFT
                + VALUE_EDIT_COMBO_TAIL_CHROME
                + _COMBO_WIDTH_EXTRA_SLACK
            )
        )
        style_ideal = self._style_combo_width_hint(longest)
        cur = self._current_type()
        if cur and cur != longest:
            style_ideal = max(style_ideal, self._style_combo_width_hint(cur))
        if style_ideal > metrics_ideal + 14:
            style_ideal = metrics_ideal + 14
        base = max(metrics_ideal, style_ideal, _COMBO_MIN_WIDTH)
        return base + max(2, min(6, len(longest))), longest

    def adjust_combo_width(self) -> None:
        try:
            width, _ = self._compute_content_driven_combo_width()
            self.value_type_combo.setFixedWidth(max(_COMBO_MIN_WIDTH, int(width)))
        except RuntimeError:
            return  # C++ 对象已删除，静默退出
        except Exception:
            try:
                self.value_type_combo.setFixedWidth(_COMBO_MIN_WIDTH)
            except RuntimeError:
                return
        self._sync_solo_compact_layout()

    def _defer_layout_refresh(self) -> None:
        if getattr(self, "value_type_combo", None):
            if not hasattr(self, "_layout_refresh_timer"):
                self._layout_refresh_timer = QTimer(self)
                self._layout_refresh_timer.setSingleShot(True)
                self._layout_refresh_timer.timeout.connect(self._on_layout_refresh_tick)
            self._layout_refresh_timer.start(0)

    def _on_layout_refresh_tick(self) -> None:
        try:
            self.adjust_combo_width()
            self._sync_subcontrol_heights()
        except RuntimeError:
            pass  # widget 已销毁，C++ 对象不可访问

    def _cleanup_timers(self) -> None:
        """停止所有命名定时器，防止 widget 销毁后回调访问已删除的 C++ 对象。"""
        for attr in ("_layout_refresh_timer",):
            t = getattr(self, attr, None)
            if t is not None and t.isActive():
                t.stop()

    def showEvent(self, event):
        super().showEvent(event)
        self._defer_layout_refresh()

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        self._defer_layout_refresh()

    def _sync_subcontrol_heights(self) -> None:
        if not getattr(self, "value_type_combo", None):
            return
        outer_h, inner_h = EDIT_CELL_WIDGET_HEIGHT_PX, EDIT_INNER_CONTROL_HEIGHT_PX
        self.setFixedHeight(outer_h)
        self.value_type_combo.setFixedHeight(inner_h)
        self.value_input.setFixedHeight(inner_h)
        if getattr(self, "value_edit_fused", None):
            self.value_edit_fused.setFixedHeight(outer_h)
            self.value_edit_fused.setMinimumHeight(outer_h)
            self.value_edit_fused.setMaximumHeight(outer_h)

    # --- 数据类型 / 校验 ---

    def _fixed_value_allows_non_numeric(self) -> bool:
        return self._point_data_type in STRING_LIKE_DATA_TYPES

    def set_data_type(self, data_type) -> None:
        self._point_data_type = str(data_type if data_type is not None else "").strip().upper()

    # --- 焦点 ---

    @staticmethod
    def _create_hint_icon() -> QPushButton:
        btn = QPushButton("?")
        btn.setObjectName("ValueEditHintIcon")
        btn.setFlat(True)
        btn.setFixedSize(14, 14)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setStyleSheet(
            "QPushButton#ValueEditHintIcon {"
            "  background: transparent;"
            "  color: rgba(245, 197, 24, 0.92);"
            "  border: 1px solid rgba(245, 197, 24, 0.5);"
            "  border-radius: 7px;"
            "  font-size: 9px;"
            "  font-weight: 600;"
            "  padding: 0;"
            "  min-width: 14px; max-width: 14px;"
            "  min-height: 14px; max-height: 14px;"
            "}"
            "QPushButton#ValueEditHintIcon:hover {"
            "  background: rgba(245, 197, 24, 0.14);"
            "  color: rgba(255, 214, 102, 1);"
            "  border-color: rgba(245, 197, 24, 0.75);"
            "}"
        )
        return btn

    def _attach_combo_view_filter(self) -> None:
        if self._combo_view_filter_installed:
            return
        if sip.isdeleted(self.value_type_combo):
            return
        view = self.value_type_combo.view()
        if view is not None:
            view.installEventFilter(self)
            self._combo_view_filter_installed = True

    def _popup_is_open(self) -> bool:
        try:
            view = self.value_type_combo.view()
            return view is not None and view.isVisible()
        except Exception:
            return False

    def _update_edit_focus_property(self) -> None:
        if sip.isdeleted(self):
            return
        if getattr(self, "value_type_combo", None):
            if self._popup_is_open():
                focused = True
            else:
                fw = QApplication.focusWidget()
                focused = fw is not None and (fw is self or self.isAncestorOf(fw))
        else:
            fw = QApplication.focusWidget()
            focused = fw is not None and (fw is self or self.isAncestorOf(fw))
        if self.property("editFocus") != focused:
            self.setProperty("editFocus", focused)
            self._repolish_root()

    def eventFilter(self, obj, event):
        focus_events = (QEvent.Type.FocusIn, QEvent.Type.FocusOut)
        popup_events = (QEvent.Type.Show, QEvent.Type.Hide)
        if getattr(self, "value_type_combo", None):
            if obj in (self.value_type_combo, self.value_input) and event.type() in focus_events:
                QTimer.singleShot(0, self._update_edit_focus_property)
            elif (
                getattr(self, "_combo_view_filter_installed", False)
                and obj is self.value_type_combo.view()
                and event.type() in popup_events
            ):
                QTimer.singleShot(0, self._update_edit_focus_property)
        elif getattr(self, "value_input", None) and obj is self.value_input:
            if event.type() in focus_events:
                QTimer.singleShot(0, self._update_edit_focus_property)
        return super().eventFilter(obj, event)

    # --- 读写值 ---

    def get_value(self) -> str:
        if not self.value_type_combo:
            return self.value_input.text().strip()
        current_type = self._current_type()
        token = self.type_mapping[current_type]
        if current_type == "固定":
            return f"{token}:{self.value_input.text().strip()}"
        if current_type not in TYPES_WITH_INPUT:
            return token
        text = self.value_input.text().strip()
        if current_type in TYPES_RANGE_INPUT:
            return f"{token}({text})"
        if current_type == "增量倍率":
            return f"{token}*{text}"
        return token

    @staticmethod
    def _is_valid_range(text: str) -> bool:
        if "-" not in text:
            return False
        parts = text.split("-")
        if len(parts) != 2:
            return False
        for part in parts:
            part = part.strip()
            if not part:
                return False
            try:
                float(part)
            except ValueError:
                return False
        return True

    def validate(self) -> bool:
        if not self.value_type_combo:
            text = self.value_input.text().strip()
            if not text:
                return False
            if self._fixed_value_allows_non_numeric():
                return True
            try:
                float(text)
                return True
            except ValueError:
                return False
        current_type = self._current_type()
        if current_type not in TYPES_WITH_INPUT:
            return True
        text = self.value_input.text().strip()
        if not text:
            return False
        if current_type in TYPES_RANGE_INPUT:
            return self._is_valid_range(text)
        if current_type == "固定" and self._fixed_value_allows_non_numeric():
            return True
        try:
            float(text)
            return True
        except ValueError:
            return False

    def set_value(self, saved_value) -> None:
        if saved_value is None:
            raw = ""
        elif isinstance(saved_value, str):
            raw = saved_value
        else:
            raw = str(saved_value)

        if (
            self._point_key == CPU_PROCESS_TOP10_POINT_KEY
            and self.value_type_combo
            and not raw.strip()
        ):
            self.value_input.setText(CPU_TOP10_DEFAULT_RANGE)
            self.value_type_combo.setCurrentText("CPUtop10")
            self.adjust_combo_width()
            self._refresh_for_type("CPUtop10")
            return

        display_type, input_value = self._parse_stored_value(raw)
        self.value_input.setText(input_value)
        if self.value_type_combo:
            if display_type == "CPUtop10" and self.value_type_combo.findText("CPUtop10") < 0:
                display_type = "固定"
            self.value_type_combo.setCurrentText(display_type)
            self.adjust_combo_width()
            self._refresh_for_type(display_type)

    def _parse_stored_value(self, raw: str) -> tuple[str, str]:
        display_type, input_value = "固定", raw
        if raw.startswith("${cputop10}(") and raw.endswith(")"):
            input_value = raw[len("${cputop10}(") : -1]
            display_type = "CPUtop10"
            if "-" not in input_value:
                input_value = CPU_TOP10_DEFAULT_RANGE
        elif raw == "${random}":
            display_type, input_value = "随机区间", "0-100"
        elif raw.startswith("${randominterval}(") and raw.endswith(")"):
            input_value = raw[len("${randominterval}(") : -1]
            display_type = "随机区间"
            if "-" not in input_value:
                input_value = f"{input_value}-{int(input_value) + 100}"
        elif raw.startswith("${incrementalmultiplier}*"):
            input_value = raw.split("*", 1)[1]
            display_type = "增量倍率"
            if "-" in input_value:
                input_value = input_value.split("-")[0].strip()
        elif ":" in raw:
            token, input_value = raw.split(":", 1)
            if token in self.reverse_mapping:
                display_type = self.reverse_mapping[token]
                input_value = self._normalize_parsed_input(display_type, input_value)
            else:
                display_type, input_value = "固定", raw
                if "-" in input_value:
                    input_value = input_value.split("-")[0].strip()
        elif raw in self.reverse_mapping:
            display_type, input_value = self.reverse_mapping[raw], ""
        elif "-" in input_value:
            input_value = input_value.split("-")[0].strip()
        return display_type, input_value

    def _normalize_parsed_input(self, display_type: str, input_value: str) -> str:
        if display_type == "随机区间" and "-" not in input_value:
            return f"{input_value}-{int(input_value) + 100}"
        if display_type == "CPUtop10" and "-" not in input_value:
            return CPU_TOP10_DEFAULT_RANGE
        if display_type in ("固定", "增量倍率") and "-" in input_value:
            return input_value.split("-")[0].strip()
        return input_value

    def _coerce_input_for_type(self, current_type: str) -> None:
        text = self.value_input.text().strip()
        if current_type == "随机区间":
            if not text:
                self.value_input.setText("200-300")
            elif "-" not in text:
                try:
                    base = int(text)
                    self.value_input.setText(f"{base}-{base + 100}")
                except (ValueError, TypeError):
                    self.value_input.setText("200-300")
        elif current_type == "CPUtop10":
            if not text:
                self.value_input.setText(CPU_TOP10_DEFAULT_RANGE)
            elif "-" not in text:
                try:
                    base = int(text)
                    self.value_input.setText(f"{base}-{base + 400}")
                except (ValueError, TypeError):
                    self.value_input.setText(CPU_TOP10_DEFAULT_RANGE)
        elif current_type in ("固定", "增量倍率") and "-" in text:
            self.value_input.setText(text.split("-")[0].strip())
