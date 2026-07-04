"""Analyze PyInstaller Analysis-00.toc size breakdown."""
from __future__ import annotations

import ast
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TOC = os.path.join(ROOT, "pack", "build", "X.tools", "Analysis-00.toc")
EXE_TOC = os.path.join(ROOT, "pack", "build", "X.tools", "EXE-00.toc")
PYZ_TOC = os.path.join(ROOT, "pack", "build", "X.tools", "PYZ-00.toc")
EXE = os.path.join(ROOT, "pack", "dist", "X.tools.exe")


def iter_toc_records(path: str):
    text = open(path, encoding="utf-8", errors="ignore").read()
    i = 0
    while i < len(text):
        start = text.find("(", i)
        if start < 0:
            break
        depth = 0
        end = start
        for j in range(start, len(text)):
            ch = text[j]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    end = j + 1
                    break
        chunk = text[start:end]
        try:
            node = ast.literal_eval(chunk)
        except (SyntaxError, ValueError):
            i = end
            continue
        if isinstance(node, tuple) and len(node) >= 3:
            yield node[0], node[1], node[2]
        i = end


def classify_binary(name: str) -> str:
    n = name.lower()
    if "pyqt6" in n or "qt6" in n:
        return "PyQt6/Qt6"
    if "python3" in n:
        return "Python runtime"
    if "ssl" in n or "crypto" in n:
        return "ssl/crypto"
    if "numpy" in n:
        return "numpy"
    if "orjson" in n:
        return "orjson"
    if "psutil" in n:
        return "psutil"
    if "win32" in n:
        return "pywin32"
    return os.path.basename(name)[:36]


def analyze_binaries(path: str) -> None:
    import re

    text = open(path, encoding="utf-8", errors="ignore").read()
    pattern = re.compile(r"\('([^']*)',\s*'([^']*)',\s*'BINARY'\)")
    groups: dict[str, int] = defaultdict(int)
    total = 0
    count = 0
    for name, fpath in pattern.findall(text):
        size = os.path.getsize(fpath) if os.path.isfile(fpath) else 0
        total += size
        count += 1
        n = name.lower()
        if "pyqt6" in n or "qt6" in n:
            group = "PyQt6/Qt6"
        elif "python311" in n:
            group = "Python311.dll"
        elif "numpy" in n:
            group = "numpy (OpenBLAS)"
        elif "pythonnet" in n or "clr_loader" in n:
            group = "pythonnet/clr_loader"
        elif "pywin32" in n or "pythoncom" in n or "pywintypes" in n:
            group = "pywin32"
        elif "crypto" in n:
            group = "pycryptodome"
        elif "orjson" in n:
            group = "orjson"
        elif "ssl" in n or "libcrypto" in n or "libssl" in n:
            group = "ssl"
        elif "psutil" in n:
            group = "psutil"
        else:
            group = "other:" + os.path.basename(name)[:28]
        groups[group] += size

    print(f"\n=== Binaries in {os.path.basename(path)} ({count} files) ===")
    print(f"Total native binaries: {total / 1024 / 1024:.2f} MB")
    for key, size in sorted(groups.items(), key=lambda x: -x[1]):
        if size >= 100_000:
            print(f"  {key:28s} {size / 1024 / 1024:7.2f} MB")


def analyze_python_packages(path: str) -> None:
    import re

    text = open(path, encoding="utf-8", errors="ignore").read()
    pattern = re.compile(r"\('([^']*)',\s*'([^']*)',\s*'PYMODULE'\)")
    pkg_bytes: dict[str, int] = defaultdict(int)
    pkg_counts: Counter[str] = Counter()
    for name, fpath in pattern.findall(text):
        size = os.path.getsize(fpath) if os.path.isfile(fpath) else 0
        top = name.split(".")[0]
        pkg_bytes[top] += size
        pkg_counts[top] += 1

    print(f"\n=== Python modules in {os.path.basename(path)} ===")
    print(f"Total .py footprint (uncompressed): {sum(pkg_bytes.values()) / 1024 / 1024:.2f} MB")
    for key, size in sorted(pkg_bytes.items(), key=lambda x: -x[1])[:25]:
        print(f"  {key:24s} {size / 1024 / 1024:6.2f} MB  ({pkg_counts[key]} modules)")


def analyze(path: str) -> None:
    binaries: dict[str, int] = defaultdict(int)
    datas: dict[str, int] = defaultdict(int)
    pkg_counts: Counter[str] = Counter()
    pkg_bytes: dict[str, int] = defaultdict(int)
    bin_total = 0
    data_total = 0
    py_total = 0

    for name, fpath, typ in iter_toc_records(path):
        size = os.path.getsize(fpath) if isinstance(fpath, str) and os.path.isfile(fpath) else 0
        if typ == "BINARY":
            bin_total += size
            binaries[classify_binary(name)] += size
        elif typ == "DATA":
            data_total += size
            datas[os.path.basename(name)] += size
        elif typ in ("PYMODULE", "PYSOURCE"):
            py_total += size
            top = name.split(".")[0]
            pkg_counts[top] += 1
            pkg_bytes[top] += size

    print(f"\n=== {os.path.basename(path)} ===")
    print(f"Native binaries total: {bin_total / 1024 / 1024:.2f} MB")
    for key, size in sorted(binaries.items(), key=lambda x: -x[1])[:15]:
        print(f"  {key:30s} {size / 1024 / 1024:7.2f} MB")

    print(f"Data files total: {data_total / 1024 / 1024:.2f} MB")
    for key, size in sorted(datas.items(), key=lambda x: -x[1])[:10]:
        print(f"  {key:40s} {size / 1024 / 1024:7.2f} MB")

    print(f"Python source/bytecode total: {py_total / 1024 / 1024:.2f} MB")
    print("Top Python packages by bundled bytes:")
    for key, size in sorted(pkg_bytes.items(), key=lambda x: -x[1])[:20]:
        print(f"  {key:24s} {size / 1024 / 1024:6.2f} MB  ({pkg_counts[key]} modules)")


def main() -> int:
    if os.path.isfile(EXE):
        print(f"EXE size: {os.path.getsize(EXE) / 1024 / 1024:.2f} MB")
    if os.path.isfile(PYZ_TOC):
        pyz_size = os.path.getsize(PYZ_TOC)
        print(f"PYZ archive (uncompressed toc list): {pyz_size / 1024 / 1024:.2f} MB")
    if os.path.isfile(EXE_TOC):
        analyze_binaries(EXE_TOC)
        analyze_python_packages(EXE_TOC)
    elif os.path.isfile(TOC):
        analyze_binaries(TOC)
        analyze_python_packages(TOC)
    else:
        print(f"Missing build toc under pack/build/X.tools/", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
