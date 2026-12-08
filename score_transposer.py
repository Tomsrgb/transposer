#!/usr/bin/env python3
"""Prototype: extract chords + note pitches from a MuseScore-exported (vector) PDF
and transpose them by N semitones.   pip install pdfplumber

usage: python score_transposer.py score.pdf --semitones 2 [--flats|--sharps]
"""
import argparse, re
import pdfplumber

NOTEHEAD, SHARP, NATURAL = "\ue12d", "\ue10e", "\ue113"
FR = {"do": 0, "re": 2, "mi": 4, "fa": 5, "sol": 7, "la": 9, "si": 11}
FR_SHARP = ["Do", "Do#", "Ré", "Ré#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"]
FR_FLAT = ["Do", "Réb", "Ré", "Mib", "Mi", "Fa", "Solb", "Sol", "Lab", "La", "Sib", "Si"]
EN_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
EN_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
STEP_PC = [4, 5, 7, 9, 11, 0, 2]          # diatonic steps above E4: E F G A B C D
STEP_OCT = [4, 4, 4, 4, 4, 5, 5]
SHARPED_ORDER = [5, 0, 7, 2, 9, 4, 11]    # F C G D A E B  (pitch classes)
CHORD_RE = re.compile(r"^(do|r[eé]|mi|fa|sol|la|si)([#b]?)(.*?)(?:/(do|r[eé]|mi|fa|sol|la|si)([#b]?))?$", re.I)


def norm(name):  # "Ré" -> "re"
    return name.lower().replace("é", "e")


def root_pc(name, acc):
    return (FR[norm(name)] + {"#": 1, "b": -1, "": 0}[acc]) % 12


def parse_chord(txt):
    m = CHORD_RE.match(txt)
    if not m:
        return None
    root, acc, qual, bass, bacc = m.groups()
    return root_pc(root, acc), qual.replace("é", "").replace("m", "m"), (root_pc(bass, bacc) if bass else None)


def fix_quality(q):  # "Rém" -> quality "m" (accent was part of the lowercase 'é' glued to the root)
    return q


def write_chord(pc, qual, bass, names):
    s = names[pc] + qual
    return s + "/" + names[bass] if bass is not None else s


def extract(path):
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[0]
        ys = sorted({round(l["top"], 1) for l in page.lines
                     if abs(l["top"] - l["bottom"]) < .1 and l["x1"] - l["x0"] > 100})
        staves = [ys[i:i + 5] for i in range(0, len(ys), 5)]
        barlines = [(round(l["x0"], 1), l["top"], l["bottom"]) for l in page.lines
                    if abs(l["x0"] - l["x1"]) < .1 and 20 < l["bottom"] - l["top"] < 45]
        glyphs = [c for c in page.chars if "MScore" in c["fontname"]]

        # --- chords: music-font-free words above a staff ---
        chords = []
        for w in page.extract_words(keep_blank_chars=False, use_text_flow=False):
            st = next((s for s in staves if 0 < s[0] - w["bottom"] < 30), None)
            if st and (c := parse_chord(w["text"])):
                chords.append((st[0], w["x0"], w["text"], c))
        chords.sort()

        # --- notes ---
        notes = []
        for si, st in enumerate(staves):
            top, bottom = st[0], st[4]
            line = [g for g in glyphs if top - 40 < g["top"] + 19 < bottom + 40]
            nsharps = sum(1 for g in line if g["text"] == SHARP and g["x0"] < 60)
            cancel_x = min((g["x0"] for g in line if g["text"] == NATURAL and g["x0"] > 400), default=1e9)
            bars = sorted(b[0] for b in barlines if abs(b[1] - top) < 2) + [1e9]
            for g in sorted((g for g in line if g["text"] == NOTEHEAD), key=lambda g: g["x0"]):
                steps = round((bottom - (g["top"] + 19)) / 2.5)
                pc = STEP_PC[steps % 7]
                octave = 4 + (steps + 2) // 7        # E4 is step 0: B4 is step 4, C5 is step 5
                if g["x0"] < cancel_x and pc in SHARPED_ORDER[:nsharps]:
                    pc = (pc + 1) % 12
                # accidental drawn just before this notehead / earlier in the same bar
                bar_start = max([b for b in bars if b <= g["x0"]] or [0])
                for a in line:
                    if a["text"] == SHARP and a["x0"] > 60 and bar_start <= a["x0"] < g["x0"] and \
                       abs((a["top"] + 19 - 3) - (g["top"] + 19)) < 6:
                        pc = (pc + 1) % 12 if pc not in [(p + 1) % 12 for p in SHARPED_ORDER[:nsharps]] else pc
                notes.append((si, g["x0"], pc, octave))
        return chords, notes


def default_flats(first_chord, shift):
    pc, qual, _ = first_chord
    pc = (pc + shift) % 12
    minor = qual.startswith("m")
    return pc in ({2, 7, 0, 5, 10, 3} if minor else {5, 10, 3, 8, 1, 6})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--semitones", "-s", type=int, default=2)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--flats", action="store_true")
    g.add_argument("--sharps", action="store_true")
    a = ap.parse_args()

    chords, notes = extract(a.pdf)
    flats = a.flats or (not a.sharps and default_flats(chords[0][3], a.semitones))
    fr, en = (FR_FLAT, EN_FLAT) if flats else (FR_SHARP, EN_SHARP)

    print(f"{len(chords)} chords, {len(notes)} notes, shift {a.semitones:+d} semitones "
          f"({'flats' if flats else 'sharps'})\n")
    print("CHORDS (original -> transposed)")
    for _, _, txt, (pc, q, b) in chords:
        print(f"  {txt:8s}-> {write_chord((pc + a.semitones) % 12, q, None if b is None else (b + a.semitones) % 12, fr)}")
    print("\nNOTES (system, x, original -> transposed)")
    for si, x, pc, octv in notes[:12]:
        midi = 12 * (octv + 1) + pc + a.semitones
        print(f"  sys{si + 1} x={x:5.1f}  {EN_SHARP[pc]}{octv} -> {en[midi % 12]}{midi // 12 - 1}")
    print("  ...")
