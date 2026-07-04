"""Load optional performance tuning variables from config/performance.env."""

from __future__ import annotations

import os
from pathlib import Path


def _config_dir() -> Path:
    """Return the source-tree config directory."""
    return Path(__file__).resolve().parents[1] / "config"


def performance_env_path() -> Path:
    return _config_dir() / "performance.env"


def performance_profile_path(profile: str) -> Path:
    return _config_dir() / f"performance.{profile}.env"


def _load_env_file(path: Path, *, override: bool = False) -> int:
    if not path.is_file():
        return 0

    applied = 0
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if override or key not in os.environ:
            os.environ[key] = value
            applied += 1
    return applied


def load_performance_env(*, override: bool = False) -> int:
    """Apply config/performance.env and optional profile overlay."""
    applied = _load_env_file(performance_env_path(), override=override)

    profile = os.environ.get("XTOOLS_PERF_PROFILE", "").strip().lower()
    if profile:
        applied += _load_env_file(performance_profile_path(profile), override=True)

    return applied


def bootstrap_runtime_tuning() -> dict[str, int]:
    """Load performance.env then apply derived runtime overrides."""
    from utils.runtime_tuning import apply_runtime_tuning

    load_performance_env()
    return apply_runtime_tuning()
