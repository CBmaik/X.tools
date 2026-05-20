from utils.logger import global_logger


class SearchEngine:
    """搜索引擎 - 纯函数式搜索算法实现

    职责：
    - 执行搜索算法（无状态，可独立测试）
    - 支持多种匹配策略
    - 返回过滤结果（原始索引列表）

    设计原则：
    - 纯函数：所有方法都是静态方法，不依赖实例状态
    - 可测试：独立于 UI 和数据管理，便于单元测试
    - 可扩展：支持自定义匹配字段和策略

    使用示例:
        >>> indices = SearchEngine.search(points_data, "温度")
        >>> print(f"找到 {len(indices)} 条匹配记录")
    """

    DEFAULT_MATCH_FIELDS = ['_name', 'key']

    @staticmethod
    def _validate_inputs(points_data, keyword, match_fields):
        """统一输入验证（提取公共逻辑）

        Args:
            points_data: 完整的测点数据列表
            keyword: 搜索关键词
            match_fields: 要匹配的字段列表

        Returns:
            tuple: (processed_keyword, validated_match_fields) 或 (None, None) 表示无效输入
        """
        if not keyword or not keyword.strip():
            global_logger.debug("[SearchEngine] 空关键词，返回空结果")
            return None, None

        if not points_data:
            global_logger.debug("[SearchEngine] 数据为空，返回空结果")
            return None, None

        if match_fields is None:
            match_fields = SearchEngine.DEFAULT_MATCH_FIELDS

        return keyword, match_fields

    @staticmethod
    def search(points_data, keyword, match_fields=None, case_sensitive=False):
        """执行搜索

        根据关键词在测点数据中进行模糊匹配，返回匹配的原始索引列表。

        Args:
            points_data: 完整的测点数据列表 [dict, dict, ...]
            keyword: 搜索关键词（字符串）
            match_fields: 要匹配的字段列表（默认：['_name', 'key']）
            case_sensitive: 是否区分大小写（默认：False，不区分）

        Returns:
            list[int]: 匹配的原始索引列表（按数据顺序排列）

        边界情况处理：
        - 空关键词 → 返回空列表
        - 空 data → 返回空列表
        - 字段不存在 → 跳过该字段，继续匹配其他字段
        - 数据异常 → 记录错误并跳过该条数据
        """
        keyword, match_fields = SearchEngine._validate_inputs(points_data, keyword, match_fields)
        if keyword is None:
            return []

        search_keyword = keyword if case_sensitive else keyword.lower().strip()
        matched_indices = []

        data_length = len(points_data)
        global_logger.debug(
            f"[SearchEngine] 开始搜索: keyword={repr(search_keyword)}, "
            f"数据总量={data_length}, 匹配字段={match_fields}"
        )

        for idx, point in enumerate(points_data):
            try:
                if SearchEngine._matches(point, search_keyword, match_fields, case_sensitive):
                    matched_indices.append(idx)
            except Exception as e:
                global_logger.error(
                    f"[SearchEngine] 遍历第{idx}条数据时发生异常: {e}, 数据: {repr(point)}"
                )

        global_logger.debug(
            f"[SearchEngine] 搜索完成: 匹配数量={len(matched_indices)}, "
            f"匹配索引={matched_indices}"
        )

        return matched_indices

    @staticmethod
    def _matches(point, keyword, fields, case_sensitive):
        """判断单个数据点是否匹配

        Args:
            point: 单个测点数据字典
            keyword: 搜索关键词（已预处理）
            fields: 要检查的字段列表
            case_sensitive: 是否区分大小写

        Returns:
            bool: 是否匹配
        """
        for field in fields:
            try:
                value = str(point.get(field, ''))
                if not case_sensitive:
                    value = value.lower()

                if keyword in value:
                    return True
            except Exception:
                continue

        return False

    @staticmethod
    def search_exact(points_data, keyword, match_fields=None, case_sensitive=False):
        """精确匹配搜索

        与 search() 不同，此方法要求字段值完全等于关键词（而非包含）。

        Args:
            points_data: 完整的测点数据列表
            keyword: 搜索关键词
            match_fields: 要匹配的字段列表
            case_sensitive: 是否区分大小写

        Returns:
            list[int]: 匹配的原始索引列表
        """
        keyword, match_fields = SearchEngine._validate_inputs(points_data, keyword, match_fields)
        if keyword is None:
            return []

        search_keyword = keyword if case_sensitive else keyword.lower().strip()
        matched_indices = []

        for idx, point in enumerate(points_data):
            try:
                for field in match_fields:
                    value = str(point.get(field, ''))
                    if not case_sensitive:
                        value = value.lower()

                    if value == search_keyword:
                        matched_indices.append(idx)
                        break
            except Exception as e:
                global_logger.error(
                    f"[SearchEngine] 精确匹配第{idx}条数据异常: {e}"
                )

        return matched_indices

    @staticmethod
    def search_with_callback(points_data, keyword, match_func, match_fields=None):
        """使用自定义匹配函数进行搜索

        支持高级匹配逻辑，如正则表达式、多条件组合等。

        Args:
            points_data: 完整的测点数据列表
            keyword: 搜索关键词
            match_func: 自定义匹配函数 (str, dict) -> bool
            match_fields: 要传递给匹配函数的字段列表

        Returns:
            list[int]: 匹配的原始索引列表
        """
        if not keyword or not callable(match_func):
            return []

        if not points_data:
            return []

        matched_indices = []

        for idx, point in enumerate(points_data):
            try:
                if match_func(keyword, point):
                    matched_indices.append(idx)
            except Exception as e:
                global_logger.error(
                    f"[SearchEngine] 自定义匹配第{idx}条数据异常: {e}"
                )

        return matched_indices
