"""ALM logging adapter: accept ST-style printf args on top of X.tools LoggerManager."""

from __future__ import annotations

from components.alm.support.text_limits import truncate_text
from utils.logger import global_logger as _base_logger

_LOG_PREVIEW_MAX_CHARS = 4000


def _format_message(message, args) -> str:
    text = str(message)
    if not args:
        return text
    try:
        return text % args
    except Exception:
        extras = " ".join(repr(a) for a in args)
        return f"{text} {extras}" if extras else text


def log_preview_text(value: object, *, max_chars: int = _LOG_PREVIEW_MAX_CHARS) -> str:
    return truncate_text(str(value or ""), max_chars)


class _AlmLogger:
    def debug(self, message, *args, exc_info: bool = False, extra=None):
        _base_logger.debug(_format_message(message, args), exc_info=exc_info, extra=extra)

    def info(self, message, *args, exc_info: bool = False, extra=None):
        _base_logger.info(_format_message(message, args), exc_info=exc_info, extra=extra)

    def warning(self, message, *args, exc_info: bool = False, extra=None):
        _base_logger.warning(_format_message(message, args), exc_info=exc_info, extra=extra)

    def error(self, message, *args, exc_info: bool = False, extra=None):
        _base_logger.error(_format_message(message, args), exc_info=exc_info, extra=extra)


global_logger = _AlmLogger()
