import json
import time
from copy import deepcopy
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QObject, QPoint, QThread, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QCloseEvent, QShowEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from urllib.parse import quote

from components.confirm_dialog import ConfirmDialog
from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import (
    apply_gateway_close_button_theme,
    install_dialog_chrome,
    make_gateway_close_button,
)
from components.form_widget import FormWidget
from components.mqtt.mqtt_action_button import MqttActionButton
from components.value_edit_widget import default_stored_val_for_import
from utils.file_handler import global_file_handler
from utils.locust_http_client import LocustHttpClient
from utils.logger import global_logger
from utils.style_manager import global_style_manager


class _ModelImportHttpWorker(QObject):
    """在子线程中执行 HTTP GET，避免阻塞 UI 事件循环。"""

    finished = pyqtSignal(dict)

    def __init__(self, url: str, headers: Optional[Dict[str, str]] = None):
        super().__init__()
        self._url = url
        self._headers = headers or {}

    @pyqtSlot()
    def do_request(self) -> None:
        try:
            client = LocustHttpClient(timeout=10)
            resp = client.get(self._url, headers=self._headers or None)
            self.finished.emit(resp if isinstance(resp, dict) else {})
        except Exception as e:
            self.finished.emit(
                {
                    "error": str(e),
                    "status_code": None,
                    "content": None,
                    "json": None,
                }
            )


