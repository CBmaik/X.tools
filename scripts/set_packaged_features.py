"""Write or restore components/common/packaged_features.py for packaging."""

from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "components" / "common" / "packaged_features.py"

_TEMPLATE = '''\
"""打包期功能开关（源码默认真；build_exe.bat 打包前可临时改写）。"""

# 源码 / 开发运行默认开启。打包脚本在 PyInstaller 分析前会写成 False，
# 打完包后再恢复为 True，避免污染工作区。
INCLUDE_TEST_MGMT = {value}
'''


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--include-test-mgmt",
        choices=("0", "1", "true", "false", "True", "False"),
        required=True,
    )
    args = parser.parse_args()
    enabled = str(args.include_test_mgmt).strip().lower() in ("1", "true")
    TARGET.write_text(
        _TEMPLATE.format(value="True" if enabled else "False"),
        encoding="utf-8",
        newline="\n",
    )
    print(f"Wrote {TARGET} INCLUDE_TEST_MGMT={enabled}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
