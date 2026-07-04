"""publish_key -> display_row 反向索引，避免发布列刷新 O(显示行×keys) 全表扫描。"""

from __future__ import annotations


class PublishKeyRowIndex:
    """随表格 load/filter 增量维护 publish_key 到显示行号的映射。"""

    __slots__ = ("_key_to_row", "_table")

    def __init__(self) -> None:
        self._key_to_row: dict[str, int] = {}
        self._table = None

    def attach(self, table) -> None:
        self._table = table

    def rebuild(self, table=None) -> None:
        table = table or self._table
        if table is None:
            self._key_to_row = {}
            return

        mapping: dict[str, int] = {}
        display_rows = getattr(table, "get_display_row_count", lambda: 0)()
        extract = getattr(table, "extract_publish_key_from_point", None)
        get_point = getattr(table, "get_point_for_display_row", None)
        if not extract or not get_point:
            self._key_to_row = mapping
            return

        for row in range(display_rows):
            point = get_point(row)
            if not point:
                continue
            pk = extract(point)
            if pk:
                mapping[str(pk)] = row
        self._key_to_row = mapping

    def lookup_rows(self, keys) -> dict[int, str]:
        """O(len(keys)) 查找，返回 {display_row: publish_key}。"""
        if not keys:
            return {}
        row_map: dict[int, str] = {}
        for key in keys:
            sk = str(key)
            if not sk:
                continue
            row = self._key_to_row.get(sk)
            if row is not None:
                row_map[row] = sk
        return row_map

    def on_filter_changed(self) -> None:
        self.rebuild()

    def clear(self) -> None:
        self._key_to_row = {}
        self._table = None
