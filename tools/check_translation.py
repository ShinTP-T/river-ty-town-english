"""Validate translation/*.csv against the source text extracted by tools/extract.py.

usage: python -I tools/check_translation.py [--river <disc River folder>] [--workbook <workbook.json>] [file.csv ...]
       (--river is required; the workbook defaults to build/check/workbook.json as written by tools/release.py;
        files default to all translation/*.csv except help.csv)

Errors (must fix): non-ASCII, hard byte limits, % format specifiers, menu tab/shortcut, MFC prompt \\n parts,
Seibutu.csv name/order/family limits and commas, Zukan name limit and per-species total, Zukan/Seibutu name match.
Warnings: dialog text wider than its control (measured with GDI in the real dialog font), lost & accelerator.
"""
import csv
import ctypes as C
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FMT = re.compile(r"%[-+ #0]*\d*(?:\.\d+)?[hlI]*[a-zA-Z%]")
SOFT = ("data:code", "data:table")  # relocated by the build when longer


def unescape(s):
    return s.replace("\\r", "\r").replace("\\n", "\n").replace("\\t", "\t")


# ------------------------------------------------------------------ GDI measurement in the dialog font
g, u = C.windll.gdi32, C.windll.user32
g.CreateFontW.restype = C.c_void_p
g.CreateFontW.argtypes = [C.c_int] * 5 + [C.c_uint] * 8 + [C.c_wchar_p]
u.GetDC.restype = C.c_void_p
g.SelectObject.restype = C.c_void_p
g.SelectObject.argtypes = [C.c_void_p, C.c_void_p]
g.GetTextExtentPoint32W.argtypes = [C.c_void_p, C.c_wchar_p, C.c_int, C.c_void_p]


class SIZE(C.Structure):
    _fields_ = [("cx", C.c_long), ("cy", C.c_long)]


_dc = u.GetDC(None)
_font = g.CreateFontW(-9, 0, 0, 0, 400, 0, 0, 0, 0, 0, 0, 0, 0, "Microsoft Sans Serif")  # 7 pt at 96 dpi
g.SelectObject(_dc, _font)


def px(text):
    s = SIZE()
    t = text.replace("&&", "\0").replace("&", "").replace("\0", "&")
    g.GetTextExtentPoint32W(_dc, t, len(t), C.byref(s))
    return s.cx


RIVER = None  # the River folder of your own disc: --river
WORKBOOK = os.path.join(ROOT, "build", "check", "workbook.json")


def widened_widths(tr):
    """Run the build's widening step on the original dialogs with the current English; return {id: cx}."""
    import pefile
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import dlgfit
    import resfmt
    exe = os.path.join(RIVER, "River.exe")
    pe = pefile.PE(exe)
    out = {}
    for t in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id != 5:
            continue
        for e in t.directory.entries:
            ds = e.directory.entries[0].data.struct
            d = resfmt.parse_dialog(pe.get_data(ds.OffsetToData, ds.Size))
            for n, it in enumerate(d.items):
                if isinstance(it.title, str) and f"D{e.id}.{n}" in tr:
                    it.title = tr[f"D{e.id}.{n}"]
            dlgfit.widen(d, f"D{e.id}")
            for n, it in enumerate(d.items):
                out[f"D{e.id}.{n}"] = it.cx
    return out


WIDE = {}


