"""Parse and serialise Win32 MENU, DIALOG/DIALOGEX and STRINGTABLE resources (UTF-16LE templates).

Round trip is byte-identical for every River.exe menu, dialog and string block.
Pure stdlib.
"""
import struct
from dataclasses import dataclass, field
from typing import List, Optional, Union

SzOrOrd = Union[None, int, str]


# ---------------------------------------------------------------- helpers
class Reader:
    def __init__(self, b: bytes):
        self.b, self.p = b, 0

    def u8(self):
        v = self.b[self.p]; self.p += 1; return v

    def u16(self):
        v = struct.unpack_from("<H", self.b, self.p)[0]; self.p += 2; return v

    def i16(self):
        v = struct.unpack_from("<h", self.b, self.p)[0]; self.p += 2; return v

    def u32(self):
        v = struct.unpack_from("<I", self.b, self.p)[0]; self.p += 4; return v

    def wstr(self) -> str:
        e = self.p
        while self.b[e:e + 2] != b"\0\0":
            e += 2
        s = self.b[self.p:e].decode("utf-16le"); self.p = e + 2; return s

    def sz_or_ord(self) -> SzOrOrd:
        w = struct.unpack_from("<H", self.b, self.p)[0]
        if w == 0:
            self.p += 2; return None
        if w == 0xFFFF:
            self.p += 2; return self.u16()
        return self.wstr()

    def align4(self):
        self.p = (self.p + 3) & ~3


class Writer:
    def __init__(self):
        self.b = bytearray()

    def u8(self, v): self.b += bytes([v])
    def u16(self, v): self.b += struct.pack("<H", v)
    def i16(self, v): self.b += struct.pack("<h", v)
    def u32(self, v): self.b += struct.pack("<I", v)
    def wstr(self, s): self.b += s.encode("utf-16le") + b"\0\0"

    def sz_or_ord(self, v: SzOrOrd):
        if v is None: self.u16(0)
        elif isinstance(v, int): self.u16(0xFFFF); self.u16(v)
        else: self.wstr(v)

    def align4(self):
        while len(self.b) % 4: self.b += b"\0"


# ---------------------------------------------------------------- menus
@dataclass
class MenuItem:
    flags: int
    id: Optional[int]
    text: str
    children: List["MenuItem"] = field(default_factory=list)


MF_POPUP, MF_END = 0x10, 0x80


def parse_menu(b: bytes):
    r = Reader(b)
    ver, off = r.u16(), r.u16()
    if ver != 0:
        raise ValueError("MENUEX not supported")
    r.p += off

    def items():
        out = []
        while True:
            fl = r.u16()
            iid = None if fl & MF_POPUP else r.u16()
            it = MenuItem(fl, iid, r.wstr())
            if fl & MF_POPUP:
                it.children = items()
            out.append(it)
            if fl & MF_END:
                return out
    return {"header": (ver, off, b[4:4 + off]), "items": items(), "tail": b[r.p:]}


def build_menu(m) -> bytes:
    w = Writer()
    ver, off, extra = m["header"]
    w.u16(ver); w.u16(off); w.b += extra

    def emit(lst):
        for it in lst:
            w.u16(it.flags)
            if not it.flags & MF_POPUP:
                w.u16(it.id)
            w.wstr(it.text)
            if it.flags & MF_POPUP:
                emit(it.children)
    emit(m["items"])
    w.b += m["tail"]
    return bytes(w.b)


def walk_menu(items, path=()):
    for i, it in enumerate(items):
        yield path + (i,), it
        yield from walk_menu(it.children, path + (i,))


# ---------------------------------------------------------------- dialogs
@dataclass
class DlgItem:
    help_id: int
    ex_style: int
    style: int
    x: int
    y: int
    cx: int
    cy: int
    id: int
    cls: SzOrOrd
    title: SzOrOrd
    extra: bytes


