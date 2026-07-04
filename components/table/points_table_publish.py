"""测点表发布列：取值、预取、快照合并与单元格刷新。"""

from __future__ import annotations


class PointsTablePublishMixin:
    """发布值/时间列逻辑（由 PointsTableCore 混入）。"""

    PUBLISH_PREFETCH_CHUNK = 200

    def _publish_col_index(self) -> int:
        if self.is_event_data:
            return 7
        if self.is_service_data:
            return 6
        return 5

    def get_point_for_display_row(self, display_row):
        if display_row < 0:
            return None
        if hasattr(self, "utils") and self.utils:
            data_idx = self.utils._get_safe_data_index(display_row)
            if 0 <= data_idx < len(self.points_data):
                return self.points_data[data_idx]
            return None
        if display_row < len(self.points_data):
            return self.points_data[display_row]
        return None

    def extract_publish_key_from_point(self, point):
        if not isinstance(point, dict):
            return ""
        if self.is_event_data:
            out_params = point.get("outParams", [])
            if isinstance(out_params, list):
                for param in out_params:
                    if isinstance(param, dict) and param.get("key"):
                        return str(param["key"])
            return str(point.get("key", "") or "")
        if self.is_service_data:
            return str(point.get("identifier") or point.get("key", "") or "")
        return str(point.get("key", "") or point.get("identifier", "") or "")

    def collect_publish_keys_for_rows(self, top_row, bottom_row):
        if top_row > bottom_row:
            return []
        keys, seen = [], set()
        for row in range(top_row, bottom_row + 1):
            point = self.get_point_for_display_row(row)
            if not point:
                continue
            key = self.extract_publish_key_from_point(point)
            if key and key not in seen:
                seen.add(key)
                keys.append(key)
        return keys

    def batch_prefetch_publish_data(self, keys):
        if not keys or not getattr(self, "data_fetcher", None):
            return {}
        fetcher = self.data_fetcher
        merged = {}
        for i in range(0, len(keys), self.PUBLISH_PREFETCH_CHUNK):
            batch = keys[i : i + self.PUBLISH_PREFETCH_CHUNK]
            try:
                part = fetcher.fetch_publish_batch_direct(batch)
                if part:
                    merged.update(part)
            except Exception:
                pass
        return merged

    def _publish_row_matches_lookup_key(self, row_point, lookup_key):
        if not lookup_key or not isinstance(row_point, dict):
            return False
        lk = str(lookup_key)
        if self.is_event_data:
            op = row_point.get("outParams") or [{}]
            row_k = (op[0].get("key", "") if op else "") or row_point.get("key", "")
            return str(row_k) == lk
        if self.is_service_data:
            rk = row_point.get("key", "") or row_point.get("identifier", "")
            return str(rk) == lk
        rk = row_point.get("key", "") or row_point.get("identifier", "")
        return str(rk) == lk

    @staticmethod
    def _snapshot_nonempty_publish(snapshot):
        if not snapshot:
            return False
        pv = snapshot.get("publish_val")
        return bool(str(pv).strip() if pv is not None else "")

    def _normalize_publish_ts_for_compare(self, ts):
        try:
            v = float(ts or 0)
        except (TypeError, ValueError):
            return 0.0
        if v > 10**12:
            v = v / 1000.0
        return v

    def _rebuild_publish_key_row_index(self) -> None:
        index = getattr(self, "publish_key_row_index", None)
        if index is not None:
            index.rebuild(self)
