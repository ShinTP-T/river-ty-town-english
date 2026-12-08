"""Minimal WinHelp 3.1/4.0 (.HLP) reader: enough to recover topic titles and paragraph text.

Usage:
  python -I tools/hlp.py <River folder> <out dir>      writes topics_jp.json + sample.txt (Japanese: use work/)
  python -I tools/hlp.py <file.hlp> --files            list internal files

Format reference: Manfred Winterhoff's "helpfile.txt" / helpdeco. Implemented:
  internal file system (B+ tree directory), |SYSTEM, |FONT (bold/italic flags), |Phrases (old phrase compression)
  and |PhrIndex/|PhrImage (Hall compression), LZ77 topic blocks, |TOPIC records 0x02 (topic header), 0x20 (text)
  and 0x23 (table), |CONTEXT (context-name hash -> topic offset), |TTLBTREE (topic offset -> title, cross-check).
Text is returned as cp932-decoded str. Formatting is reduced to: paragraphs, line breaks ("\n"), tabs ("\t"),
bold (**..**), pictures ("{picture}") and hotspot targets (jump/popup) kept as metadata on the paragraph.
"""
import hashlib
import json
import os
import struct
import sys

ENC = "cp932"


# ------------------------------------------------------------------ low level
def lz77(data: bytes, limit=None) -> bytes:
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        flags = data[i]
        i += 1
        for bit in range(8):
            if i >= n:
                break
            if flags & (1 << bit):
                w = data[i] | data[i + 1] << 8
                i += 2
                length, dist = (w >> 12) + 3, (w & 0x0FFF) + 1
                for _ in range(length):
                    out.append(out[-dist])
            else:
                out.append(data[i])
                i += 1
            if limit is not None and len(out) >= limit:
                return bytes(out[:limit])
    return bytes(out)


class Reader:
    """Cursor over bytes with WinHelp's compressed integer types."""

    def __init__(self, b: bytes, pos=0):
        self.b, self.p = b, pos

    def u8(self):
        v = self.b[self.p]
        self.p += 1
        return v

    def u16(self):
        v = struct.unpack_from("<H", self.b, self.p)[0]
        self.p += 2
        return v

    def s16(self):
        v = struct.unpack_from("<h", self.b, self.p)[0]
        self.p += 2
        return v

    def u32(self):
        v = struct.unpack_from("<I", self.b, self.p)[0]
        self.p += 4
        return v

    def s32(self):
        v = struct.unpack_from("<i", self.b, self.p)[0]
        self.p += 4
        return v

    def cword(self):  # compressed unsigned short
        if self.b[self.p] & 1:
            return self.u16() >> 1
        return self.u8() >> 1

    def cint(self):  # compressed signed short
        if self.b[self.p] & 1:
            return (self.u16() >> 1) - 0x4000
        return (self.u8() >> 1) - 0x40

    def clong(self):  # compressed signed long
        if self.b[self.p] & 1:
            return (self.u32() >> 1) - 0x40000000
        return (self.u16() >> 1) - 0x4000

    def culong(self):  # compressed unsigned long
        if self.b[self.p] & 1:
            return self.u32() >> 1
        return self.u16() >> 1

    def cstr(self) -> bytes:
        e = self.b.index(b"\0", self.p)
        s = self.b[self.p:e]
        self.p = e + 1
        return s


