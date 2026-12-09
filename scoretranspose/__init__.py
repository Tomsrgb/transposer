"""Score Transposer: transpose MuseScore PDF scores into a new key."""
from .service import ConversionResult, Summary, convert

__version__ = "0.2.0"
__all__ = ["convert", "ConversionResult", "Summary", "__version__"]
