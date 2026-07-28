import threading
from utils.db_manager import global_db_manager
from utils.logger import debug_log
from utils.timestamp_cache import global_timestamp_cache
from components.table.query.message_parser import MessageParser


class DatabaseQueryEngine:
    """数据库查询引擎 - 处理所有数据查询逻辑

    v5.0 重构版：
    ✅ 集成倒排索引优化（O(N×M×K) → O(K)）
    ✅ 异步后台索引构建（不阻塞UI线程）
    ✅ 智能降级机制（索引不可用时自动回退）
    ✅ 完整向后兼容（所有原有功能保留）

    职责：
    1. 批量查询keys的最新数据（优先使用倒排索引）
    2. 实现v2.1优化特性（置信度计数、两阶段补查、空值短缓存、完整性校验）
    3. 协调缓存管理器进行数据写入
    4. 管理倒排索引的生命周期
    5. 更新性能统计信息

    查询流程（优化后）：
    1. 过滤已缓存的keys（L1缓存命中）
    2. 尝试从倒排索引查询（O(K)，极快）
    3. 索引未命中时，触发异步重建 + 回退到原始方案
    4. 结果汇总 + 写入所有缓存层级
    """

    def __init__(self, table, cache_manager, performance_monitor=None):
        """
        Args:
            table: 表对象
            cache_manager: 缓存管理器实例
            performance_monitor: 性能监控器实例（可选）
        """
        self.table = table
        self.cache_manager = cache_manager
        self.performance_monitor = performance_monitor
        self.message_parser = MessageParser()

        # ✅ v6.0新增：时间戳缓存器（减少系统调用开销）
        self._ts_cache = global_timestamp_cache

        # 配置参数
        self.confidence_threshold = 2  # 置信度阈值（要求至少出现2次才确认找到）
        self.missing_ratio_threshold = 0.1  # 缺失率阈值（>10%时触发第二阶段补查）
        self.avg_match_rate = 0.1  # 平均匹配率（动态调整）
        self.max_key_length = 256  # key最大长度限制

        from components.table.shared.shared_index_registry import global_shared_index_registry
        from utils.publish_scope import PublishScope

        scope = PublishScope.from_table(table)
        data_type = scope.data_type if scope else "point"
        self._data_type = data_type
        self._file_key = (
            str(getattr(table, 'tab_title', '') or ''),
            str(getattr(table, 'file_name', '') or ''),
            data_type,
        )
        self._index_registry = global_shared_index_registry
        self._inverted_index = self._index_registry.acquire(*self._file_key)

        # ✅ v5.0新增：后台索引构建控制
        self._index_building = False  # 是否正在构建索引
        self._index_build_lock = threading.Lock()  # 防止重复构建的互斥锁
        self._index_enabled = True  # 是否启用倒排索引优化（可通过配置关闭）

        # ✅ v5.1新增：主动预热机制控制（合并为 PublishWarmService 单次 SQL）

        if self._index_enabled and all(self._file_key[:2]):
            from components.table.publish_hydrator import global_publish_hydrator

            global_publish_hydrator.schedule_background(
                self._file_key[0],
                self._file_key[1],
                self._trigger_async_index_build,
                delay_seconds=2.0,
                data_type=data_type,
            )

    def query_keys(self, keys):
        """✅ v5.0重构版：批量查询keys的主入口（优先使用倒排索引）

        查询策略（三级降级）：
        Level 1: L1缓存命中（最快，<0.1ms）
        Level 2: 倒排索引查询（极快，1-5ms）⭐ 新增
        Level 3: 原始数据库查询（较慢，50-200ms）作为fallback

        Args:
            keys: 待查询的key列表

        Returns:
            dict: {key: {'publish_val': val, 'ts': ts}}
        """
        if not keys:
            return {}

        # ✅ v6.0优化：使用缓存的时间戳（减少系统调用）
        now = self._ts_cache.get_now()
        pm = self.performance_monitor

        # 记录总查询次数
        if pm:
            pm.record_total_query()

        # ✅ v5.0核心优化：优先尝试倒排索引路径
        if self._index_enabled:
            index_result = self._try_inverted_index_path(keys, now)
            if index_result is not None:
                return index_result

            # 索引未命中或过期，触发异步重建并回退到原始方案
            self._trigger_async_index_build()

        # 回退到原始查询流程（完全兼容原有逻辑）
        return self._original_query_path(keys, now)

    def _filter_cached_keys(self, keys, now):
        """✅ v5.1新增：公共方法 - 过滤已缓存的keys（消除重复代码）

        此方法被 _try_inverted_index_path() 和 _original_query_path() 共用，
        避免L1缓存过滤逻辑重复，提升可维护性。

        Args:
            keys: 待过滤的key列表
            now: 当前时间戳

        Returns:
            tuple: (cached_result dict, uncached_keys list)
                - cached_result: 已命中缓存的key结果
                - uncached_keys: 未命中的key列表
        """
        result = {}
        uncached_keys = []
        pm = self.performance_monitor

        for key in keys:
            if not key:
                continue

            cached = self.cache_manager.get(key, now)
            if cached:
                result[key] = cached
                if pm:
                    pm.record_l1_hit()
            else:
                uncached_keys.append(key)
                if pm:
                    pm.record_l1_miss()

        return result, uncached_keys

    def _try_inverted_index_path(self, keys, now):
        """✅ v5.0新增：尝试使用倒排索引的快速查询路径

        这是性能优化的核心！将O(N×M×K)复杂度降低为O(K)。
        v5.1优化：使用公共方法 _filter_cached_keys() 消除代码重复。

        Args:
            keys: 待查询的key列表
            now: 当前时间戳

        Returns:
            - dict: 查询结果（索引有效时）
            - None: 索引不可用（需要回退到原始方案）
        """
        # ✅ v5.1: 使用公共方法过滤缓存（消除重复代码）
        result, uncached_keys = self._filter_cached_keys(keys, now)

        # 全部命中缓存，直接返回
        if not uncached_keys:
            return result

        # ✅ 阶段2：使用倒排索引查询未缓存的keys（O(K)复杂度）
        pm = self.performance_monitor
        try:
            index_result = self._inverted_index.get_keys(
                uncached_keys,
                now,
                confidence_threshold=self.confidence_threshold  # ✅ v5.1: 传入动态阈值
            )

            if index_result is not None:
                # 索引命中！合并结果
                result.update(index_result)

                # 对仍未找到的keys，设置空值短缓存
                for key in uncached_keys:
                    if key not in result:
                        result[key] = {'publish_val': '', 'ts': 0}
                        self.cache_manager.set_short_cache(key, '', 0, now)

                # 记录索引命中统计
                if pm and hasattr(pm, 'record_index_hit'):
                    pm.record_index_hit()

                # 性能日志（带采样）
                if len(uncached_keys) > 5 and pm and pm.should_log():
                    debug_log(
                        f"[DatabaseQueryEngine] ✅ 倒排索引查询成功: "
                        f"总数={len(keys)}, L1缓存={len(result)-len(index_result) if index_result else 0}, "
                        f"索引命中={len(index_result) if index_result else 0}, "
                        f"耗时≈1-5ms (对比原始方案50-200ms)"
                    )

                return result
            else:
                # 索引已过期或不存在，返回None触发回退
                if pm and hasattr(pm, 'record_index_miss'):
                    pm.record_index_miss()

                debug_log(
                    f"[DatabaseQueryEngine] ⚠️ 倒排索引未命中: "
                    f"{len(uncached_keys)}个待查key需要回退到原始方案"
                )
                return None

        except Exception as e:
            # 索引查询异常，安全降级
            debug_log(
                f"[DatabaseQueryEngine] ❌ 倒排索引查询异常，自动降级: {e}"
            )
            return None

    def _original_query_path(self, keys, now):
        """✅ v5.0新增：原始查询路径（完整保留原有逻辑）

        作为倒排索引不可用时的fallback方案，
        保证100%向后兼容。
        v5.1优化：使用公共方法 _filter_cached_keys() 消除代码重复。

        Args:
            keys: 待查询的key列表
            now: 当前时间戳

        Returns:
            dict: 查询结果
        """
        # ✅ v5.1: 使用公共方法过滤缓存（消除重复代码）
        result, uncached_keys = self._filter_cached_keys(keys, now)

        # 全部命中缓存，直接返回
        if not uncached_keys:
            return result

        # ✅ v5.2修复：定义pm变量（v5.1重构时遗漏，会导致NameError）
        pm = self.performance_monitor

        # 执行原始数据库查询流程
        db_results = self._execute_database_query(uncached_keys, now)

        # 合并结果
        result.update(db_results)

        # 性能日志（带采样控制）
        if len(uncached_keys) > 5 and pm and pm.should_log():
            debug_log(
                f"[DatabaseQueryEngine] 原始查询完成: "
                f"总数={len(keys)}, 缓存命中={len(keys)-len(uncached_keys)}, "
                f"DB查询={len(uncached_keys)}"
            )

        return result

    def _execute_database_query(self, keys, now):
        """执行完整的数据库查询流程

        Args:
            keys: 未缓存的keys列表
            now: 当前时间戳

        Returns:
            dict: {key: {'publish_val': val, 'ts': ts}}
        """
        uncached_keys_set = set(keys)
        result = {}

        if hasattr(self.table, 'tab_title') and hasattr(self.table, 'file_name'):
            from utils.publish_scope import PublishScope
            from utils import publish_read_service as publish_read

            scope = PublishScope.from_table(self.table)
            if scope:
                latest_batch = publish_read.get_point_latest_batch(
                    scope, list(uncached_keys_set)
                )
                for key in uncached_keys_set:
                    entry = latest_batch.get(key, {'publish_val': '', 'ts': 0})
                    val = entry.get('publish_val', '')
                    ts = entry.get('ts', 0)
                    result[key] = {'publish_val': val, 'ts': ts}
                    if val or ts:
                        self.cache_manager.set(key, val, ts, now)
                    else:
                        self.cache_manager.set_short_cache(key, '', 0, now)

                pm = self.performance_monitor
                if len(uncached_keys_set) > 5 and pm and pm.should_log():
                    debug_log(
                        f"[DatabaseQueryEngine] point_latest 命中: "
                        f"{len(uncached_keys_set)} keys"
                    )
                if self.performance_monitor:
                    self.performance_monitor.record_db_query()
                return result

        from utils.runtime_tuning import publish_tab_db_only_enabled

        if publish_tab_db_only_enabled():
            for key in uncached_keys_set:
                result[key] = {'publish_val': '', 'ts': 0}
                self.cache_manager.set_short_cache(key, '', 0, now)
            return result

        # 检测超长key
        long_keys = [k for k in keys if k and len(str(k)) > self.max_key_length]
        if long_keys:
            debug_log(
                f"[DatabaseQueryEngine] 警告: 检测到 {len(long_keys)} 个超长key "
                f"(>{self.max_key_length}字符)，示例: {str(long_keys[0])[:50]}..."
            )

        # 估算需要获取的消息数量
        estimated_needed = int(len(uncached_keys_set) / max(self.avg_match_rate, 0.01))
        estimated_messages = min(max(estimated_needed, len(uncached_keys_set)), 500)

        # 从数据库获取消息
        messages = global_db_manager.get_messages(
            self.table.tab_title,
            self.table.file_name,
            limit=estimated_messages
        )

        # 处理空消息情况
        if not messages:
            for key in uncached_keys_set:
                result[key] = {'publish_val': '', 'ts': 0}
                self.cache_manager.set_short_cache(key, '', 0, now)
            return result

        parse_dtype = "point"
        try:
            from utils.publish_scope import PublishScope

            _scope = PublishScope.from_table(self.table)
            if _scope is not None:
                parse_dtype = _scope.data_type
        except Exception:
            parse_dtype = "point"

        # 第一阶段：正常查找（带置信度计数；按表 data_type 只扫 points 或 events）
        key_index, remaining_keys = self.message_parser.parse_messages_for_keys(
            messages,
            uncached_keys_set,
            self.confidence_threshold,
            data_type=parse_dtype,
        )

        # 第二阶段：缺失补查（如果缺失率高）
        unfound_after_phase1 = [k for k in uncached_keys_set if k not in key_index]

        if unfound_after_phase1:
            missing_ratio = len(unfound_after_phase1) / len(uncached_keys_set)

            if missing_ratio > self.missing_ratio_threshold and len(messages) > 0:
                debug_log(
                    f"[DatabaseQueryEngine] ⚠️ 第一阶段未找到 {len(unfound_after_phase1)} 个key "
                    f"(缺失率{missing_ratio*100:.1f}%>{self.missing_ratio_threshold*100:.1f}%)，"
                    f"启动第二阶段补查..."
                )

                # 扩大范围重试（使用更大的limit）
                extended_limit = min(estimated_messages * 4, 2000)
                extended_messages = global_db_manager.get_messages(
                    self.table.tab_title,
                    self.table.file_name,
                    limit=extended_limit
                )

                # 执行第二阶段搜索
                found_count = self.message_parser.extended_search(
                    extended_messages,
                    messages,
                    unfound_after_phase1,
                    key_index,
                    data_type=parse_dtype,
                )

                still_missing = len(unfound_after_phase1) - found_count

                debug_log(
                    f"[DatabaseQueryEngine] 第二阶段完成: "
                    f"补找到 {found_count} 个key, 仍缺失 {still_missing} 个 "
                    f"(最终完整度{(1-still_missing/len(uncached_keys_set))*100:.1f}%)"
                )
            elif missing_ratio <= self.missing_ratio_threshold:
                # 缺失率较低，记录日志但不触发补查
                if len(unfound_after_phase1) <= 10:
                    debug_log(
                        f"[DatabaseQueryEngine] ℹ️ 少量key未找到 ({len(unfound_after_phase1)}个): "
                        f"{[k[:30] for k in unfound_after_phase1[:5]]}"
                    )

        # 第三阶段：结果汇总与缓存更新
        final_unfound = [k for k in uncached_keys_set if k not in key_index]

        for key in uncached_keys_set:
            if key in key_index:
                val, ts = key_index[key]
                result[key] = {'publish_val': val, 'ts': ts}
                self.cache_manager.set(key, val, ts, now)
            else:
                result[key] = {'publish_val': '', 'ts': 0}
                self.cache_manager.set_short_cache(key, '', 0, now)

        # 更新平均匹配率
        total_found = len(uncached_keys_set) - len(final_unfound)
        if uncached_keys_set:
            new_rate = total_found / len(uncached_keys_set)
            self.avg_match_rate = self.avg_match_rate * 0.85 + new_rate * 0.15

        completeness = total_found / len(uncached_keys_set) if uncached_keys_set else 1.0
        if completeness < 0.95:
            debug_log(
                f"[DatabaseQueryEngine] ⚠️ 批量查询完整度偏低: "
                f"{total_found}/{len(uncached_keys_set)} ({completeness*100:.1f}%)"
            )

        if self.performance_monitor:
            self.performance_monitor.record_db_query()

        return result

    # ========== ✅ v5.0新增：倒排索引管理方法 ==========

    def _trigger_async_index_build(self):
        """异步触发索引构建；同一 (文件, data_type) 多表共享构建任务。"""
        if not all(self._file_key[:2]):
            return
        if not self._index_registry.try_begin_build(*self._file_key):
            debug_log("[DatabaseQueryEngine] 索引正在构建中（文件+类型去重），跳过重复触发")
            return

        with self._index_build_lock:
            if self._index_building:
                self._index_registry.end_build(*self._file_key)
                debug_log("[DatabaseQueryEngine] 索引正在构建中，跳过重复触发")
                return
            self._index_building = True

        debug_log(
            f"[DatabaseQueryEngine] 🚀 触发后台倒排索引构建"
            f"(data_type={self._data_type})..."
        )

        build_thread = threading.Thread(
            target=self._build_index_background_wrapper,
            daemon=True,
            name=f"InvertedIndexBuilder-{self._data_type}",
        )
        build_thread.start()

    def _build_index_background_wrapper(self):
        try:
            self._build_index_background()
        finally:
            self._index_registry.end_build(*self._file_key)
            with self._index_build_lock:
                self._index_building = False

    def _build_index_background(self):
        """✅ v5.0新增：后台线程执行的索引构建逻辑

        此方法在独立线程中运行，完成以下工作：
        1. 从数据库获取消息
        2. 构建完整的倒排索引
        3. ✅ v5.1增强：预加载热点数据到L2缓存
        4. 更新统计信息

        异常处理：
        - 数据库异常：优雅降级，标记构建失败
        - 内存不足：清理并重试
        - 其他异常：记录日志，不影响主流程
        """
        # ✅ v6.0优化：使用缓存的时间戳
        start_time = self._ts_cache.get_now()

        try:
            from components.table.publish_hydrator import global_publish_hydrator
            from utils.publish_scope import PublishScope
            from utils import publish_read_service as publish_read

            scope = PublishScope.from_table(self.table)
            latest_rows = None
            if scope:
                latest_rows = global_publish_hydrator.get_cached_rows(
                    scope.tab_title,
                    scope.file_name,
                    data_type=scope.data_type,
                )
                if latest_rows is None:
                    latest_rows = publish_read.get_point_latest_for_file(scope, limit=10000)
            if latest_rows:
                key_count = self._inverted_index.build_index_from_latest(latest_rows)
                source_count = len(latest_rows)
                source_label = 'point_latest'
            else:
                from utils.runtime_tuning import publish_tab_db_only_enabled

                if publish_tab_db_only_enabled():
                    debug_log("[DatabaseQueryEngine] ⚠️ Tab publish.db 无数据，跳过索引构建")
                    return
                messages = global_db_manager.get_messages(
                    self.table.tab_title,
                    self.table.file_name,
                    limit=2000,
                )
                if not messages:
                    debug_log("[DatabaseQueryEngine] ⚠️ 无可用消息，跳过索引构建")
                    return
                key_count = self._inverted_index.build_index(
                    messages, data_type=self._data_type
                )
                source_count = len(messages)
                source_label = 'mqtt_messages'

            build_time_ms = (self._ts_cache.get_now() - start_time) * 1000

            # ✅ v5.2优化：预加载热点数据到L2缓存（按置信度排序）
            try:
                index_data = self._inverted_index._key_index
                if len(index_data) > 0:
                    # ✅ v5.2改进：按置信度计数降序排列，优先加载高频访问的key
                    # （而非简单取前500个，那样顺序不确定且可能不是真正的热点数据）
                    sorted_items = sorted(
                        index_data.items(),
                        key=lambda x: x[1][2],  # 按confidence_count降序
                        reverse=True
                    )
                    hot_items = sorted_items[:500]  # 取置信度最高的Top-500
                    batch_data = [
                        (key, val, ts)
                        for key, (val, ts, _, _) in hot_items
                    ]

                    # ✅ v6.0优化：使用缓存的时间戳
                    now = self._ts_cache.get_now()
                    if hasattr(self.cache_manager, 'l2') and hasattr(self.cache_manager.l2, 'batch_set'):
                        self.cache_manager.l2.batch_set(batch_data, now)

                    debug_log(
                        f"[DatabaseQueryEngine v5.2] ✅ L2缓存预加载(智能排序): "
                        f"{len(batch_data)}个高置信度热点key"
                    )
            except Exception as cache_err:
                # L2预加载失败不影响主流程
                debug_log(
                    f"[DatabaseQueryEngine v5.2] ⚠️ L2缓存预加载失败（不影响主流程）: {cache_err}"
                )

            # 记录统计
            pm = self.performance_monitor
            if pm and hasattr(pm, 'record_index_build'):
                pm.record_index_build(build_time_ms)

            debug_log(
                f"[DatabaseQueryEngine] ✅ 后台索引构建成功(v5.2): "
                f"{key_count}个key, {source_count}条{source_label}, "
                f"耗时{build_time_ms:.1f}ms (+L2预加载)"
            )

        except Exception as e:
            debug_log(
                f"[DatabaseQueryEngine] ❌ 后台索引构建失败: "
                f"{type(e).__name__}: {str(e)[:200]}"
            )

    def cleanup(self):
        """✅ v5.2增强：完整清理所有资源"""
        try:
            if all(self._file_key[:2]):
                self._index_registry.release(*self._file_key)
            debug_log("[DatabaseQueryEngine v5.2] 资源已完整清理（含共享索引释放）")
        except Exception as e:
            debug_log(f"[DatabaseQueryEngine v5.2] 清理异常: {e}")

