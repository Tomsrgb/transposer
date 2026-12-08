#!/usr/bin/env python3
"""Score Transposer: read a MuseScore-exported vector PDF, transpose it, write a new PDF.

    pip install pdfplumber verovio cairosvg pypdf

    python score_transposer.py score.pdf --semitones 2 -o score_plus2.pdf
"""
import argparse
import io
import re
from xml.sax.saxutils import escape

import pdfplumber

# --- MuseScore (MScoreRegular) glyph codes -------------------------------------------------
NOTEHEAD, SHARP, NATURAL = "\ue12d", "\ue10e", "\ue113"
EIGHTH_REST, DOT, REPEAT_DOTS = "\ue109", "\ue127", "\ue043"
FLAGS = {"\ue190", "\ue194"}  # eighth flag, stem up / stem down

LETTERS = "CDEFGAB"
LETTER_PC = [0, 2, 4, 5, 7, 9, 11]
FR_NAMES = ["Do", "Ré", "Mi", "Fa", "Sol", "La", "Si"]
FR_INDEX = {"do": 0, "re": 1, "mi": 2, "fa": 3, "sol": 4, "la": 5, "si": 6}
SHARP_ORDER = [3, 0, 4, 1, 5, 2, 6]  # F C G D A E B (letter indexes)
CHORD_RE = re.compile(
    r"^(do|r[eé]|mi|fa|sol|la|si)(#|b)?(.*?)(?:/(do|r[eé]|mi|fa|sol|la|si)(#|b)?)?$", re.I)
ACC_TEXT = {0: "", 1: "#", 2: "##", -1: "b", -2: "bb"}
FLAT_ORDER = [6, 2, 5, 1, 4, 0, 3]  # B E A D G C F (letter indexes)
ACC_NAME = {0: "natural", 1: "sharp", 2: "double-sharp", -1: "flat", -2: "flat-flat"}
TYPE_BY_DUR = {1: "16th", 2: "eighth", 4: "quarter", 8: "half", 16: "whole"}


# ===========================================================================================
# 1. Extraction
# ===========================================================================================
def _bb(o):
    return {"x0": o["x0"], "x1": o["x1"], "top": o["top"], "bottom": o["bottom"]}


