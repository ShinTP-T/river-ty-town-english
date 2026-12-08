"""Bitmap text tools: find text labels in a palette bitmap and redraw them in English with Windows GDI.

The original images are never stored in the repo: the build reads them from the user's disc files and applies the
label specs in tools/image_specs.py. Text is drawn non-antialiased in black (or a given palette colour), so the
result only uses colours already in the 8-bit palette and the image stays byte-compatible with the game.
"""
import ctypes as C
import struct
import sys


# ------------------------------------------------------------------ palette DIB access
class DIB:
    def __init__(self, dib: bytes):
        self.hs, self.w, h, _, self.bpp, comp = struct.unpack_from("<IiiHHI", dib, 0)
        assert self.bpp == 8 and comp == 0, (self.bpp, comp)
        clr = struct.unpack_from("<I", dib, 32)[0] or 256
        self.ncol = clr
        self.pal = [tuple(dib[self.hs + 4 * i:self.hs + 4 * i + 3][::-1]) for i in range(clr)]
        self.bottom_up = h > 0
        self.h = abs(h)
        self.off = self.hs + 4 * clr
        self.stride = (self.w + 3) & ~3
        self.b = bytearray(dib)

    def _o(self, x, y):
        yy = self.h - 1 - y if self.bottom_up else y
        return self.off + yy * self.stride + x

    def get(self, x, y):
        return self.b[self._o(x, y)]

    def set(self, x, y, i):
        self.b[self._o(x, y)] = i

    def nearest(self, rgb):
        return min(range(self.ncol), key=lambda i: sum((a - b) ** 2 for a, b in zip(self.pal[i], rgb)))


def find_labels(d: DIB, ink, gap=3, min_px=6):
    """Bounding boxes of ink-coloured pixel clusters (labels), ignoring long straight lines."""
    pts = {(x, y) for y in range(d.h) for x in range(d.w) if d.get(x, y) in ink}
    # drop pixels on long horizontal/vertical runs (frames, rules, grids)
    def run(x, y, dx, dy):
        n = 0
        while (x + dx * n, y + dy * n) in pts:
            n += 1
        m = 0
        while (x - dx * m, y - dy * m) in pts:
            m += 1
        return n + m - 1
    pts = {p for p in pts if run(*p, 1, 0) < 16 and run(*p, 0, 1) < 16}
    boxes = []
    seen = set()
    for p in sorted(pts, key=lambda q: (q[1], q[0])):
        if p in seen:
            continue
        stack, comp = [p], []
        seen.add(p)
        while stack:
            x, y = stack.pop()
            comp.append((x, y))
            for dx in range(-gap, gap + 1):
                for dy in range(-1, 2):
                    q = (x + dx, y + dy)
                    if q in pts and q not in seen:
                        seen.add(q)
                        stack.append(q)
        if len(comp) >= min_px:
            xs, ys = [c[0] for c in comp], [c[1] for c in comp]
            boxes.append((min(xs), min(ys), max(xs) + 1, max(ys) + 1))
    return boxes


# ------------------------------------------------------------------ GDI text rendering
g, u = C.windll.gdi32, C.windll.user32
g.CreateFontW.restype = C.c_void_p
g.CreateCompatibleDC.restype = C.c_void_p
g.CreateDIBSection.restype = C.c_void_p
g.CreateDIBSection.argtypes = [C.c_void_p, C.c_char_p, C.c_uint, C.c_void_p, C.c_void_p, C.c_uint]
g.CreateCompatibleDC.argtypes = [C.c_void_p]
g.CreateFontW.argtypes = [C.c_int] * 5 + [C.c_uint] * 8 + [C.c_wchar_p]
g.SelectObject.restype = C.c_void_p
g.SelectObject.argtypes = [C.c_void_p, C.c_void_p]
g.DeleteObject.argtypes = [C.c_void_p]
g.DeleteDC.argtypes = [C.c_void_p]
g.SetBkMode.argtypes = [C.c_void_p, C.c_int]
g.SetTextColor.argtypes = [C.c_void_p, C.c_uint]
g.TextOutW.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_wchar_p, C.c_int]
g.GetTextExtentPoint32W.argtypes = [C.c_void_p, C.c_wchar_p, C.c_int, C.c_void_p]


