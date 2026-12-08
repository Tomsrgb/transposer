# Score Transposer

A small tool to change the key of a score. Bands often find scores online that are not in the right key for their singer or instruments. This project reads a score, extracts its notes and chords, and transposes both by the interval you choose.

**Status: prototype.** It extracts and transposes chords and note pitches. It does not yet rebuild a transposed score file (see [Roadmap](#roadmap)).

## Features

- Extracts the **chords** written above the staff (French notation: Do, Ré, Mi, Fa, Sol, La, Si, with `m`, `7`, `9` and slash chords such as `Si7/La`).
- Extracts the **notes** (pitch, octave, position) from the staff, taking the key signature, key changes and sharps into account.
- Lets you choose the **transposition** as a number of semitones (`+2` = one tone up, `-3` = a minor third down).
- Rewrites chords and notes in the new key, using **sharps or flats** automatically depending on the new key (can be forced).

## Requirements

- Python 3.9 or newer (uses the `:=` operator)
- [pdfplumber](https://github.com/jsvine/pdfplumber)

```bash
pip install pdfplumber
```

## Usage

```bash
python score_transposer.py score.pdf --semitones 2
```

| Option | Meaning |
|---|---|
| `score.pdf` | Input score (see [Supported input](#supported-input)) |
| `-s`, `--semitones N` | Transposition in semitones. Positive = up, negative = down. Default: `2` |
| `--flats` | Force flat spelling (Sib, Mib...) |
| `--sharps` | Force sharp spelling (Fa#, Do#...) |

Without `--flats` or `--sharps`, the tool picks the spelling from the transposed key of the first chord.

### Example

```bash
python score_transposer.py Noel_des_enfants_du_monde.pdf -s 2
```

```
31 chords, 111 notes, shift +2 semitones (sharps)

CHORDS (original -> transposed)
  Lam     -> Sim
  Mim     -> Fa#m
  si7     -> Do#7
  Rém     -> Mim
  Si7/La  -> Do#7/Si
  ...

NOTES (system, x, original -> transposed)
  sys1 x= 72.0  A4 -> B4
  sys1 x= 97.1  C5 -> D5
  sys1 x=122.1  B4 -> C#5
  ...
```

Notes are printed in English note names (A, B, C#...), chords in French notation, as in the source score.

## Supported input

The tool reads **vector PDFs exported from MuseScore** (the notes are drawn as music-font glyphs with exact coordinates, so no image recognition is needed).

| Input | Supported |
|---|---|
| PDF exported from MuseScore | Yes |
| PDF from other notation software | Maybe (depends on the music font used; glyph codes may differ) |
| Scanned or photographed score | No (needs OCR, e.g. Audiveris) |
| MusicXML / MIDI | Not by this script. Use `music21` instead (see Roadmap) |

## How it works

1. **Staff detection.** Long horizontal lines are grouped by five to find each staff. Short vertical lines are the bar lines.
2. **Chords.** Words found just above a staff that match a chord pattern (French root + optional `#`/`b` + quality + optional bass note) are parsed into a pitch class, a quality and an optional bass.
3. **Notes.** Each notehead glyph is converted to a diatonic step from its vertical distance to the bottom staff line (half a staff space per step). Then:
   - sharps in the key signature are applied (a natural sign near the end of a system cancels them, which handles key changes);
   - sharps written before a note apply until the end of the bar.
4. **Transposition.** Pitch classes are shifted by the chosen number of semitones, then spelled with sharps or flats.

## Known limitations

- **Note durations are not extracted.** The PDF only exposes noteheads; reading beams, flags, rests and dots is not implemented yet.
- **No output score.** Results are printed; no new PDF or MusicXML is written.
- **Accidentals:** only sharps are handled. Flats and double accidentals are not.
- **Chord quality:** qualities are kept as written (`m`, `7`, `9`...). Only the root and bass are transposed. A mistyped chord in the source (for example `Fa#` instead of `Fa#m`) is transposed as written.
- **Single page only.** Only the first page of the PDF is read.
- **Clef:** treble clef is assumed.
- Only one staff per system is expected (melody + chords, no piano grand staff).

## Roadmap

1. Extract note durations (beams, flags, rests, dots).
2. Write the transposed score as **MusicXML**, so it opens in MuseScore for printing or export to PDF.
3. Support all pages and multiple staves.
4. Add a flat/accidental handling pass.
5. Alternative, more reliable path when the source is available: load the **MusicXML** or **.mscz** file with [`music21`](https://web.mit.edu/music21/) and call `score.transpose(...)`, which handles notes, durations and chord symbols natively.
6. A simple interface (CLI prompts or small web UI) where the user picks the target key by name (for example "G to A") instead of a number of semitones.

## Files

| File | Description |
|---|---|
| `score_transposer.py` | The extraction and transposition script |
| `README.md` | This file |