def fit_warning(ctx, en, id_=None):
    m = re.match(r"(\w+) id=(-?\d+) (\d+)x(\d+) dlu", ctx or "")
    if not m:
        return None
    cls, cx, cy = m.group(1), int(m.group(3)), int(m.group(4))
    cx = WIDE.get(id_, cx)  # width after the build's widening step
    width = cx * 6 // 4  # dialog base unit X = 6 px (VERIFIED: MS Gothic 9 == MS Sans Serif 7)
    lines_avail = max(1, (cy * 12 // 8) // 12)
    if cls == "button":
        pad = 14 if cy <= 10 else 8  # check/radio box, or push-button margins (HYPOTHESIS, conservative)
        width -= pad
    lines = en.split("\n")
    if cls == "static" and lines_avail > 1 and len(lines) == 1:
        # word-wrapped static: rough total-width check
        if px(en) > width * lines_avail * 0.92:
            return f"wraps to more than {lines_avail} lines ({px(en)}px in {lines_avail}x{width}px)"
        return None
    worst = max(px(l.rstrip("\r")) for l in lines)
    if worst > width:
        return f"{worst}px wider than control ({width}px, {cls} {cx}x{cy} dlu)"
    return None


def main(args):
    global RIVER, WORKBOOK
    paths = []
    while args:
        a = args.pop(0)
        if a == "--river":
            RIVER = args.pop(0)
        elif a == "--workbook":
            WORKBOOK = args.pop(0)
        else:
            paths.append(a)
    if not RIVER:
        raise SystemExit("pass --river <the River folder of your own disc>")
    src = {r["id"]: r for r in json.load(open(WORKBOOK, encoding="utf-8"))}
    # help.csv is checked by tools/helpdoc.py (its ids come from RIVER.HLP, not the exe workbook)
    paths = paths or [p for p in sorted(glob.glob(os.path.join(ROOT, "translation", "*.csv")))
                      if os.path.basename(p) != "help.csv"]
    tr, errors, warns = {}, [], []
    for path in sorted(glob.glob(os.path.join(ROOT, "translation", "*.csv"))):
        for row in csv.DictReader(open(path, encoding="utf-8", newline="")):
            tr[row["id"]] = unescape(row["en"])
    WIDE.update(widened_widths(tr))
    checked = set()
    for path in paths:
        for row in csv.DictReader(open(path, encoding="utf-8", newline="")):
            i, en = row["id"], unescape(row["en"])
            checked.add(i)
            if any(c in row["en"] + row.get("notes", "") for c in "\r\n"):
                errors.append(f"{i}: raw line break in the CSV cell; write it as the escape \\r\\n")
            r = src.get(i)
            if r is None:
                # allowed: an added English title for a dialog whose original title is empty (build: text.added)
                if not (re.fullmatch(r"D\d+\.t", i) and not row.get("jp_sha1") and row.get("notes", "").startswith("added")):
                    errors.append(f"{i}: id not in the source (stale?)")
                continue
            jp, cat = r["jp"], r["cat"]
            bad = sorted({c for c in en if not (" " <= c <= "~" or c in "\r\n\t")})
            if bad:
                errors.append(f"{i}: non-ASCII {bad!r}")
            if r["max_bytes"] is not None and cat not in SOFT and len(en) > r["max_bytes"]:
                errors.append(f"{i}: {len(en)} bytes > hard limit {r['max_bytes']}: {en!r}")
            conv = lambda t: [re.sub(r"^%[-+ #0]*\d*(?:\.\d+)?", "%", x) for x in FMT.findall(t)]  # noqa: E731
            if conv(jp) != conv(en):  # same conversions in the same order (padding/width may differ)
                errors.append(f"{i}: format specifiers must match in order: JP {FMT.findall(jp)} EN {FMT.findall(en)}")
            if "\t" in jp and "\t" not in en:
                errors.append(f"{i}: menu shortcut column (\\t) lost")
            if cat == "string" and "\n" in jp and jp.count("\n") != en.count("\n"):
                errors.append(f"{i}: MFC prompt needs {jp.count(chr(10))} \\n separators")
            if "&" in jp.replace("&&", "") and "&" not in en:
                warns.append(f"{i}: & accelerator lost")
            if cat == "dialog":
                w = fit_warning(r["ctx"], en, i)
                if w:
                    warns.append(f"{i}: {w}: {en!r}")
            if cat == "csv:Seibutu.csv":
                field = int(i.split(".")[1])
                lim = 31 if field == 1 else 15
                if len(en) > lim:
                    errors.append(f"{i}: Seibutu field {field} max {lim} bytes: {en!r}")
                if "," in en:
                    errors.append(f"{i}: no commas in Seibutu.csv")
                if field == 1 and tr.get("Z" + i[1:]) not in (None, en):
                    errors.append(f"{i}: name must equal Z{i[1:]} ({tr.get('Z' + i[1:])!r})")
            if cat == "csv:Zukan.csv" and i.endswith(".1") and len(en) > 63:
                errors.append(f"{i}: Zukan name max 63 bytes")
    # Zukan per-species totals (name + sci + prose + separators <= 1023; keep a margin)
    species = {}
    for i, r in src.items():
        if r["cat"] == "csv:Zukan.csv":
            sid = i[1:].split(".")[0]
            species.setdefault(sid, 0)
            species[sid] += len(tr.get(i, r["jp"])) + 2
    for sid, n in species.items():
        if n + 64 > 1000 and any(k.startswith(f"Z{sid}.") for k in checked):
            errors.append(f"Z{sid}: species text ~{n + 64} bytes, game truncates at 1023 (keep under ~1000)")
    for w in warns:
        print("warn ", w)
    for e in errors:
        print("ERROR", e)
    print(f"{len(checked)} rows checked, {len(errors)} errors, {len(warns)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
