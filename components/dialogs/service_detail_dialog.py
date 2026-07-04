from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QSize
from PyQt6.QtGui import QIcon, QPixmap
from datetime import datetime

from utils.style_manager import global_style_manager
from utils.path_manager import global_path_manager
from utils.theme_palette import required_field_label_html
from components.trimmed_line_edit import TrimmedLineEdit
from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import install_dialog_chrome, DialogHeaderBar
from components.service_points_multi_selector import ServicePointsMultiSelector
from components.common.service_input_keys import (
    format_service_input_keys_for_table,
    parse_service_input_keys,
    join_service_input_keys,
)
from components.common.service_point_candidates import (
    keys_for_service_input_params,
    keys_for_service_output_params,
)


class ServiceDetailDialog(ModalDialog):
    data_saved = pyqtSignal(dict)

    _LABEL_MIN_WIDTH = 88

    @classmethod
    def _sd_style(cls, name: str, fallback: str = "") -> str:
        return global_style_manager.get_style("service_detail_dialog", name, fallback)

    def _create_field_label(self, text: str, required: bool = False) -> QLabel:
        label = QLabel(self)
        if required:
            label.setText(required_field_label_html(text))
        else:
            label.setText(text)
        label.setStyleSheet(self._sd_style("form_label"))
        label.setMinimumWidth(self._LABEL_MIN_WIDTH)
        label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        return label

    def _create_form_row(
        self, label_text: str, widget: QWidget, required: bool = False
    ) -> QWidget:
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(self._create_field_label(label_text, required), 0)
        layout.addWidget(widget, 1)
        return row

    def _apply_input_style(self, widget: QWidget) -> None:
        style = self._sd_style("form_input")
        if style:
            widget.setStyleSheet(style)

    def _section_header(self, title: str) -> QLabel:
        header = QLabel(title, self)
        header.setObjectName("PointDetailSectionHeader")
        header.setStyleSheet(self._sd_style("section_header"))
        return header

    def __init__(self, parent=None, service_data=None, data_row_index=-1):
        super().__init__(parent)

        self._table = parent
        self.data_row_index = data_row_index

        self.original_data = {}
        if service_data:
            self.original_data = service_data.copy()

        self.service_data = service_data or {}

        self.is_edit_mode = False
        self.backup_data = {}
        self.identifier_edit = None
        self.input_selector = None
        self.output_selector = None
        self._field_base_styles = {}

        self.setWindowTitle("服务详情")
        self.setFixedSize(540, 520)
        self.setModal(True)

        dialog_style = self._sd_style("dialog") or global_style_manager.get_style(
            "window", "detail_dialog"
        )
        if dialog_style:
            self.setStyleSheet(dialog_style)

        self.center_on_screen()
        self.init_layout()

    def init_layout(self):
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(12)
        self.layout.setContentsMargins(0, 0, 0, 14)
        install_dialog_chrome(self, self.layout, "服务详情")

        self._chrome_header = DialogHeaderBar("服务详情", self, show_close=False)
        self.layout.addWidget(self._chrome_header)
        self._add_custom_close_button()

        self.title_container = QWidget(self)
        title_layout = QHBoxLayout(self.title_container)
        title_layout.setContentsMargins(15, 10, 15, 5)
        title_layout.setSpacing(0)

        self.title_label = QLabel("服务详情")
        self.title_label.setStyleSheet(self._sd_style("title"))
        title_layout.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_layout.addStretch()

        self.layout.addWidget(self.title_container)

        self.content_container = QWidget(self)
        content_container_layout = QVBoxLayout(self.content_container)
        content_container_layout.setContentsMargins(15, 0, 15, 0)
        content_container_layout.setSpacing(0)

        self.content_scroll = self._create_content_area()
        content_container_layout.addWidget(self.content_scroll)

        self.layout.addWidget(self.content_container)

        separator = QFrame(self)
        separator.setObjectName("PointDetailActionSeparator")
        separator.setFixedHeight(1)
        separator.setStyleSheet(self._sd_style("action_separator"))
        self.layout.addWidget(separator)

        self.button_container = self._create_button_area()
        self.layout.addWidget(self.button_container)

    def _add_custom_close_button(self):
        sm = global_style_manager
        self._close_btn = QPushButton()
        self._close_btn.setObjectName("GatewayCloseBtn")
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        icon_name = "close_icon.svg" if sm.is_dark_mode else "close_icon_dark.svg"
        icon_path = global_path_manager.get_icon_path(icon_name)
        self._close_btn.setIcon(QIcon(QPixmap(icon_path)))
        self._close_btn.setIconSize(QSize(16, 16))
        self._close_btn.setStyleSheet(sm.get_style('gateway_dialog', 'close_button'))
        self._close_btn.clicked.connect(self._dismiss_dialog)
        self._chrome_header.layout().addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

    def _create_button_area(self):
        button_container = QWidget(self)
        button_layout = QHBoxLayout(button_container)
        button_layout.setContentsMargins(15, 0, 15, 0)
        button_layout.setSpacing(10)

        button_layout.addStretch()

        self.edit_toggle_btn = QPushButton("编辑")
        self.edit_toggle_btn.setFixedHeight(38)
        self.edit_toggle_btn.setMinimumWidth(88)
        self.edit_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_toggle_btn.clicked.connect(self._on_edit_toggle_clicked)
        button_layout.addWidget(self.edit_toggle_btn)

        self.close_save_btn = QPushButton("关闭")
        self.close_save_btn.setFixedHeight(38)
        self.close_save_btn.setMinimumWidth(88)
        self.close_save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_save_btn.clicked.connect(self._on_close_save_clicked)
        button_layout.addWidget(self.close_save_btn)

        self._apply_button_styles()

        return button_container

    def _apply_button_styles(self):
        if self.is_edit_mode:
            self.edit_toggle_btn.setStyleSheet(self._sd_style("btn_link"))
            self.close_save_btn.setStyleSheet(self._sd_style("btn_save"))
        else:
            self.edit_toggle_btn.setStyleSheet(self._sd_style("btn_edit"))
            self.close_save_btn.setStyleSheet(self._sd_style("btn_link"))

    def _on_edit_toggle_clicked(self):
        if not self.is_edit_mode:
            self._enter_edit_mode()
        else:
            self._cancel_edit_mode()

    def _dismiss_dialog(self) -> None:
        self.reject()

    def _on_close_save_clicked(self):
        if self.is_edit_mode:
            self._save_and_exit()
        else:
            self._dismiss_dialog()

    def _enter_edit_mode(self):
        self.is_edit_mode = True
        self.backup_data = self.service_data.copy() if self.service_data else {}

        self._build_edit_content()
        self._populate_edit_fields()
        self.view_content_widget.setVisible(False)
        self.edit_content_widget.setVisible(True)

        self.edit_toggle_btn.setText("取消")
        self.close_save_btn.setText("保存")
        self._apply_button_styles()

        self.title_label.setText("编辑服务")

    def _cancel_edit_mode(self):
        self.is_edit_mode = False
        self.service_data = (
            self.backup_data.copy()
            if self.backup_data
            else (self.original_data.copy() if self.original_data else {})
        )

        self._populate_view_content()
        self.edit_content_widget.setVisible(False)
        self.view_content_widget.setVisible(True)

        self.edit_toggle_btn.setText("编辑")
        self.close_save_btn.setText("关闭")
        self._apply_button_styles()

        self.title_label.setText("服务详情")

    def _show_validation_hint(
        self, message: str, widget: Optional[QWidget] = None
    ) -> None:
        from utils.rounded_tooltip import show_hover_hint_at

        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)
            err = self._sd_style("form_field_error")
            key = id(widget)
            if err and key not in self._field_base_styles:
                self._field_base_styles[key] = widget.styleSheet()
            if err and key in self._field_base_styles:
                widget.setStyleSheet(f"{self._field_base_styles[key]}\n{err}")
            global_pos = widget.mapToGlobal(widget.rect().bottomLeft())
            show_hover_hint_at(global_pos, message, 2500)
        else:
            anchor = self.close_save_btn
            pos = anchor.mapToGlobal(anchor.rect().topLeft())
            show_hover_hint_at(pos, message, 2500)

    def _save_and_exit(self):
        edited_data = self._collect_current_data()

        ident = (edited_data.get("identifier") or "").strip()
        if not ident:
            self._show_validation_hint(
                "标识符不能为空", self.identifier_edit
            )
            return

        in_keys = parse_service_input_keys(edited_data.get("key", ""))
        if not in_keys:
            self._show_validation_hint(
                "入参测点不能为空", self.input_selector
            )
            return

        if not self._validate_identifier_unique(ident):
            self._show_validation_hint(
                f"标识符「{ident}」已存在，请使用唯一值。"
            )
            return

        self.service_data = edited_data
        self.original_data = edited_data.copy()

        self.is_edit_mode = False

        self._populate_view_content()
        self.edit_content_widget.setVisible(False)
        self.view_content_widget.setVisible(True)

        self.edit_toggle_btn.setText("编辑")
        self.close_save_btn.setText("关闭")
        self._apply_button_styles()

        self.title_label.setText("服务详情")

        self.close_save_btn.setFocus(Qt.FocusReason.OtherFocusReason)
        QTimer.singleShot(0, lambda d=edited_data: self.data_saved.emit(d))

    def _validate_identifier_unique(self, identifier: str) -> bool:
        if not self._table or not hasattr(self._table, "points_data"):
            return True
        pdata = self._table.points_data
        idx = self.data_row_index
        for i, row in enumerate(pdata):
            if i == idx:
                continue
            if not isinstance(row, dict):
                continue
            if str(row.get("identifier", "")).strip() == identifier:
                return False
        return True

    def _points_list_for_selectors(self):
        sup = getattr(self._table, "device_points_supplier", None) if self._table else None
        if callable(sup):
            try:
                return sup() or []
            except Exception:
                return []
        return []

    def _style_service_selector(
        self, selector: Optional[ServicePointsMultiSelector]
    ) -> None:
        if selector is None:
            return
        shell = self._sd_style("service_selector_shell")
        if shell:
            selector.apply_detail_dialog_shell_style(shell)

    def _create_content_area(self):
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setStyleSheet(self._sd_style("scroll_area"))

        content_widget = QWidget()
        content_widget.setObjectName("content_widget")
        content_widget.setStyleSheet(self._sd_style("content_panel"))
        self._content_widget = content_widget

        self.content_layout = QVBoxLayout(content_widget)
        self.content_layout.setContentsMargins(18, 16, 18, 16)
        self.content_layout.setSpacing(14)

        self.view_content_widget = QWidget()
        self.view_content_widget.setObjectName("view_content")
        self.view_layout = QVBoxLayout(self.view_content_widget)
        self.view_layout.setContentsMargins(0, 0, 0, 0)
        self.view_layout.setSpacing(12)
        self._populate_view_content()
        self.content_layout.addWidget(self.view_content_widget)

        self.edit_content_widget = QWidget()
        self.edit_content_widget.setObjectName("edit_content")
        self.edit_layout = QVBoxLayout(self.edit_content_widget)
        self.edit_layout.setContentsMargins(0, 0, 0, 0)
        self.edit_layout.setSpacing(12)
        self.edit_content_widget.setVisible(False)
        self.content_layout.addWidget(self.edit_content_widget)

        self.content_layout.addStretch()
        scroll_area.setWidget(content_widget)

        return scroll_area

    def _publish_display_pair(self):
        sd = self.service_data
        lookup = str(sd.get("key", "") or "").strip()
        pub = str(sd.get("publish_val", "") or "").strip()
        ts_show = sd.get("ts", 0) or 0

        if (not pub) and self._table and lookup and hasattr(self._table, "get_latest_point_data"):
            try:
                latest = self._table.get_latest_point_data(lookup) or {}
                lp = str(latest.get("publish_val", "") or "").strip()
                if lp:
                    pub = lp
                    ts_show = latest.get("ts", 0) or ts_show
            except Exception:
                pass

        pub_disp = pub if pub else "-"
        ts_disp = self.format_timestamp(ts_show) if pub_disp != "-" else "-"
        return pub_disp, ts_disp

    def _populate_view_content(self):
        while self.view_layout.count():
            item = self.view_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        sd = self.service_data
        ident = sd.get("identifier", "") or "-"
        service_name = sd.get("ServiceName", "") or "-"
        in_disp = format_service_input_keys_for_table(sd.get("key", "")) or "-"
        out_disp = format_service_input_keys_for_table(sd.get("val", "")) or "-"
        pub_disp, pub_ts_disp = self._publish_display_pair()
        cfg_ts = self.format_timestamp(sd.get("ts", 0))

        basic_group = self._create_info_section(
            "基本信息",
            [
                ("服务名称", service_name),
                ("标识符", ident),
                ("入参测点", in_disp),
                ("出参测点", out_disp),
                ("发布值", pub_disp),
                ("发布时间", pub_ts_disp),
                ("配置更新时间", cfg_ts),
            ],
        )
        self.view_layout.addWidget(basic_group)

    def _build_edit_content(self):
        while self.edit_layout.count():
            item = self.edit_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self._field_base_styles = {}

        form_widget = QWidget(self)
        form_layout = QVBoxLayout(form_widget)
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.setSpacing(14)

        form_layout.addWidget(self._section_header("基本信息"))

        self.service_name_edit = TrimmedLineEdit(self)
        self.service_name_edit.setText(str(self.service_data.get("ServiceName", "")))
        self.service_name_edit.setPlaceholderText("请输入服务名称")
        self._apply_input_style(self.service_name_edit)
        form_layout.addWidget(
            self._create_form_row("服务名称", self.service_name_edit)
        )

        self.identifier_edit = TrimmedLineEdit(self)
        self.identifier_edit.setText(str(self.service_data.get("identifier", "")))
        self.identifier_edit.setPlaceholderText("请输入标识符")
        self._apply_input_style(self.identifier_edit)
        form_layout.addWidget(
            self._create_form_row("标识符", self.identifier_edit, required=True)
        )

        self.input_selector = ServicePointsMultiSelector(
            self,
            chevron_tooltip="选择入参测点（可多选）",
        )
        self.input_selector.set_options(
            keys_for_service_input_params(self._points_list_for_selectors())
        )
        self.input_selector.set_value(self.service_data.get("key", ""))
        self._style_service_selector(self.input_selector)
        form_layout.addWidget(
            self._create_form_row("入参测点", self.input_selector, required=True)
        )

        self.output_selector = ServicePointsMultiSelector(
            self,
            chevron_tooltip="选择出参测点（可多选）",
        )
        self.output_selector.set_options(
            keys_for_service_output_params(self._points_list_for_selectors())
        )
        raw_val = self.service_data.get("val", "")
        self.output_selector.set_value(
            raw_val if isinstance(raw_val, str) else str(raw_val or "")
        )
        self._style_service_selector(self.output_selector)
        form_layout.addWidget(
            self._create_form_row("出参测点", self.output_selector)
        )

        self.edit_layout.addWidget(form_widget)

    def _populate_edit_fields(self):
        if self.identifier_edit:
            self.identifier_edit.setText(str(self.service_data.get("identifier", "")))
        if getattr(self, "service_name_edit", None):
            self.service_name_edit.setText(str(self.service_data.get("ServiceName", "")))
        if self.input_selector:
            self.input_selector.set_value(self.service_data.get("key", ""))
        if self.output_selector:
            raw_val = self.service_data.get("val", "")
            self.output_selector.set_value(
                raw_val if isinstance(raw_val, str) else str(raw_val or "")
            )

    def _collect_current_data(self):
        base = self.backup_data.copy() if self.backup_data else self.service_data.copy()

        ident = self.identifier_edit.text().strip() if self.identifier_edit else ""
        service_name = (
            self.service_name_edit.text().strip()
            if getattr(self, "service_name_edit", None)
            else ""
        )
        in_raw = self.input_selector.get_value().strip() if self.input_selector else ""
        out_raw = self.output_selector.get_value().strip() if self.output_selector else ""

        in_keys = parse_service_input_keys(in_raw)
        out_keys = parse_service_input_keys(out_raw)

        data = dict(base)
        data["identifier"] = ident
        data["ServiceName"] = service_name
        data["key"] = join_service_input_keys(in_keys)
        data["val"] = join_service_input_keys(out_keys)
        data["inputParams"] = [{"pointKey": k} for k in in_keys]
        data["outputParams"] = [{"pointKey": k} for k in out_keys]

        return data

    def _create_info_section(self, title, fields):
        section_widget = QWidget(self)
        section_layout = QVBoxLayout(section_widget)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(10)

        section_layout.addWidget(self._section_header(title))

        for label_text, value in fields:
            row_widget = self._create_info_row(label_text, value)
            section_layout.addWidget(row_widget)

        return section_widget

    def _create_info_row(self, label_text, value_text):
        row_widget = QWidget(self)
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 3, 0, 3)
        row_layout.setSpacing(14)

        label = self._create_field_label(label_text, required=False)
        row_layout.addWidget(label, 0)

        value = QLabel(str(value_text), row_widget)
        value.setStyleSheet(self._sd_style("info_value"))
        value.setWordWrap(True)
        value.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        row_layout.addWidget(value, 1)

        return row_widget

    @staticmethod
    def format_timestamp(ts):
        if ts and ts > 0:
            try:
                if ts > 10**12:
                    ts = ts / 1000
                return datetime.fromtimestamp(ts).strftime("%m-%d %H:%M:%S")
            except (ValueError, OSError):
                return str(ts)
        elif ts == 0:
            return "-"
        else:
            return str(ts)

    def showEvent(self, event):
        self.apply_theme()
        super().showEvent(event)

    def apply_theme(self) -> None:
        try:
            sm = global_style_manager
            section_bg = "background: transparent;"
            dialog_style = self._sd_style("dialog") or sm.get_style(
                "window", "detail_dialog"
            )
            if dialog_style:
                self.setStyleSheet(dialog_style)
            if hasattr(self, '_chrome_header'):
                self._chrome_header.apply_theme()

            if hasattr(self, '_close_btn') and self._close_btn:
                try:
                    self._close_btn.setStyleSheet(sm.get_style('gateway_dialog', 'close_button'))
                    icon_name = "close_icon.svg" if sm.is_dark_mode else "close_icon_dark.svg"
                    icon_path = global_path_manager.get_icon_path(icon_name)
                    self._close_btn.setIcon(QIcon(QPixmap(icon_path)))
                except Exception:
                    pass

            self.title_label.setStyleSheet(self._sd_style("title"))
            for container in (
                getattr(self, "title_container", None),
                getattr(self, "content_container", None),
                getattr(self, "button_container", None),
            ):
                if container is not None:
                    container.setStyleSheet(section_bg)
            if hasattr(self, "content_scroll") and self.content_scroll:
                self.content_scroll.setStyleSheet(self._sd_style("scroll_area"))
            if hasattr(self, "_content_widget") and self._content_widget:
                self._content_widget.setStyleSheet(self._sd_style("content_panel"))
            self._apply_button_styles()
            if self.input_selector:
                self._style_service_selector(self.input_selector)
            if self.output_selector:
                self._style_service_selector(self.output_selector)
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("刷新服务详情弹窗主题失败")
