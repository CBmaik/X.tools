"""No-op HTTP request log (ST log popup not ported)."""
from __future__ import annotations


class HttpRequestLogPopup:
    @staticmethod
    def record_snapshot(*_args, **_kwargs) -> None:
        return None

    @staticmethod
    def show_history(*_args, **_kwargs) -> None:
        return None