def extract(path):
    page = pdfplumber.open(path).pages[0]
    text_page = page.filter(lambda o: o.get("object_type") != "char"
                            or "MScore" not in o.get("fontname", ""))
    glyphs = [c for c in page.chars if "MScore" in c["fontname"]]

    hl = [l for l in page.lines if abs(l["top"] - l["bottom"]) < .1 and l["x1"] - l["x0"] > 100]
    ys = sorted({round(l["top"], 1) for l in hl})
    staves = [ys[i:i + 5] for i in range(0, len(ys) - 4, 5)]
    staff_x0, staff_x1 = min(l["x0"] for l in hl), max(l["x1"] for l in hl)

    vlines = [l for l in page.lines if abs(l["x0"] - l["x1"]) < .1]
    stems = [{"x": l["x0"], "top": l["top"], "bottom": l["bottom"]} for l in vlines
             if l.get("linewidth", 1) < .7 and l["bottom"] - l["top"] > 8]
    beams = [_bb(r) for r in page.rects if r["height"] < 4 and r["width"] > 2]
    beams += [_bb(c) for c in page.curves if c["height"] < 10 and c["width"] > 3]

    words = text_page.extract_words(x_tolerance=1.5)
    hyphens = [l for l in page.lines if abs(l["top"] - l["bottom"]) < .1 and 3 < l["x1"] - l["x0"] < 5.5]

    head_words = text_page.extract_words()
    title = " ".join(w["text"] for w in head_words if w["top"] < 45)
    left = " ".join(w["text"] for w in head_words if 55 < w["top"] < 80 and w["x0"] < 300)
    right = " ".join(w["text"] for w in head_words if 55 < w["top"] < 80 and w["x0"] >= 300)

    measures, last_fifths = [], None
    for si, st in enumerate(staves):
        top, bottom = st[0], st[4]
        in_sys = lambda g, up=45, down=45: top - up < g["top"] + 19 < bottom + down
        fifths = sum(1 for g in glyphs if g["text"] == SHARP and g["x0"] < 62 and in_sys(g, 30, 5))

        # ---- bar boundaries (thin/thick bar lines clustered; repeat dots decide the direction)
        bl = sorted((l["x0"], l.get("linewidth", 1)) for l in vlines
                    if abs(l["top"] - top) < .7 and abs(l["bottom"] - bottom) < .7)
        clusters = []
        for x, w in bl:
            if clusters and x - clusters[-1]["hi"] < 9:
                clusters[-1]["hi"] = x
                clusters[-1]["thick"] |= w > 2
            else:
                clusters.append({"lo": x, "hi": x, "thick": w > 2})
        dots = [g["x0"] for g in glyphs if g["text"] == REPEAT_DOTS and in_sys(g, 0, 10)]
        for c in clusters:
            near = [d for d in dots if c["lo"] - 16 < d < c["hi"] + 16]
            c["fwd"] = any(d > c["hi"] for d in near)
            c["back"] = any(d < c["lo"] for d in near)
        spans, start, pending_fwd = [], staff_x0, False
        for c in clusters:
            spans.append({"lo": start, "hi": c["lo"], "fwd": pending_fwd, "back": c["back"]})
            start, pending_fwd = c["hi"], c["fwd"]

        # ---- items (notes + rests) -------------------------------------------------------
        sharps_here = [g for g in glyphs if g["text"] == SHARP and g["x0"] > 62 and in_sys(g, 40, 40)]
        naturals_here = [g for g in glyphs if g["text"] == NATURAL and g["x0"] > 62 and in_sys(g, 40, 40)]
        heads = [g for g in glyphs if g["text"] == NOTEHEAD and in_sys(g)]
        rests = [g for g in glyphs if g["text"] == EIGHTH_REST and top - 25 < g["top"] < top + 5]
        flags = [g for g in glyphs if g["text"] in FLAGS]
        dots_aug = [g for g in glyphs if g["text"] == DOT]

        items = []
        for g in heads:
            cx, cy = g["x0"], g["top"] + 19
            stem = next((s for s in stems if (abs(s["x"] - (cx + .4)) < 1 or abs(s["x"] - (cx + 6.3)) < 1.2)
                         and s["top"] - 2.5 <= cy <= s["bottom"] + 2.5), None)
            nbeam, shapes = 0, []
            if stem:
                down = abs(stem["x"] - (cx + .4)) < 1
                tip = stem["bottom"] if down else stem["top"]
                cand = []
                for b in beams:
                    if b["x0"] - 1 <= stem["x"] <= b["x1"] + 1:
                        dist = max(0, b["top"] - tip, tip - b["bottom"])
                        if dist <= 4.5:
                            cand.append((dist, id(b)))
                cand.sort()
                shapes = [i for _, i in cand]
                nbeam = len(shapes)
                if not nbeam and any(abs(f["x0"] - stem["x"]) < 3 and abs(f["top"] + 19 - tip) < 4 for f in flags):
                    nbeam = 1
            dur = {0: 4, 1: 2, 2: 1}.get(nbeam, 1)
            dotted = any(3 < d["x0"] - cx < 14 and abs(d["top"] - g["top"]) < 4 for d in dots_aug)
            steps = round((bottom - cy) / 2.5)
            letter, octave = (2 + steps) % 7, 4 + (steps + 2) // 7
            items.append({"kind": "note", "x": cx, "letter": letter, "octave": octave, "step_y": g["top"],
                          "dur": dur * 1.5 if dotted else dur, "base": dur, "dotted": dotted,
                          "shapes": shapes, "chords": [], "lyrics": {}})
        for g in rests:
            items.append({"kind": "rest", "x": g["x0"], "dur": 2, "base": 2, "dotted": False,
                          "shapes": [], "chords": [], "lyrics": {}})
        items.sort(key=lambda i: i["x"])

        # ---- distribute items to bars, resolve accidentals per bar ------------------------
        sys_measures = []
        for sp in spans:
            its = [i for i in items if sp["lo"] < i["x"] + 3 < sp["hi"]]
            state = {}
            for it in its:
                if it["kind"] != "note":
                    continue
                key = (it["letter"], it["octave"])
                for a, val in [(s, 1) for s in sharps_here] + [(n, 0) for n in naturals_here]:
                    if 3 < it["x"] - a["x0"] < 14 and abs(a["top"] - it["step_y"]) < 2.5:
                        state[key] = val
                base = 1 if it["letter"] in SHARP_ORDER[:fifths] else 0
                it["alter"] = state.get(key, base)
            sys_measures.append({"system": si, "fifths": fifths, "items": its, **sp})
        measures += sys_measures

        # ---- chords above the staff ------------------------------------------------------
        for w in words:
            if 0 < top - w["bottom"] < 30:
                m = CHORD_RE.match(w["text"])
                if not m or not sys_measures:
                    continue
                mm = next((m_ for m_ in sys_measures if m_["lo"] < w["x0"] + 3 < m_["hi"]), None)
                if mm and mm["items"]:
                    tgt = min(mm["items"], key=lambda i: abs(i["x"] - w["x0"]))
                    r, a, q, b, ba = m.groups()
                    tgt["chords"].append({"root": FR_INDEX[r.lower().replace("é", "e")], "ra": _alt(a),
                                          "qual": q, "bass": None if not b else FR_INDEX[b.lower().replace("é", "e")],
                                          "ba": _alt(ba), "text": w["text"]})

        # ---- lyrics below the staff ------------------------------------------------------
        rows = {}
        for w in words:
            if bottom + 6 < w["top"] < bottom + 34:
                rows.setdefault(round(w["top"]), []).append(w)
        note_items = [i for i in items if i["kind"] == "note"]
        for verse, (_, row) in enumerate(sorted(rows.items()), start=1):
            row.sort(key=lambda w: w["x0"])
            ry = row[0]["top"]
            hy = [h for h in hyphens if abs(h["top"] - (ry + 6)) < 3]
            link = [any(row[i]["x1"] - 1.5 <= h["x0"] and h["x1"] <= row[i + 1]["x0"] + 1.5 for h in hy)
                    for i in range(len(row) - 1)]
            for syl, j in zip(row, _align([(w["x0"] + w["x1"]) / 2 for w in row],
                                          [n["x"] + 3.1 for n in note_items])):
                if j is not None:
                    note_items[j]["lyrics"][verse] = {"text": syl["text"], "idx": row.index(syl)}
            for n in note_items:
                ly = n["lyrics"].get(verse)
                if ly:
                    i = ly["idx"]
                    prev, nxt = (i > 0 and link[i - 1]), (i < len(link) and link[i])
                    ly["syl"] = "middle" if prev and nxt else "begin" if nxt else "end" if prev else "single"

        last_fifths = fifths

    return {"title": title, "lyricist": left, "composer": right, "measures": measures}


