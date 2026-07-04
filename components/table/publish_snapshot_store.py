"""发布值/时间快照存储 — 按测点 key 索引的单一数据源。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


def _norm_ts(ts) -> int:
    try:
        v = int(ts or 0)
    except (TypeError, ValueError):
        return 0
    return v


def _norm_ts_compare(ts) -> float:
    v = float(_norm_ts(ts))
    if v > 10**12:
        v = v / 1000.0
    return v


def _parse_publish_val(data: dict) -> str:
    """与 tab_publish_store 物化写入一致：保留数值 0，仅 None 视为空。"""
    raw = data.get("publish_val", data.get("val", ""))
    return "" if raw is None else str(raw)


@dataclass(frozen=True)
class PublishSnapshot:
    publish_val: str
    ts: int


class PublishSnapshotStore:
    """按 point key 保存最新发布快照；ts 单调合并。"""

    def __init__(self) -> None:
        self._snapshots: Dict[str, PublishSnapshot] = {}

    def clear(self) -> None:
        self._snapshots.clear()

    def get(self, key: str) -> Optional[PublishSnapshot]:
        if not key:
            return None
        return self._snapshots.get(str(key))

    @staticmethod
    def _is_newer(new: PublishSnapshot, old: PublishSnapshot) -> bool:
        tn = _norm_ts_compare(new.ts)
        to = _norm_ts_compare(old.ts)
        if tn > to:
            return True
        if to > tn:
            return False
        return new.publish_val != old.publish_val

    @staticmethod
    def _merged_snap(new_snap: PublishSnapshot, old: PublishSnapshot) -> PublishSnapshot:
        """接受较新快照；空 publish_val 不覆盖已有非空值。"""
        val = new_snap.publish_val
        if not val.strip() and old.publish_val.strip():
            val = old.publish_val
        return PublishSnapshot(publish_val=val, ts=new_snap.ts)

    def _apply_one(self, lk: str, data: dict) -> bool:
        val = _parse_publish_val(data)
        ts = _norm_ts(data.get("ts", 0))
        new_snap = PublishSnapshot(publish_val=val, ts=ts)
        old = self._snapshots.get(lk)
        if old is None:
            self._snapshots[lk] = new_snap
            return True
        if self._is_newer(new_snap, old):
            self._snapshots[lk] = self._merged_snap(new_snap, old)
            return True
        return False

    def apply_batch(self, updates: Dict[str, dict]) -> List[str]:
        """写入批量快照，返回实际变更的 key 列表。"""
        changed: List[str] = []
        if not updates:
            return changed
        for key, data in updates.items():
            if not key or not isinstance(data, dict):
                continue
            if self._apply_one(str(key), data):
                changed.append(str(key))
        return changed

    def apply_batch_fill_missing(self, updates: Dict[str, dict]) -> List[str]:
        """首开灌库：仅写入 store 中尚不存在的 key（不覆盖 live notify 热路径）。"""
        changed: List[str] = []
        if not updates:
            return changed
        for key, data in updates.items():
            if not key or not isinstance(data, dict):
                continue
            lk = str(key)
            if lk in self._snapshots:
                continue
            if self._apply_one(lk, data):
                changed.append(lk)
        return changed

    def size(self) -> int:
        return len(self._snapshots)