# ------------------------------------------------------------------ help file
class HelpFile:
    def __init__(self, path):
        self.raw = open(path, "rb").read()
        magic, dir_start, _free, size = struct.unpack_from("<IiiI", self.raw, 0)
        if magic != 0x00035F3F:
            raise ValueError("not a WinHelp file")
        self.files = dict(self._btree(dir_start, self._dir_leaf))
        self._system()
        self._fonts()
        self._phrases()

    # ---- internal file system
    def file(self, name) -> bytes:
        off = self.files[name]
        _reserved, used, _flags = struct.unpack_from("<IIB", self.raw, off)
        return self.raw[off + 9:off + 9 + used]

    def _btree(self, off, leaf_fn, data=None):
        """Yield leaf entries of a B+ tree stored in an internal file (data) or at raw offset off."""
        if data is None:
            _r, used, _f = struct.unpack_from("<IIB", self.raw, off)
            data = self.raw[off + 9:off + 9 + used]
        magic, flags, page_size = struct.unpack_from("<HHH", data, 0)
        if magic != 0x293B:
            raise ValueError("bad btree")
        fmt = data[6:22].split(b"\0")[0].decode("ascii")
        root, _neg1, total_pages, levels, entries = struct.unpack_from("<hhhhi", data, 26)
        pages = data[38:]
        page = root
        for _ in range(levels - 1):  # descend to the first leaf: index page's PreviousPage is its leftmost child
            page = struct.unpack_from("<h", pages, page * page_size + 4)[0]
        n_seen = 0
        while page != -1:
            base = page * page_size
            _unused, n, _prev, nxt = struct.unpack_from("<Hhhh", pages, base)
            r = Reader(pages, base + 8)
            for _ in range(n):
                yield leaf_fn(r, fmt)
                n_seen += 1
            page = nxt
        assert n_seen == entries, (n_seen, entries)

    @staticmethod
    def _dir_leaf(r, fmt):
        return r.cstr().decode("ascii", "replace"), r.s32()

    # ---- |SYSTEM
    def _system(self):
        b = self.file("|SYSTEM")
        magic, self.minor, self.major, self.gen_date, self.flags = struct.unpack_from("<HHHiH", b, 0)
        assert magic == 0x036C
        self.records = {}
        if self.minor <= 16:
            self.title = Reader(b, 12).cstr().decode(ENC)
        else:
            r = Reader(b, 12)
            while r.p + 4 <= len(b):
                t, size = r.u16(), r.u16()
                self.records.setdefault(t, []).append(b[r.p:r.p + size])
                r.p += size
            self.title = self.records.get(1, [b""])[0].split(b"\0")[0].decode(ENC)
        # topic block layout (helpfile.txt): minor<=16: 2k uncompressed; else flags 0 = 4k uncompressed,
        # 4 = 4k LZ77, 8 = 2k LZ77.
        self.compressed = self.minor > 16 and self.flags in (4, 8)
        self.block_size = 2048 if (self.minor <= 16 or self.flags == 8) else 4096
        self.dsize = 0x4000 if self.compressed else self.block_size - 12  # bytes of topic data per block

    # ---- |FONT: per-descriptor bold/italic
    def _fonts(self):
        self.font_attr = []
        if "|FONT" not in self.files:
            return
        b = self.file("|FONT")
        n_face, n_desc, face_off, desc_off = struct.unpack_from("<HHHH", b, 0)
        face_len = (desc_off - face_off) // max(n_face, 1)
        self.face_names = [b[face_off + i * face_len:face_off + (i + 1) * face_len].split(b"\0")[0].decode(ENC, "replace")
                           for i in range(n_face)]
        if face_off >= 12 or (len(b) - desc_off) != n_desc * 11:
            # NEWFONT/MVBFONT descriptors (styles present): not used by RIVER.HLP (VERIFIED: 15 x 11-byte
            # OLDFONT descriptors, 32-byte face names), so formatting falls back to plain text.
            self.font_kind = "new"
            return
        self.font_kind = "old"
        for i in range(n_desc):
            attr, half_pts, family, face = struct.unpack_from("<BBBH", b, desc_off + i * 11)
            self.font_attr.append({"bold": bool(attr & 1), "italic": bool(attr & 2), "underline": bool(attr & 4),
                                   "pt": half_pts / 2, "face": face})

    # ---- phrases
    def _phrases(self):
        self.phrases = None
        self.hall = False
        if "|Phrases" in self.files:
            b = self.file("|Phrases")
            n, one_hundred = struct.unpack_from("<HH", b, 0)
            if one_hundred == 0x0100 and self.minor > 16:  # LZ77-compressed phrase text
                dsize = struct.unpack_from("<I", b, 4)[0]
                offs = struct.unpack_from(f"<{n + 1}H", b, 8)
                text = lz77(b[8 + 2 * (n + 1):], dsize)
                base = offs[0]
            else:  # offsets are relative to the start of the offset table
                offs = struct.unpack_from(f"<{n + 1}H", b, 4)
                text = b[4:]
                base = 0
            self.phrases = [text[offs[i] - base:offs[i + 1] - base] for i in range(n)]
        elif "|PhrIndex" in self.files:
            idx = self.file("|PhrIndex")
            img = self.file("|PhrImage")
            magic, n, _cmp_size, img_size, img_csize, _unk, bits_b, _unk2 = struct.unpack_from("<IIIIIIHH", idx, 0)
            bits = idx[28:]
            if img_size != img_csize:
                img = lz77(img, img_size)
            # offsets: Elias-gamma-like coding (helpfile.txt "|PhrIndex"); bits read LSB-first from 32-bit words
            nbits = bits_b & 0x0F
            pos = [0]
            bitpos = 0

            def getbit():
                nonlocal bitpos
                w = struct.unpack_from("<I", bits, (bitpos >> 5) * 4)[0]
                v = (w >> (bitpos & 31)) & 1
                bitpos += 1
                return v

            for _ in range(n):
                k = 1
                while getbit():
                    k += 1 << nbits
                for j in range(nbits):
                    if getbit():
                        k += 1 << j
                pos.append(pos[-1] + k)
            self.phrases = [img[pos[i]:pos[i + 1]] for i in range(n)]
            self.hall = True

    def unphrase(self, data: bytes) -> bytes:
        out = bytearray()
        i = 0
        if self.hall:
            while i < len(data):
                c = data[i]
                i += 1
                if c & 1 == 0:
                    out += self.phrases[c >> 1]
                elif c & 3 == 1:
                    out += self.phrases[128 + (c >> 2) * 256 + data[i]]
                    i += 1
                elif c & 7 == 3:
                    k = (c >> 3) + 1
                    out += data[i:i + k]
                    i += k
                elif c & 15 == 7:
                    out += b" " * ((c >> 4) + 1)
                else:
                    out += b"\0" * ((c >> 4) + 1)
            return bytes(out)
        while i < len(data):
            c = data[i]
            i += 1
            if 0 < c < 0x10 and i < len(data):
                n = 256 * (c - 1) + data[i]
                i += 1
                out += self.phrases[n >> 1]
                if n & 1:
                    out += b" "
            else:
                out.append(c)
        return bytes(out)

    # ---- |TOPIC
    def topic_stream(self):
        """Concatenated topic data of all blocks; positions map as block*dsize + (offset-12)."""
        b = self.file("|TOPIC")
        parts = []
        for blk in range(0, len(b), self.block_size):
            chunk = b[blk + 12:blk + self.block_size]
            if self.compressed:
                chunk = lz77(chunk, self.dsize)
            parts.append(chunk.ljust(self.dsize, b"\0") if blk + self.block_size < len(b) else chunk)
        return b"".join(parts)

    def linear(self, topicpos):
        if self.minor <= 16:
            return topicpos - 12  # 3.0: plain file offset (not handled precisely; not used here)
        blk, off = topicpos >> 14, topicpos & 0x3FFF
        return blk * self.dsize + off - 12

    def links(self):
        """Yield (pos, record_type, linkdata1, linkdata2, topic_offset) for every TOPICLINK in order."""
        s = self.topic_stream()
        first = struct.unpack_from("<i", self.file("|TOPIC"), 4)[0]
        pos = self.linear(first)
        topic_offset = 0
        cur_block = -1
        while 0 <= pos < len(s) - 21:
            size, dlen2, prev, nxt, dlen1, rtype = struct.unpack_from("<iiiiiB", s, pos)
            if size <= 0:
                break
            ld1 = s[pos + 21:pos + dlen1]
            raw2 = s[pos + dlen1:pos + size]
            ld2 = self.unphrase(raw2) if dlen2 > len(raw2) else raw2[:dlen2]
            blk = pos // self.dsize
            if blk != cur_block:  # TOPICOFFSET character count restarts in every block (helpdeco rule)
                cur_block = blk
                topic_offset = blk * 0x8000
            yield pos, rtype, ld1, ld2, topic_offset
            if rtype in (0x20, 0x23):
                topic_offset += Reader(ld1).clong() * 0 + _topic_length(ld1)
            if nxt <= 0:
                break
            npos = self.linear(nxt)
            if npos <= pos:
                break
            pos = npos

    # ---- SHG/MRB bitmaps: hotspots only (the pixels are dropped)
    def hotspots(self, bm):
        """[(kind, x, y, w, h, hash, context_name)] for every hotspot in |bm<n> (all pictures in it)."""
        name = f"|bm{bm}"
        if name not in self.files:
            return []
        b = self.file(name)
        magic, n = struct.unpack_from("<HH", b, 0)
        if magic not in (0x506C, 0x706C):
            return []
        out = []
        for off in struct.unpack_from(f"<{n}I", b, 4):
            r = Reader(b, off)
            ptype, _packing = r.u8(), r.u8()
            if ptype in (5, 6):
                r.culong(), r.culong(), r.cword(), r.cword(), r.culong(), r.culong(), r.culong(), r.culong()
                _csize, hsize = r.culong(), r.culong()
                _coff, hoff = r.u32(), r.u32()
            elif ptype == 8:
                r.cword(), r.u16(), r.u16()
                r.culong(), r.culong()
                hsize = r.culong()
                _coff, hoff = r.u32(), r.u32()
            else:
                continue
            if not hsize or not hoff:
                continue
            h = Reader(b, off + hoff)
            if h.u8() != 1:
                continue
            nh, macro_size = h.u16(), h.u32()
            recs = []
            for _ in range(nh):
                id0, _id1, _id2 = h.u8(), h.u8(), h.u8()
                x, y, w, hh = h.u16(), h.u16(), h.u16(), h.u16()
                recs.append((id0, x, y, w, hh, h.u32()))
            h.p += macro_size
            for id0, x, y, w, hh, hv in recs:
                _hname = h.cstr()
                target = h.cstr().decode(ENC, "replace")
                kind = {0xE2: "popup", 0xE3: "jump", 0xE6: "popup", 0xE7: "jump"}.get(id0, f"{id0:#x}")
                out.append((kind, x, y, w, hh, hv, target))
        return out

    # ---- context hashes
    def contexts(self):
        if "|CONTEXT" not in self.files:
            return {}
        return dict(self._btree(None, lambda r, f: (r.u32(), r.u32()), self.file("|CONTEXT")))

    def ttl(self):
        if "|TTLBTREE" not in self.files:
            return {}
        return dict(self._btree(None, lambda r, f: (r.u32(), r.cstr().decode(ENC, "replace")), self.file("|TTLBTREE")))


