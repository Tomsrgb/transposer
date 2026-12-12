"""Load the Cairo bindings used by the export modules."""
import ctypes
import os
import sys
from pathlib import Path


def _preload_windows_cairo() -> None:
    # Some CFFI versions cannot resolve a bare DLL name via add_dll_directory.
    # Loading by absolute path also searches beside Cairo for dependencies.
    directories = os.environ.get("CAIROCFFI_DLL_DIRECTORIES") or r"C:\msys64\ucrt64\bin"
    for directory in directories.split(os.pathsep):
        dll = Path(directory) / "libcairo-2.dll"
        if not dll.is_absolute() or not dll.is_file():
            continue
        try:
            ctypes.CDLL(str(dll))
        except OSError:
            # Try remaining directories, then allow cairocffi's own lookup.
            continue
        return


if sys.platform == "win32":
    _preload_windows_cairo()

try:
    import cairocffi as cairo
except OSError as exc:
    if sys.platform == "win32":
        raise RuntimeError(
            "Cairo could not be loaded. Install 64-bit Cairo with MSYS2 UCRT64 and set "
            "CAIROCFFI_DLL_DIRECTORIES to its ucrt64\\bin directory before running Score Transposer. "
            "See the Windows setup in README.md."
        ) from exc
    raise