def _alt(a):
    return {"#": 1, "b": -1, None: 0, "": 0}[a]


def _align(sx, hx):
    """Monotonic one-to-one assignment of syllables to note heads (min total distance)."""
    S, H, INF = len(sx), len(hx), 1e18
    dp = [[0.0] * (H + 1)] + [[INF] * (H + 1) for _ in range(S)]
    for i in range(1, S + 1):
        for j in range(1, H + 1):
            dp[i][j] = min(dp[i][j - 1], dp[i - 1][j - 1] + abs(sx[i - 1] - hx[j - 1]))
    res, j = [None] * S, H
    for i in range(S, 0, -1):
        while j > 0 and dp[i][j] == dp[i][j - 1]:
            j -= 1
        if j == 0 or dp[i][j] >= INF:
            break
        res[i - 1], j = j - 1, j - 1
    return res


# ===========================================================================================
# 2. Transposition
# ===========================================================================================
def choose_dfifths(measures, semitones, prefer):
    """Pick the key-signature shift (in fifths) giving the simplest key signatures."""
    keys = {m["fifths"] for m in measures}
    best = None
    for k in range(-4, 5):
        d = 7 * semitones + 12 * k
        worst = max(abs(f + d) for f in keys)
        score = (worst > 7, worst, -d * prefer if prefer else abs(d), -d)
        if best is None or score < best[0]:
            best = (score, d)
    return best[1]


def transpose_pitch(letter, alter, octave, semitones, dfifths):
    nl = (letter + 4 * dfifths) % 7
    midi = 12 * (octave + 1) + LETTER_PC[letter] + alter + semitones
    o = round((midi - LETTER_PC[nl]) / 12) - 1
    return nl, midi - (12 * (o + 1) + LETTER_PC[nl]), o


