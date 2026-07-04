from PyQt6.QtGui import QSyntaxHighlighter, QTextCharFormat, QColor
from PyQt6.QtCore import QRegularExpression, QTimer, QPoint
from PyQt6.QtWidgets import QTextEdit
import time
from utils.log.config import config  # ✅ 新增：导入配置

class JsonHighlighter(QSyntaxHighlighter):
    """✅ 高性能JSON语法高亮器（优化版 - 三轮审查完善）
    
    线程安全说明：
    - 所有公共方法应在主线程（Qt GUI线程）中调用
    - 内部计数器（_highlight_count等）非线程安全，但实际使用中仅主线程访问
    - 如需在工作线程中使用，请在外部加锁
    
    性能特性：
    - 增量高亮：只渲染可视区域（rehighlightVisible()）
    - 防抖机制：300ms延迟合并频繁变更（scheduleFullRehighlight()）
    - 自动统计重置：每1000次输出平均耗时并重置计数器
    - 模式ID快速分支：使用预编译ID替代字符串比较
    
    优化历史：
    - v1.0: 基础高亮功能
    - v2.0: 添加增量高亮和防抖机制
    - v3.0: 移除冗余代码、统一配置、增强监控
    - v4.0: 添加搜索关键词高亮功能
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.highlight_rules = []
        
        # 定义颜色
        self.key_format = QTextCharFormat()
        self.key_format.setForeground(QColor(100, 149, 237))  # CornflowerBlue
        
        self.string_format = QTextCharFormat()
        self.string_format.setForeground(QColor(144, 238, 144))  # LightGreen
        
        self.number_format = QTextCharFormat()
        self.number_format.setForeground(QColor(255, 165, 0))  # Orange
        
        self.boolean_format = QTextCharFormat()
        self.boolean_format.setForeground(QColor(238, 130, 238))  # Violet
        
        self.null_format = QTextCharFormat()
        self.null_format.setForeground(QColor(211, 211, 211))  # LightGray
        
        self.punctuation_format = QTextCharFormat()
        self.punctuation_format.setForeground(QColor(255, 255, 255))  # White
        
        # ✅ 搜索高亮格式
        self.search_format = QTextCharFormat()
        self.search_format.setBackground(QColor(255, 255, 0))  # 黄色背景
        self.search_format.setForeground(QColor(0, 0, 0))  # 黑色文字
        self.search_keyword = ""
        
        # 定义规则（带ID用于快速识别）
        key_pattern = QRegularExpression(r'"[^"]+"\s*:')
        self.highlight_rules.append((key_pattern, self.key_format, 'key'))
        
        boolean_pattern = QRegularExpression(r'\b(true|false)\b', QRegularExpression.PatternOption.CaseInsensitiveOption)
        self.highlight_rules.append((boolean_pattern, self.boolean_format, 'boolean'))
        
        null_pattern = QRegularExpression(r'\bnull\b', QRegularExpression.PatternOption.CaseInsensitiveOption)
        self.highlight_rules.append((null_pattern, self.null_format, 'null'))
        
        number_pattern = QRegularExpression(r'\b\d+(\.\d+)?\b')
        self.highlight_rules.append((number_pattern, self.number_format, 'number'))
        
        string_pattern = QRegularExpression(r':\s*"[^"]*"')
        self.highlight_rules.append((string_pattern, self.string_format, 'string_value'))
        
        punctuation_pattern = QRegularExpression(r'[{}[\],:]')
        self.highlight_rules.append((punctuation_pattern, self.punctuation_format, 'punctuation'))
        
        # ✅ 性能优化：防抖定时器（合并频繁的文本变更）
        self._debounce_timer = QTimer()
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(config.HIGHLIGHT_DEBOUNCE_MS)  # ✅ 使用配置常量
        self._debounce_timer.timeout.connect(self._do_full_rehighlight)
        self._pending_rehighlight = False

        # 增量范围高亮专用短防抖（与全量定时器分离，避免 append 与 on_text_changed 互相覆盖）
        self._incremental_timer = QTimer()
        self._incremental_timer.setSingleShot(True)
        self._incremental_timer.setInterval(getattr(
            config, 'HIGHLIGHT_INCREMENTAL_DEBOUNCE_MS', 48))
        self._incremental_timer.timeout.connect(self._do_incremental_rehighlight)
        self._pending_incremental_span = None  # [start, end_exclusive) 合并后的待高亮区间
        
        # ✅ 性能监控
        self._last_highlight_time = 0
        self._highlight_count = 0
        self._total_highlight_time = 0
        # 全量慢高亮 WARNING 节流（秒），避免日志刷屏
        self._last_slow_full_rehighlight_warn_monotonic = 0.0

        # ✅✅✅ Phase 2.1：增量脏块高亮机制（核心性能优化） ✅✅✅
        self._block_fingerprints = {}  # {block_number: content_hash} 块指纹缓存
        self._dirty_blocks = set()     # 需要重新高亮的脏块号集合
        self._incremental_enabled = True  # 是否启用增量模式（默认开启）
        self._full_rehighlight_count = 0   # 全量高亮次数统计（用于策略决策）

        self._last_dirty_block_compute_time = 0.0  # 上次脏块计算时间（任务1.2-B）
        self._cached_dirty_blocks = []  # 缓存的脏块结果（任务1.2-B）
        # 可开关指标：全文档脏块扫描次数（验收用）
        self._metrics_full_dirty_scan_count = 0
        self._metrics_visible_dirty_scan_count = 0

        # ✅✅✅ 阶段1优化：时间片分片渲染机制 ✅✅✅
        self._time_slice_state = None  # 分片状态字典或None
        self._time_slice_enabled = True  # 是否启用分片（默认开启）

    def scheduleIncrementalHighlight(self, start_pos, length):
        """调度增量范围高亮（短防抖定时器，不与全量 300ms 防抖共享状态）。"""
        if not self._incremental_enabled:
            self.scheduleFullRehighlight()
            return
        if length <= 0:
            return
        end = start_pos + length
        if self._pending_incremental_span is None:
            self._pending_incremental_span = [start_pos, end]
        else:
            s0, e0 = self._pending_incremental_span
            self._pending_incremental_span = [min(s0, start_pos), max(e0, end)]
        ms = getattr(config, 'HIGHLIGHT_INCREMENTAL_DEBOUNCE_MS', 48)
        self._incremental_timer.start(ms)

    def _cancel_incremental_highlight(self):
        """取消待处理的增量高亮（全量重绘前调用）。"""
        try:
            self._incremental_timer.stop()
        except Exception:
            pass
        self._pending_incremental_span = None

    def invalidate_fingerprint_cache(self):
        """全文替换或格式重置后清空块指纹，避免与旧文档块号错位。"""
        self._block_fingerprints.clear()
        self._dirty_blocks.clear()
        self._cached_dirty_blocks = []
        self._last_dirty_block_compute_time = 0.0

    def _do_incremental_rehighlight(self):
        """短防抖到期：仅处理合并后的增量区间。"""
        span = self._pending_incremental_span
        self._pending_incremental_span = None
        if not span:
            return
        start_pos, end_excl = span[0], span[1]
        length = end_excl - start_pos
        if length <= 0 or length >= 100000:
            return
        t0 = time.time()
        self._highlight_range_only(start_pos, length)
        if getattr(config, 'JSON_HIGHLIGHT_METRICS_ENABLED', False):
            from utils.logger import global_logger
            global_logger.debug(
                "[JSON高亮指标] strategy=incremental_timer elapsed_ms=%.2f range_len=%s",
                (time.time() - t0) * 1000,
                length,
            )

    def _flush_pending_incremental_sync(self):
        """全量重绘前先同步执行队列中的尾部增量，避免遗漏着色。"""
        try:
            self._incremental_timer.stop()
        except Exception:
            pass
        span = self._pending_incremental_span
        self._pending_incremental_span = None
        if not span:
            return
        start_pos, end_excl = span[0], span[1]
        length = end_excl - start_pos
        if 0 < length < 100000:
            self._highlight_range_only(start_pos, length)

    def _record_metrics_full_scan(self):
        if getattr(config, 'JSON_HIGHLIGHT_METRICS_ENABLED', False):
            self._metrics_full_dirty_scan_count += 1

    def _record_metrics_visible_scan(self):
        if getattr(config, 'JSON_HIGHLIGHT_METRICS_ENABLED', False):
            self._metrics_visible_dirty_scan_count += 1

    def _log_json_highlight_metrics(self, strategy_used, start_time, total_blocks):
        if not getattr(config, 'JSON_HIGHLIGHT_METRICS_ENABLED', False):
            return
        elapsed_ms = (time.time() - start_time) * 1000
        from utils.logger import global_logger
        global_logger.debug(
            "[JSON高亮指标] strategy=%s elapsed_ms=%.2f blocks=%s full_scans=%s visible_scans=%s",
            strategy_used,
            elapsed_ms,
            total_blocks,
            self._metrics_full_dirty_scan_count,
            self._metrics_visible_dirty_scan_count,
        )
    
    def _highlight_range_only(self, start_pos, length):
        """✅ 新增：只高亮指定的文档范围（局部高亮，极高性能）
        
        算法：
        1. 根据start_pos和length确定涉及的文本块范围
        2. 只对这些块调用rehighlightBlock()
        3. 不计算指纹、不对比、不遍历其他块
        
        Args:
            start_pos: 起始位置（字符偏移）
            length: 长度（字符数）
        """
        try:
            doc = self.document()
            if not doc or length <= 0:
                return
            
            start_time = time.time()
            
            # 找到起始位置所在的块
            start_block = doc.findBlock(start_pos)
            if not start_block.isValid():
                return
            
            # 找到结束位置所在的块
            end_pos = start_pos + length
            end_block = doc.findBlock(end_pos)
            if not end_block.isValid():
                return
            
            # 遍历起始块到结束块之间的所有块进行高亮
            block = start_block
            block_count = 0
            
            while block.isValid() and (block.position() < end_pos or block == end_block):
                self.rehighlightBlock(block)
                block = block.next()
                block_count += 1
                
                # 安全保护：防止无限循环（最多处理100个块）
                if block_count > 100:
                    from utils.logger import global_logger
                    global_logger.warning(f"增量高亮块数超限(>100)，可能存在异常")
                    break

            self._sync_fingerprints_for_document_range(start_pos, length)
            
            # 记录性能数据
            elapsed = (time.time() - start_time) * 1000
            self._highlight_count += 1
            self._total_highlight_time += elapsed
            
            if elapsed > 20:  # 超过20ms记录警告
                from utils.logger import global_logger
                global_logger.debug(
                    f"增量范围高亮耗时: {elapsed:.1f}ms (块数: {block_count}, 范围: {length}字符)"
                )
                
        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"增量范围高亮失败，降级到可见区域: {e}")
            self.rehighlightVisible()

    def _compute_dirty_blocks_fast(self):
        """✅ 新增：快速计算脏块（基于内容哈希对比）

        算法：
        1. 遍历当前文档的所有文本块
        2. 计算每个块的哈希值（使用Python内置hash()，极快）
        3. 与上次缓存的指纹对比，找出变化的块
        4. 更新指纹缓存

        ✅ 任务1.2-B优化：增加频率限制和缓存机制

        Returns:
            list: 脏块号列表 [block_num_1, block_num_2, ...]
        """
        doc = self.document()
        if not doc:
            return []

        # 块数较多时略延长缓存 TTL，减少连续编辑时的全文档扫描频率（仍保留脏块缓存对比）
        nblocks = doc.blockCount()
        cache_ttl = 0.25 if nblocks > 2500 else 0.1
        now = time.monotonic()
        time_since_last_compute = now - self._last_dirty_block_compute_time
        if time_since_last_compute < cache_ttl and self._cached_dirty_blocks:
            return self._cached_dirty_blocks

        self._record_metrics_full_scan()

        current_fingerprints = {}
        block = doc.begin()

        while block.isValid():
            block_num = block.blockNumber()
            text = block.text()

            # 使用轻量级哈希（无需完整MD5，Python内置hash() <0.001ms/次）
            fingerprint = hash(text) if text else 0
            current_fingerprints[block_num] = fingerprint

            block = block.next()

        # 对比上次的指纹，找出变化的块（脏块）
        dirty_blocks_list = []
        for block_num, new_fp in current_fingerprints.items():
            old_fp = self._block_fingerprints.get(block_num)
            if old_fp != new_fp:
                dirty_blocks_list.append(block_num)

        # 更新指纹缓存（为下次对比做准备）
        self._block_fingerprints = current_fingerprints
        
        # ✅ 新增：缓存计算结果和时间戳
        self._cached_dirty_blocks = dirty_blocks_list
        self._last_dirty_block_compute_time = now

        return dirty_blocks_list

    def _sync_fingerprints_for_document_range(self, start_pos, length):
        """插入/高亮后同步区间内各块的指纹，避免后续依赖全文档扫描。"""
        doc = self.document()
        if not doc or length <= 0:
            return
        start_block = doc.findBlock(start_pos)
        if not start_block.isValid():
            return
        end_pos = start_pos + length
        end_block = doc.findBlock(max(0, end_pos - 1))
        if not end_block.isValid():
            return
        block = start_block
        safety = 0
        while block.isValid() and safety < 5000:
            safety += 1
            bn = block.blockNumber()
            t = block.text()
            self._block_fingerprints[bn] = hash(t) if t else 0
            if block == end_block:
                break
            block = block.next()

    def _compute_dirty_blocks_visible_only(self, top_block, bottom_block):
        """仅根据视口内块文本与已存指纹对比得到脏块集合，O(视口块数)，不全文档扫描。"""
        self._record_metrics_visible_scan()
        dirty = set()
        block = top_block
        while block.isValid() and block != bottom_block.next():
            bn = block.blockNumber()
            t = block.text()
            fp = hash(t) if t else 0
            if self._block_fingerprints.get(bn) != fp:
                dirty.add(bn)
            block = block.next()
        return dirty

    def _apply_incremental(self, dirty_blocks):
        """✅ 新增：精确高亮指定的脏块（增量更新核心方法）

        Args:
            dirty_blocks: 脏块号列表
        """
        doc = self.document()
        if not doc or not dirty_blocks:
            return

        for block_num in dirty_blocks:
            block = doc.findBlockByNumber(block_num)
            if block.isValid():
                # 调用QSyntaxHighlighter的rehighlightBlock方法（只高亮单个块）
                self.rehighlightBlock(block)

    def _text_edit_host(self):
        """高亮器挂在 QTextDocument 上，通过 parent 链找到所属的 QTextEdit。"""
        doc = self.document()
        if not doc:
            return None
        p = doc.parent()
        while p is not None:
            if isinstance(p, QTextEdit):
                return p
            p = p.parent()
        return None

    def highlightBlock(self, text):
        """高性能单块高亮（优化版）"""
        if not text:
            return

        doc = self.document()
        if doc is not None and doc.characterCount() > config.LARGE_TEXT_THRESHOLD:
            default_format = QTextCharFormat()
            default_format.setForeground(QColor(255, 255, 255))
            self.setFormat(0, len(text), default_format)
            return
        
        # 重置当前块的格式
        self.setCurrentBlockState(0)
        
        # 首先高亮所有内容为默认颜色
        default_format = QTextCharFormat()
        default_format.setForeground(QColor(255, 255, 255))
        self.setFormat(0, len(text), default_format)
        
        # ✅ 性能优化：使用预编译的模式ID进行快速分支
        for pattern, format_obj, pattern_id in self.highlight_rules:
            match_iterator = pattern.globalMatch(text)
            
            if pattern_id == 'key':
                # 键名模式优化
                while match_iterator.hasNext():
                    match = match_iterator.next()
                    start = match.capturedStart() + 1
                    end_quote_pos = text.find('"', start)
                    if end_quote_pos > start:
                        self.setFormat(start, end_quote_pos - start, format_obj)
            
            elif pattern_id == 'string_value':
                # 字符串值模式优化
                while match_iterator.hasNext():
                    match = match_iterator.next()
                    quote_pos = text.find('"', match.capturedStart())
                    if quote_pos > -1:
                        start = quote_pos + 1
                        end_quote_pos = text.find('"', start)
                        if end_quote_pos > start:
                            self.setFormat(start, end_quote_pos - start, format_obj)
            
            else:
                # 其他模式：直接高亮整个匹配
                while match_iterator.hasNext():
                    match = match_iterator.next()
                    self.setFormat(match.capturedStart(), match.capturedLength(), format_obj)
        
        # ✅ 搜索关键词高亮
        self._highlight_search(text)
    
    def _highlight_search(self, text):
        """高亮搜索关键词"""
        if not self.search_keyword:
            return
        
        keyword = self.search_keyword.lower()
        text_lower = text.lower()
        index = text_lower.find(keyword)
        
        while index != -1:
            # 在原始文本中应用高亮（保持原始大小写）
            self.setFormat(index, len(keyword), self.search_format)
            # 继续查找下一个匹配
            index = text_lower.find(keyword, index + len(keyword))
    
    def set_search_keyword(self, keyword):
        """设置搜索关键词并触发重新高亮（关键词未变时不排队，避免日志刷新刷屏）。"""
        if keyword is None:
            keyword = ""
        if keyword == self.search_keyword:
            return
        self.search_keyword = keyword
        self.scheduleFullRehighlight()

    def rehighlightVisible(self):
        """只高亮可见区域：在视口内用块文本指纹对比找脏块（_compute_dirty_blocks_visible_only）。

        不再为可见区高亮做全文档 _compute_dirty_blocks_fast 扫描；全文档扫描仅保留在
        _do_full_rehighlight 的编辑路径策略中。
        """
        try:
            editor = self._text_edit_host()
            if not editor:
                return

            viewport = editor.viewport()
            if not viewport:
                return

            h = max(0, viewport.height() - 1)
            top_block = editor.cursorForPosition(QPoint(0, 0)).block()
            bottom_block = editor.cursorForPosition(QPoint(0, h)).block()

            if top_block.position() > bottom_block.position():
                top_block, bottom_block = bottom_block, top_block

            # 仅视口内对比指纹，避免 rehighlightVisible 触发全文档 O(块数) 扫描
            try:
                global_dirty_blocks = self._compute_dirty_blocks_visible_only(top_block, bottom_block)
            except Exception:
                global_dirty_blocks = None

            if global_dirty_blocks is not None and not global_dirty_blocks:
                return

            start_time = time.time()
            block_count = 0
            skipped_count = 0

            block = top_block
            while block.isValid() and block != bottom_block.next():
                block_num = block.blockNumber()

                if global_dirty_blocks is not None and block_num not in global_dirty_blocks:
                    skipped_count += 1
                    block = block.next()
                    continue

                self.rehighlightBlock(block)
                t = block.text()
                self._block_fingerprints[block_num] = hash(t) if t else 0
                block_count += 1
                block = block.next()

            elapsed = (time.time() - start_time) * 1000
            self._highlight_count += 1
            self._total_highlight_time += elapsed

            # ✅ 新增：每1000次自动重置统计（避免数值过大，保持统计意义）
            if self._highlight_count >= 1000:
                avg_time = self._total_highlight_time / self._highlight_count
                from utils.logger import global_logger
                global_logger.debug(
                    f"高亮性能统计（周期重置）: 平均耗时={avg_time:.1f}ms, "
                    f"总次数={self._highlight_count}"
                )
                self.resetPerformanceStats()

            # ✅ 阶段2优化：增强日志输出（包含跳过统计）
            if elapsed > 50 or skipped_count > 0:
                from utils.logger import global_logger
                global_logger.debug(
                    f"可见区域高亮(脏块过滤): {elapsed:.1f}ms "
                    f"(处理: {block_count}块, 跳过: {skipped_count}块)"
                )

        except Exception as e:
            from utils.logger import global_logger
            global_logger.debug(f"可见区域高亮失败: {e}")

    def _rehighlight_visible_time_sliced(self, max_ms_per_frame=8):
        """✅ 阶段1优化：分片渲染可见区域（避免UI冻结）

        算法：
        1. 计算可见区域的块范围
        2. 每次只处理 max_ms_per_frame 毫秒的块数
        3. 使用 QTimer.singleShot(0, ...) 调度下一帧
        4. 保证 UI 不冻结（每帧 < 16ms，60FPS）

        Args:
            max_ms_per_frame: 每帧最大允许耗时（毫秒），默认8ms（半帧）
        """
        try:
            editor = self._text_edit_host()
            if not editor:
                return

            viewport = editor.viewport()
            if not viewport:
                return

            h = max(0, viewport.height() - 1)
            top_block = editor.cursorForPosition(QPoint(0, 0)).block()
            bottom_block = editor.cursorForPosition(QPoint(0, h)).block()

            if top_block.position() > bottom_block.position():
                top_block, bottom_block = bottom_block, top_block

            # 收集所有待处理的块
            blocks_to_process = []
            block = top_block
            while block.isValid() and block != bottom_block.next():
                blocks_to_process.append(block)
                block = block.next()

            if not blocks_to_process:
                return

            # ✅ 取消之前的分片任务（如果有）
            if self._time_slice_state is not None:
                self._time_slice_state = None

            # 初始化分片状态
            self._time_slice_state = {
                'blocks': blocks_to_process,
                'current_index': 0,
                'start_time': time.time(),
                'max_ms_per_frame': max_ms_per_frame,
                'total_blocks': len(blocks_to_process)
            }

            # 开始处理第一帧
            self._process_next_time_slice()

        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"分片渲染初始化失败，降级到同步模式: {e}")
            self._time_slice_state = None
            self.rehighlightVisible()

    def _process_next_time_slice(self):
        """✅ 处理下一个时间片（由 QTimer.singleShot 调度）"""
        if not hasattr(self, '_time_slice_state') or not self._time_slice_state:
            return

        state = self._time_slice_state
        frame_start = time.time()
        processed_in_frame = 0

        # 在时间预算内处理尽可能多的块
        while state['current_index'] < len(state['blocks']):
            # 检查是否超出本帧时间预算
            elapsed_in_frame = (time.time() - frame_start) * 1000
            if elapsed_in_frame >= state['max_ms_per_frame']:
                break

            # 处理当前块
            block = state['blocks'][state['current_index']]
            self.rehighlightBlock(block)
            state['current_index'] += 1
            processed_in_frame += 1

        # 检查是否处理完毕
        if state['current_index'] >= len(state['blocks']):
            # 分片完成，清理状态并记录性能数据
            total_elapsed = (time.time() - state['start_time']) * 1000
            total_blocks = state['total_blocks']
            self._time_slice_state = None  # 清理状态

            # 性能统计
            self._highlight_count += 1
            self._total_highlight_time += total_elapsed
            self._last_highlight_time = total_elapsed

            # 日志输出（降低阈值：分片模式下30ms就算慢了）
            if total_elapsed > 30:
                from utils.logger import global_logger
                global_logger.debug(
                    f"分片高亮完成: 总耗时={total_elapsed:.1f}ms, "
                    f"块数={total_blocks}, 帧数≈{int(total_elapsed / state.get('max_ms_per_frame', 8)) + 1}"
                )
        else:
            # 调度下一帧（使用 QTimer.singleShot(0, ...) 让出控制权）
            QTimer.singleShot(0, self._process_next_time_slice)

    def scheduleFullRehighlight(self):
        """✅ 延迟全量高亮（防抖机制）

        不在此处取消增量定时器：否则在「先打字防抖未到期、后追加日志」时
        会误杀掉尚未执行的尾部增量高亮；增量在全量回调开头统一冲洗。
        """
        if not self._pending_rehighlight:
            self._pending_rehighlight = True
            self._debounce_timer.start(config.HIGHLIGHT_DEBOUNCE_MS)  # ✅ 使用配置常量（消除魔法数字）
    
    def _do_full_rehighlight(self):
        """✅ 优化#2.1：智能策略选择器（增量 > 可见区域 > 全量降级）
        
        ✅ 任务1.2-C优化：增加快速路径判断和块数量阈值保护

        策略选择逻辑：
        0. 尾部增量区间由独立短防抖定时器处理；进入本函数前已 _flush_pending_incremental_sync
        1. 首次加载或指纹缓存为空 → 可见区域高亮（快速初始化）
        2. 脏块数量 < 总块数的30% 且 < 100个 → 增量精确高亮（快）
        3. 脏块数量过多 → 回退到可见区域高亮（平衡性能与正确性）
        4. 超大规模文档(>5000块) → 分片或同步可见区域高亮（保底）
        5. 异常情况 → 降级到全量高亮（保底方案）

        性能预期：
        - 追加1条日志：~5ms（仅1个脏块或增量范围）
        - 追加50条日志：~15ms（50个脏块或增量范围）
        - 全文变更：~20ms（可见区域高亮）
        """
        self._flush_pending_incremental_sync()
        self._pending_rehighlight = False
        start_time = time.time()

        total_blocks = self.document().blockCount()
        strategy_used = "unknown"

        # ✅✅✅ 防御性检查：确保增量高亮属性存在（自动初始化缺失属性） ✅✅✅
        if not hasattr(self, '_block_fingerprints'):
            from utils.logger import global_logger
            global_logger.warning(
                "[JsonHighlighter] 检测到增量高亮属性缺失，正在自动初始化..."
            )
            self._block_fingerprints = {}
            self._dirty_blocks = set()
            self._incremental_enabled = True
            self._full_rehighlight_count = 0
            global_logger.info("[JsonHighlighter] ✓ 属性初始化完成，继续执行智能策略")

        try:
            # 超过分片入口阈值即走分片/可见路径，避免 2k～5k 块仍做全文档脏块扫描
            slice_entry = int(getattr(
                config,
                'HIGHLIGHT_TIME_SLICE_ENTRY_BLOCK_THRESHOLD',
                config.HIGHLIGHT_LARGE_DOC_THRESHOLD,
            ))
            if slice_entry < 1:
                slice_entry = config.HIGHLIGHT_LARGE_DOC_THRESHOLD

            # ✅🆕 阶段1优化：超大规模文档使用分片渲染（避免UI冻结）
            if total_blocks > slice_entry:
                # 检查是否启用分片模式
                if hasattr(self, '_time_slice_enabled') and self._time_slice_enabled:
                    strategy_used = "time_sliced (超大规模分片, {}块)".format(total_blocks)
                    self._rehighlight_visible_time_sliced(max_ms_per_frame=config.HIGHLIGHT_TIME_SLICE_MS)

                    # 分片模式下无法立即获取总耗时，只记录启动信息
                    from utils.logger import global_logger
                    global_logger.debug(
                        f"JSON高亮[{strategy_used}]: 已启动分片渲染"
                    )
                else:
                    # 分片禁用时降级为同步可见区域高亮
                    strategy_used = "visible_region (超大规模降级, {}块)".format(total_blocks)
                    self.rehighlightVisible()

                    elapsed = (time.time() - start_time) * 1000
                    self._last_highlight_time = elapsed
                    if elapsed > 100:
                        from utils.logger import global_logger
                        global_logger.warning(
                            f"JSON高亮[{strategy_used}]: {elapsed:.1f}ms (建议考虑分页或虚拟滚动)"
                        )
                self._log_json_highlight_metrics(strategy_used, start_time, total_blocks)
                return
            
            # ✅ 策略1：首次加载或缓存空 → 使用可见区域高亮
            if not self._block_fingerprints or total_blocks == 0:
                strategy_used = "visible_region (首次)"
                self.rehighlightVisible()
            else:
                # ✅ 策略2/3：计算脏块并决策
                dirty_blocks = self._compute_dirty_blocks_fast()
                dirty_count = len(dirty_blocks)

                # 决策阈值
                max_dirty_for_incremental = min(100, int(total_blocks * 0.3))

                if dirty_count <= max_dirty_for_incremental and dirty_count > 0:
                    # ✅ 脏块较少 → 增量精确高亮（最快路径）
                    strategy_used = f"incremental ({dirty_count}脏块)"
                    self._apply_incremental(dirty_blocks)
                elif dirty_count == 0:
                    # ✅ 无变化 → 跳过高亮（零开销）
                    strategy_used = "skip (无变化)"
                else:
                    # ✅ 脏块太多 → 回退到可见区域高亮
                    strategy_used = f"visible_region (回退, {dirty_count}脏块>{max_dirty_for_incremental})"
                    self.rehighlightVisible()

        except Exception as e:
            # ✅ 策略4：异常情况 → 降级到全量高亮（保底）
            from utils.logger import global_logger
            global_logger.warning(f"智能高亮策略失败，降级到全量: {e}")
            strategy_used = "full_sync (异常降级)"
            self.rehighlight()  # 调用原始的全量高亮

        # 性能统计与日志输出
        elapsed = (time.time() - start_time) * 1000
        self._last_highlight_time = elapsed
        self._log_json_highlight_metrics(strategy_used, start_time, total_blocks)

        dynamic_threshold = max(100.0, 100.0 + total_blocks * 0.1)

        # 根据使用的策略调整阈值
        if "incremental" in strategy_used or "skip" in strategy_used:
            visible_threshold = dynamic_threshold * 0.1  # 增量应该更快
        elif "visible_region" in strategy_used:
            visible_threshold = dynamic_threshold * 0.3  # 可见区域中等速度
        else:  # full_sync
            visible_threshold = dynamic_threshold * 1.0  # 全量使用原阈值

        if elapsed <= visible_threshold:
            return  # 性能正常，不输出日志

        from utils.logger import global_logger
        now = time.monotonic()
        severe = elapsed >= 200.0 or elapsed >= visible_threshold * 3
        throttle_elapsed = now - self._last_slow_full_rehighlight_warn_monotonic

        msg = (
            f"JSON高亮[{strategy_used}]: {elapsed:.1f}ms "
            f"(总块数: {total_blocks}, 阈值: {visible_threshold:.0f}ms)"
        )

        if severe:
            global_logger.warning(msg)
            self._last_slow_full_rehighlight_warn_monotonic = now
        elif throttle_elapsed >= 60.0:
            global_logger.warning(msg)
            self._last_slow_full_rehighlight_warn_monotonic = now
        else:
            global_logger.debug(msg)
    
    def resetPerformanceStats(self):
        """重置性能统计"""
        self._highlight_count = 0
        self._total_highlight_time = 0
        self._last_highlight_time = 0
        self._metrics_full_dirty_scan_count = 0
        self._metrics_visible_dirty_scan_count = 0