class ModelImportDialog(ModalDialog):
    """模型测点/服务/事件导入弹窗。"""

    shell_fill_token = "background"

    def __init__(
        self,
        parent=None,
        *,
        import_file_path: Optional[str] = None,
        tab_title: Optional[str] = None,
        file_name: Optional[str] = None,
        points_table: Any = None,
        target_table: Any = None,
        import_kind: str = "points",
    ):
        super().__init__(parent)
        kind = (import_kind or "points").strip().lower()
        if kind == "services":
            self._import_kind = "services"
        elif kind == "events":
            self._import_kind = "events"
        else:
            self._import_kind = "points"
        self._target_table = target_table if target_table is not None else points_table

        if self._import_kind == "services":
            title = "服务导入"
        elif self._import_kind == "events":
            title = "事件导入"
        else:
            title = "测点导入"
        self.setWindowTitle(title)
        self.setFixedWidth(560)
        self.setModal(True)
        window_style = global_style_manager.get_style("window", "model_import_dialog")
        if window_style:
            self.setStyleSheet(window_style)

        self._import_thread: Optional[QThread] = None
        self._import_worker: Optional[_ModelImportHttpWorker] = None
        self._import_file_path = (import_file_path or "").strip() or None
        self._tab_title = tab_title
        self._file_name = file_name
        if self._import_kind == "services":
            self._import_btn_label = "服务导入"
        elif self._import_kind == "events":
            self._import_btn_label = "事件导入"
        else:
            self._import_btn_label = "测点导入"
        if self._import_kind == "services":
            self._import_loading_text = "服务导入中…"
        elif self._import_kind == "events":
            self._import_loading_text = "事件导入中…"
        else:
            self._import_loading_text = "测点导入中…"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 14)
        layout.setSpacing(12)
        install_dialog_chrome(self, layout, title)

        # 与网关注册认证一致的顶栏关闭按钮
        title_row = QWidget(self)
        title_layout = QHBoxLayout(title_row)
        title_layout.setContentsMargins(16, 12, 12, 0)
        title_layout.setSpacing(0)
        self._title_label = QLabel(title, title_row)
        self._title_label.setStyleSheet(
            global_style_manager.get_style("gateway_dialog", "dialog_title")
            or global_style_manager.get_style("app_dialog", "header_title")
            or ""
        )
        title_layout.addWidget(self._title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_layout.addStretch(1)
        self.close_btn = make_gateway_close_button(self.reject, parent=title_row)
        title_layout.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(title_row)

        body = QWidget(self)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 8, 16, 0)
        body_layout.setSpacing(12)
        layout.addWidget(body, 1)

        if self._import_kind == "services":
            hint_text = "填写环境地址与鉴权信息后，从云端拉取服务列表并写入当前设备。"
        elif self._import_kind == "events":
            hint_text = "填写环境地址与鉴权信息后，从云端拉取事件列表并写入当前设备。"
        else:
            hint_text = "填写环境地址与鉴权信息后，从云端拉取模型测点并写入当前设备。"
        hint_label = QLabel(hint_text, self)
        hint_label.setWordWrap(True)
        hint_label.setStyleSheet(
            global_style_manager.get_style("model_import_dialog", "form_hint")
        )
        self._hint_label = hint_label
        body_layout.addWidget(hint_label)

        self._form_card = QFrame(self)
        form_card = self._form_card
        form_card.setObjectName("ModelImportFormCard")
        form_card.setStyleSheet(
            global_style_manager.get_style("model_import_dialog", "form_section_card")
        )
        card_layout = QVBoxLayout(form_card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        self.form_widget = FormWidget(self)
        self.form_widget.configure_gateway_layout()
        self.form_widget.setStyleSheet("background: transparent;")

        self.form_widget.add_field(
            field_name="environment_address",
            field_type="combo_box",
            label_text="环境地址",
            required=True,
            editable=True,
            placeholder="https://api.example.com",
            options={},
        )
        self.form_widget.add_field(
            field_name="model_uid",
            field_type="line_edit",
            label_text="模型 UID",
            required=True,
            placeholder="modelUid",
        )
        self.form_widget.add_field(
            field_name="spaceuid",
            field_type="line_edit",
            label_text="spaceuid",
            required=True,
            placeholder="空间 UID",
        )
        self.form_widget.add_field(
            field_name="spacetype",
            field_type="combo_box",
            label_text="spacetype",
            required=True,
            editable=False,
            options=["1", "2", "3"],
        )
        self.form_widget.add_field(
            field_name="authorization",
            field_type="line_edit",
            label_text="authorization",
            required=True,
            placeholder="Bearer <token>",
        )

        card_layout.addWidget(self.form_widget)
        body_layout.addWidget(form_card)

        button_row = QWidget(self)
        button_row.setStyleSheet("background: transparent;")
        button_layout = QHBoxLayout(button_row)
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setSpacing(10)

        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setFixedHeight(38)
        self.cancel_btn.setMinimumWidth(88)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setStyleSheet(
            global_style_manager.get_style("model_import_dialog", "btn_link")
        )
        self.cancel_btn.clicked.connect(self.reject)

        self.import_btn = MqttActionButton(
            self,
            text=self._import_btn_label,
            icon_path="creatives/Connect.svg",
            variant="primary",
        )
        self.import_btn.setMinimumWidth(128)
        self.import_btn.clicked.connect(self._on_model_import_clicked)

        button_layout.addStretch(1)
        button_layout.addWidget(self.cancel_btn)
        button_layout.addWidget(self.import_btn)
        body_layout.addWidget(button_row)

        self._wire_validation_feedback()
        # 与网关注册认证一致：打开时回填全局缓存（测点/事件/服务共用）
        self._load_form_cache()
        self.finished.connect(self._on_dialog_finished_save_cache)

        self.adjustSize()
        self.setFixedHeight(self.height())
        self.center_in_parent()

    def showEvent(self, event: QShowEvent) -> None:
        self.apply_theme()
        super().showEvent(event)

    def apply_theme(self) -> None:
        sm = global_style_manager
        window_style = sm.get_style("window", "model_import_dialog")
        if window_style:
            self.setStyleSheet(window_style)
        if hasattr(self, "_title_label") and self._title_label:
            self._title_label.setStyleSheet(
                sm.get_style("gateway_dialog", "dialog_title")
                or sm.get_style("app_dialog", "header_title")
                or ""
            )
        if hasattr(self, "close_btn") and self.close_btn:
            apply_gateway_close_button_theme(self.close_btn)
        if hasattr(self, "_chrome_header"):
            self._chrome_header.apply_theme()
        if hasattr(self, "_hint_label") and self._hint_label:
            self._hint_label.setStyleSheet(
                sm.get_style("model_import_dialog", "form_hint")
            )
        if hasattr(self, "_form_card") and self._form_card:
            self._form_card.setStyleSheet(
                sm.get_style("model_import_dialog", "form_section_card")
            )
        if hasattr(self, "form_widget") and self.form_widget:
            self.form_widget.apply_theme()
        if hasattr(self, "cancel_btn") and self.cancel_btn:
            self.cancel_btn.setStyleSheet(sm.get_style("model_import_dialog", "btn_link"))

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._import_thread is not None and self._import_thread.isRunning():
            event.ignore()
            return
        self._save_form_cache()
        super().closeEvent(event)

    def _load_form_cache(self) -> None:
        """加载全局导入表单缓存并回填（与网关注册 load_cached_config 一致）。"""
        try:
            from utils.model_import_cache import (
                FORM_FIELDS,
                environment_address_history,
                load,
            )

            cached = load()
            history = environment_address_history(cached)
            combo = self.form_widget.fields.get("environment_address")
            if combo is not None and history:
                combo.blockSignals(True)
                try:
                    combo.clear()
                    for addr in history:
                        combo.addItem(addr)
                finally:
                    combo.blockSignals(False)

            for key in FORM_FIELDS:
                val = cached.get(key)
                if val is None:
                    continue
                text = str(val).strip()
                if text:
                    self.form_widget.set_value(key, text)

            # 无缓存时 spacetype 默认 3
            if not str(self.form_widget.get_value("spacetype") or "").strip():
                self.form_widget.set_value("spacetype", "3")
        except Exception as e:
            global_logger.debug(f"加载模型导入表单缓存失败: {e}")
            try:
                self.form_widget.set_value("spacetype", "3")
            except Exception:
                pass

    def _save_form_cache(self) -> None:
        try:
            from utils.model_import_cache import save

            save(self.get_form_values())
        except Exception as e:
            global_logger.debug(f"保存模型导入表单缓存失败: {e}")

    def _on_dialog_finished_save_cache(self, _result: int = 0) -> None:
        self._save_form_cache()

    def _wire_validation_feedback(self) -> None:
        self._field_base_styles: Dict[str, str] = {}
        self._last_error_field: Optional[str] = None
        self._applying_field_error = False
        self._last_hint_signature: Optional[tuple] = None
        self._last_hint_time_ms: float = 0.0
        self._field_error_style = global_style_manager.get_style(
            "model_import_dialog", "form_field_error"
        )
        for name, widget in self.form_widget.fields.items():
            self._field_base_styles[name] = widget.styleSheet()
            field_type = self.form_widget.field_types.get(name)
            if field_type == "line_edit":
                widget.textChanged.connect(
                    lambda _text, field=name: self._clear_field_error(field)
                )
            elif field_type == "combo_box":
                widget.currentTextChanged.connect(
                    lambda _text, field=name: self._clear_field_error(field)
                )

    def _clear_field_error(self, field_name: str) -> None:
        if self._applying_field_error:
            return
        widget = self.form_widget.fields.get(field_name)
        if widget is None or field_name not in self._field_base_styles:
            return
        widget.blockSignals(True)
        try:
            widget.setStyleSheet(self._field_base_styles[field_name])
        finally:
            widget.blockSignals(False)
        if self._last_error_field == field_name:
            self._last_error_field = None

    def _apply_field_error(self, field_name: str) -> None:
        if self._last_error_field and self._last_error_field != field_name:
            self._clear_field_error(self._last_error_field)
        widget = self.form_widget.fields.get(field_name)
        if widget is None:
            return
        self._applying_field_error = True
        try:
            self._last_error_field = field_name
            base = self._field_base_styles.get(field_name, widget.styleSheet())
            err = self._field_error_style or ""
            widget.blockSignals(True)
            try:
                widget.setStyleSheet(f"{base}\n{err}" if err else base)
            finally:
                widget.blockSignals(False)
            field_type = self.form_widget.field_types.get(field_name)
            if field_type == "line_edit":
                widget.setFocus(Qt.FocusReason.OtherFocusReason)
            elif field_type == "combo_box" and widget.isEditable():
                line_edit = widget.lineEdit()
                if line_edit is not None:
                    line_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        finally:
            self._applying_field_error = False

    def _show_validation_hint(
        self, message: str, field_name: Optional[str] = None
    ) -> None:
        """模态弹窗内校验提示：圆角浮层，避免主窗口 Tooltip 堆栈与模态焦点冲突。"""
        signature = (message, field_name)
        now_ms = time.time() * 1000
        if (
            self._last_hint_signature == signature
            and (now_ms - self._last_hint_time_ms) < 800
        ):
            return
        self._last_hint_signature = signature
        self._last_hint_time_ms = now_ms

        if field_name:
            self._apply_field_error(field_name)

        anchor = (
            self.form_widget.fields.get(field_name)
            if field_name
            else self.import_btn
        )
        if anchor is None:
            return

        from utils.rounded_tooltip import show_hover_hint_at

        global_pos = anchor.mapToGlobal(QPoint(0, anchor.height() + 4))
        show_hover_hint_at(global_pos, message, 2800)

    def _begin_import_loading(self) -> None:
        self.import_btn.set_loading(True, loading_text=self._import_loading_text)
        self.cancel_btn.setEnabled(False)

    def _end_import_loading(self) -> None:
        self.import_btn.set_loading(False)
        self.cancel_btn.setEnabled(True)

    def _clear_import_thread_refs(self) -> None:
        self._import_thread = None
        self._import_worker = None

    def _on_import_http_finished(self, resp: Dict[str, Any]) -> None:
        async_merge = False
        try:
            err = resp.get("error")
            if err:
                ConfirmDialog.show_error(self, "请求失败", str(err))
                return

            code = resp.get("status_code")
            if code == 200:
                payload = self._parse_paged_list_response(resp)
                if isinstance(payload, str):
                    ConfirmDialog.show_warning(self, "导入失败", payload)
                    return
                rows, api_msg = payload
                if self._import_kind == "services":
                    list_hint = "接口返回中未包含服务列表（data.data）。"
                elif self._import_kind == "events":
                    list_hint = "接口返回中未包含事件列表（data.data）。"
                else:
                    list_hint = "接口返回中未包含测点列表（data.data）。"
                if not rows:
                    hint = api_msg or list_hint
                    ConfirmDialog.show_info(self, "提示", hint)
                    return
                if not self._import_file_path:
                    if self._import_kind == "services":
                        entity = "服务"
                    elif self._import_kind == "events":
                        entity = "事件"
                    else:
                        entity = "测点"
                    ConfirmDialog.show_warning(
                        self, "无法保存", f"未绑定当前设备文件路径，{entity}未写入。"
                    )
                    return
                captured_api_msg = api_msg

                def _merge_import_payload() -> dict:
                    pt_added = 0
                    updated = 0
                    merged_rows: List[Dict[str, Any]] = []
                    if self._import_kind == "services":
                        added, skip_msg, merged_rows = self._merge_services_into_device_file(rows)
                        pt_added, pt_skip = self._merge_service_point_identifiers_into_points(
                            rows
                        )
                        if pt_skip:
                            skip_msg = (
                                f"{skip_msg}\n{pt_skip}" if skip_msg else pt_skip
                            )
                    elif self._import_kind == "events":
                        added, updated, skip_msg, merged_rows = self._merge_events_into_device_file(rows)
                    else:
                        added, skip_msg, merged_rows = self._merge_points_into_device_file(rows)
                    return {
                        "added": added,
                        "updated": updated,
                        "pt_added": pt_added,
                        "skip_msg": skip_msg,
                        "api_msg": captured_api_msg,
                        "merged": merged_rows,
                    }

                from utils.async_utils import run_async

                async_merge = True
                run_async(
                    _merge_import_payload,
                    callback=lambda result: self._on_import_merge_finished(result),
                )
                return
            else:
                msg = f"HTTP {code}" if code is not None else "无状态码"
                body = (resp.get("content") or "")[:500]
                if body:
                    msg = f"{msg}\n\n{body}"
                ConfirmDialog.show_warning(self, "响应异常", msg)
        finally:
            if not async_merge:
                self._end_import_loading()

    @staticmethod
    def _extract_model_point_rows(body: Any) -> List[Dict[str, Any]]:
        """解析嵌套 data.data 列表。"""
        if not isinstance(body, dict):
            return []
        outer = body.get("data")
        if not isinstance(outer, dict):
            return []
        inner = outer.get("data")
        if not isinstance(inner, list):
            return []
        return [x for x in inner if isinstance(x, dict)]

    @staticmethod
    def _normalize_model_point_rw(rw: Any) -> str:
        """读/写/读写 → r/w/rw；已是 r/w/rw 或常见英文则规范化。"""
        if rw is None:
            return ""
        t = str(rw).strip()
        if not t:
            return ""
        zh_map = {"读": "r", "写": "w", "读写": "rw"}
        if t in zh_map:
            return zh_map[t]
        tl = t.lower()
        if tl in ("r", "w", "rw"):
            return tl
        if tl in ("read", "readonly", "ro"):
            return "r"
        if tl in ("write", "writable", "wo"):
            return "w"
        if tl in ("readwrite", "read/write", "read / write"):
            return "rw"
        return tl

    @staticmethod
    def _row_to_point(row: Dict[str, Any], ts_ms: int) -> Optional[Dict[str, Any]]:
        key = (row.get("modelPointIdentifier") or "").strip()
        if not key:
            return None
        name = row.get("modelPointName")
        _name = str(name) if name is not None else ""
        unit_raw = row.get("modelPointUnitAbbr")
        unit = "" if unit_raw is None else str(unit_raw)
        rw = ModelImportDialog._normalize_model_point_rw(row.get("modelPointRwType"))
        dt_raw = row.get("modelPointDataType") or row.get("dataType") or ""
        data_type = str(dt_raw).strip()
        val = default_stored_val_for_import(key, unit)
        return {
            "_name": _name,
            "key": key,
            "val": val,
            "readWrite": rw,
            "unit": unit,
            "ts": ts_ms,
            "sync": [],
            "dataType": data_type,
        }

    def _parse_paged_list_response(
        self, resp: Dict[str, Any]
    ) -> Any:
        """
        校验 JSON 并返回 (rows, summary_msg)。
        失败时返回 str 错误信息。
        """
        j = resp.get("json")
        if j is None:
            return "响应不是合法 JSON。"
        if not isinstance(j, dict):
            return "响应 JSON 格式异常。"
        if not j.get("success"):
            api_msg = j.get("message") or j.get("msg") or ""
            code = j.get("code", "")
            tail = f"（code={code}）" if code != "" else ""
            return f"接口返回 success 为 false{tail}" + (
                f": {api_msg}" if api_msg else "。"
            )
        rows = self._extract_model_point_rows(j)
        outer = j.get("data") if isinstance(j.get("data"), dict) else {}
        total_raw = outer.get("totalSize")
        page_size_raw = outer.get("pageSize")
        api_msg = ""
        try:
            total_i = int(total_raw) if total_raw is not None else None
            page_i = int(page_size_raw) if page_size_raw is not None else None
        except (TypeError, ValueError):
            total_i = page_i = None
        if total_i is not None and page_i is not None and total_i > page_i:
            api_msg = (
                f"注意：接口分页返回本页 {len(rows)} 条，"
                f"共 {total_i} 条（pageSize={page_i}）。"
            )
        return rows, api_msg

    def _on_import_merge_finished(self, result) -> None:
        self._end_import_loading()
        if not result.get("success"):
            ConfirmDialog.show_error(
                self, "导入失败", str(result.get("error") or "合并写入失败")
            )
            return
        self._save_form_cache()
        payload = result.get("data") or {}
        added = int(payload.get("added") or 0)
        updated = int(payload.get("updated") or 0)
        pt_added = int(payload.get("pt_added") or 0)
        skip_msg = str(payload.get("skip_msg") or "")
        api_msg = str(payload.get("api_msg") or "")
        merged_rows = payload.get("merged") or []
        if self._import_kind == "services":
            detail = f"新增服务 {added} 条。"
            if pt_added > 0:
                detail += f" 新增关联测点 {pt_added} 条。"
        elif self._import_kind == "events":
            detail = f"新增事件 {added} 条。"
            if updated > 0:
                detail += f" 更新事件 {updated} 条。"
        else:
            detail = f"新增测点 {added} 条。"
        if skip_msg:
            detail = f"{detail}\n{skip_msg}"
        if api_msg:
            detail = f"{api_msg}\n\n{detail}"
        if added > 0 or pt_added > 0 or updated > 0:
            ConfirmDialog.show_info(self, "导入完成", detail)
        else:
            ConfirmDialog.show_warning(self, "导入结果", detail)
        if merged_rows:
            self._refresh_target_table_ui(merged_rows)
        if self._target_table is not None and hasattr(self._target_table, "refresh_data"):
            try:
                self._target_table.refresh_data()
            except Exception:
                pass
        # 事件导入后失效事件报文上报索引，使新条件即时生效
        if self._import_kind == "events" and self._import_file_path:
            try:
                from utils.mqtt.event_report_manager import global_event_report_manager
                global_event_report_manager.invalidate(self._import_file_path)
            except Exception:
                pass

    def _merge_points_into_device_file(
        self, rows: List[Dict[str, Any]]
    ) -> tuple[int, str, List[Dict[str, Any]]]:
        """将模型测点合并进当前设备 DB（按 key 去重，仅追加新 key）。"""
        fp = self._import_file_path
        if not fp:
            return 0, "", []
        try:
            file_data = global_file_handler.read_file(fp) or {}
        except Exception as e:
            global_logger.error(f"模型导入读取设备文件失败: {fp}, {e}")
            return 0, f"读取设备文件失败: {e}", []

        existing: List[Dict[str, Any]] = list(file_data.get("points") or [])
        existing_keys = {
            str(p.get("key"))
            for p in existing
            if isinstance(p, dict) and p.get("key")
        }
        ts_ms = int(time.time() * 1000)
        merged = list(existing)
        added = 0
        dup_in_payload = 0
        seen_new: set[str] = set()

        for row in rows:
            pt = self._row_to_point(row, ts_ms)
            if not pt:
                continue
            k = pt["key"]
            if k in seen_new:
                dup_in_payload += 1
                continue
            seen_new.add(k)
            if k in existing_keys:
                continue
            merged.append(pt)
            existing_keys.add(k)
            added += 1

        if added == 0:
            skip = "未新增测点（标识符均已存在或无效）。"
            if dup_in_payload:
                skip += f" 响应内重复标识符 {dup_in_payload} 条已忽略。"
            return 0, skip, []

        ok = global_file_handler.update_points_data(fp, merged)
        if not ok:
            return 0, "写入设备文件失败。", []

        try:
            from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path
            from utils.mqtt import global_mqtt_manager

            tab_t = resolve_tab_title_from_device_path(fp)
            if tab_t:
                global_mqtt_manager.notify_device_source_changed(tab_t, fp, False)
        except Exception as e:
            global_logger.debug(f"模型导入后 MQTT 通知: {e}")

        extra = ""
        if dup_in_payload:
            extra = f" 响应内重复标识符 {dup_in_payload} 条已忽略。"
        return added, extra, merged

    def _merge_services_into_device_file(
        self, rows: List[Dict[str, Any]]
    ) -> tuple[int, str, List[Dict[str, Any]]]:
        """将模型服务合并进当前设备 DB（按 identifier 去重，仅追加新服务）。"""
        fp = self._import_file_path
        if not fp:
            return 0, "", []
        try:
            file_data = global_file_handler.read_file(fp) or {}
        except Exception as e:
            global_logger.error(f"服务导入读取设备文件失败: {fp}, {e}")
            return 0, f"读取设备文件失败: {e}", []

        existing: List[Dict[str, Any]] = list(file_data.get("services") or [])
        existing_ids = {
            str(s.get("identifier"))
            for s in existing
            if isinstance(s, dict) and s.get("identifier")
        }
        ts_ms = int(time.time() * 1000)
        merged = list(existing)
        added = 0
        dup_in_payload = 0
        seen_new: set[str] = set()

        for row in rows:
            svc = self._row_to_service(row, ts_ms)
            if not svc:
                continue
            sid = svc["identifier"]
            if sid in seen_new:
                dup_in_payload += 1
                continue
            seen_new.add(sid)
            if sid in existing_ids:
                continue
            merged.append(svc)
            existing_ids.add(sid)
            added += 1

        if added == 0:
            skip = "未新增服务（标识符均已存在或无效）。"
            if dup_in_payload:
                skip += f" 响应内重复标识符 {dup_in_payload} 条已忽略。"
            return 0, skip, []

        ok = global_file_handler.update_db_file(fp, merged, "services")
        if not ok:
            return 0, "写入设备文件失败。", []

        try:
            from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path
            from utils.mqtt import global_mqtt_manager

            tab_t = resolve_tab_title_from_device_path(fp)
            if tab_t:
                global_mqtt_manager.notify_device_source_changed(tab_t, fp, False)
        except Exception as e:
            global_logger.debug(f"服务导入后 MQTT 通知: {e}")

        extra = ""
        if dup_in_payload:
            extra = f" 响应内重复标识符 {dup_in_payload} 条已忽略。"
        return added, extra, merged

    def _merge_events_into_device_file(
        self, rows: List[Dict[str, Any]]
    ) -> tuple[int, int, str, List[Dict[str, Any]]]:
        """将模型事件合并进当前设备 DB（按 identifier 去重；已存在则 upsert 覆盖完整字段）。"""
        from utils.event_import_mapper import cloud_row_to_event, event_record_is_incomplete

        fp = self._import_file_path
        if not fp:
            return 0, 0, "", []
        try:
            file_data = global_file_handler.read_file(fp) or {}
        except Exception as e:
            global_logger.error(f"事件导入读取设备文件失败: {fp}, {e}")
            return 0, 0, f"读取设备文件失败: {e}", []

        existing: List[Dict[str, Any]] = list(file_data.get("events") or [])
        index_by_id: Dict[str, int] = {}
        for i, ev in enumerate(existing):
            if not isinstance(ev, dict):
                continue
            eid = str(ev.get("identifier") or ev.get("code") or "").strip()
            if eid:
                index_by_id[eid] = i

        ts_ms = int(time.time() * 1000)
        merged = list(existing)
        added = 0
        updated = 0
        dup_in_payload = 0
        seen_new: set[str] = set()

        for row in rows:
            ev = cloud_row_to_event(row, ts_ms)
            if not ev:
                continue
            eid = ev["identifier"]
            if eid in seen_new:
                dup_in_payload += 1
                continue
            seen_new.add(eid)
            if eid in index_by_id:
                old = merged[index_by_id[eid]]
                if old != ev or event_record_is_incomplete(old):
                    merged[index_by_id[eid]] = ev
                    updated += 1
                continue
            merged.append(ev)
            index_by_id[eid] = len(merged) - 1
            added += 1

        if added == 0 and updated == 0:
            skip = "未新增或更新事件（标识符均已存在且数据完整，或响应无效）。"
            if dup_in_payload:
                skip += f" 响应内重复标识符 {dup_in_payload} 条已忽略。"
            return 0, 0, skip, list(merged) if merged else []

        ok = global_file_handler.update_db_file(fp, merged, "events")
        if not ok:
            return 0, 0, "写入设备文件失败。", []

        try:
            from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path
            from utils.mqtt import global_mqtt_manager

            tab_t = resolve_tab_title_from_device_path(fp)
            if tab_t:
                global_mqtt_manager.notify_device_source_changed(tab_t, fp, False)
        except Exception as e:
            global_logger.debug(f"事件导入后 MQTT 通知: {e}")

        extra = ""
        if updated > 0:
            extra = f"更新事件 {updated} 条。"
        if dup_in_payload:
            extra += f" 响应内重复标识符 {dup_in_payload} 条已忽略。"
        return added, updated, extra, merged

    def _refresh_target_table_ui(self, merged_rows: List[Dict[str, Any]]) -> None:
        tbl = self._target_table
        if tbl is None:
            return
        try:
            if hasattr(tbl, "clear_search_filter"):
                tbl.clear_search_filter()
        except Exception:
            pass
        try:
            tbl.points_data = deepcopy(merged_rows)
            tbl.original_data = [dict(p) for p in tbl.points_data]
            tbl.total_rows = len(tbl.points_data)
            if hasattr(tbl, "fill_data"):
                tbl.fill_data(is_initial_load=True)
        except Exception as e:
            global_logger.warning(f"导入后刷新表格失败: {e}")

    @staticmethod
    def _identifier_list_to_newline_text(ids: Any) -> str:
        """将标识符列表（字符串或数字）转为换行拼接的 key/val 文本。"""
        if not isinstance(ids, list):
            return ""
        parts: List[str] = []
        for x in ids:
            if x is None:
                continue
            s = str(x).strip()
            if s:
                parts.append(s)
        return "\n".join(parts)

    @staticmethod
    def _collect_point_keys_from_params(params: Any) -> str:
        """从入参/出参列表或 JSON 字符串中收集 pointKey，换行拼接。"""
        if params is None:
            return ""
        if isinstance(params, str) and params.strip():
            try:
                params = json.loads(params)
            except (json.JSONDecodeError, TypeError, ValueError):
                return ""
        if not isinstance(params, list):
            return ""
        keys: List[str] = []
        for p in params:
            if isinstance(p, str):
                s = p.strip()
                if s:
                    keys.append(s)
                continue
            if not isinstance(p, dict):
                continue
            pk = p.get("pointKey") or p.get("pointIdentifier") or p.get("key")
            if pk is not None and str(pk).strip():
                keys.append(str(pk).strip())
        return "\n".join(keys)

    @staticmethod
    def _collect_unique_point_identifiers_from_service_rows(
        rows: List[Dict[str, Any]],
    ) -> List[str]:
        """从服务行的入参/出参标识符列表中收集去重后的标识符顺序列表。"""
        seen: set[str] = set()
        ordered: List[str] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            for field in ("inputPointIdentifierList", "outputPointIdentifierList"):
                ids = row.get(field)
                if not isinstance(ids, list):
                    continue
                for x in ids:
                    if x is None:
                        continue
                    s = str(x).strip()
                    if s and s not in seen:
                        seen.add(s)
                        ordered.append(s)
        return ordered

    @staticmethod
    def _minimal_point_for_identifier(ident: str, ts_ms: int) -> Dict[str, Any]:
        """仅根据标识符构造写入设备库的最小测点条目。"""
        k = ident.strip()
        val = default_stored_val_for_import(k, "")
        return {
            "_name": k,
            "key": k,
            "val": val,
            "readWrite": "",
            "unit": "",
            "ts": ts_ms,
            "sync": [],
        }

    def _merge_service_point_identifiers_into_points(
        self, rows: List[Dict[str, Any]]
    ) -> tuple[int, str]:
        """
        将接口返回的服务入参/出参标识符合并为设备 DB 中的测点（按 key 去重，仅追加）。
        """
        fp = self._import_file_path
        if not fp:
            return 0, ""
        idents = self._collect_unique_point_identifiers_from_service_rows(rows)
        if not idents:
            return 0, ""
        try:
            file_data = global_file_handler.read_file(fp) or {}
        except Exception as e:
            global_logger.error(f"关联测点导入读取设备文件失败: {fp}, {e}")
            return 0, f"读取设备文件失败（关联测点）: {e}"

        existing: List[Dict[str, Any]] = list(file_data.get("points") or [])
        existing_keys = {
            str(p.get("key"))
            for p in existing
            if isinstance(p, dict) and p.get("key")
        }
        ts_ms = int(time.time() * 1000)
        merged = list(existing)
        added = 0
        for ident in idents:
            if ident in existing_keys:
                continue
            merged.append(self._minimal_point_for_identifier(ident, ts_ms))
            existing_keys.add(ident)
            added += 1

        if added == 0:
            return 0, "未新增关联测点（标识符均已存在于测点表）。"

        ok = global_file_handler.update_points_data(fp, merged)
        if not ok:
            return 0, "写入关联测点到设备文件失败。"

        try:
            from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path
            from utils.mqtt import global_mqtt_manager

            tab_t = resolve_tab_title_from_device_path(fp)
            if tab_t:
                global_mqtt_manager.notify_device_source_changed(tab_t, fp, False)
        except Exception as e:
            global_logger.debug(f"关联测点导入后 MQTT 通知: {e}")

        return added, ""

    @staticmethod
    def _row_to_service(row: Dict[str, Any], ts_ms: int) -> Optional[Dict[str, Any]]:
        raw_id = (
            row.get("modelServiceIdentifier")
            or row.get("modelEventIdentifier")
            or row.get("serviceIdentifier")
            or row.get("identifier")
        )
        identifier = str(raw_id).strip() if raw_id is not None else ""
        if not identifier:
            return None
        raw_name = (
            row.get("ServiceName")
            or row.get("modelServiceName")
            or row.get("serviceName")
            or row.get("name")
        )
        service_name = str(raw_name).strip() if raw_name is not None else ""
        key = ModelImportDialog._identifier_list_to_newline_text(
            row.get("inputPointIdentifierList")
        )
        val = ModelImportDialog._identifier_list_to_newline_text(
            row.get("outputPointIdentifierList")
        )
        inp = (
            row.get("inputParams")
            or row.get("modelServiceInputParams")
            or row.get("serviceInputParams")
            or row.get("inputParamList")
            or row.get("modelServiceInput")
        )
        out = (
            row.get("outputParams")
            or row.get("modelServiceOutputParams")
            or row.get("serviceOutputParams")
            or row.get("outputParamList")
            or row.get("modelServiceOutput")
        )
        if not key:
            key = ModelImportDialog._collect_point_keys_from_params(inp)
        if not val:
            val = ModelImportDialog._collect_point_keys_from_params(out)
        return {
            "identifier": identifier,
            "ServiceName": service_name,
            "key": key,
            "val": val,
            "ts": ts_ms,
        }

    @staticmethod
    def _row_to_event(row: Dict[str, Any], ts_ms: int) -> Optional[Dict[str, Any]]:
        from utils.event_import_mapper import cloud_row_to_event
        return cloud_row_to_event(row, ts_ms)

    def _build_import_url(self, environment_base: str, model_uid: str) -> str:
        """环境地址 + 分页接口；仅 modelUid 在查询串中（URL 编码）。"""
        base = (environment_base or "").strip().rstrip("/")
        mu = quote(model_uid, safe="")
        if self._import_kind == "services":
            return (
                f"{base}/api/iotCloudDevice/deviceModelService/pageList"
                f"?pageNum=1&pageSize=9999&modelUid={mu}&modelServiceIdentifierOrName="
            )
        if self._import_kind == "events":
            return (
                f"{base}/api/iotCloudDevice/deviceModelEvent/pageList"
                f"?pageNum=1&pageSize=9999&modelUid={mu}&modelEventIdentifierOrName="
            )
        return (
            f"{base}/api/iotCloudDevice/deviceModelPoint/pageList"
            f"?pageNum=1&pageSize=9999&modelUid={mu}&modelPointIdentifierOrName="
        )

    @staticmethod
    def _build_model_import_headers(
        authorization: str,
        space_type: str,
        space_uid: str,
    ) -> Dict[str, str]:
        """模型导入请求头（测点/服务共用；键名与网关约定一致，小写）。"""
        return {
            "accept-language": "zh-CN",
            "authorization": authorization.strip(),
            "spacetype": space_type.strip(),
            "spaceuid": space_uid.strip(),
        }

    def _on_model_import_clicked(self) -> None:
        if getattr(self.import_btn, "_is_loading", False):
            if self._import_thread is not None and self._import_thread.isRunning():
                return
            self._end_import_loading()

        if self._import_thread is not None and self._import_thread.isRunning():
            return

        values = self.form_widget.get_all_values()
        base = (values.get("environment_address") or "").strip()
        if not base:
            self._show_validation_hint("请先填写环境地址。", "environment_address")
            return

        model_uid = (values.get("model_uid") or "").strip()
        if not model_uid:
            self._show_validation_hint("请先填写模型 UID。", "model_uid")
            return

        space_uid = (values.get("spaceuid") or "").strip()
        if not space_uid:
            self._show_validation_hint("请先填写 spaceuid。", "spaceuid")
            return

        space_type = (values.get("spacetype") or "").strip()
        if not space_type:
            self._show_validation_hint("请先选择 spacetype。", "spacetype")
            return

        authorization = (values.get("authorization") or "").strip()
        if not authorization:
            self._show_validation_hint("请先填写 authorization。", "authorization")
            return

        if not self._import_file_path:
            if self._import_kind == "services":
                entity = "服务"
            elif self._import_kind == "events":
                entity = "事件"
            else:
                entity = "测点"
            self._show_validation_hint(f"未绑定当前设备文件，无法保存{entity}。")
            return
        if not str(self._import_file_path).lower().endswith(".db"):
            if self._import_kind == "services":
                hint = "当前文件不是 DB 设备库，无法导入服务。"
            elif self._import_kind == "events":
                hint = "当前文件不是 DB 设备库，无法导入事件。"
            else:
                hint = "当前文件不是 DB 设备库，无法导入测点。"
            self._show_validation_hint(hint)
            return

        full_url = self._build_import_url(base, model_uid)
        req_headers = self._build_model_import_headers(
            authorization=authorization,
            space_type=space_type,
            space_uid=space_uid,
        )

        self._begin_import_loading()

        thread = QThread(self)
        worker = _ModelImportHttpWorker(full_url, req_headers)
        worker.moveToThread(thread)

        thread.started.connect(worker.do_request)
        worker.finished.connect(self._on_import_http_finished)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._clear_import_thread_refs)

        self._import_thread = thread
        self._import_worker = worker
        thread.start()

    def get_form_values(self) -> dict:
        """返回当前表单值（含 environment_address、model_uid、spaceuid、spacetype、authorization）。"""
        return self.form_widget.get_all_values()
