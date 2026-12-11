"""Command-line interface: scoretranspose score.pdf -s 2 -o out.pdf"""
from __future__ import annotations

import argparse
from pathlib import Path

from .music import MAX_CAPO_FRET
from .pdf_import import ScoreImportError
from .service import convert
from .transpose import PREFER_AUTO, PREFER_FLATS, PREFER_SHARPS


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Transpose a MuseScore PDF score into a new PDF.")
    ap.add_argument("pdf")
    ap.add_argument("-s", "--semitones", type=int, default=2, help="e.g. 2 = one tone up, -3 = down")
    ap.add_argument("-o", "--output", help="output PDF (default: <input>_transposed.pdf)")
    ap.add_argument("--musicxml", help="also save the transposed MusicXML here")
    ap.add_argument("--subtitle", help="subtitle text (default: automatic; use '' for none)")
    ap.add_argument("--capo", type=int, choices=range(MAX_CAPO_FRET + 1), default=0, metavar="FRET",
                    help=f"add guitar chord shapes for frets 1–{MAX_CAPO_FRET} (default: 0, no capo)")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--flats", action="store_true")
    group.add_argument("--sharps", action="store_true")
    args = ap.parse_args(argv)

    prefer = PREFER_FLATS if args.flats else PREFER_SHARPS if args.sharps else PREFER_AUTO
    try:
        with open(args.pdf, "rb") as f:
            result = convert(f, args.semitones, prefer, subtitle=args.subtitle, capo_fret=args.capo)
    except ScoreImportError as exc:
        print(f"error: {exc}")
        return 1
    s = result.summary
    print(f"{s.bars} bars, {s.notes} notes, {s.semitones:+d} semitones "
          f"(key signatures {' then '.join(f'{a:+d} -> {b:+d}' for a, b in s.key_changes)}, + = sharps, - = flats)")
    for w in s.warnings:
        print("warning:", w)
    out = Path(args.output) if args.output else Path(args.pdf).with_name(Path(args.pdf).stem + "_transposed.pdf")
    out.write_bytes(result.pdf)
    if args.musicxml:
        Path(args.musicxml).write_text(result.musicxml, encoding="utf-8")
    print("written:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
