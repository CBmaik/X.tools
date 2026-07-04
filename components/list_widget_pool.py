"""虚拟列表 Widget 对象池：滚动出屏时回收而非 deleteLater。"""


class ListWidgetPool:
    """固定容量 FIFO 池，超出容量时仍 deleteLater。"""

    def __init__(self, max_size=32, *, can_pool=None):
        self._max_size = max(1, int(max_size))
        self._available = []
        self._can_pool = can_pool or (lambda _w: True)
        self.stats = {
            "reuse": 0,
            "new": 0,
            "release": 0,
            "discard": 0,
        }

    def acquire(self, factory):
        """取池内 widget 或 factory() 新建。返回 (widget, reused)。"""
        while self._available:
            widget = self._available.pop()
            if self._can_pool(widget):
                self.stats["reuse"] += 1
                return widget, True
            try:
                widget.deleteLater()
            except RuntimeError:
                pass
            self.stats["discard"] += 1

        self.stats["new"] += 1
        return factory(), False

    def release(self, widget):
        """回收 widget；不可池化或池满则销毁。"""
        self.stats["release"] += 1
        try:
            widget.hide()
        except RuntimeError:
            return

        if self._can_pool(widget) and len(self._available) < self._max_size:
            self._available.append(widget)
            return

        self.stats["discard"] += 1
        try:
            widget.deleteLater()
        except RuntimeError:
            pass

    def clear(self):
        """销毁池中全部 idle widget。"""
        for widget in self._available:
            try:
                widget.deleteLater()
            except RuntimeError:
                pass
        self._available.clear()

    def iter_pooled(self):
        """遍历 idle 池内 widget（供 apply_theme 等）。"""
        return list(self._available)

    def pooled_count(self):
        return len(self._available)