def transpose_all(score, semitones, prefer=0):
    d = choose_dfifths(score["measures"], semitones, prefer)
    for m in score["measures"]:
        m["new_fifths"] = m["fifths"] + d
        for it in m["items"]:
            if it["kind"] == "note":
                it["tl"], it["ta"], it["to"] = transpose_pitch(it["letter"], it["alter"], it["octave"], semitones, d)
            for c in it["chords"]:
                c["tr"] = transpose_pitch(c["root"], c["ra"], 4, semitones, d)[:2]
                c["tb"] = None if c["bass"] is None else transpose_pitch(c["bass"], c["ba"], 4, semitones, d)[:2]
                c["out"] = FR_NAMES[c["tr"][0]] + ACC_TEXT[c["tr"][1]] + c["qual"] + (
                    "" if c["tb"] is None else "/" + FR_NAMES[c["tb"][0]] + ACC_TEXT[c["tb"][1]])
    return d


# ===========================================================================================
# 3. MusicXML
# ===========================================================================================
def key_alter(letter, fifths):
    if fifths > 0 and letter in SHARP_ORDER[:fifths]:
        return 1
    if fifths < 0 and letter in FLAT_ORDER[:-fifths]:
        return -1
    return 0


def to_musicxml(score, semitones):
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN" '
           '"http://www.musicxml.org/dtds/partwise.dtd">',
           '<score-partwise version="3.1">',
           f'<work><work-title>{escape(score["title"])}</work-title></work>',
           '<identification>'
           f'<creator type="lyricist">{escape(score["lyricist"])}</creator>'
           f'<creator type="composer">{escape(score["composer"])}</creator></identification>']
    sub = f"Transposed {semitones:+d} semitone{'s' if abs(semitones) != 1 else ''}" if semitones else ""
    for typ, txt, just, size in [("title", score["title"], "center", 22), ("subtitle", sub, "center", 11),
                                 ("lyricist", score["lyricist"], "left", 11),
                                 ("composer", score["composer"], "right", 11)]:
        if txt:
            out.append(f'<credit page="1"><credit-type>{typ}</credit-type>'
                       f'<credit-words justify="{just}" valign="top" font-size="{size}">{escape(txt)}</credit-words></credit>')
    out += ['<part-list><score-part id="P1"><part-name></part-name></score-part></part-list>', '<part id="P1">']

    prev_fifths = None
    for n, m in enumerate(score["measures"], start=1):
        first_in_system = n == 1 or m["system"] != score["measures"][n - 2]["system"]
        out.append(f'<measure number="{n}">')
        if first_in_system and n > 1:
            out.append('<print new-system="yes"/>')
        attrs = ""
        if n == 1:
            attrs += "<divisions>4</divisions>"
        if m["new_fifths"] != prev_fifths:
            attrs += f'<key><fifths>{m["new_fifths"]}</fifths></key>'
        if n == 1:
            attrs += '<time symbol="common"><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef>'
        if attrs:
            out.append(f"<attributes>{attrs}</attributes>")
        prev_fifths = m["new_fifths"]
        if m["fwd"]:
            out.append('<barline location="left"><bar-style>heavy-light</bar-style><repeat direction="forward"/></barline>')

        notes = [i for i in m["items"]]
        acc_state = {}
        for idx, it in enumerate(notes):
            for c in it["chords"]:
                out.append(f'<direction placement="above"><direction-type><words font-weight="bold">{escape(c["out"])}</words></direction-type></direction>')
            body = ""
            if it["kind"] == "rest":
                body = f'<rest/><duration>{int(it["dur"])}</duration><type>{TYPE_BY_DUR[it["base"]]}</type>'
            else:
                alter = f'<alter>{it["ta"]}</alter>' if it["ta"] else ""
                pkey = (it["tl"], it["to"])
                current = acc_state.get(pkey, key_alter(it["tl"], m["new_fifths"]))
                acc_xml = ""
                if it["ta"] != current:  # explicit accidental needed (not in key / not already shown in this bar)
                    acc_xml = f'<accidental>{ACC_NAME[it["ta"]]}</accidental>'
                acc_state[pkey] = it["ta"]
                body = (f'<pitch><step>{LETTERS[it["tl"]]}</step>{alter}<octave>{it["to"]}</octave></pitch>'
                        f'<duration>{int(it["dur"])}</duration><type>{TYPE_BY_DUR[it["base"]]}</type>'
                        + ("<dot/>" if it["dotted"] else "") + acc_xml)
                body += _beam_xml(notes, idx)
                for v, ly in sorted(it["lyrics"].items()):
                    body += (f'<lyric number="{v}"><syllabic>{ly["syl"]}</syllabic>'
                             f'<text>{escape(ly["text"])}</text></lyric>')
            out.append(f"<note>{body}</note>")
        if m["back"]:
            out.append('<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward"/></barline>')
        out.append("</measure>")
    out += ["</part>", "</score-partwise>"]
    return "\n".join(out)