def _topic_length(ld1):
    r = Reader(ld1)
    r.clong()
    return r.cword()


_HASH = {**{c: i + 1 for i, c in enumerate("123456789")}, "0": 10, ".": 12, "_": 13,
         **{chr(65 + i): 17 + i for i in range(26)}}


def context_hash(name: str) -> int:
    h = 0
    for ch in name.upper():
        h = (h * 43 + _HASH.get(ch, ord(ch))) & 0xFFFFFFFF  # only letters/digits/./_ used in this file
    return h


# ------------------------------------------------------------------ text records
class Para:
    def __init__(self):
        self.text = []  # list of str pieces
        self.jumps = []
        self.pictures = 0
        self.bitmaps = []  # |bm<n> number per picture (None if embedded/unknown)
        self.table_cell = None

    def plain(self):
        return "".join(self.text)


def parse_text(hf: HelpFile, rtype, ld1: bytes, ld2: bytes, stats):
    """Return list of Para for one 0x20/0x23 record."""
    r = Reader(ld1)
    r.clong()  # TopicSize
    r.cword()  # TopicLength
    t2 = Reader(ld2)
    paras = []
    cur = Para()
    in_table = rtype == 0x23
    if in_table:
        ncols = r.u8()
        ttype = r.u8()
        if ttype in (0, 2):
            r.s16()
        for _ in range(ncols):
            r.s16(), r.s16()
        stats["tables"] = stats.get("tables", 0) + 1
    bold = False
    while True:
        col = None
        if in_table:
            col = r.s16()
            if col == -1:
                break
            r.s16(), r.u8()
        r.u8()  # unknown
        r.u8()  # unknown biased char (0x80)
        r.u16()  # id
        bits = r.u16()
        if bits & 0x0001:
            r.clong()
        for flag in (0x0002, 0x0004, 0x0008, 0x0010, 0x0020, 0x0040):
            if bits & flag:
                r.cint()
        if bits & 0x0100:
            r.u8(), r.s16()
        if bits & 0x0200:
            for _ in range(r.cint()):
                stop = r.cword()
                if stop & 0x4000:
                    r.cword()
        cur.table_cell = col
        # formatting commands interleaved with text strings
        while True:
            if t2.p < len(ld2):
                s = t2.cstr()
                if s:
                    cur.text.append(s.decode(ENC, "replace"))
            if r.p >= len(ld1):
                break
            c = r.u8()
            if c == 0xFF:
                break
            if c == 0x20:
                r.s32()
            elif c == 0x21:
                r.s16()
            elif c == 0x80:
                fnt = r.u16()
                attr = hf.font_attr[fnt] if fnt < len(hf.font_attr) else {}
                if attr.get("bold") != bold:
                    bold = bool(attr.get("bold"))
                    cur.text.append("**")
            elif c == 0x81:
                cur.text.append("\n")
            elif c == 0x82:
                if bold:
                    cur.text.append("**")
                    bold = False
                paras.append(cur)
                cur = Para()
                cur.table_cell = col
            elif c == 0x83:
                cur.text.append("\t")
            elif c in (0x86, 0x87, 0x88):
                ptype = r.u8()
                size = r.clong()
                if ptype == 0x22:
                    r.cword()  # number of hotspots
                pdata = ld1[r.p:r.p + size]
                r.p += size
                if ptype in (0x03, 0x22) and len(pdata) >= 4:  # 0 = reference to |bm<n>
                    embedded, bm = struct.unpack_from("<HH", pdata, 0)
                    cur.bitmaps.append(bm if embedded == 0 else None)
                else:
                    cur.bitmaps.append(None)
                cur.pictures += 1
                cur.text.append("{picture}")
                stats["pictures"] = stats.get("pictures", 0) + 1
            elif c == 0x89:
                pass  # end of hotspot
            elif c in (0x8B,):
                cur.text.append("\u00a0")
            elif c in (0x8C,):
                cur.text.append("-")
            elif c in (0xC8, 0xCC):
                n = r.s16()
                cur.jumps.append(("macro", ld1[r.p:r.p + n].split(b"\0")[0].decode(ENC, "replace")))
                r.p += n
                stats["macros"] = stats.get("macros", 0) + 1
            elif c in (0xE0, 0xE1):
                cur.jumps.append(("jump" if c & 1 else "popup", r.u32()))
            elif c in (0xE2, 0xE3, 0xE6, 0xE7):
                cur.jumps.append(("jump" if c & 1 else "popup", r.u32()))
                stats["popups" if not c & 1 else "jumps"] = stats.get("popups" if not c & 1 else "jumps", 0) + 1
            elif c in (0xEA, 0xEB, 0xEE, 0xEF):
                n = r.s16()
                r.p += n
                cur.jumps.append(("external", None))
                stats["external"] = stats.get("external", 0) + 1
            else:
                raise ValueError(f"unknown command {c:#x} at {r.p - 1}")
        if not in_table:
            break
    if r.p != len(ld1) or ld2[t2.p:].strip(b"\0"):  # parse self-check: both streams fully consumed
        stats["unconsumed"] = stats.get("unconsumed", 0) + 1
    if cur.text or cur.pictures:
        paras.append(cur)
    return paras