@dataclass
class Dialog:
    ex: bool
    help_id: int
    ex_style: int
    style: int
    x: int
    y: int
    cx: int
    cy: int
    menu: SzOrOrd
    cls: SzOrOrd
    title: str
    font: Optional[tuple]  # (pointsize, weight, italic, charset, face)
    items: List[DlgItem]
    tail: bytes = b""


DS_SETFONT, DS_SHELLFONT = 0x40, 0x48


def parse_dialog(b: bytes) -> Dialog:
    r = Reader(b)
    ex = struct.unpack_from("<HH", b, 0) == (1, 0xFFFF)
    if ex:
        r.p = 4
        help_id, ex_style, style = r.u32(), r.u32(), r.u32()
    else:
        help_id = 0
        style, ex_style = r.u32(), r.u32()
    n = r.u16()
    x, y, cx, cy = r.i16(), r.i16(), r.i16(), r.i16()
    menu, cls, title = r.sz_or_ord(), r.sz_or_ord(), r.wstr()
    font = None
    if style & DS_SETFONT:
        if ex:
            font = (r.u16(), r.u16(), r.u8(), r.u8(), r.wstr())
        else:
            font = (r.u16(), None, None, None, r.wstr())
    items = []
    for _ in range(n):
        r.align4()
        if ex:
            hid, exs, st = r.u32(), r.u32(), r.u32()
        else:
            hid = 0
            st, exs = r.u32(), r.u32()
        ix, iy, icx, icy = r.i16(), r.i16(), r.i16(), r.i16()
        iid = r.u32() if ex else r.u16()
        icls, ititle = r.sz_or_ord(), r.sz_or_ord()
        cnt = r.u16()
        extra = b[r.p:r.p + cnt]; r.p += cnt
        items.append(DlgItem(hid, exs, st, ix, iy, icx, icy, iid, icls, ititle, extra))
    return Dialog(ex, help_id, ex_style, style, x, y, cx, cy, menu, cls, title, font, items, b[r.p:])


def build_dialog(d: Dialog) -> bytes:
    w = Writer()
    if d.ex:
        w.u16(1); w.u16(0xFFFF); w.u32(d.help_id); w.u32(d.ex_style); w.u32(d.style)
    else:
        w.u32(d.style); w.u32(d.ex_style)
    w.u16(len(d.items))
    for v in (d.x, d.y, d.cx, d.cy):
        w.i16(v)
    w.sz_or_ord(d.menu); w.sz_or_ord(d.cls); w.wstr(d.title)
    if d.style & DS_SETFONT:
        ps, wt, it, cs, face = d.font
        w.u16(ps)
        if d.ex:
            w.u16(wt); w.u8(it); w.u8(cs)
        w.wstr(face)
    for i in d.items:
        w.align4()
        if d.ex:
            w.u32(i.help_id); w.u32(i.ex_style); w.u32(i.style)
        else:
            w.u32(i.style); w.u32(i.ex_style)
        for v in (i.x, i.y, i.cx, i.cy):
            w.i16(v)
        if d.ex: w.u32(i.id)
        else: w.u16(i.id)
        w.sz_or_ord(i.cls); w.sz_or_ord(i.title)
        w.u16(len(i.extra)); w.b += i.extra
    w.b += d.tail
    return bytes(w.b)


# ---------------------------------------------------------------- string tables
def parse_strings(b: bytes) -> List[Optional[str]]:
    r = Reader(b)
    out = []
    for _ in range(16):
        n = r.u16()
        out.append(b[r.p:r.p + 2 * n].decode("utf-16le") if n else None)
        r.p += 2 * n
    return out + ([b[r.p:]] if r.p < len(b) else [])


def build_strings(lst) -> bytes:
    w = Writer()
    for s in lst[:16]:
        s = s or ""
        w.u16(len(s)); w.b += s.encode("utf-16le")
    if len(lst) > 16:
        w.b += lst[16]
    return bytes(w.b)
