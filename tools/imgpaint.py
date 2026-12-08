"""Redraw Japanese text baked into 8-bit photo/artwork bitmaps (anti-aliased English, palette kept).

Works on a packed DIB (resource bitmap) or a .bmp file. All painting is done in RGB; only pixels that
changed are mapped back to the bitmap's own palette (nearest colour), so the rest stays byte-identical
and the palette never changes. Build-time only (Pillow + numpy); recipes live in tools/image_specs.py.

Ops (each a tuple, first item the op name):
  ("fill", box, rgb)                     solid fill
  ("clear", box, rgb, keep_rgb_tol)      set every pixel in box that is not within tol of rgb to rgb
  ("patch", box, search)                 replace box with the best-matching same-size patch of texture
                                         found in the search box (border match), feathered 3 px
  ("inpaint", box)                       smooth diffusion fill from the box border (under new text)
  ("move", box, dx, dy, bg_rgb)          move a block of pixels; vacated area filled with bg
  ("text", x, y, text, style)            y is the vertical middle of the text line
Style keys: font (file in C:/Windows/Fonts), px, color or grad=(top_rgb, bottom_rgb), outline=(rgb, w),
  shadow=(dx, dy, rgb), align (left|center|right), max_w (shrink to fit).
"""
import os
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


class Bitmap:
    def __init__(self, data: bytes):
        self.file = data[:2] == b"BM"
        self.head = data[:14] if self.file else b""
        d = data[14:] if self.file else data
        self.d = bytearray(d)
        hs, w, h, _, bpp, comp = struct.unpack_from("<IiiHHI", d, 0)
        assert bpp == 8 and comp == 0, (bpp, comp)
        clr = struct.unpack_from("<I", d, 32)[0] or 256
        self.w, self.h, self.flip = w, abs(h), h > 0
        self.pal = np.frombuffer(d[hs:hs + 4 * clr], np.uint8).reshape(clr, 4)[:, 2::-1].astype(np.float32)
        self.off = hs + 4 * clr
        self.stride = (w + 3) & ~3
        a = np.frombuffer(bytes(d[self.off:self.off + self.stride * self.h]), np.uint8).reshape(self.h, self.stride)
        a = a[::-1] if self.flip else a
        self.idx = a[:, :w].copy()
        self.rgb = self.pal[self.idx]
        self.orig = self.rgb.copy()

    def to_bytes(self) -> bytes:
        changed = np.abs(self.rgb - self.orig).sum(2) > 0.5
        idx = self.idx.copy()
        if changed.any():
            px = self.rgb[changed]
            dist = ((px[:, None, :] - self.pal[None, :, :]) ** 2).sum(2)
            idx[changed] = dist.argmin(1).astype(np.uint8)
        rows = idx[::-1] if self.flip else idx
        buf = np.zeros((self.h, self.stride), np.uint8)
        buf[:, :self.w] = rows
        self.d[self.off:self.off + self.stride * self.h] = buf.tobytes()
        return self.head + bytes(self.d)

    # ---- ops ----
    def fill(self, box, rgb):
        x0, y0, x1, y1 = box
        self.rgb[y0:y1, x0:x1] = rgb

    def clear(self, box, rgb, tol=40):
        x0, y0, x1, y1 = box
        r = self.rgb[y0:y1, x0:x1]
        m = np.abs(r - np.array(rgb, np.float32)).max(2) > tol
        r[m] = rgb

    def patch(self, box, search):
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        b = 3
        tgt = self.rgb[y0 - b:y1 + b, x0 - b:x1 + b]
        ring = np.ones(tgt.shape[:2], bool)
        ring[b:-b, b:-b] = False
        best = None
        sx0, sy0, sx1, sy1 = search
        for sy in range(sy0 + b, sy1 - h - b, 2):
            for sx in range(sx0 + b, sx1 - w - b, 2):
                src = self.rgb[sy - b:sy + h + b, sx - b:sx + w + b]
                e = ((src[ring] - tgt[ring]) ** 2).sum()
                if best is None or e < best[0]:
                    best = (e, sx, sy)
        _, sx, sy = best
        src = self.rgb[sy - b:sy + h + b, sx - b:sx + w + b].copy()
        # feather: alpha 1 inside the box, ramping to 0 across the border ring
        yy, xx = np.mgrid[0:h + 2 * b, 0:w + 2 * b]
        dist = np.minimum.reduce([xx, yy, w + 2 * b - 1 - xx, h + 2 * b - 1 - yy]).astype(np.float32)
        a = np.clip(dist / b, 0, 1)[..., None]
        self.rgb[y0 - b:y1 + b, x0 - b:x1 + b] = src * a + tgt * (1 - a)

    def inpaint(self, box, iters=400):
        x0, y0, x1, y1 = box
        X0, Y0, X1, Y1 = max(x0 - 1, 0), max(y0 - 1, 0), min(x1 + 1, self.w), min(y1 + 1, self.h)
        r = self.rgb[Y0:Y1, X0:X1].copy()
        inner = np.zeros(r.shape[:2], bool)
        inner[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0] = True
        r[inner] = r[~inner].mean(0)
        for _ in range(iters):
            p = np.pad(r, ((1, 1), (1, 1), (0, 0)), mode="edge")
            avg = (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 4
            r[inner] = avg[inner]
        self.rgb[Y0:Y1, X0:X1] = r

    def move(self, box, dx, dy, bg):
        x0, y0, x1, y1 = box
        blk = self.rgb[y0:y1, x0:x1].copy()
        self.rgb[y0:y1, x0:x1] = bg
        self.rgb[y0 + dy:y1 + dy, x0 + dx:x1 + dx] = blk

    def text(self, x, y, text, st):
        px = st["px"]
        font = ImageFont.truetype(os.path.join(FONTS, st["font"]), px)
        if st.get("max_w"):
            while font.getlength(text) > st["max_w"] and px > 6:
                px -= 1
                font = ImageFont.truetype(os.path.join(FONTS, st["font"]), px)
        tw = font.getlength(text)
        x = {"left": x, "center": x - tw / 2, "right": x - tw}[st.get("align", "left")]
        m = Image.new("L", (self.w, self.h), 0)
        ImageDraw.Draw(m).text((round(x), y), text, font=font, fill=255, anchor="lm")
        mask = np.asarray(m, np.float32) / 255
        if "shadow" in st:
            dx, dy, c = st["shadow"]
            sm = np.roll(np.roll(mask, dy, 0), dx, 1)
            self._comp(sm, lambda: np.array(c, np.float32))
        if "outline" in st:
            c, ow = st["outline"]
            om = np.asarray(m.filter(ImageFilter.MaxFilter(2 * ow + 1)), np.float32) / 255
            self._comp(om, lambda: np.array(c, np.float32))
        if "grad" in st:
            top, bot = (np.array(c, np.float32) for c in st["grad"])
            ys = np.where(mask.any(1))[0]
            t = np.clip((np.arange(self.h) - ys[0]) / max(1, ys[-1] - ys[0]), 0, 1)[:, None, None]
            self._comp(mask, lambda: top * (1 - t) + bot * t)
        else:
            self._comp(mask, lambda: np.array(st.get("color", (255, 255, 255)), np.float32))

    def gtext(self, x, y, text, face, px, rgb, bold=False, align="left"):
        """Crisp (non-antialiased) GDI text for tiny sizes; y is the top of the text cell."""
        import imgtext
        w, h, rows = imgtext.render_mask(text, face, px, bold)
        x -= {"left": 0, "center": w // 2, "right": w}[align]
        m = np.array(rows, bool)
        self.rgb[y:y + h, x:x + w][m] = rgb

    def _comp(self, mask, color):
        a = mask[..., None]
        c = color()
        self.rgb = self.rgb * (1 - a) + np.broadcast_to(c, self.rgb.shape) * a if c.ndim > 1 else \
            self.rgb * (1 - a) + c * a


def apply(data: bytes, ops) -> bytes:
    bm = Bitmap(data)
    for op in ops:
        getattr(bm, op[0])(*op[1:])
    out = bm.to_bytes()
    assert len(out) == len(data)
    return out
