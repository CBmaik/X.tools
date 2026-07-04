from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QTextEdit, QFrame
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QTextCursor, QPalette, QColor
from utils.components.http.json_highlighter import JsonHighlighter
from utils.logger import global_logger
from utils.log.config import config  # ✅ 新增：导入配置
from utils.components.json_editor_styles import json_editor_stylesheet
import hashlib
import json  # ✅ 新增：移到顶部（避免函数内重复导入）
import time

class JsonEditorWidget(QWidget):
    def __init__(self, parent=None, show_line_numbers=True):
        super().__init__(parent)
        self.show_line_numbers = show_line_numbers
        self._invalidate_plain_sync_fingerprint()
        self.setup_ui()
        self.setup_connections()

    def _invalidate_plain_sync_fingerprint(self):
        """文档与已知入参不一致（用户编辑、增量插入、程序性写入未同步指纹）时失效，避免误跳过 set_text。"""
        self._plain_sync_valid = False
        self._plain_fp = None
        self._plain_len = -1
        self._plain_cc = -1

    def _sha256_utf8_digest(self, s: str) -> bytes:
        return hashlib.sha256(s.encode('utf-8')).digest()

    def _update_plain_sync_from_known_text(self, text: str):
        """在已知编辑器内容与 `text` 一致时更新指纹（无需 toPlainText）。"""
        doc = self.json_editor.document()
        self._plain_sync_valid = True
        self._plain_len = len(text)
        self._plain_fp = self._sha256_utf8_digest(text)
        try:
            self._plain_cc = doc.characterCount() if doc else -1
        except Exception:
            self._plain_cc = -1

    def _plain_fingerprint_matches_incoming(self, text: str) -> bool:
        if not self._plain_sync_valid or self._plain_fp is None:
            return False
        if len(text) != self._plain_len:
            return False
        if self._sha256_utf8_digest(text) != self._plain_fp:
            return False
        doc = self.json_editor.document()
        if not doc:
            return False
        try:
            if doc.characterCount() != self._plain_cc:
                return False
        except Exception:
            return False
        return True
        
    def setup_ui(self):
        # 创建主布局
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        
        self.setStyleSheet("background: transparent; border: none;")

        # 创建JSON编辑器容器
        self.bottom_json_area = QWidget(self)
        self.bottom_json_area.setStyleSheet("background: transparent; border: none;")
        self.bottom_json_layout = QHBoxLayout(self.bottom_json_area)
        self.bottom_json_layout.setSpacing(0)
        self.bottom_json_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建行号显示区域（默认隐藏）
        self.line_numbers = QTextEdit(self.bottom_json_area)
        self.line_numbers.setReadOnly(True)
        self.line_numbers.setStyleSheet("""
            QTextEdit {
                background-color: transparent;
                border: none;
                padding: 10px 5px;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 12px;
                color: rgba(255, 255, 255, 0.0); /* 设为透明，隐藏行号 */
                text-align: right;
                outline: none;
            }
            QTextEdit:focus {
                border: none;
            }
            QTextEdit QScrollBar:vertical {
                background: transparent;
                width: 0px;
                margin: 0;
            }
            QTextEdit QScrollBar:horizontal {
                background: transparent;
                height: 0px;
                margin: 0;
            }
        """)
        self.line_numbers.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.line_numbers.setText("1\n")
        self.line_numbers.setFixedWidth(0)  # 设置宽度为0，完全隐藏
        
        # 创建JSON编辑器
        self.json_editor = QTextEdit(self.bottom_json_area)
        # 禁用格式的粘贴
        self.json_editor.setAcceptRichText(False)
        self.json_editor.setStyleSheet(json_editor_stylesheet())
        self.json_editor.setFrameShape(QFrame.Shape.NoFrame)
        editor_palette = self.json_editor.palette()
        editor_palette.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        self.json_editor.setPalette(editor_palette)
        self.json_editor.setAutoFillBackground(False)
        self.json_editor.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        
        # 添加到布局
        self.bottom_json_layout.addWidget(self.line_numbers)
        self.bottom_json_layout.addWidget(self.json_editor)
        
        # 确保JSON编辑器可以编辑
        self.json_editor.setReadOnly(False)
        self.json_editor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        
        # 应用语法高亮
        self.highlighter = JsonHighlighter(self.json_editor.document())
        
        # 确保QTextEdit只接受纯文本
        self.json_editor.setPlainText('')  # 清空编辑器
        
        # 重新应用语法高亮
        self.highlighter.rehighlight()
        
        # 添加到主布局
        self.layout.addWidget(self.bottom_json_area)
        
        # 初始化滚动条管理
        self._init_scrollbar_management()

        # 与 setPlainText('') 一致，便于首次 set_text('') 等重复写入走指纹短路
        self._update_plain_sync_from_known_text('')

    def _init_scrollbar_management(self):
        """初始化滚动条管理"""
        # 滚动条显隐相关初始化
        self.log_is_hovered = [False]
        self.log_auto_hide_timer = QTimer(self)
        self.log_auto_hide_timer.setSingleShot(True)
        self.log_auto_hide_timer.setInterval(config.SCROLLBAR_HIDE_DELAY)  # ✅ 使用配置常量
        
        # 显示滚动条
        def show_scrollbars():
            self.json_editor.verticalScrollBar().show()
            self.json_editor.horizontalScrollBar().show()
        
        # 隐藏滚动条（如果合适）
        def hide_scrollbars_if_needed():
            if not self.log_is_hovered[0]:
                self.json_editor.verticalScrollBar().hide()
                self.json_editor.horizontalScrollBar().hide()
        
        # 保存QWidget类的原始事件处理方法
        original_enter_event = QWidget.enterEvent
        original_leave_event = QWidget.leaveEvent
        
        # 鼠标进入事件处理 - 绑定到当前widget
        def log_enter_event(event):
            self.log_is_hovered[0] = True
            show_scrollbars()
            # 调用QWidget类的原始事件处理方法
            original_enter_event(self, event)
        
        # 鼠标离开事件处理 - 绑定到当前widget
        def log_leave_event(event):
            self.log_is_hovered[0] = False
            self.log_auto_hide_timer.start()  # 启动自动隐藏定时器
            # 调用QWidget类的原始事件处理方法
            original_leave_event(self, event)
        
        # 自动隐藏定时器处理
        def on_auto_hide_timer_triggered():
            hide_scrollbars_if_needed()
        
        # 替换事件处理方法
        self.enterEvent = log_enter_event
        self.leaveEvent = log_leave_event
        
        # 连接信号
        self.log_auto_hide_timer.timeout.connect(on_auto_hide_timer_triggered)
        
        # 初始隐藏滚动条
        self.json_editor.verticalScrollBar().hide()
        self.json_editor.horizontalScrollBar().hide()
        
    def setup_connections(self):
        # 创建防抖定时器
        self.validation_timer = QTimer()
        self.validation_timer.setSingleShot(True)
        self.validation_timer.setInterval(config.VALIDATION_DEBOUNCE_MS)  # ✅ 使用配置常量
        
        # 连接信号
        self.json_editor.textChanged.connect(self.on_text_changed)
        self.json_editor.verticalScrollBar().valueChanged.connect(self.sync_scroll)
        self.json_editor.horizontalScrollBar().valueChanged.connect(self.sync_scroll)
        self.validation_timer.timeout.connect(self.validate_json)
        
        # 初始校验
        self.validate_json()
    
    def update_line_numbers(self):
        if not self.show_line_numbers:
            self.line_numbers.setFixedWidth(0)
            return
        text = self.json_editor.toPlainText()
        lines = text.count('\n') + 1
        line_numbers_text = '\n'.join(str(i) for i in range(1, lines + 1))
        self.line_numbers.setPlainText(line_numbers_text)
        
        # 根据行号长度自动调整列宽
        max_line_length = len(str(lines))
        # 计算合适的宽度：每个数字约8px，加上边距
        new_width = max(30, max_line_length * 8 + 10)
        self.line_numbers.setFixedWidth(new_width)

    def validate_json(self):
        # 只读展示（HTTP 响应、日志 JSON 等）：跳过全量 json.loads / 逐行解析，避免主线程 O(n) 卡顿；
        # 边框 API 已为空实现，校验无可见收益。
        if self.json_editor.isReadOnly():
            return
        # ✅ 优化：json模块已在文件顶部导入
        text = self.json_editor.toPlainText()
        if not text:
            # 空字符串时显示正常边框
            self.update_json_border(True)
            return

        try:
            # 尝试解析为单个JSON对象
            json.loads(text)
            self.update_json_border(True)
            global_logger.debug("JSON格式有效")
        except json.JSONDecodeError as e:
            # 如果是 "Extra data" 错误，可能是多个JSON对象拼接（日志场景）
            if e.msg == "Extra data":
                # 尝试逐行验证每个JSON对象
                lines = text.split('\n')
                valid_count = 0
                total_count = 0

                for line in lines:
                    line = line.strip()
                    if not line or line.startswith('/*'):
                        continue

                    total_count += 1
                    try:
                        # 尝试解析单行
                        if (line.startswith('{') and line.endswith('}')) or \
                           (line.startswith('[') and line.endswith(']')):
                            json.loads(line)
                            valid_count += 1
                    except json.JSONDecodeError:
                        pass

                # 如果大部分行都是有效JSON，视为日志格式（允许）
                if total_count > 0 and valid_count >= total_count * 0.8:
                    self.update_json_border(True)
                    global_logger.debug(f"日志模式：检测到{valid_count}/{total_count}个有效JSON对象")
                    return

            # 其他错误或验证失败比例过低，显示红色边框
            self.update_json_border(False)
            error_msg = f"JSON格式无效: {e.msg} at line {e.lineno}, column {e.colno}"
            global_logger.debug(error_msg)
            if hasattr(self, 'status_bar'):
                self.status_bar.showMessage(error_msg, 3000)
        except Exception as e:
            # 其他错误
            self.update_json_border(False)
            error_msg = f"JSON验证失败: {str(e)}"
            global_logger.debug(error_msg)
            if hasattr(self, 'status_bar'):
                self.status_bar.showMessage(error_msg, 3000)
    
    def on_text_changed(self):
        self._invalidate_plain_sync_fingerprint()
        # 可编辑时才防抖校验；只读大文档不排队 validation_timer
        if not self.json_editor.isReadOnly():
            self.validation_timer.stop()
            self.validation_timer.start()
        # 更新行号
        self.update_line_numbers()

        # ✅ 性能优化：使用防抖高亮（避免频繁全量重绘）
        self.highlighter.scheduleFullRehighlight()
    
    def sync_scroll(self):
        # 同步行号区域和编辑器的滚动位置
        self.line_numbers.verticalScrollBar().setValue(self.json_editor.verticalScrollBar().value())
        self.line_numbers.horizontalScrollBar().setValue(self.json_editor.horizontalScrollBar().value())
    
    def update_json_border(self, is_valid):
        """校验结果不再改变边框/背景，保持与页面一致。"""
        self.json_editor.setStyleSheet(json_editor_stylesheet())
    
    def get_text(self):
        return self.json_editor.toPlainText()

    def set_highlighting_enabled(self, enabled: bool):
        """Enable or disable JSON syntax highlighting for this editor."""
        if not hasattr(self, 'highlighter') or self.highlighter is None:
            if enabled:
                self.highlighter = JsonHighlighter(self.json_editor.document())
            return

        current_doc = self.highlighter.document()
        target_doc = self.json_editor.document() if enabled else None
        if current_doc is target_doc:
            return

        self.highlighter.setDocument(target_doc)
        if enabled and hasattr(self.highlighter, 'invalidate_fingerprint_cache'):
            self.highlighter.invalidate_fingerprint_cache()
    
    def append_text(self, text):
        """✅ 新增：真正的增量追加（使用QTextCursor直接插入，避免全量重建）
        
        性能优势：
        - 不调用toPlainText()读取全文（节省O(n)时间）
        - 不触发完整的文档重建（节省重绘时间）
        - 只对新插入的文本进行高亮（局部更新）
        
        Args:
            text: 要追加的文本内容
        """
        if not text:
            return
        
        try:
            start_time = time.time()

            # 临时禁用信号，避免触发validate_json和on_text_changed
            self.json_editor.blockSignals(True)

            try:
                # 使用QTextCursor直接在文档末尾插入文本（核心优化点）
                cursor = QTextCursor(self.json_editor.document())
                cursor.movePosition(QTextCursor.MoveOperation.End)

                # 记录插入位置（用于后续局部高亮）
                insert_position = cursor.position()

                # 直接插入文本（不读取、不重建整个文档）
                cursor.insertText(text)
            finally:
                self.json_editor.blockSignals(False)

            # 追加后全文指纹未知（保守失效）；避免误跳过后续 set_text
            self._invalidate_plain_sync_fingerprint()

            # ✅ 性能优化：只对新插入的部分进行可见区域高亮
            # 而不是对整个文档进行高亮计算
            if hasattr(self, 'highlighter') and self.highlighter:
                self.highlighter.scheduleIncrementalHighlight(insert_position, len(text))

            # 更新行号（轻量级操作）
            self.update_line_numbers()

            elapsed_ms = (time.time() - start_time) * 1000
            if elapsed_ms > 20:  # 单次追加超过20ms记录警告
                global_logger.debug(f"增量追加耗时: {elapsed_ms:.1f}ms (长度: {len(text)}字符)")

        except Exception as e:
            self.json_editor.blockSignals(False)
            self._invalidate_plain_sync_fingerprint()
            global_logger.warning(f"增量追加失败，尝试末尾重试插入: {e}")
            insert_position = None
            try:
                self.json_editor.blockSignals(True)
                cursor = QTextCursor(self.json_editor.document())
                cursor.movePosition(QTextCursor.MoveOperation.End)
                insert_position = cursor.position()
                cursor.insertText(text)
            except Exception as e_insert:
                global_logger.warning(f"末尾重试插入失败，回退全文 set_text: {e_insert}")
                self.set_text(self.get_text() + text)
                return
            finally:
                self.json_editor.blockSignals(False)

            self._invalidate_plain_sync_fingerprint()
            try:
                if hasattr(self, 'highlighter') and self.highlighter and insert_position is not None:
                    self.highlighter.scheduleIncrementalHighlight(insert_position, len(text))
                self.update_line_numbers()
            except Exception as e2:
                global_logger.warning(f"增量追加重试后高亮失败: {e2}")
    
    def set_text(self, text, incremental=False):
        if text is None:
            text = ''
        doc = self.json_editor.document()

        if incremental:
            current_text = self.json_editor.toPlainText()
            if current_text == text:
                self._update_plain_sync_from_known_text(text)
                return
            if current_text:
                self.json_editor.blockSignals(True)
                try:
                    self.json_editor.moveCursor(QTextCursor.MoveOperation.End)
                    if current_text.strip().endswith(']'):
                        self.json_editor.moveCursor(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor)
                        self.json_editor.textCursor().removeSelectedText()
                        if text.strip().startswith('['):
                            try:
                                new_data = json.loads(text)
                                if isinstance(new_data, list) and new_data:
                                    new_elements = json.dumps(new_data, ensure_ascii=False, indent=2)
                                    new_elements = new_elements[1:-1]
                                    self.json_editor.insertPlainText(',\n' + new_elements + ']')
                            except Exception:
                                self.json_editor.insertPlainText(',\n' + text)
                finally:
                    self.json_editor.blockSignals(False)
                self._invalidate_plain_sync_fingerprint()
                if hasattr(self, 'highlighter') and self.highlighter:
                    if hasattr(self.highlighter, 'invalidate_fingerprint_cache'):
                        self.highlighter.invalidate_fingerprint_cache()
                    self.highlighter.scheduleFullRehighlight()
                return
            incremental = False

        if self._plain_fingerprint_matches_incoming(text):
            return

        need_set = True
        if len(text) >= config.MEDIUM_TEXT_THRESHOLD:
            try:
                if doc.characterCount() != len(text):
                    need_set = True
                else:
                    need_set = self.json_editor.toPlainText() != text
            except Exception:
                need_set = self.json_editor.toPlainText() != text
        else:
            need_set = self.json_editor.toPlainText() != text

        if not need_set:
            self._update_plain_sync_from_known_text(text)
            return

        if hasattr(self, 'highlighter') and self.highlighter:
            if hasattr(self.highlighter, '_cancel_incremental_highlight'):
                self.highlighter._cancel_incremental_highlight()
            if hasattr(self.highlighter, 'invalidate_fingerprint_cache'):
                self.highlighter.invalidate_fingerprint_cache()

        self.json_editor.blockSignals(True)
        try:
            text_length = len(text)

            if text_length > config.LARGE_TEXT_THRESHOLD:
                self.json_editor.setPlainText(text)
                self._update_plain_sync_from_known_text(text)
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(50, lambda: self._delayed_update_large())
            elif text_length > config.MEDIUM_TEXT_THRESHOLD:
                self.json_editor.setPlainText(text)
                self._update_plain_sync_from_known_text(text)
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(100, lambda: self._delayed_update())
            else:
                self.json_editor.setPlainText(text)
                self._update_plain_sync_from_known_text(text)
                if hasattr(self, 'highlighter') and self.highlighter:
                    self.highlighter.rehighlightVisible()
                self.update_line_numbers()

        finally:
            self.json_editor.blockSignals(False)
    
    def _delayed_update(self):
        """延迟更新语法高亮和行号，避免界面卡顿"""
        try:
            # ✅ 性能优化：使用可见区域高亮替代全量高亮
            self.highlighter.rehighlightVisible()

            # 优化行号更新
            self.update_line_numbers()
        except Exception as e:
            global_logger.debug(f"延迟更新失败: {str(e)}")

    def _delayed_update_large(self):
        """超大文本的延迟更新（>100KB），使用分块处理避免冻结"""
        try:
            # ✅ 性能优化：使用可见区域高亮（避免分块处理复杂度）
            self.highlighter.rehighlightVisible()
            self.update_line_numbers()

            global_logger.debug(f"超大文本可见区域高亮完成")

        except Exception as e:
            global_logger.debug(f"超大文本更新失败: {str(e)}")
