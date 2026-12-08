# Score Transposer

Transpose a score into another key and get a **new PDF**. Bands often find scores online that are not in the right key for their singer or instruments: this tool reads the score, transposes the notes and chords, and prints a clean new score (notes, chords, lyrics, repeats).

## What it does

1. **Extracts** from a MuseScore-exported PDF: notes (pitch and rhythm), chords (French notation), lyrics (all verses), key signatures (including key changes), bar lines and repeats.
2. **Transposes** everything by a number of semitones and re-spells it correctly (sharps or flats chosen to give the simplest key signatures; key changes are kept).
3. **Writes** a new PDF (via MusicXML and the Verovio engraver). The MusicXML can also be saved, to open in MuseScore.

## Install

Python 3.9+ and:

```bash
pip install pdfplumber verovio cairosvg pypdf
```

## Usage

```bash
python score_transposer.py score.pdf --semitones 2 -o score_plus2.pdf
```

| Option | Meaning |
|---|---|
| `score.pdf` | Input score (MuseScore vector PDF, see below) |
| `-s`, `--semitones N` | Transposition: `2` = one tone up, `-3` = a minor third down. Default `2` |
| `-o`, `--output FILE` | Output PDF (default: `<input>_transposed.pdf`) |
| `--musicxml FILE` | Also save the transposed MusicXML |
| `--flats` / `--sharps` | Prefer flat or sharp key signatures when both are possible |

The tool prints a short report (bars, notes, key signatures before and after) and warns if a bar does not add up to 4 beats, which usually means a rhythm was misread.

### Example

`Noel_des_enfants_du_monde.pdf` with `-s 2`: key signature G major / E minor (1 sharp) becomes A major / F# minor (3 sharps), the later C major / A minor section becomes D major / B minor (2 sharps), and `Lam Mim Si7` becomes `Sim Fa#m Do#7`.

## Supported input

| Input | Supported |
|---|---|
| PDF exported from MuseScore (vector, melody + chords + lyrics) | Yes |
| PDF from other notation software | Maybe: glyph codes may differ |
| Scanned or photographed score | No (needs OCR, for example Audiveris) |
| MusicXML / MIDI | Not by this script. Use `music21` (`score.transpose(...)`) |

## How it works

- PDF vector data is read with `pdfplumber`: staff lines, bar lines, stems, beams and the music-font glyphs (noteheads, flags, rests, dots, sharps, naturals, repeat dots).
- **Pitch** comes from the notehead's distance to the staff lines, plus the key signature and accidentals within the bar.
- **Rhythm** comes from stems, beams (one beam = eighth, two = sixteenth), flags and augmentation dots. Bar totals are checked.
- **Chords** are the words above the staff; **lyrics** are the words below it, aligned to notes by position and joined into words using the drawn hyphens.
- **Transposition** shifts every pitch by the interval and spells it using one consistent shift along the circle of fifths, so chords, notes and key signatures always agree.
- Output goes through MusicXML, rendered by Verovio, converted to PDF with cairosvg.

## Known limitations

- Layout is rebuilt, not copied: it looks like the original but fonts and spacing differ slightly.
- One page, one melody staff, treble clef, 4/4 time (other time signatures are not read yet).
- Only note values seen in the example are read: sixteenth, eighth, quarter, dotted variants, eighth rests. Half/whole notes, other rests, ties, slurs, triplets, flats and dynamics are not supported yet.
- Chord qualities are kept as written (`m`, `7`, `9`...), only roots and bass notes are transposed. A typo in the source (for example `Fa#` for `Fa#m`) is transposed as written.
- Lyrics are matched to notes by position; check dense or unusual lyric lines.
- Always proofread the result against the original before a rehearsal.

## Files

| File | Description |
|---|---|
| `score_transposer.py` | The tool |
| `README.md` | This file |
| `Noel_des_enfants_du_monde_plus2.pdf` | Example output (+1 tone) |
| `Noel_des_enfants_du_monde_plus2.musicxml` | Same score as MusicXML |
