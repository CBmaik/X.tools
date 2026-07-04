"""数据合并与校验管理器

负责实时推送数据和数据库数据的合并，
以及数据一致性校验和时间戳异常告警。
"""
import time
from utils.logger import global_logger, debug_log


class DataMergeManager:
    """实时数据与数据库数据合并管理器

    职责：
    1. 合并实时推送数据和数据库查询数据
    2. 数据一致性校验
    3. 时间戳异常检测、告警（带去重和节流）与自动校正为当前时间
    4. 时间戳格式化
    """

    def __init__(self, table_ref):
        """
        Args:
            table_ref: 表格对象引用（用于访问data_fetcher）
        """
        self.table = table_ref

        # 时间戳异常告警去重与节流机制（防止刷屏）
        self._timestamp_warning_cache = set()
        self._last_timestamp_warning_time = 0
        self._TIMESTAMP_WARNING_THROTTLE_MS = 60000  # 告警节流间隔：60秒
        self._TIMESTAMP_WARNING_CACHE_MAX = 100  # 缓存最大容量

    def merge(self, key, realtime_data):
        """合并实时推送数据和数据库查询数据

        解决数据分批场景下的不一致问题：
        - 实时推送的 val/unit/_name 是最新的（及时性优先）
        - 数据库查询的 publish_val/ts 可能来自不同批次（完整性优先）
        - 合并后保证数据的一致性和完整性

        策略：
        1. 以实时推送数据为基础（包含最新的值变化）
        2. 如果实时数据中缺少 publish_val，从数据库补充
        3. 如果两者都有，选择时间戳更新的版本

        Args:
            key: 测点标识符
            realtime_data: 实时推送的数据字典

        Returns:
            dict: 合并后的完整数据字典
        """
        try:
            if not realtime_data or not isinstance(realtime_data, dict):
                return realtime_data or {}

            merged = dict(realtime_data)

            # 检查是否需要从数据库补充发布值
            has_publish_val = 'publish_val' in merged and merged['publish_val']
            has_ts = 'ts' in merged and merged['ts']

            if has_publish_val and has_ts:
                return merged

            if not has_publish_val or not has_ts:
                try:
                    # 仅查缓存，避免在 GUI 实时热路径上同步查 DB（get_messages + json.loads）。
                    # 缓存未命中则异步预热，下一次同 key 的合并即可命中缓存。
                    fetcher = self.table.data_fetcher
                    db_data = fetcher.get_cached_latest_point_data(key)
                    if db_data:
                        # 补充缺失的发布值或时间戳
                        if not has_publish_val and db_data.get('publish_val'):
                            merged['publish_val'] = db_data['publish_val']
                            debug_log(
                                f"[DataMergeManager] 从缓存补充发布值: "
                                f"key={key}, publish_val={str(db_data['publish_val'])[:20]}..."
                            )

                        if not has_ts and db_data.get('ts'):
                            merged['ts'] = db_data['ts']
                    else:
                        # 缓存未命中：后台异步预热，不阻塞当前实时合并
                        fetcher.schedule_async_backfill([key])

                except Exception as e:
                    debug_log(f"合并数据时查询缓存失败: key={key}, 错误: {e}")

            return merged

        except Exception as e:
            debug_log(f"合并实时和数据库数据失败: key={key}, 错误: {e}")
            return realtime_data or {}

    def validate(self, data):
        """数据一致性校验

        Args:
            data: 待校验的数据字典

        Returns:
            bool: True 校验通过，False 校验失败
        """
        if not data or not isinstance(data, dict):
            return False

        if 'key' not in data and 'publish_val' not in data and 'ts' not in data:
            return False

        # 时间戳合理性检查（带去重和节流机制）
        if 'ts' in data and data['ts']:
            try:
                ts = int(data['ts'])
                now = int(time.time() * 1000)
                time_diff = abs(ts - now)

                if time_diff > 86400000:  # 超过1天
                    # 先按原始 ts 节流告警，再写入当前时间戳供后续合并与展示
                    self._handle_timestamp_warning(ts, now, time_diff)
                    data['ts'] = now
            except (ValueError, TypeError):
                pass

        return True

    def format_timestamp(self, timestamp):
        """将时间戳转换为年月日时分秒格式"""
        if not timestamp or timestamp == 0:
            return ''
        try:
            # 处理毫秒时间戳
            if timestamp > 10**12:
                timestamp = timestamp / 1000
            import datetime
            dt = datetime.datetime.fromtimestamp(timestamp)
            return dt.strftime('%m-%d %H:%M:%S')
        except Exception:
            return ''

    def _handle_timestamp_warning(self, ts, now, time_diff):
        """处理时间戳异常告警（带去重和节流）

        Args:
            ts: 数据时间戳
            now: 当前时间戳
            time_diff: 时间差（毫秒）
        """
        # 生成时间戳模式（取整到小时，避免毫秒级差异导致重复告警）
        ts_pattern = int(ts / 3600000)  # 按小时取整

        # 检查是否在缓存中（去重）
        if ts_pattern in self._timestamp_warning_cache:
            return

        # 检查节流（限制告警频率）
        current_time = int(time.time() * 1000)
        if current_time - self._last_timestamp_warning_time < self._TIMESTAMP_WARNING_THROTTLE_MS:
            return

        # 清理过期缓存（防止内存泄漏）
        if len(self._timestamp_warning_cache) >= self._TIMESTAMP_WARNING_CACHE_MAX:
            self._timestamp_warning_cache.clear()

        # 记录本次告警
        self._timestamp_warning_cache.add(ts_pattern)
        self._last_timestamp_warning_time = current_time

        # 计算可读的时间差
        hours_diff = time_diff / 3600000
        days_diff = hours_diff / 24

        if days_diff >= 1:
            time_str = f"{days_diff:.1f}天"
        else:
            time_str = f"{hours_diff:.1f}小时"

        global_logger.warning(
            f"时间戳异常: 数据时间戳与当前时间相差{time_str} "
            f"(ts={ts}, 当前={now})，"
            f"可能原因：设备离线后重新上线或时钟不同步；"
            f"已将该条数据的 ts 校正为当前时间"
        )

    def cleanup(self):
        """清理资源"""
        self._timestamp_warning_cache.clear()
