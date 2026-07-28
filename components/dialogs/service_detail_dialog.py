from PyQt6.QtWidgets import (
    QVBoxLayout,
    QWidget,
)
from typing import Optional

from PyQt6.QtCore import Qt, QTimer

from components.trimmed_line_edit import TrimmedLineEdit
from components.dialogs.detail_dialog_base import DetailDialogBase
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


class ServiceDetailDialog(DetailDialogBase):
    _DIALOG_TITLE = "服务详情"
    _THEME_ERROR_MSG = "刷新服务详情弹窗主题失败"

    def __init__(self, parent=None, service_data=None, data_row_index=-1):
        super().__init__(parent)

        self._table = parent
        self.data_row_index = data_row_index

        self.original_data = {}
        if service_data:
            self.original_data = service_data.copy()

        self.service_data = service_data or {}

        self.backup_data = {}
        self.identifier_edit = None
        self.input_selector = None
        self.output_selector = None
        self._field_base_styles = {}

        self._setup_detail_shell(self._DIALOG_TITLE)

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
            err = self._style("form_field_error")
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
        shell = self._style("service_selector_shell")
        if shell:
            selector.apply_detail_dialog_shell_style(shell)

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

    def _apply_theme_extras(self) -> None:
        if self.input_selector:
            self._style_service_selector(self.input_selector)
        if self.output_selector:
            self._style_service_selector(self.output_selector)
