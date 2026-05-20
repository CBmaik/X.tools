from __future__ import annotations

import logging
import os
from collections import deque
from logging.handlers import RotatingFileHandler

from utils.path_manager import global_path_manager


_LOGGER_NAME = "st_frontend"
_LOG_FILE_NAME = "st_frontend.log"
_LOGGER = logging.getLogger(_LOGGER_NAME)


def _ensure_log_directory() -> str:
    log_dir = global_path_manager.get_log_path()
    os.makedirs(log_dir, exist_ok=True)
    return log_dir


def _configure_logger() -> logging.Logger:
    if _LOGGER.handlers:
        return _LOGGER

    log_dir = _ensure_log_directory()
    log_path = os.path.join(log_dir, _LOG_FILE_NAME)

    _LOGGER.setLevel(logging.DEBUG)
    _LOGGER.propagate = False

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=2 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    _LOGGER.addHandler(file_handler)

    return _LOGGER


global_logger = _configure_logger()


def debug_log(*args, **kwargs):
    if not args:
        return None
    message = args[0]
    extra = args[1:]
    if extra:
        global_logger.debug(message, *extra, **kwargs)
    else:
        global_logger.debug(message, **kwargs)
    return None


def get_log_file_path() -> str:
    return os.path.join(_ensure_log_directory(), _LOG_FILE_NAME)


def read_recent_log_lines(limit: int = 200) -> list[str]:
    path = get_log_file_path()
    if not os.path.exists(path):
        return []

    with open(path, "r", encoding="utf-8", errors="ignore") as file:
        lines = deque(file, maxlen=max(1, int(limit)))
    return [line.rstrip("\n") for line in lines]
