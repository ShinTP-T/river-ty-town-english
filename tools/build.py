"""Build the English River-ty Town files from the original disc files and translation/*.csv.

Usage:
  python -I tools/build.py <original River folder> <out folder> [--pseudo] [--report report.txt]

Steps (all verified against the original bytes):
  1. compat_patch.build()                     modern-Windows fixes
  2. menus, dialogs, string tables           rebuilt in English; dialog font -> Microsoft Sans Serif 7 (same units as
                                              MS Gothic 9, VERIFIED with GDI); changed resources go to a new section
  3. .data strings                            in place if they fit, else moved to the new section and every
                                              relocated pointer to them rewritten; record strings must fit their field
  4. code font                                face name -> Tahoma, both code fonts -> ANSI_CHARSET
  5. data files                               Zukan.csv, Seibutu.csv, Map210/310.dat
--pseudo fills every string with same-length placeholder text to find layout limits before translating.
"""
import argparse
import csv
import glob
import hashlib
import os
import re
import shutil
import struct
import sys

import pefile

sys.path.insert(0, os.path.dirname(__file__))
import compat_patch  # noqa: E402
import datastr  # noqa: E402
import money  # noqa: E402
import image_specs  # noqa: E402
import imgtext  # noqa: E402
import imgpaint  # noqa: E402
import dlgfit  # noqa: E402
import extract  # noqa: E402
import helpdoc  # noqa: E402
import resfmt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = 0x400000
# Dialog font: same dialog base units as MS Gothic 9pt (6x12 px at 96 dpi with MulDiv rounding, VERIFIED with GDI),
# so every dialog keeps its exact pixel layout. Candidates that match: Verdana 7, Microsoft Sans Serif 7.
DIALOG_FACE = "Microsoft Sans Serif"
DIALOG_PT = 7
CODE_FACE = b"Tahoma"
NEW_SECTION = b".rtxt"


# ------------------------------------------------------------------ translations
def unescape(s: str) -> str:
    return s.replace("\\r", "\r").replace("\\n", "\n").replace("\\t", "\t")


def load_translations():
    tr = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "translation", "*.csv"))):
        with open(path, encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f)
            if "id" not in (rd.fieldnames or []):
                continue  # not a translation table
            for row in rd:
                if row.get("en"):
                    tr[row["id"]] = (unescape(row["en"]), row.get("jp_sha1", ""))
    return tr


def pseudo(jp: str) -> str:
    """Same-byte-length placeholder: every double-byte character -> two letters, half-width kana -> one."""
    out, k = [], 0
    for ch in jp:
        if ord(ch) < 0x80:
            out.append(ch)
            continue
        n = len(ch.encode("cp932", "replace"))
        out.append("Wmxy"[k % 4:k % 4 + n] if n <= 2 else "W" * n)
        k += 1
    return "".join(out)


# ------------------------------------------------------------------ PE helpers
class PE:
    def __init__(self, data: bytes):
        self.b = bytearray(data)
        self.pe = pefile.PE(data=bytes(data))
        self.extra = bytearray()  # content of the new section
        self.has_code = False      # set by alloc_code: the section is then also executable
        oh = self.pe.OPTIONAL_HEADER
        last = self.pe.sections[-1]
        self.sect_rva = (last.VirtualAddress + last.Misc_VirtualSize + oh.SectionAlignment - 1) & ~(oh.SectionAlignment - 1)

    def alloc(self, data: bytes, align=4) -> int:
        """Place bytes in the new section, return their RVA."""
        while len(self.extra) % align:
            self.extra += b"\0"
        rva = self.sect_rva + len(self.extra)
        self.extra += data
        return rva

    def alloc_code(self, build) -> int:
        """Place code in the new section; build(va) -> bytes (so rel32 operands can be computed). Returns the VA."""
        while len(self.extra) % 16:
            self.extra += b"\xcc"
        va = BASE + self.sect_rva + len(self.extra)
        self.extra += build(va)
        self.has_code = True
        return va

    def off(self, rva):
        return self.pe.get_offset_from_rva(rva)

    def finish(self) -> bytes:
        pe, oh = self.pe, self.pe.OPTIONAL_HEADER
        fa, sa = oh.FileAlignment, oh.SectionAlignment
        if not self.extra:
            return bytes(self.b)
        hdr_off = pe.sections[-1].get_file_offset() + 40
        if hdr_off + 40 > pe.sections[0].PointerToRawData:
            raise SystemExit("no room for a section header")
        raw_ptr = (len(self.b) + fa - 1) & ~(fa - 1)
        raw = bytes(self.extra) + b"\0" * (-len(self.extra) % fa)
        hdr = struct.pack("<8sIIIIIIHHI", NEW_SECTION, len(self.extra), self.sect_rva, len(raw), raw_ptr,
                          0, 0, 0, 0, 0xE0000060 if self.has_code else 0xC0000040)  # (code,) data, r/w(/x)
        self.b[hdr_off:hdr_off + 40] = hdr
        self.b += b"\0" * (raw_ptr - len(self.b)) + raw
        fh = pe.FILE_HEADER.get_file_offset()
        struct.pack_into("<H", self.b, fh + 2, pe.FILE_HEADER.NumberOfSections + 1)
        size_image = (self.sect_rva + len(self.extra) + sa - 1) & ~(sa - 1)
        struct.pack_into("<I", self.b, oh.get_file_offset() + 56, size_image)
        return bytes(self.b)


