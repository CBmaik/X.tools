"""打包期功能开关（源码默认真；build_exe.bat 打包前可临时改写）。"""

# 源码 / 开发运行默认开启。打包脚本在 PyInstaller 分析前会写成 False，
# 打完包后再恢复为 True，避免污染工作区。
INCLUDE_TEST_MGMT = True