def topics(hf: HelpFile):
    """List of topics in file order: {"num", "offset", "title", "macros", "paras": [Para]}."""
    out, stats = [], {}
    for pos, rtype, ld1, ld2, toff in hf.links():
        if rtype == 0x02:
            r = Reader(ld2)
            parts = ld2.split(b"\0")
            title = parts[0].decode(ENC, "replace")
            macros = [p.decode(ENC, "replace") for p in parts[1:] if p]
            num = struct.unpack_from("<i", ld1, 12)[0] if len(ld1) >= 16 else len(out)
            out.append({"num": num, "offset": toff, "title": title, "macros": macros, "paras": []})
        elif rtype in (0x20, 0x23):
            out[-1]["paras"] += parse_text(hf, rtype, ld1, ld2, stats)
        else:
            stats[f"rtype_{rtype:#x}"] = stats.get(f"rtype_{rtype:#x}", 0) + 1
    return out, stats


# ------------------------------------------------------------------ .cnt contents file
def read_cnt(path):
    """[(level, text, context or None)] for each heading/entry line; directives (':Base' etc.) skipped."""
    out = []
    for line in open(path, encoding=ENC).read().splitlines():
        if not line or line.startswith(":") or not line[0].isdigit():
            continue
        lvl, rest = line.split(" ", 1)
        ctx = None
        if "=" in rest:
            rest, ctx = rest.rsplit("=", 1)
            ctx = ctx.split("@")[0].split(">")[0].strip()
        out.append((int(lvl), rest.strip(), ctx))
    return out


