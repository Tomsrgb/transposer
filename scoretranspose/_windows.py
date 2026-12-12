"""Windows native library setup."""
import ctypes
import os
from pathlib import Path


def preload_cairo():
    # Some CFFI versions cannot resolve a bare DLL name via add_dll_directory.
    # Loading by absolute path also searches beside Cairo for dependencies.
    directories = os.environ.get("CAIROCFFI_DLL_DIRECTORIES") or r"C:\msys64\ucrt64\bin"
    for directory in directories.split(os.pathsep):
        dll = Path(directory) / "libcairo-2.dll"
        if dll.is_absolute() and dll.is_file():
            try:
                ctypes.CDLL(str(dll))
                return
            except OSError:
                # Try remaining directories, then allow cairocffi's own lookup.
                continue
