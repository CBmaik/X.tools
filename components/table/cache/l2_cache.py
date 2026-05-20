import time
from collections import OrderedDict


class L2Cache:
    """In-memory frontend preview cache."""

    def __init__(self, ttl=30, max_size=50000, table=None):
        self._ttl = ttl
        self._max_size = max_size
        self._cache = OrderedDict()

    def get(self, cache_key, now=None):
        now = time.time() if now is None else now
        item = self._cache.get(cache_key)
        if not item:
            return None
        value, ts, updated_at = item
        if now - updated_at > self._ttl:
            self._cache.pop(cache_key, None)
            return None
        self._cache.move_to_end(cache_key)
        return {"publish_val": value, "ts": ts}

    def set(self, cache_key, val, ts, now=None):
        now = time.time() if now is None else now
        self._cache[cache_key] = (val, ts, now)
        self._cache.move_to_end(cache_key)
        while len(self._cache) > self._max_size:
            self._cache.popitem(last=False)

    def batch_set(self, batch_data, now=None):
        for cache_key, val, ts in batch_data or []:
            self.set(cache_key, val, ts, now)

    def clear(self):
        self._cache.clear()

