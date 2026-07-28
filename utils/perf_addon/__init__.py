"""Optional page-performance addon (sidecar Node process; not bundled in EXE)."""

from utils.perf_addon.manifest import AddonInfo, resolve_addon
from utils.perf_addon.launcher import PerfAddonLauncher
from utils.perf_addon.client import PerfHttpClient

__all__ = [
    "AddonInfo",
    "resolve_addon",
    "PerfAddonLauncher",
    "PerfHttpClient",
]