# ------------------------------------------------------------------ model used by translation + helpdoc
def sha(s: str) -> str:  # same as tools/extract.py
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def _find(folder, name):
    return next(os.path.join(folder, f) for f in os.listdir(folder) if f.lower() == name.lower())


def load(folder):
    """Structured help model (holds Japanese; keep it in work/).

    Topic ids: H<nnn> where nnn is the number in the topic's context name HID<nnnnnnnn> (= file order + 1,
    VERIFIED for every context in |CONTEXT). Paragraph kinds:
      text     translation unit H<nnn>.p<i>; "see": topic ids it jumps to (hotspot inside the paragraph)
      icon     text that followed a small inline picture (toolbar button icon) - also a unit
      link     whole paragraph is a jump whose text equals the target's title -> rendered from the target's
               title, no unit of its own
      picture  standalone picture (dropped); "hotspots": popup/jump topic ids on it, author (HID) order
    The bold first paragraph that repeats the topic title (WinHelp non-scrolling region) is dropped.
    Topics without a title are popups shown from picture hotspots; "parent" is the topic showing the picture.
    """
    hf = HelpFile(_find(folder, "river.hlp"))
    tps, stats = topics(hf)
    ctx = hf.contexts()
    by_offset = {}
    for i, t in enumerate(tps):
        by_offset.setdefault(t["offset"], i)
    hash_to_index = {h: by_offset[o] for h, o in ctx.items() if o in by_offset}
    tid = lambda i: f"H{i + 1:03d}"  # noqa: E731

    out_topics = []
    hotspot_parent = {}
    for i, t in enumerate(tps):
        paras = []
        for p in t["paras"]:
            raw = p.plain()
            txt = raw.replace("{picture}", "").replace("**", "").strip()
            targets = []
            for kind, h in p.jumps:
                if kind in ("jump", "popup") and h in hash_to_index and tid(hash_to_index[h]) not in targets:
                    targets.append(tid(hash_to_index[h]))
            if not txt and not p.pictures:
                continue
            if not paras and txt == t["title"] and not p.pictures:
                stats["title_repeats_dropped"] = stats.get("title_repeats_dropped", 0) + 1
                continue
            if not txt:
                spots = []
                for bm in p.bitmaps:
                    for kind, *_xywh, hv, name in (hf.hotspots(bm) if bm is not None else []):
                        if hv in hash_to_index and tid(hash_to_index[hv]) not in spots:
                            spots.append(tid(hash_to_index[hv]))
                        elif name:
                            stats["hotspot_unresolved"] = stats.get("hotspot_unresolved", 0) + 1
                spots.sort()
                for s_ in spots:
                    hotspot_parent.setdefault(s_, tid(i))
                paras.append({"kind": "picture", "bitmap": p.bitmaps, "hotspots": spots})
                continue
            if len(targets) == 1 and txt == tps[int(targets[0][1:]) - 1]["title"]:
                paras.append({"kind": "link", "text": txt, "target": targets[0]})
                continue
            kind = "icon" if raw.lstrip().startswith("{picture}") else "text"
            paras.append({"kind": kind, "text": txt, "see": targets, "jp_sha1": sha(txt)})
        out_topics.append({"id": tid(i), "offset": t["offset"], "title": t["title"],
                           "title_sha1": sha(t["title"]) if t["title"] else None,
                           "popup": not t["title"], "parent": None, "macros": t["macros"],
                           "contents_path": [], "paragraphs": paras})
    for t in out_topics:
        t["parent"] = hotspot_parent.get(t["id"])

    contents, path = [], []
    for n, (lvl, text, c) in enumerate(read_cnt(_find(folder, "river.cnt"))):
        del path[lvl - 1:]
        e = {"id": f"C.{n}", "level": lvl, "text": text, "context": c, "topic": None}
        ti = hash_to_index.get(context_hash(c)) if c is not None else None
        if c is None:  # a book heading: tie it to the overview topic of the same title, if there is exactly one
            same = [k for k, t in enumerate(out_topics) if t["title"] == text]
            ti = same[0] if len(same) == 1 else None
        if ti is not None:
            e["topic"] = tid(ti)
            if not out_topics[ti]["contents_path"]:
                out_topics[ti]["contents_path"] = [x["ref"] for x in path]
        # its own unit unless it is just the linked topic's title
        e["unit"] = e["topic"] is None or text != out_topics[int(e["topic"][1:]) - 1]["title"]
        if e["unit"]:
            e["jp_sha1"] = sha(text)
        e["ref"] = e["id"] if e["unit"] else f"{e['topic']}.t"  # unit that holds this entry's text
        path.append(e)
        contents.append(e)
    # topics not in the contents inherit the path of their parent / of the topic that jumps to them first
    for t in out_topics:
        if not t["contents_path"] and t["parent"]:
            par = out_topics[int(t["parent"][1:]) - 1]
            t["contents_path"] = par["contents_path"] + [par["id"] + ".t"]

    return {"title": hf.title, "minor": hf.minor, "flags": hf.flags, "compressed": hf.compressed,
            "phrases": None if hf.phrases is None else ("hall" if hf.hall else "old") + f":{len(hf.phrases)}",
            "files": sorted(hf.files), "stats": stats, "n_contexts": len(ctx),
            "ttl_match": _ttl_check(hf, tps), "contents": contents, "topics": out_topics}


