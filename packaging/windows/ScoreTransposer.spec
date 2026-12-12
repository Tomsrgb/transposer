# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules


packaging_dir = Path(SPECPATH).resolve()
root = packaging_dir.parents[1]
data = [(str(root / "scoretranspose" / "web" / "static"), "scoretranspose/web/static")]
data += collect_data_files("verovio")
data += collect_data_files("pypdfium2") + collect_data_files("pypdfium2_raw")
binaries = collect_dynamic_libs("pypdfium2_raw", search_patterns=["*.dll", "*.so", "*.dylib"])

if sys.platform == "win32":
    # The build script adds the UCRT64 directory to PATH so PyInstaller also
    # collects the DLLs imported by Cairo. Place Cairo beside those dependencies.
    cairo = Path(os.environ["CAIROCFFI_DLL_DIRECTORIES"]) / "libcairo-2.dll"
    binaries.append((str(cairo), "."))

analysis = Analysis(
    [str(packaging_dir / "launch.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=data,
    hiddenimports=collect_submodules("uvicorn"),
)

exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="ScoreTransposer",
    upx=False,
    console=True,
)