def _beam_xml(items, i):
    it = items[i]
    if it["base"] >= 4 or not it["shapes"]:
        return ""
    prev = items[i - 1] if i > 0 else None
    nxt = items[i + 1] if i + 1 < len(items) else None

    def linked(a, b, level):
        return (a and b and a["kind"] == "note" and b["kind"] == "note"
                and len(a["shapes"]) >= level and len(b["shapes"]) >= level
                and a["shapes"][level - 1] == b["shapes"][level - 1])

    xml = ""
    for level in range(1, len(it["shapes"]) + 1):
        p, nx = linked(prev, it, level), linked(it, nxt, level)
        if p and nx:
            kind = "continue"
        elif nx:
            kind = "begin"
        elif p:
            kind = "end"
        elif level > 1:
            kind = "backward hook" if linked(prev, it, 1) else "forward hook"
        else:
            continue
        xml += f'<beam number="{level}">{kind}</beam>'
    return xml


# ===========================================================================================
# 4. PDF rendering
# ===========================================================================================
def render_pdf(xml, out_pdf):
    import cairosvg
    import verovio
    from pypdf import PdfWriter

    tk = verovio.toolkit()
    tk.setOptions({"pageWidth": 2100, "pageHeight": 2970, "scale": 70, "breaks": "encoded",
                   "header": "auto", "footer": "none", "pageMarginLeft": 120, "pageMarginRight": 120,
                   "pageMarginTop": 100, "pageMarginBottom": 100, "lyricSize": 4.2})
    tk.loadData(xml)
    writer = PdfWriter()
    for p in range(1, tk.getPageCount() + 1):
        buf = io.BytesIO()
        cairosvg.svg2pdf(bytestring=tk.renderToSVG(p).encode(), write_to=buf,
                         output_width=595 / .75, output_height=842 / .75)
        buf.seek(0)
        from pypdf import PdfReader
        writer.add_page(PdfReader(buf).pages[0])
    with open(out_pdf, "wb") as f:
        writer.write(f)


# ===========================================================================================
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf")
    ap.add_argument("-s", "--semitones", type=int, default=2)
    ap.add_argument("-o", "--output", help="output PDF (default: <input>_transposed.pdf)")
    ap.add_argument("--musicxml", help="also save the transposed MusicXML here")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--flats", action="store_true")
    g.add_argument("--sharps", action="store_true")
    a = ap.parse_args()

    score = extract(a.pdf)
    d = transpose_all(score, a.semitones, prefer=-1 if a.flats else 1 if a.sharps else 0)
    n_notes = sum(1 for m in score["measures"] for i in m["items"] if i["kind"] == "note")
    print(f"{len(score['measures'])} bars, {n_notes} notes, shift {a.semitones:+d} semitones "
          f"(key signatures {sorted({m['fifths'] for m in score['measures']})} -> "
          f"{sorted({m['new_fifths'] for m in score['measures']})})")
    for k, m in enumerate(score["measures"], 1):
        beats = sum(i["dur"] for i in m["items"]) / 4
        if abs(beats - 4) > 1e-6:
            print(f"  warning: bar {k} adds up to {beats} beats (expected 4)")
    xml = to_musicxml(score, a.semitones)
    if a.musicxml:
        open(a.musicxml, "w", encoding="utf-8").write(xml)
    out = a.output or re.sub(r"\.pdf$", "", a.pdf, flags=re.I) + "_transposed.pdf"
    render_pdf(xml, out)
    print("written:", out)


if __name__ == "__main__":
    main()
