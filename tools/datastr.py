"""Find the Japanese strings in River.exe's .data section and how each one is referenced.

For every candidate (NUL-terminated cp932 text with at least one double-byte character) it records:
  refs_code   VAs in .text whose relocated dword equals the string's VA (pointer operands)
  refs_data   VAs in .data/.rdata whose relocated dword equals the string's VA (pointer tables)
  room        bytes available in place: up to the next byte that is a pointer target or a non-NUL byte after the
              string's NUL padding (conservative)
Strings with no pointer are 'record' strings (fixed-size fields reached by index): room = field size when known.
"""
import re
import struct
from collections import defaultdict

import pefile

BASE = 0x400000
# Fixed-size record tables with no per-string pointers (VERIFIED by disassembly).
RECORD_TABLES = [
    # (first VA, last VA, stride, field size, name); "message" groups are 0x1008 apart with 4 fields of 0x400
    (0x4C3D58, 0x4E0A38 + 0x400, 0x1008, 0x400, "message"),  # group 0 = map 1 intro (VERIFIED: table base)
    (0x4E2F90, 0x4E2F90 + 64 * 31, 64, 64, "comment"),  # 31 resident comments (VERIFIED by dump)
    (0x4C2990, 0x4C2990 + 16 * 8, 16, 16, "maptitle"),
    (0x4E2C90, 0x4E2C90 + 16 * 4, 16, 16, "discovery"),
    (0x4E3B18, 0x4E3B18 + 0x100 * 4, 0x100, 0x100, "advisor"),  # 4 advisor self-introductions
    (0x4C37D0, 0x4C37D0 + 0x64 * 12, 0x64, None, "event"),  # field ends at the next non-zero byte
]
FULLWIDTH = re.compile("[\u3040-\u30ff\u4e00-\u9fff]")
JP = re.compile("[\u3000-\u30ff\u4e00-\u9fff\uff00-\uffef]")


# Byte runs that decode as cp932 but are not player text (VERIFIED by inspection 2026-12-06):
NOT_TEXT = {
    0x4C263C,  # "MS Gothic" font face name: patched by build.apply_code_font, not translated
    0x4E4F72,  # binary
    0x4E3F60,  # 91 7E 00 00 92 7E ... = a table of numbers
}


def field_off(rec, va):
    """Offset of va inside its fixed-size field."""
    return ((va - rec[0]) % rec[2]) % rec[3]


def relocs(pe):
    out = []
    for blk in pe.DIRECTORY_ENTRY_BASERELOC:
        for e in blk.entries:
            if e.type == 3:
                out.append(BASE + e.rva)
    return out


def scan(path):
    pe = pefile.PE(path)
    mem = pe.get_memory_mapped_image()
    data = next(s for s in pe.sections if s.Name.startswith(b".data"))
    d0 = BASE + data.VirtualAddress
    raw = data.get_data()[:data.SizeOfRawData]
    text = next(s for s in pe.sections if s.Name.startswith(b".text"))
    t0, t1 = BASE + text.VirtualAddress, BASE + text.VirtualAddress + text.Misc_VirtualSize

    targets = defaultdict(list)
    for loc in relocs(pe):
        v = struct.unpack_from("<I", mem, loc - BASE)[0]
        targets[v].append(loc)

    out = []
    p = 0
    while p < len(raw):
        if raw[p] == 0:
            p += 1
            continue
        e = raw.find(b"\0", p)
        if e < 0:
            break
        chunk = raw[p:e]
        va = d0 + p
        try:
            s = chunk.decode("cp932")
        except UnicodeDecodeError:
            s = None
        if s and JP.search(s) and all(c >= " " or c in "\r\n\t" for c in s):
            refs = targets.get(va, [])
            code = [r for r in refs if t0 <= r < t1]
            dat = [r for r in refs if not t0 <= r < t1]
            rec = next((t for t in RECORD_TABLES if t[0] <= va < t[1]), None)
            # room in place: through the NUL padding, stop at next pointer target or non-zero byte
            q = e + 1
            while q < len(raw) and raw[q] == 0 and (d0 + q) not in targets:
                q += 1
            # Never spill past the literal's own 4-byte-aligned slot: zero bytes after it can be separate
            # zero-initialised globals reached by base+offset (no reloc). Safety rule (HYPOTHESIS-driven).
            room = min(q - p, (len(chunk) + 1 + 3) & ~3)
            junk = (len(chunk) < 4 or len(FULLWIDTH.findall(s)) < 2
                    or any(0xE000 <= ord(c) <= 0xF8FF for c in s)
                    or (rec and rec[3] and field_off(rec, va)))  # record text starts at a field boundary
            # A pointer value can decode as half-width kana (e.g. D4 43 4E 00 = 0x004E43D4). VERIFIED: treating
            # 0x4E43DC as text and overwriting it crashed the game at startup (2026-12-06).
            dword = struct.unpack_from("<I", raw, p)[0] if p + 4 <= len(raw) else 0
            is_ptr = va % 4 == 0 and BASE <= dword < BASE + pe.OPTIONAL_HEADER.SizeOfImage
            pua = any(0xE000 <= ord(c) <= 0xF8FF for c in s)
            if va in NOT_TEXT or is_ptr or pua or (not refs and junk) or (refs and len(chunk) < 4 and not FULLWIDTH.search(s)):
                p = e + 1
                continue  # binary data that happens to decode as cp932
            if rec and rec[3] and (not refs or va == rec[0] or (rec[4] == "message" and field_off(rec, va) == 0)):
                # Field-structured table: always written in place. A code ref to a field start is the table
                # base the game indexes from (base + n*stride), so it must never be moved/repointed.
                # VERIFIED 2026-12-07: moving 0x4C3D58 (message group 0) turned every later advisor message to "????";
                # moving 0x4E3B18 (advisor greeting 0) made advisors 2-4 read past the new section and crash
                # (Choose Advisor, and maps 3-4 whose default advisor is 3 or 4).
                room = rec[3] - field_off(rec, va)
                code = dat = []
            kind = "code" if code else "table" if dat else ("record:" + rec[4]) if rec else "unref"
            out.append({"va": va, "text": s, "bytes": len(chunk), "room": room - 1, "kind": kind,
                        "refs": code + dat})
        p = e + 1
    return out


if __name__ == "__main__":
    import sys
    from collections import Counter
    rows = scan(sys.argv[1])
    print(Counter(r["kind"] for r in rows))
    for r in rows:
        if r["kind"] == "unref":
            print(hex(r["va"]), r["bytes"], r["text"][:40].encode("unicode_escape").decode()[:80])