# ------------------------------------------------------------------ steps
# Side-by-side manifest next to River.exe (the exe has none embedded, so Windows reads this file): common controls v6,
# i.e. themed buttons. Unthemed radio/check glyphs are drawn ~25 px wide in 15-px controls on Windows 10/11 and look
# squashed (the original Japanese build does the same); themed ones draw correctly. VERIFIED 2026-12-07 by a full
# menu/dialog sweep with and without it. No DPI settings here: Windows keeps scaling the game as before.
MANIFEST = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity type="win32" name="RiverTyTown.English" version="1.0.0.0" processorArchitecture="x86"/>
  <dependency>
    <dependentAssembly>
      <assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0"
                        processorArchitecture="x86" publicKeyToken="6595b64144ccf1df" language="*"/>
    </dependentAssembly>
  </dependency>
</assembly>
"""


def apply_images(p: PE, log):
    """Redraw baked-in Japanese labels in bitmap resources (same size, so in place). See tools/image_specs.py."""
    for t in p.pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id != 2:
            continue
        for e in t.directory.entries:
            if e.id not in image_specs.RESOURCE_BITMAPS and e.id not in image_specs.PAINT_BITMAPS:
                continue
            ds = e.directory.entries[0].data.struct
            o = p.off(ds.OffsetToData)
            if e.id in image_specs.RESOURCE_BITMAPS:
                new = imgtext.apply_specs(bytes(p.b[o:o + ds.Size]), image_specs.RESOURCE_BITMAPS[e.id],
                                          image_specs.FACE, image_specs.PX, image_specs.INK, image_specs.BG)
            else:
                new = imgpaint.apply(bytes(p.b[o:o + ds.Size]), image_specs.PAINT_BITMAPS[e.id])
            assert len(new) == ds.Size
            p.b[o:o + ds.Size] = new
            log.append(f"bitmap {e.id}")


def apply_resources(p: PE, text, log):
    for t in p.pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id not in (4, 5, 6):
            continue
        for e in t.directory.entries:
            for lang in e.directory.entries:
                ds = lang.data.struct
                orig = p.pe.get_data(ds.OffsetToData, ds.Size)
                if t.id == 4:
                    m = resfmt.parse_menu(orig)
                    for path, it in resfmt.walk_menu(m["items"]):
                        it.text = text(f"M{e.id}." + ".".join(map(str, path)), it.text)
                    new = resfmt.build_menu(m)
                elif t.id == 5:
                    d = resfmt.parse_dialog(orig)
                    d.title = text(f"D{e.id}.t", d.title) or text.added(f"D{e.id}.t") or ""
                    for n, it in enumerate(d.items):
                        if isinstance(it.title, str):
                            it.title = text(f"D{e.id}.{n}", it.title)
                    if d.font and not d.font[4].isascii():
                        ps, wt, it_, cs, face = d.font
                        d.font = (DIALOG_PT if ps == 9 else ps, wt, it_, 0 if cs is not None else None, DIALOG_FACE)
                    log.extend(dlgfit.widen(d, f"D{e.id}"))
                    new = resfmt.build_dialog(d)
                else:
                    lst = resfmt.parse_strings(orig)
                    for i in range(16):
                        if lst[i]:
                            lst[i] = text(f"S{(e.id - 1) * 16 + i}", lst[i])
                    new = resfmt.build_strings(lst)
                if new != orig:
                    if len(new) <= ds.Size:
                        o = p.off(ds.OffsetToData)
                        p.b[o:o + ds.Size] = new + b"\0" * (ds.Size - len(new))
                    else:
                        rva = p.alloc(new)
                        struct.pack_into("<I", p.b, ds.get_file_offset(), rva)
                    struct.pack_into("<I", p.b, ds.get_file_offset() + 4, len(new))
                    log.append(f"res {t.id}/{e.id}: {ds.Size} -> {len(new)} bytes")


def encode(s: str, id_: str) -> bytes:
    try:
        return s.encode("ascii")
    except UnicodeEncodeError:
        raise SystemExit(f"{id_}: English text must be ASCII: {s!r}")


def apply_data(p: PE, rows, text, log, errors):
    for r in rows:
        id_ = f"X{r['va']:06X}"
        en = text(id_, r["text"])
        if en == r["text"]:
            continue
        b = encode(en, id_) if not text.keep_jp(id_) else en.encode("cp932")
        o = p.off(r["va"] - BASE)
        if len(b) <= r["room"]:
            p.b[o:o + r["bytes"] + 1] = b"\0" * (r["bytes"] + 1)
            p.b[o:o + len(b)] = b
            p.b[o + len(b)] = 0
        elif r["refs"]:
            va = BASE + p.alloc(b + b"\0")
            for ref in r["refs"]:
                ro = p.off(ref - BASE)
                assert struct.unpack_from("<I", p.b, ro)[0] == r["va"], hex(ref)
                struct.pack_into("<I", p.b, ro, va)
            log.append(f"{id_}: moved ({len(b)} > {r['room']}), {len(r['refs'])} refs")
        else:
            errors.append(f"{id_} [{r['kind']}] {len(b)} bytes > field room {r['room']}: {en!r}")


def apply_code_font(p: PE):
    o = p.off(0x4C263C - BASE)
    old = b'\x82l\x82r \x83S\x83V\x83b\x83N' + b"\0"  # "MS Gothic" in cp932
    assert bytes(p.b[o:o + len(old)]) == old
    p.b[o:o + len(old)] = CODE_FACE.ljust(len(old), b"\0")
    o = p.off(0x415AF7 - BASE)  # mov byte ptr [ebx+0x103], 0x80  (lfCharSet = SHIFTJIS_CHARSET)
    ins = bytes(p.b[o:o + 7])
    assert ins[-1] == 0x80, ins.hex()
    p.b[o + 6] = 0x00  # ANSI_CHARSET (DEFAULT_CHARSET would pick a CJK font on CJK system locales; text is ASCII)
    o = p.off(0x41606A - BASE)  # mov byte ptr [esp+0x37], 1  (second code font: lfCharSet = DEFAULT_CHARSET)
    assert bytes(p.b[o:o + 5]) == bytes.fromhex("c644243701"), bytes(p.b[o:o + 5]).hex()
    p.b[o + 4] = 0x00


SEIBUTU_FMT = b"%d,%31[^,],%15[^,],%15[^,]" + b",%d" * 30 + b"\0"


def apply_csv_patches(p: PE):
    """Let English names and prose use spaces and commas (all VERIFIED by disassembly, 2026-12-07).

    Zukan.csv loader (0x44f750): fields split at ASCII ',' (cmp eax,0x2c at 0x44f826) -> split at TAB instead;
    the build writes Zukan.csv tab-separated, so English prose may contain commas.
    Seibutu.csv loader (0x4059a0): turns every ',' into ' ' (0x405a84) and reads names with sscanf "%s", so a
    name with a space would shift all 30 numbers after it. Keep the commas and read with a comma-separated,
    length-bounded format (name char[32] at +0x0c, order char[16] at +0x2c, family char[16] at +0x3c).
    """
    o = p.off(0x44F828 - BASE)
    assert bytes(p.b[o - 2:o + 1]) == b"\x83\xf8\x2c"
    p.b[o] = 0x09
    o = p.off(0x405A84 - BASE)
    assert bytes(p.b[o:o + 3]) == b"\xc6\x00\x20"
    p.b[o + 2] = 0x2C  # write the comma back: a no-op
    o = p.off(0x405B6C - BASE)
    assert bytes(p.b[o:o + 5]) == b"\x68\x68\x24\x4c\x00"
    va = BASE + p.alloc(SEIBUTU_FMT)
    p.b[o + 1:o + 5] = va.to_bytes(4, "little")  # operand already covered by a reloc entry
    apply_guide_format_reset(p)
    apply_found_list(p)
    apply_wildlife_list(p)
    apply_survey_list(p)
    apply_watch_values(p)


WATCH_ENV_MID = b"Fair\0"
MAPDAT_COPIES = {0x11: 0xE1D9E, 0x31: 0xE7DBF}  # Map210/310.dat header name field -> its copy in the town record


def apply_watch_values(p: PE):
    """Watch Window: the label (in bitmap 268) and the value (drawn right-aligned by the game, Tahoma 11 px) share a
    96-px row, so every row's longest value must fit beside its label (VERIFIED 2026-12-07 by measuring a screenshot:
    label from x 189, values end at 285.5). "Average" (X4E283C) is shared by the Environment, Water and Approval rows;
    the Environment row (Clean / Fair / Dirty / Filthy) gets its own shorter word: `push 0x4E283C` at 0x44373E (one of
    the CString initialisers at 0x4436xx-0x4438dd) points to a new string instead.
    """
    o = p.off(0x44373E - BASE)
    assert bytes(p.b[o:o + 5]) == b"\x68\x3c\x28\x4e\x00", bytes(p.b[o:o + 5]).hex()
    va = BASE + p.alloc(WATCH_ENV_MID)
    p.b[o + 1:o + 5] = va.to_bytes(4, "little")
    apply_slot_label(p)
    apply_budget_grid(p)
    apply_message_margins(p)


def apply_message_margins(p: PE):
    """Advisor's / Engineer's / Accountant's / Residents' message window (0x433E10): the text was wrapped in a 244-px
    rect (x 143..387) and the white panel is that rect inflated by only 3 px, so English lines ran into the panel's
    right and bottom edges (VERIFIED on screen 2026-12-07; Japanese wrapped per character and looked the same).
    Text now wraps at 236 px (x 145..381) and the panel is inflated by 5 px: panel x 140..386 (left edge unchanged,
    clear of the portrait), 5-px margins all round. Window height is still text + 16 (0x433FD9), so it fits.
    """
    for va, old, new in (
        (0x433EA3, "c7442410" "8f000000", "c7442410" "91000000"),               # rect.left 143 -> 145
        (0x433EBE, "c7442420" "83010000", "c7442420" "7d010000"),               # rect.right 387 -> 381
        (0x433EE8, "3d" "f4000000", "3d" "ec000000"),                           # min width 244 -> 236
        (0x433EF3, "05" "f4000000", "05" "ec000000"),
        (0x433F0C, "6a03" "6a03", "6a05" "6a05"),                               # InflateRect(panel, 5, 5)
    ):
        o = p.off(va - BASE)
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        assert bytes(p.b[o:o + len(old)]) == old, (hex(va), bytes(p.b[o:o + len(old)]).hex())
        p.b[o:o + len(new)] = new


def apply_budget_grid(p: PE):
    """Budget Window cost grid (Construction / Removal / Maintenance rows and Total): each cell is drawn right-aligned
    into a 116-px box while the columns are 96 px apart, so "104.0 million yen" and "10.00 million yen" side by side
    were only ~7 px apart (VERIFIED on screen 2026-12-07). The two grid loops get an empty suffix instead of " yen"
    (X4C2688). Not NULL: the drawer 0x419ef0 builds the shown text as number + suffix only when the suffix pointer is
    set (0x41a1e9), so NULL would draw nothing. The heading in bitmap 221 says "Facility Costs (yen)" instead; the
    summary lines below the grid keep "yen".
    """
    va = BASE + p.alloc(b"\0")
    for site in (0x4153E9, 0x415471):
        o = p.off(site - BASE)
        assert p.b[o] == 0x68, hex(site)  # push imm32: X4C2688 (the translation may have moved the string)
        rva = int.from_bytes(p.b[o + 1:o + 5], "little") - BASE
        if rva >= p.sect_rva:  # moved into the new section
            cur = bytes(p.extra[rva - p.sect_rva:rva - p.sect_rva + 5])
        else:
            cur = bytes(p.b[p.off(rva):p.off(rva) + 5])
        assert cur == b" yen\0", (hex(site), cur)
        p.b[o + 1:o + 5] = va.to_bytes(4, "little")


def apply_slot_label(p: PE):
    """Save/Open slot lists: used slots read "000: Keihin City" like the empty "001: -- Empty --" (the game joined
    number and name with ":" at 0x4E25DC). Only the two list builders (0x43cb04 save, 0x466b45 open) get ": "; the
    other users of ":" (0x43d2a8, 0x4672a8) build drive names ("c:") for the folder list (VERIFIED by disassembly).
    """
    va = BASE + p.alloc(b": \0")
    for site in (0x43CB04, 0x466B45):
        o = p.off(site - BASE)
        assert bytes(p.b[o:o + 5]) == b"\x68\xdc\x25\x4e\x00", hex(site)
        p.b[o + 1:o + 5] = va.to_bytes(4, "little")


def apply_found_list(p: PE):
    """Wildlife Found list (filled by 0x44a630): tab-separated rows + list tab stops instead of space padding.

    Row format 0x4E2CB0 "%-28s %8d    %s" (name, count, status; for MS Gothic) -> "%s\\t%d\\t%s". Its CString::Format
    call at 0x44a6b0 goes through a cave in the new section that first sends LB_SETTABSTOPS (stops in
    tools/dlgfit.FOUND_TABS) to list 1111; the dialog build sets LBS_USETABSTOPS. Fixed image base (no ASLR,
    DllCharacteristics 0), so the cave's absolute operands need no reloc entries.
    """
    o = p.off(0x4E2CB0 - BASE)
    assert bytes(p.b[o:o + 16]) == b"%-28s %8d    %s\0"
    p.b[o:o + 16] = b"%s\t%d\t%s".ljust(16, b"\0")
    tabs = BASE + p.alloc(struct.pack("<2i", *dlgfit.FOUND_TABS))

    def build(cave):
        code = bytearray()

        def rel(op, t):
            code.extend(op + (t - (cave + len(code) + 5)).to_bytes(4, "little", signed=True))
        code += b"\x60"                                    # pushad
        code += b"\x8b\x4d\xec"                            # mov ecx,[ebp-0x14]   ; the dialog
        code += b"\x68" + (0x457).to_bytes(4, "little")    # push 1111
        rel(b"\xe8", 0x484BEF)                             # call CWnd::GetDlgItem
        code += b"\x68" + tabs.to_bytes(4, "little")       # push tabs
        code += b"\x6a\x02"                                # push 2
        code += b"\x68" + (0x192).to_bytes(4, "little")    # push LB_SETTABSTOPS
        code += b"\xff\x70\x1c"                            # push [eax+0x1c]       ; HWND
        code += b"\xff\x15" + (0x4F4DB8).to_bytes(4, "little")  # call [SendMessageA]
        code += b"\x61"                                    # popad
        rel(b"\xe9", 0x47E8A7)                             # jmp CString::Format
        return bytes(code)
    cave = p.alloc_code(build)
    o = p.off(0x44A6B0 - BASE)
    assert p.b[o] == 0xE8
    p.b[o + 1:o + 5] = (cave - (0x44A6B0 + 5)).to_bytes(4, "little", signed=True)


def apply_survey_list(p: PE):
    """Residents' Views Survey Results (D10519, filled by 0x45cdfc): rows "%-32s             %10d" (space padding for
    a fixed-width font, ragged in the dialog font) -> "%s\\t%d", and the LB_ADDSTRING call at 0x45ce8a goes through a
    cave that first sends LB_SETTABSTOPS (dlgfit.SURVEY_TABS) to the same list (VERIFIED by disassembly 2026-12-07).
    At the call: [esp] = hwnd, msg, wparam, lparam (stdcall SendMessageA through the IAT slot 0x4F4DB8).
    """
    o = p.off(0x4E3750 - BASE)
    old = b"%-32s             %10d\0"
    assert bytes(p.b[o:o + len(old)]) == old
    p.b[o:o + len(old)] = b"%s\t%d".ljust(len(old), b"\0")
    tabs = BASE + p.alloc(struct.pack(f"<{len(dlgfit.SURVEY_TABS)}i", *dlgfit.SURVEY_TABS))

    def build(va):
        c = bytearray(b"\x60")                                   # pushad
        c += b"\x68" + tabs.to_bytes(4, "little")                # push tabs
        c += b"\x6a" + bytes([len(dlgfit.SURVEY_TABS)])          # push n
        c += b"\x68" + (0x192).to_bytes(4, "little")             # push LB_SETTABSTOPS
        c += b"\xff\x74\x24\x30"                                 # push [esp+0x30]  (hwnd: 0x20 pushad + 0xC + ret)
        c += b"\xff\x15" + (0x4F4DB8).to_bytes(4, "little")      # call [SendMessageA]
        c += b"\x61"                                             # popad
        c += b"\xff\x25" + (0x4F4DB8).to_bytes(4, "little")      # jmp [SendMessageA]  (the original LB_ADDSTRING)
        return bytes(c)
    cave = p.alloc_code(build)
    o = p.off(0x45CE8A - BASE)
    assert bytes(p.b[o:o + 6]) == bytes.fromhex("ff15b84d4f00")
    p.b[o:o + 6] = b"\xe8" + (cave - 0x45CE8F).to_bytes(4, "little", signed=True) + b"\x90"


def apply_wildlife_list(p: PE):
    """Wildlife List (D10140, rows added by the loop ending 0x44527b): same fix as apply_found_list.

    Row format 0x4E2B34 "%-30s %9d(%9d)  %s %s" (name, count, previous count, found date, last-seen date) ->
    "%s\\t%d\\t%d\\t%s\\t%s"; the sprintf call at 0x445252 goes through a cave (in the new section) that first sends
    LB_SETTABSTOPS to list 1106 via CWnd::SendDlgItemMessage (ebx = the dialog in this loop).
    """
    o = p.off(0x4E2B34 - BASE)
    old = b"%-30s %9d(%9d)  %s %s\x00"
    assert bytes(p.b[o:o + len(old)]) == old
    p.b[o:o + len(old)] = b"%s\t%d\t%d\t%s\t%s".ljust(len(old), b"\x00")
    tabs = BASE + p.alloc(struct.pack("<4i", *dlgfit.LIST_TABS))

    def build(va):
        c = bytearray(b"\x60")                              # pushad
        c += b"\x68" + tabs.to_bytes(4, "little")           # push tabs
        c += b"\x6a" + bytes([len(dlgfit.LIST_TABS)])       # push n
        c += b"\x68" + (0x192).to_bytes(4, "little")        # push LB_SETTABSTOPS
        c += b"\x68" + (0x452).to_bytes(4, "little")        # push 1106
        c += b"\x89\xd9"                                    # mov ecx,ebx
        c += b"\xe8" + (0x484C15 - (va + len(c) + 5)).to_bytes(4, "little", signed=True)  # SendDlgItemMessage
        c += b"\x61"                                        # popad
        c += b"\xe9" + (0x46D450 - (va + len(c) + 5)).to_bytes(4, "little", signed=True)  # jmp sprintf
        return bytes(c)
    cave = p.alloc_code(build)
    o = p.off(0x445252 - BASE)
    assert p.b[o] == 0xE8 and int.from_bytes(p.b[o + 1:o + 5], "little", signed=True) == 0x46D450 - 0x445257
    p.b[o + 1:o + 5] = (cave - 0x445257).to_bytes(4, "little", signed=True)


def apply_guide_format_reset(p: PE):
    """Wildlife guide RichEdit (renderer 0x44f9f0): reset the formatting of the *old* text before replacing it.

    The game sets the default char format (SCF_DEFAULT) and the current selection's format, then
    SetWindowText. Win95 RichEdit 1.0 gave the new text the default format; modern RichEdit gives it the format of
    the old first character, so after the first page the whole description turned blue bold like the name
    heading (VERIFIED in game 2026-12-07). New code at 0x44fa41 (45 bytes, no relocs):
        lea ebp,[esi+0x9fc]   ; the CRichEditCtrl (ebp is free here: reloaded/zeroed at 0x44fa8b)
        SetDefaultCharFormat(cf); SetSel(0,-1); SetSelectionCharFormat(cf)   ; = whole old text to default
    """
    a = 0x44FA41
    o = p.off(a - BASE)
    old = bytes.fromhex("8d44241c8d8efc09000050e811ca01008d4c241c518d8efc090000e81fca0100538d8efc09000053e8c7c90100")
    assert bytes(p.b[o:o + len(old)]) == old
    code = bytearray(bytes.fromhex("8dae fc090000"))           # lea ebp,[esi+0x9fc]

    def call(t):
        code.extend(b"\xe8" + (t - (a + len(code) + 5)).to_bytes(4, "little", signed=True))
    code += bytes.fromhex("8d44241c 50 89e9")                 # lea eax,[esp+0x1c]; push eax; mov ecx,ebp
    call(0x46C462)                                            # SetDefaultCharFormat
    code += bytes.fromhex("6aff 53 89e9")                     # push -1; push ebx(0); mov ecx,ebp
    call(0x46C435)                                            # SetSel(0, -1)
    code += bytes.fromhex("8d44241c 50 89e9")
    call(0x46C480)                                            # SetSelectionCharFormat
    assert len(code) <= len(old)
    code += b"\x90" * (len(old) - len(code))
    p.b[o:o + len(old)] = code


def kill_relocs(p: PE, lo: int, hi: int) -> int:
    """Turn HIGHLOW reloc entries for VAs in [lo, hi) into padding entries; return how many."""
    dd = p.pe.OPTIONAL_HEADER.DATA_DIRECTORY[5]
    o0, n, pos = p.off(dd.VirtualAddress), 0, 0
    while pos < dd.Size:
        page, bsz = struct.unpack_from("<II", p.b, o0 + pos)
        if bsz < 8:
            break
        for i in range((bsz - 8) // 2):
            eo = o0 + pos + 8 + 2 * i
            e = struct.unpack_from("<H", p.b, eo)[0]
            if e >> 12 == 3 and lo <= BASE + page + (e & 0xFFF) < hi:
                struct.pack_into("<H", p.b, eo, 0)
                n += 1
        pos += bsz
    return n


def apply_money(p: PE):
    """Replace the Japanese money formatter with tools/money.py (exact yen with thousands separators)."""
    o = p.off(money.FUNC_VA - BASE)
    assert bytes(p.b[o:o + 8]) == bytes.fromhex("5657 8b74240c 81fe"), "unexpected formatter bytes"
    code = money.assemble()
    size = money.FUNC_END - money.FUNC_VA
    p.b[o:o + size] = code + b"\xCC" * (size - len(code))
    # the new routine has no absolute operands: drop the old ones (format-string pushes) from the reloc table
    assert kill_relocs(p, money.FUNC_VA, money.FUNC_END) == 4
    # 64-bit number formatter (money, days, cases) used by the info/budget windows and reports
    o = p.off(money.BIG_VA - BASE)
    assert bytes(p.b[o:o + 9]) == bytes.fromhex("64a100000000 558bec"), "unexpected formatter bytes"
    code = money.assemble_big()
    size = money.BIG_END - money.BIG_VA
    p.b[o:o + size] = code + b"\xCC" * (size - len(code))
    assert kill_relocs(p, money.BIG_VA, money.BIG_END) > 0  # old absolute operands; new code has none
    # Third copy: the same 10^4-group loop inlined in a drawing method (0x419ef0, used for budget/funds fields).
    # The loop at 0x419f8c..0x41a1d3 fills CString [ebp-0x14] from value [ebp+8..0xc] with group count [ebp-0x10];
    # the code after it adds the suffix and draws (VERIFIED: ebx is reloaded, esi/edi only restored at exit).
    lo, hi = 0x419F8C, 0x41A1D3
    o = p.off(lo - BASE)
    assert bytes(p.b[o:o + 4]) == bytes.fromhex("837df000")

    def rel(at, target):  # rel32 for an instruction whose rel32 field ends at `at`
        return struct.pack("<i", target - at)
    c = bytearray()
    c += bytes.fromhex("FF75F0 6A00 FF750C FF7508 8D45CC 50")      # groups, no suffix, value hi/lo, &tmp
    c += b"\xE8" + rel(lo + len(c) + 5, money.BIG_VA)               # tmp = format(...)
    c += bytes.fromhex("8D45CC 50 8D4DEC")                           # [ebp-0x14] = tmp
    c += b"\xE8" + rel(lo + len(c) + 5, 0x4857D2)                    # CString::operator=(const CString&)
    c += bytes.fromhex("8D4DCC")
    c += b"\xE8" + rel(lo + len(c) + 5, 0x4856D3)                    # CString::~CString
    c += b"\xE9" + rel(lo + len(c) + 5, hi)                          # continue with suffix + drawing
    p.b[o:o + (hi - lo)] = bytes(c) + b"\xCC" * (hi - lo - len(c))
    assert kill_relocs(p, lo, hi) > 0


def build(src, out, pseudo_mode=False, only=None):
    tr = load_translations()
    rows = extract.extract(src)
    jp_of = {r["id"]: r for r in rows}
    used, missing, stale = set(), [], []

    def text(id_, jp):
        if id_ not in jp_of:
            return jp
        if pseudo_mode:
            return "[" + pseudo(jp)[:-2] + "]" if len(jp) > 2 else pseudo(jp)
        if id_ in tr:
            en, h = tr[id_]
            if h and h != jp_of[id_]["jp_sha1"]:
                stale.append(id_)
            used.add(id_)
            return en
        missing.append(id_)
        return jp
    text.keep_jp = lambda id_: (not pseudo_mode) and id_ not in tr
    # rows with no Japanese source (e.g. a title the original left empty): marked "added" in notes, no jp_sha1
    text.added = lambda id_: (tr[id_][0] if id_ in tr and id_ not in jp_of and not pseudo_mode else None)

    log, errors = [], []
    exe = open(os.path.join(src, "River.exe"), "rb").read()
    p = PE(compat_patch.build(exe))
    if only in (None, "res"):
        apply_resources(p, text, log)
        if not pseudo_mode:
            apply_images(p, log)
    if only in (None, "data"):
        rows_d = datastr.scan(os.path.join(src, "River.exe"))
        apply_data(p, rows_d, text, log, errors)
    apply_code_font(p)
    apply_csv_patches(p)
    apply_money(p)
    new_exe = p.finish()

    o_abs, s_abs = os.path.realpath(out), os.path.realpath(src)
    if o_abs == s_abs or s_abs.startswith(o_abs.rstrip(os.sep) + os.sep) or o_abs == os.path.dirname(o_abs):
        raise SystemExit(f"refusing to build into {out}: it is, or contains, the source folder")
    if os.path.exists(out):
        if os.listdir(out) and not os.path.exists(os.path.join(out, "River.exe")):
            raise SystemExit(f"refusing to replace {out}: not empty and not a previous build")
        shutil.rmtree(out)
    shutil.copytree(src, out, ignore=shutil.ignore_patterns("RIVER.HLP", "River.GID", "River.cnt", "River.exe"))
    for root, _, files in os.walk(out):
        for f in files:
            os.chmod(os.path.join(root, f), 0o666)
    open(os.path.join(out, "River.exe"), "wb").write(new_exe)
    apply_datafiles(src, out, text, errors)
    log.append(helpdoc.write(src, out))  # River.HTM, opened by the redirected WinHelpA calls
    with open(os.path.join(out, "River.exe.manifest"), "w", encoding="ascii", newline="\r\n") as f:
        f.write(MANIFEST)
    return {"log": log, "errors": errors, "missing": missing, "stale": stale, "sha256": hashlib.sha256(new_exe).hexdigest()}


def apply_datafiles(src, out, text, errors):
    for name, ops in image_specs.PAINT_FILES.items():  # data bitmaps with baked-in Japanese
        open(os.path.join(out, name), "wb").write(imgpaint.apply(open(os.path.join(src, name), "rb").read(), ops))
    for name, prefix in (("Zukan.csv", "Z"), ("Seibutu.csv", "B")):
        # newline="": keep CRLF. VERIFIED 2026-12-07: text mode dropped every CR, and the guide loader (0x44f750),
        # which ends a record only at CR, then matched no species (empty description box).
        lines = open(os.path.join(src, "Data", name), encoding="cp932", newline="").read().split("\n")
        res = []
        for line in lines:
            f = line.rstrip("\r").split(",")
            if len(f) > 1:
                for n in range(1, len(f)):
                    v = f[n].strip()
                    if v:
                        # The Japanese prose paragraphs start with a half-width space (an indent); in English it
                        # reads as a stray space at the start of each paragraph, so guide prose drops it.
                        keep = f[n].startswith(" ") and not (prefix == "Z" and n >= 3)
                        f[n] = (" " if keep else "") + text(f"{prefix}{f[0]}.{n}", v)
            sep = "\t" if name == "Zukan.csv" else ","  # Zukan loader patched to split at TAB
            res.append(sep.join(f) + ("\r" if line.endswith("\r") else ""))
        data = "\n".join(res)
        try:
            raw = data.encode("cp932")
        except UnicodeEncodeError as e:
            errors.append(f"{name}: {e}")
            continue
        open(os.path.join(out, "Data", name), "wb").write(raw)
    for name in ("Map210.dat", "Map310.dat"):
        raw = bytearray(open(os.path.join(src, "Data", name), "rb").read())
        for m in re.finditer(rb"(?:[\x81-\x9f\xe0-\xfc][\x40-\xfc]){2,}", bytes(raw[:4096])):
            id_ = f"P{name[3:6]}.{m.start()}"
            en = text(id_, m.group().decode("cp932"))
            b = en.encode("cp932")
            if len(b) > 30:
                errors.append(f"{id_}: {len(b)} > 30 bytes")
                continue
            end = raw.index(0, m.start())
            orig = bytes(raw[m.start():end])
            raw[m.start():end] = b"\0" * (end - m.start())
            raw[m.start():m.start() + len(b)] = b
            # The town record holds a second copy of each name, and that copy is what the game shows (Info Window,
            # title bar). VERIFIED 2026-12-07: city at 0xE1D9E (32-byte field), river at 0xE7DBF, in both files.
            copy = MAPDAT_COPIES[m.start()]
            assert bytes(raw[copy:copy + len(orig) + 1]) == orig + b"\0", (name, hex(copy))
            raw[copy:copy + len(orig)] = b"\0" * len(orig)
            raw[copy:copy + len(b) + 1] = b + b"\0"
        open(os.path.join(out, "Data", name), "wb").write(raw)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--pseudo", action="store_true")
    ap.add_argument("--only", choices=["res", "data"], help="debug: apply only one text step")
    a = ap.parse_args()
    r = build(a.src, a.out, a.pseudo, a.only)
    print("River.exe", r["sha256"])
    print(r["log"][-1])
    print(len(r["log"]), "changes;", len(r["missing"]), "untranslated;", len(r["stale"]), "stale")
    for e in r["errors"]:
        print("ERROR", e)
    sys.exit(1 if r["errors"] else 0)
