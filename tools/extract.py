"""Extract every piece of Japanese text from the original game files into a local workbook.

Usage: python -I tools/extract.py <River folder> <out workbook.json>
The workbook holds Japanese text and is written under work/ (git-ignored). The repo keeps only English
(translation/*.csv), keyed by the same IDs and tied to the source by jp_sha1.

IDs
  M<res>.<path>       menu item               D<res>.t / D<res>.<n>   dialog title / control n
  S<id>               string table entry      X<va>                   .data string
  Z<row>.<field>      Zukan.csv field         B<row>.<field>          Seibutu.csv field
  P<file>.<offset>    map file name field
"""
import hashlib
import json
import os
import re
import sys

import pefile

sys.path.insert(0, os.path.dirname(__file__))
import datastr  # noqa: E402
import resfmt  # noqa: E402

NONASCII = re.compile(r"[^\x00-\x7f]")


def sha(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def resources(pe, kind):
    for t in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id == kind:
            for e in t.directory.entries:
                for lang in e.directory.entries:
                    yield e.id, pe.get_data(lang.data.struct.OffsetToData, lang.data.struct.Size)


def extract(folder):
    out = []

    def add(id_, cat, jp, max_bytes=None, ctx=""):
        if jp and NONASCII.search(jp):
            out.append({"id": id_, "cat": cat, "jp": jp, "max_bytes": max_bytes, "ctx": ctx, "jp_sha1": sha(jp)})

    exe = os.path.join(folder, "River.exe")
    pe = pefile.PE(exe)
    for rid, b in resources(pe, 4):
        m = resfmt.parse_menu(b)
        for path, it in resfmt.walk_menu(m["items"]):
            add(f"M{rid}." + ".".join(map(str, path)), "menu", it.text, ctx=f"id={it.id}")
    for rid, b in resources(pe, 5):
        d = resfmt.parse_dialog(b)
        add(f"D{rid}.t", "dialog", d.title, ctx=f"{d.cx}x{d.cy} dlu")
        for n, it in enumerate(d.items):
            if isinstance(it.title, str):
                cls = it.cls if isinstance(it.cls, str) else {0x80: "button", 0x81: "edit", 0x82: "static",
                                                              0x83: "listbox", 0x85: "combo"}.get(it.cls, it.cls)
                add(f"D{rid}.{n}", "dialog", it.title, ctx=f"{cls} id={it.id} {it.cx}x{it.cy} dlu")
    for rid, b in resources(pe, 6):
        for i, s in enumerate(resfmt.parse_strings(b)[:16]):
            add(f"S{(rid - 1) * 16 + i}", "string", s)
    for r in datastr.scan(exe):
        add(f"X{r['va']:06X}", "data:" + r["kind"], r["text"], r["room"], ctx=f"refs={len(r['refs'])}")

    data = os.path.join(folder, "Data")
    for name, prefix in (("Zukan.csv", "Z"), ("Seibutu.csv", "B")):
        for line in open(os.path.join(data, name), encoding="cp932").read().splitlines():
            f = line.split(",")
            for n, v in enumerate(f[1:], start=1):
                add(f"{prefix}{f[0]}.{n}", "csv:" + name, v.strip())
    for name in ("Map210.dat", "Map310.dat"):
        raw = open(os.path.join(data, name), "rb").read()
        for m in re.finditer(rb"(?:[\x81-\x9f\xe0-\xfc][\x40-\xfc]){2,}", raw[:4096]):
            add(f"P{name[3:6]}.{m.start()}", "mapdat", m.group().decode("cp932"), 30, ctx="31-byte field")
    return out


if __name__ == "__main__":
    rows = extract(sys.argv[1])
    os.makedirs(os.path.dirname(sys.argv[2]) or ".", exist_ok=True)
    json.dump(rows, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    from collections import Counter
    print(len(rows), "entries", Counter(r["cat"] for r in rows))
    print(len({r["jp"] for r in rows}), "unique Japanese strings;",
          sum(len(r["jp"]) for r in rows), "characters")