class SIZE(C.Structure):
    _fields_ = [("cx", C.c_long), ("cy", C.c_long)]


def render_mask(text, face, px, bold=False):
    """Return (w, h, rows of 0/1) for text drawn non-antialiased at a cell height of px pixels."""
    dc = g.CreateCompatibleDC(None)
    font = g.CreateFontW(-px, 0, 0, 0, 700 if bold else 400, 0, 0, 0, 0, 0, 0, 3, 0, face)  # 3 = NONANTIALIASED
    old = g.SelectObject(dc, font)
    sz = SIZE()
    g.GetTextExtentPoint32W(dc, text, len(text), C.byref(sz))
    w, h = sz.cx + 2, sz.cy + 2
    bmi = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = C.c_void_p()
    hb = g.CreateDIBSection(dc, bmi, 0, C.byref(bits), None, 0)
    ob = g.SelectObject(dc, hb)
    C.memset(bits, 0xFF, w * h * 4)
    g.SetBkMode(dc, 1)
    g.SetTextColor(dc, 0)
    g.TextOutW(dc, 0, 0, text, len(text))
    g.GdiFlush()
    raw = C.string_at(bits, w * h * 4)
    rows = [[1 if raw[(y * w + x) * 4] < 128 else 0 for x in range(w)] for y in range(h)]
    g.SelectObject(dc, ob)
    g.DeleteObject(hb)
    g.SelectObject(dc, old)
    g.DeleteObject(font)
    g.DeleteDC(dc)
    # trim empty columns/rows on the right/bottom only (keep the font's top bearing for baseline consistency)
    while w and not any(r[w - 1] for r in rows):
        w -= 1
        rows = [r[:w] for r in rows]
    return w, h, rows


def text_width(text, face, px, bold=False):
    return render_mask(text, face, px, bold)[0]


def draw(d: DIB, x, y, text, face, px, ink, bold=False, align="left", max_w=None):
    w, h, rows = render_mask(text, face, px, bold)
    if max_w is not None and w > max_w:
        raise ValueError(f"{text!r}: {w}px > {max_w}px")
    if align == "right":
        x -= w
    elif align == "center":
        x -= w // 2
    for yy in range(h):
        for xx in range(w):
            if rows[yy][xx] and 0 <= x + xx < d.w and 0 <= y + yy < d.h:
                d.set(x + xx, y + yy, ink)
    return w


def fill(d: DIB, box, idx):
    x0, y0, x1, y1 = box
    for y in range(y0, y1):
        for x in range(x0, x1):
            d.set(x, y, idx)


if __name__ == "__main__":
    import pefile
    pe = pefile.PE(sys.argv[1])
    want = {int(a) for a in sys.argv[2:]}
    for t in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id != 2:
            continue
        for e in t.directory.entries:
            if e.id not in want:
                continue
            dd = e.directory.entries[0].data.struct
            d = DIB(pe.get_data(dd.OffsetToData, dd.Size))
            black = {i for i, c in enumerate(d.pal) if sum(c) < 60}
            print(f"res{e.id} {d.w}x{d.h} black={sorted(black)[:4]}")
            for bx in find_labels(d, black):
                print("  ", bx, f"{bx[2]-bx[0]}x{bx[3]-bx[1]}", "bg", d.get(max(bx[0] - 2, 0), bx[1]))


# ------------------------------------------------------------------ apply specs
def cap_top(face, px):
    _, _, rows = render_mask("H", face, px)
    return next(i for i, r in enumerate(rows) if any(r))


def apply_specs(dib: bytes, specs, face, px, ink, bg) -> bytes:
    d = DIB(dib)
    for sp in specs:
        box, text, align, ax = sp[:4]
        f, p = (sp[4], sp[5]) if len(sp) > 4 else (face, px)
        fill(d, box, bg)
        y = box[1] + 1 - cap_top(f, p) if p >= 11 else box[1] - cap_top(f, p)
        draw(d, ax, y, text, f, p, ink, align=align)
    return bytes(d.b)