def units(m):
    """Translation units in document order: (id, jp, english context note)."""
    T = {t["id"]: t for t in m["topics"]}
    out = []
    for c in m["contents"]:
        if c["unit"]:
            what = "contents heading (book)" if c["topic"] is None else f"contents entry for {c['topic']}"
            out.append((c["id"], c["text"], f"{what}, level {c['level']}"))
    for t in m["topics"]:
        if t["title"]:
            note = "topic title"
            if t["contents_path"]:
                note += "; under " + " > ".join(t["contents_path"])
            out.append((f"{t['id']}.t", t["title"], note))
        prev_pic = False
        for i, p in enumerate(t["paragraphs"]):
            if p["kind"] in ("text", "icon"):
                notes = []
                if t["popup"]:
                    par = t["parent"]
                    notes.append(f"popup for a part of the picture in {par}" if par else "popup")
                if p["kind"] == "icon":
                    notes.append("follows a small button icon (picture dropped): say which button")
                elif prev_pic:
                    notes.append("follows a screenshot (dropped)")
                tx = p["text"]
                if tx[:1] in "\u25cf\u25a0\u30fb":
                    notes.append("bullet item")
                elif tx[:1] in "\u203b":
                    notes.append("note (*)")
                elif tx[:1] == "\uff08" and tx[1:2].isdigit():
                    notes.append("numbered step")
                if p["see"]:
                    notes.append("jumps to " + ", ".join(_title_note(T[x]) for x in p["see"]))
                out.append((f"{t['id']}.p{i}", tx, "; ".join(notes)))
            prev_pic = p["kind"] == "picture"
    return out


