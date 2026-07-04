"""Tab 设备列表加载性能基准（单 DB）。"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from utils.disabled_files_store import load_disabled_files
from utils.tab_device_service import TabDeviceService


def _benchmark_list(tab_title: str, iterations: int = 3) -> dict:
    disabled = load_disabled_files(tab_title)
    timings: list[float] = []
    count = 0
    for _ in range(iterations):
        start = time.perf_counter()
        TabDeviceService.ensure_tab_ready(tab_title)
        items = TabDeviceService.list_devices_for_tab(tab_title, disabled)
        count = len(items)
        timings.append(time.perf_counter() - start)

    return {
        "tab": tab_title,
        "mode": "single_db",
        "device_count": count,
        "iterations": iterations,
        "p50_ms": statistics.median(timings) * 1000,
        "p99_ms": max(timings) * 1000,
    }


def main():
    parser = argparse.ArgumentParser(description="Tab 设备列表加载基准")
    parser.add_argument("--tab", required=True)
    parser.add_argument("--iterations", type=int, default=3)
    args = parser.parse_args()
    result = _benchmark_list(args.tab, args.iterations)
    print(
        f"[{result['mode']}] tab={result['tab']} devices={result['device_count']} "
        f"p50={result['p50_ms']:.1f}ms p99={result['p99_ms']:.1f}ms"
    )


if __name__ == "__main__":
    main()
