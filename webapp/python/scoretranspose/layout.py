"""Layout options for the rendered score."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

DEFAULT_SYSTEM_SPACING = 2  # staff spaces


def default_subtitle(semitones: int) -> str:
    if not semitones:
        return ""
    return f"Transposed {semitones:+d} semitone{'s' if abs(semitones) != 1 else ''}"


@dataclass(frozen=True)
class LayoutOptions:
    title_size: Optional[int] = None  # points, or the engraver's default
    subtitle_size: int = 11
    credit_size: int = 11       # lyricist / composer line
    scale: int = 70             # Verovio scale in percent
    extra_title_gap: int = 0    # staff spaces below the header
    system_spacing: int = DEFAULT_SYSTEM_SPACING  # minimum gap in staff spaces
    chord_color: Optional[str] = None
    capo_chord_color: Optional[str] = None
    extra_top_margin: int = 0  # millimeters added to the PDF's top margin

    def for_original_preview(self) -> LayoutOptions:
        """Retain shared engraving settings for the rebuilt original."""
        return LayoutOptions(
            subtitle_size=self.subtitle_size,
            credit_size=self.credit_size,
            scale=self.scale,
        )


DEFAULT_LAYOUT = LayoutOptions()


@dataclass(frozen=True)
class ChordSheetLayout:
    """Optional typography overrides for the two parts of a chord sheet."""

    chord_color: Optional[str] = None
    chord_size: Optional[int] = None
    lyric_color: Optional[str] = None
    lyric_size: Optional[int] = None
    capo_chord_color: Optional[str] = None
