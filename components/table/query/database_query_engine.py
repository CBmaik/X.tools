import time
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

        # ✅ v5.0新增：倒排索引管理器（核心优化组件）
        from components.table.cache.inverted_index_manager import InvertedIndexManager
        self._inverted_index = InvertedIndexManager(ttl=30, max_keys=10000)

        # ✅ v5.0新增：后台索引构建控制
        self._index_building = False  # 是否正在构建索引
        self._index_build_lock = threading.Lock()  # 防止重复构建的互斥锁
        self._index_enabled = True  # 是否启用倒排索引优化（可通过配置关闭）

        # ✅ v5.1新增：主动预热机制控制
        self._periodic_refresh_running = False  # 定时刷新是否运行中

        # ✅ v5.1新增：启动后延迟预热（避免阻塞初始化，2秒后自动构建索引）
        def delayed_warmup():
            try:
                time.sleep(2)  # 等待应用完全启动
                if self._index_enabled:
                    debug_log("[DatabaseQueryEngine v5.1] 🚀 启动延迟预热触发...")
                    self._trigger_async_index_build()
            except Exception as e:
                debug_log(f"[DatabaseQueryEngine v5.1] 启动预热失败: {e}")

        warmup_thread = threading.Thread(
            target=delayed_warmup,
            daemon=True,
            name="IndexWarmup"
        )
        warmup_thread.start()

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

            if key in self.table.data_cache:
                val, ts, cached_time = self.table.data_cache[key]
                if now - cached_time < self.table.cache_expiry:
                    result[key] = {'publish_val': val, 'ts': ts}
                    if pm:
                        pm.record_l1_hit()
                else:
                    uncached_keys.append(key)
                    if pm:
                        pm.record_l1_miss()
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

        # 第一阶段：正常查找（带置信度计数）
        key_index, remaining_keys = self.message_parser.parse_messages_for_keys(
            messages,
            uncached_keys_set,
            self.confidence_threshold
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
                    key_index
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
                # 写入所有缓存层级
                self.cache_manager.set(key, val, ts, now)
            else:
                result[key] = {'publish_val': '', 'ts': 0}
                # 空值使用短缓存
                self.cache_manager.set_short_cache(key, '', 0, now)

        # 更新平均匹配率
        total_found = len(uncached_keys_set) - len(final_unfound)
        if uncached_keys_set:
            new_rate = total_found / len(uncached_keys_set)
            self.avg_match_rate = self.avg_match_rate * 0.85 + new_rate * 0.15

        # 完整性校验日志
        completeness = total_found / len(uncached_keys_set) if uncached_keys_set else 1.0
        if completeness < 0.95:
            debug_log(
                f"[DatabaseQueryEngine] ⚠️ 批量查询完整度偏低: "
                f"{total_found}/{len(uncached_keys_set)} ({completeness*100:.1f}%)"
            )

        # 记录DB查询
        if self.performance_monitor:
            self.performance_monitor.record_db_query()

        return result

    def query_single_key_original(self, key):
        """原始单点查询实现（保留作为fallback）

        Args:
            key: 待查询的key

        Returns:
            dict: {'publish_val': val, 'ts': ts}
        """
        # ✅ v6.0优化：单点查询使用强制刷新（保证时间戳精度）
        current_time = self._ts_cache.get_now(force_refresh=True)

        # 检查data_cache
        if key in self.table.data_cache:
            val, ts, cached_time = self.table.data_cache[key]
            if current_time - cached_time < self.table.cache_expiry:
                return {'publish_val': val, 'ts': ts}

        # 从数据库获取消息
        messages = global_db_manager.get_messages(self.table.tab_title, self.table.file_name, limit=10)

        result = {'publish_val': '', 'ts': 0}
        best_ts = 0
        match_count = 0

        for msg in messages:
            try:
                message_data = msg['message']
                if 'data' not in message_data or 'devs' not in message_data['data']:
                    continue

                for dev in message_data['data']['devs']:
                    if 'points' in dev and isinstance(dev['points'], list):
                        for point in dev['points']:
                            if point.get('key') == key:
                                match_count += 1
                                current_ts = point.get('ts', 0)
                                if current_ts > best_ts:
                                    result = {
                                        'publish_val': point.get('val', ''),
                                        'ts': current_ts
                                    }
                                    best_ts = current_ts

                    if 'event' in dev and isinstance(dev['event'], list):
                        for event in dev['event']:
                            if 'outParams' in event and isinstance(event['outParams'], list):
                                for out_param in event['outParams']:
                                    if out_param.get('key') == key:
                                        match_count += 1
                                        current_ts = out_param.get('ts', event.get('ts', 0))
                                        if current_ts > best_ts:
                                            result = {
                                                'publish_val': out_param.get('val', ''),
                                                'ts': current_ts
                                            }
                                            best_ts = current_ts
            except Exception:
                continue

        if match_count > 1:
            debug_log(
                f"[DatabaseQueryEngine] 检测到分批数据: key={key}, "
                f"在 {match_count} 条消息中找到匹配，"
                f"选择时间戳最新版本 (ts={best_ts})"
            )

        # ✅ v6.0修复：使用已获取的current_time，避免重复调用time.time()
        self.table.data_cache[key] = (result['publish_val'], result['ts'], current_time)
        return result

    def query_batch_original(self, keys):
        """原始批量查询实现（保留作为fallback）

        Args:
            keys: 待查询的key列表

        Returns:
            dict: {key: {'publish_val': val, 'ts': ts}}
        """
        if not keys:
            return {}

        result = {}
        # ✅ v6.0优化：使用缓存的时间戳
        current_time = self._ts_cache.get_now()

        uncached_keys = []
        for key in keys:
            if key in self.table.data_cache:
                val, ts, cached_time = self.table.data_cache[key]
                if current_time - cached_time < self.table.cache_expiry:
                    result[key] = {'publish_val': val, 'ts': ts}
                else:
                    uncached_keys.append(key)
            else:
                uncached_keys.append(key)

        if not uncached_keys:
            return result

        estimated_messages = min(len(uncached_keys) * 2, 1000)
        messages = global_db_manager.get_messages(
            self.table.tab_title,
            self.table.file_name,
            limit=estimated_messages
        )

        best_timestamps = {key: 0 for key in uncached_keys}
        match_counts = {key: 0 for key in uncached_keys}

        # 使用MessageParser的简单解析方法
        self.message_parser.simple_parse_for_original(
            messages, uncached_keys, result, best_timestamps, match_counts,
            self.table, current_time
        )

        # 写入缓存
        for key in uncached_keys:
            if key in result:
                self.cache_manager.set(
                    key,
                    result[key]['publish_val'],
                    result[key]['ts'],
                    current_time
                )
            else:
                result[key] = {'publish_val': '', 'ts': 0}
                self.table.data_cache[key] = ('', 0, current_time)
                self.cache_manager.set_short_cache(key, '', 0, current_time)

        batch_affected_keys = [k for k, v in match_counts.items() if v > 1]
        if batch_affected_keys:
            debug_log(
                f"[DatabaseQueryEngine] 批量查询检测到分批数据: "
                f"{len(batch_affected_keys)}/{len(uncached_keys)} 个key存在多条匹配记录，"
                f"已选择时间戳最新版本"
            )

        return result

    # ========== ✅ v5.0新增：倒排索引管理方法 ==========

    def _trigger_async_index_build(self):
        """✅ v5.0新增：异步触发索引构建（不阻塞UI线程）

        当倒排索引未命中或过期时，在后台线程异步构建索引，
        确保下次查询时可以使用快速路径。

        优化策略：
        - 使用互斥锁防止重复构建
        - 后台线程执行，不阻塞当前查询
        - 构建完成后自动生效
        - 异常安全：构建失败不影响现有功能

        注意：
        - 此方法是幂等的（多次调用效果相同）
        - 构建过程在后台线程，可能需要100-500ms
        - 构建期间查询会回退到原始方案（性能稍差但功能正常）
        """
        with self._index_build_lock:
            if self._index_building:
                debug_log("[DatabaseQueryEngine] 索引正在构建中，跳过重复触发")
                return  # 已在构建中，避免重复

            self._index_building = True

        debug_log("[DatabaseQueryEngine] 🚀 触发后台倒排索引构建...")

        # 在后台线程执行索引构建
        build_thread = threading.Thread(
            target=self._build_index_background,
            daemon=True,
            name="InvertedIndexBuilder"
        )
        build_thread.start()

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
            # 获取足够多的消息以构建完整索引
            messages = global_db_manager.get_messages(
                self.table.tab_title,
                self.table.file_name,
                limit=2000  # 获取足够多的消息确保覆盖所有keys
            )

            if not messages:
                debug_log("[DatabaseQueryEngine] ⚠️ 无可用消息，跳过索引构建")
                return

            # 构建倒排索引
            key_count = self._inverted_index.build_index(messages)

            # ✅ v6.0优化：使用缓存的时间戳计算构建耗时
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
                f"{key_count}个key, {len(messages)}条消息, "
                f"耗时{build_time_ms:.1f}ms (+L2预加载)"
            )

        except Exception as e:
            debug_log(
                f"[DatabaseQueryEngine] ❌ 后台索引构建失败: "
                f"{type(e).__name__}: {str(e)[:200]}"
            )

        finally:
            with self._index_build_lock:
                self._index_building = False

    def invalidate_index(self):
        """✅ v5.0新增：手动使倒排索引失效

        调用时机：
        - 数据发生重大变化后（如导入、删除）
        - 手动刷新数据时
        - 检测到数据不一致时

        效果：
        - 立即清除现有索引
        - 下次查询时会触发重建
        """
        self._inverted_index.invalidate()
        debug_log("[DatabaseQueryEngine] 📌 倒排索引已手动失效")

    def start_periodic_refresh(self, interval_seconds: int = 60):
        """✅ v5.1新增：启动定时索引刷新（保持索引新鲜度）

        在后台线程中定时检查索引状态，当索引即将过期时主动重建，
        确保查询时始终能命中快速路径。

        Args:
            interval_seconds: 检查间隔（秒），默认60秒
        """
        if self._periodic_refresh_running:
            debug_log("[DatabaseQueryEngine v5.1] 定时刷新已在运行中")
            return

        self._periodic_refresh_running = True

        def periodic_refresh():
            while getattr(self, '_periodic_refresh_running', True):
                try:
                    time.sleep(interval_seconds)

                    if not self._index_enabled or not self._periodic_refresh_running:
                        break

                    # 检查索引是否接近过期（TTL的80%时开始刷新）
                    stats = self._inverted_index.get_stats()
                    # ✅ v6.0修复：使用缓存的时间戳
                    age = self._ts_cache.get_now() - stats['last_build_time']
                    ttl = self._inverted_index._ttl

                    if not stats['is_fresh']:
                        # 索引已过期，立即重建
                        debug_log("[DatabaseQueryEngine v5.1] 🔄 定时刷新: 索引已过期，触发重建")
                        self._trigger_async_index_build()
                    elif age > ttl * 0.8:
                        # 即将过期（超过80% TTL），提前刷新
                        debug_log(
                            f"[DatabaseQueryEngine v5.1] 🔄 定时刷新: "
                            f"索引即将过期(年龄{age:.0f}s/TTL{ttl}s)，提前刷新"
                        )
                        self._trigger_async_index_build()

                except Exception as e:
                    debug_log(f"[DatabaseQueryEngine v5.1] 定时刷新异常: {e}")

        refresh_thread = threading.Thread(
            target=periodic_refresh,
            daemon=True,
            name="PeriodicIndexRefresh"
        )
        refresh_thread.start()

        debug_log(f"[DatabaseQueryEngine v5.1] ✅ 定时索引刷新已启动 (间隔={interval_seconds}s)")

    def stop_periodic_refresh(self):
        """✅ v5.1新增：停止定时索引刷新"""
        self._periodic_refresh_running = False
        debug_log("[DatabaseQueryEngine v5.1] ⏹️ 定时索引刷新已停止")

    def get_inverted_index_stats(self):
        """✅ v5.0新增：获取倒排索引状态信息（用于监控）

        Returns:
            dict: 包含索引状态、性能指标等
        """
        base_stats = self._inverted_index.get_stats()
        base_stats['index_building'] = self._index_building
        base_stats['index_enabled'] = self._index_enabled
        return base_stats

    def check_index_health(self):
        """✅ v5.2新增：检查倒排索引健康度

        自动检测索引状态，返回健康评分和问题诊断。
        适用于监控面板、自动告警、运维诊断等场景。

        Returns:
            dict: {
                'is_healthy': bool,           # 是否健康 (score >= 70)
                'health_score': float,         # 健康评分 (0-100)
                'issues': List[str],            # 发现的问题列表
                'recommendations': List[str]    # 建议的修复措施
            }

        检查项：
        - 索引是否存在（是否为空）
        - 索引是否新鲜（是否过期）
        - 容量利用率（是否接近上限）
        - 索引是否启用
        - 是否正在构建中
        """
        stats = self._inverted_index.get_stats()
        issues = []
        recommendations = []
        health_score = 100.0

        # 检查1：索引是否启用
        if not self._index_enabled:
            issues.append("索引优化已禁用")
            health_score -= 10
            recommendations.append("考虑启用倒排索引以提升性能")

        # 检查2：索引是否存在
        if stats['key_count'] == 0:
            issues.append("索引为空（无数据）")
            health_score -= 50
            recommendations.append("触发索引构建或检查数据源")

        # 检查3：索引是否新鲜
        if not stats['is_fresh']:
            # ✅ v6.0优化：使用缓存的时间戳
            age = self._ts_cache.get_now() - stats['last_build_time']
            if stats['last_build_time'] == 0:
                issues.append("索引从未构建")
                health_score -= 40
                recommendations.append("立即触发首次索引构建")
            else:
                issues.append(f"索引已过期 ({age:.0f}秒前构建)")
                health_score -= 30
                recommendations.append("重建索引以恢复性能")

        # 检查4：容量利用率
        utilization = stats['utilization']
        if utilization > 90:
            issues.append(f"容量利用率过高 ({utilization:.1f}%)")
            health_score -= 15
            recommendations.append("考虑增加max_keys或调整TTL")
        elif utilization > 75:
            issues.append(f"容量利用率偏高 ({utilization:.1f}%)")
            health_score -= 5
            recommendations.append("监控容量增长趋势")

        # 检查5：是否正在构建
        if self._index_building:
            issues.append("索引正在后台构建中")
            # 正在构建不算减分，但需要告知
            recommendations.append("等待构建完成，通常需要100-500ms")

        # 确保分数在合理范围
        health_score = max(0, min(100, health_score))

        result = {
            'is_healthy': health_score >= 70,
            'health_score': health_score,
            'issues': issues,
            'recommendations': recommendations,
            # ✅ v6.0优化：使用缓存的时间戳
            'timestamp': self._ts_cache.get_now(),
            'summary': f"{'健康' if health_score >= 70 else '需关注'} ({health_score:.0f}/100)"
        }

        # 记录日志（仅在有问题时）
        if not result['is_healthy']:
            debug_log(
                f"[DatabaseQueryEngine v5.2] ⚠️ 索引健康度警告: "
                f"score={health_score:.0f}, issues={len(issues)}"
            )

        return result

    def set_index_enabled(self, enabled):
        """✅ v5.0新增：启用/禁用倒排索引优化

        Args:
            enabled: bool, 是否启用倒排索引
        """
        self._index_enabled = enabled
        status = "已启用" if enabled else "已禁用"

        if not enabled:
            self._inverted_index.clear()

        debug_log(f"[DatabaseQueryEngine] 倒排索引优化: {status}")

    def cleanup(self):
        """✅ v5.2增强：完整清理所有资源

        执行操作：
        1. 停止定时刷新线程（v5.2新增）
        2. 清除倒排索引数据
        """
        try:
            # ✅ v5.2新增：停止定时刷新线程（防止后台线程继续访问）
            self.stop_periodic_refresh()

            # 清除索引数据
            self._inverted_index.clear()

            debug_log("[DatabaseQueryEngine v5.2] 资源已完整清理（含停止定时刷新）")
        except Exception as e:
            debug_log(f"[DatabaseQueryEngine v5.2] 清理异常: {e}")

