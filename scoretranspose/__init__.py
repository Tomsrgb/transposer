"""Score Transposer: transpose MuseScore PDF scores into a new key."""
import sys

if sys.platform == "win32":
    # Load Cairo before service imports cairocffi through the export modules.
    from ._windows import preload_cairo

    preload_cairo()

from .service import ConversionResult, Summary, convert

__version__ = "0.2.0"
__all__ = ["convert", "ConversionResult", "Summary", "__version__"]