def _title_note(t):  # helpdoc links the English title of the target if the paragraph mentions it
    return f"{t['id']}.t" if t["title"] else f"popup {t['id']} (in {t['parent']})"




def _ttl_check(hf, tps):
    ttl = hf.ttl()
    if not ttl:
        return None
    mine = {t["offset"]: t["title"] for t in tps}
    ok = sum(1 for o, s in ttl.items() if mine.get(o) == s)
    return f"{ok}/{len(ttl)}"


def main():
    if len(sys.argv) >= 3 and sys.argv[2] == "--files":
        hf = HelpFile(sys.argv[1])
        for k, v in sorted(hf.files.items(), key=lambda kv: kv[1]):
            print(f"{v:8d} {len(hf.file(k)):8d} {k}")
        print("minor", hf.minor, "flags", hf.flags, "compressed", hf.compressed, "title", hf.title.encode("ascii", "replace"))
        return
    folder, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    m = load(folder)
    with open(os.path.join(outdir, "topics_jp.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    us = units(m)
    with open(os.path.join(outdir, "sample.txt"), "w", encoding="utf-8", newline="\n") as f:
        for t in m["topics"]:
            if t["id"] in SAMPLE:
                f.write(dump_topic(t) + "\n")
    print("topics", len(m["topics"]), "titled", sum(1 for t in m["topics"] if t["title"]),
          "popups", sum(1 for t in m["topics"] if t["popup"]), "contents entries", len(m["contents"]))
    print("units", len(us), "jp chars", sum(len(u[1]) for u in us))
    print("minor", m["minor"], "flags", m["flags"], "compressed", m["compressed"], "phrases", m["phrases"])
    print("stats", m["stats"], "contexts", m["n_contexts"], "ttl", m["ttl_match"])
    print("macros", sum(len(t["macros"]) for t in m["topics"]))


def dump_topic(t) -> str:
    head = t["title"] or f"(popup, parent {t['parent']})"
    lines = [f"===== {t['id']} {head}"]
    for i, p in enumerate(t["paragraphs"]):
        if p["kind"] == "picture":
            lines.append(f"  p{i} [picture |bm{p['bitmap']}] hotspots: {' '.join(p['hotspots'])}")
        elif p["kind"] == "link":
            lines.append(f"  p{i} [link -> {p['target']}] {p['text']}")
        else:
            see = f"  (see {' '.join(p['see'])})" if p["see"] else ""
            lines.append(f"  p{i} {'[icon] ' if p['kind'] == 'icon' else ''}{p['text']}{see}")
    return "\n".join(lines) + "\n"


SAMPLE = ("H004", "H007", "H062", "H063", "H106")

if __name__ == "__main__":
    main()
