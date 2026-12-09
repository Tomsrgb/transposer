"""Layout options for the rendered score. Everything the user can tweak without touching the notes.

Today the web UI uses the defaults; this is where future settings (space between title and music,
subtitle text and size, page scale...) are added, so no other module has to change.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LayoutOptions:
    title_size: int = 22
    subtitle_size: int = 11
    credit_size: int = 11       # lyricist / composer line
    scale: int = 70             # Verovio scale in percent
