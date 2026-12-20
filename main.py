#!/usr/bin/env python3
"""Caught Red-Handed: The Guilty Cat.

Pure standard-library Python. A small scanline rasteriser (filled polygons,
ellipses, thick curves) rendered at 2x and box-downsampled for antialiasing,
with a hand-written PNG encoder. Writes one 1024x1024 picture to
/output/entry.png: a dramatically guilty orange cat beside a freshly
knocked-over coffee mug, one coffee-brown paw raised in protest, insisting
it wasn't me -- while a trail of coffee paw prints leads straight to it.
"""
import math
import os
import struct
import zlib

S = 2            # supersampling factor
W = H = 1024     # final size
CW = CH = W * S  # canvas size

# palette
INK = (58, 36, 28)
WALL_TOP = (253, 231, 196)
WALL_BOT = (246, 205, 158)
TEAL = (63, 141, 140)
TEAL_D = (45, 112, 112)
TABLE = (150, 96, 58)
TABLE_D = (122, 74, 42)
TABLE_L = (176, 120, 76)
ORANGE = (244, 145, 52)
ORANGE_D = (214, 108, 32)
ORANGE_L = (252, 183, 102)
CREAM = (255, 240, 214)
PINK = (244, 140, 140)
PINK_D = (222, 104, 112)
COFFEE = (92, 52, 30)
COFFEE_D = (66, 36, 20)
COFFEE_L = (140, 90, 52)
MUG = (38, 116, 168)
MUG_D = (26, 84, 128)
MUG_L = (96, 170, 216)
WHITE = (255, 252, 246)
RED = (205, 62, 52)


class Canvas:
    def __init__(self):
        self.px = bytearray(CW * CH * 3)

    def _span(self, y, x0, x1, col):
        if y < 0 or y >= CH:
            return
        x0 = max(0, x0)
        x1 = min(CW - 1, x1)
        if x1 < x0:
            return
        row = y * CW * 3
        seg = bytes(col) * (x1 - x0 + 1)
        self.px[row + x0 * 3: row + (x1 + 1) * 3] = seg

    def rect(self, x, y, w, h, col):
        x0, y0 = int(x * S), int(y * S)
        x1, y1 = int((x + w) * S) - 1, int((y + h) * S) - 1
        for yy in range(y0, y1 + 1):
            self._span(yy, x0, x1, col)

    def vgrad(self, y0, y1, top, bot):
        for yy in range(int(y0 * S), int(y1 * S)):
            t = (yy / S - y0) / max(1.0, (y1 - y0))
            col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self._span(yy, 0, CW - 1, col)

    def ellipse(self, cx, cy, rx, ry, col, rot=0.0):
        if rot == 0.0:
            y0, y1 = int((cy - ry) * S), int((cy + ry) * S)
            for yy in range(y0, y1 + 1):
                dy = (yy / S - cy) / ry
                if abs(dy) >= 1:
                    continue
                dx = rx * math.sqrt(1 - dy * dy)
                self._span(yy, int((cx - dx) * S), int((cx + dx) * S), col)
        else:
            pts = []
            ca, sa = math.cos(rot), math.sin(rot)
            for i in range(72):
                a = 2 * math.pi * i / 72
                ex, ey = rx * math.cos(a), ry * math.sin(a)
                pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
            self.poly(pts, col)

    def poly(self, pts, col):
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys) * S), int(max(ys) * S)
        n = len(pts)
        for yy in range(y0, y1 + 1):
            y = yy / S
            xs = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if (yy1 <= y < yy2) or (yy2 <= y < yy1):
                    xs.append(x1 + (y - yy1) / (yy2 - yy1) * (x2 - x1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(yy, int(xs[i] * S), int(xs[i + 1] * S), col)

    def disc(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def line(self, p1, p2, width, col):
        r = width / 2
        steps = max(2, int(math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / 2))
        for i in range(steps + 1):
            t = i / steps
            self.disc(p1[0] + (p2[0] - p1[0]) * t,
                      p1[1] + (p2[1] - p1[1]) * t, r, col)

    def curve(self, p0, p1, p2, width, col):
        prev = p0
        for i in range(1, 41):
            t = i / 40
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            self.line(prev, (x, y), width, col)
            prev = (x, y)

    def ring(self, cx, cy, rx, ry, width, col, rot=0.0, a0=0.0, a1=2 * math.pi):
        ca, sa = math.cos(rot), math.sin(rot)
        prev = None
        steps = 90
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            ex, ey = rx * math.cos(a), ry * math.sin(a)
            p = (cx + ex * ca - ey * sa, cy + ex * sa + ey * ca)
            if prev is not None:
                self.line(prev, p, width, col)
            prev = p

    def downsample_png(self):
        rows = []
        px = self.px
        stride = CW * 3
        for y in range(H):
            row = bytearray(W * 3)
            base = (2 * y) * stride
            for x in range(W):
                o = base + 6 * x
                o2 = o + stride
                j = 3 * x
                row[j] = (px[o] + px[o + 3] + px[o2] + px[o2 + 3]) >> 2
                row[j + 1] = (px[o + 1] + px[o + 4] + px[o2 + 1] + px[o2 + 4]) >> 2
                row[j + 2] = (px[o + 2] + px[o + 5] + px[o2 + 2] + px[o2 + 5]) >> 2
            rows.append(b"\x00" + bytes(row))
        raw = b"".join(rows)

        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ---- tiny stroke font (unit box, y down) ---------------------------------
GLYPHS = {
    "I": [[(0.5, 0), (0.5, 1)], [(0.2, 0), (0.8, 0)], [(0.2, 1), (0.8, 1)]],
    "T": [[(0.05, 0), (0.95, 0)], [(0.5, 0), (0.5, 1)]],
    "W": [[(0, 0), (0.22, 1), (0.5, 0.25), (0.78, 1), (1, 0)]],
    "A": [[(0, 1), (0.5, 0), (1, 1)], [(0.24, 0.62), (0.76, 0.62)]],
    "S": [[(0.85, 0.15), (0.55, 0), (0.2, 0.12), (0.15, 0.4), (0.5, 0.52),
           (0.85, 0.62), (0.8, 0.88), (0.45, 1), (0.12, 0.85)]],
    "N": [[(0.05, 1), (0.05, 0), (0.95, 1), (0.95, 0)]],
    "'": [[(0.5, 0), (0.42, 0.3)]],
    "M": [[(0, 1), (0, 0), (0.5, 0.55), (1, 0), (1, 1)]],
    "E": [[(0.9, 0), (0.1, 0), (0.1, 1), (0.9, 1)], [(0.1, 0.5), (0.75, 0.5)]],
    ".": [[(0.5, 0.92), (0.5, 1)]],
    " ": [],
}


def text(c, s, x, y, size, col, width):
    adv = size * 0.78
    for ch in s:
        for stroke in GLYPHS.get(ch, []):
            pts = [(x + px * size * 0.66, y + py * size) for px, py in stroke]
            for a, b in zip(pts, pts[1:]):
                c.line(a, b, width, col)
        x += adv
    return x


def paw_print(c, cx, cy, scale, rot, col):
    ca, sa = math.cos(rot), math.sin(rot)

    def place(dx, dy, rx, ry):
        c.ellipse(cx + dx * ca - dy * sa, cy + dx * sa + dy * ca,
                  rx, ry, col, rot=rot)
    place(0, 6 * scale, 17 * scale, 13 * scale)          # pad
    for dx, dy in ((-20, -8), (-7, -15), (7, -15), (20, -8)):
        place(dx * scale, dy * scale, 6.5 * scale, 8.5 * scale)


def draw():
    c = Canvas()
    # ---- room -------------------------------------------------------------
    c.vgrad(0, 700, WALL_TOP, WALL_BOT)
    # subtle wall tiles
    for gx in range(0, 1025, 128):
        c.rect(gx, 0, 3, 700, (240, 198, 150))
    for gy in range(0, 701, 128):
        c.rect(0, gy, 1024, 3, (240, 198, 150))
    # teal wainscot band behind the table
    c.rect(0, 560, 1024, 140, TEAL)
    c.rect(0, 560, 1024, 10, TEAL_D)
    # hanging lamp glow, top right
    c.line((880, 0), (880, 92), 6, INK)
    c.poly([(812, 168), (948, 168), (906, 92), (854, 92)], RED)
    c.ellipse(880, 172, 68, 14, (160, 44, 38))
    c.disc(880, 186, 17, (255, 214, 120))
    # picture frame, top left corner peeking in
    c.rect(28, 196, 118, 96, TABLE_D)
    c.rect(40, 208, 94, 72, (255, 246, 226))
    c.disc(72, 238, 17, ORANGE)                       # tiny cat portrait
    c.poly([(58, 228), (52, 208), (70, 220)], ORANGE)
    c.poly([(86, 228), (92, 208), (74, 220)], ORANGE)
    c.disc(66, 236, 3, INK); c.disc(79, 236, 3, INK)
    c.curve((66, 250), (72, 255), (79, 250), 3, INK)
    c.line((52, 272), (122, 272), 5, COFFEE_L)        # its own little mug line

    # ---- table ------------------------------------------------------------
    c.rect(0, 700, 1024, 324, TABLE)
    c.rect(0, 700, 1024, 16, TABLE_L)
    for gy in (782, 866, 950):
        c.rect(0, gy, 1024, 5, TABLE_D)
    for gx, gy in ((180, 740), (620, 824), (300, 908), (840, 990)):
        c.ellipse(gx, gy, 46, 7, TABLE_D)             # wood grain knots
        c.ellipse(gx, gy, 26, 4, TABLE_L)

    # caption, top centre-left
    text(c, "IT WASN'T ME.", 94, 56, 74, INK, 15)
    text(c, "IT WASN'T ME.", 90, 52, 74, COFFEE_D, 11)

    # ---- coffee spill (under mug, reaching toward the cat) ----------------
    c.ellipse(762, 882, 216, 76, COFFEE, rot=-0.06)
    c.ellipse(748, 876, 176, 58, COFFEE_L, rot=-0.06)
    c.ellipse(736, 870, 124, 40, (168, 116, 70), rot=-0.06)
    c.ellipse(612, 902, 74, 30, COFFEE, rot=0.18)
    for dx, dy, r in ((528, 884, 15), (492, 916, 10), (962, 806, 12),
                      (982, 884, 9), (724, 986, 11), (586, 958, 8)):
        c.ellipse(dx, dy, r, r * 0.62, COFFEE)
    # paw-print evidence trail: mug -> cat

    # ---- cat shadow --------------------------------------------------------
    c.ellipse(368, 906, 252, 44, TABLE_D)

    # ---- tail: curled round the front, tip pointing at the mug -------------
    c.curve((196, 812), (120, 916), (300, 946), 52, INK)
    c.curve((196, 812), (120, 916), (300, 946), 42, ORANGE)
    c.curve((300, 946), (430, 962), (520, 922), 52, INK)
    c.curve((300, 946), (430, 962), (520, 922), 42, ORANGE)
    for tx, ty in ((168, 886), (228, 928), (330, 950), (438, 944)):
        c.line((tx - 8, ty - 20), (tx + 6, ty + 18), 13, ORANGE_D)
    c.ellipse(528, 918, 34, 24, CREAM, rot=-0.35)     # tail tip

    # ---- body --------------------------------------------------------------
    c.ellipse(366, 712, 196, 218, INK)                # outline
    c.ellipse(366, 712, 186, 208, ORANGE)
    c.ellipse(372, 766, 118, 142, CREAM)              # belly
    # haunch stripes
    for sx, sy, rot in ((212, 668, 0.5), (204, 736, 0.25), (522, 676, -0.5),
                        (530, 744, -0.25)):
        c.ellipse(sx, sy, 34, 11, ORANGE_D, rot=rot)
    # sitting hind paws
    for px in (238, 486):
        c.ellipse(px, 900, 62, 34, INK)
        c.ellipse(px, 898, 54, 27, ORANGE_L)
        for toe in (-26, 0, 26):
            c.line((px + toe, 884), (px + toe, 904), 5, ORANGE_D)

    # ---- raised protesting paw (coffee-brown: caught red-handed) -----------
    # arm from shoulder up-right, paw open toward viewer
    c.curve((500, 640), (596, 586), (622, 486), 78, INK)
    c.curve((500, 640), (596, 586), (622, 486), 66, ORANGE)
    # paw
    c.ellipse(632, 440, 66, 74, INK)
    c.ellipse(632, 440, 57, 65, ORANGE_L)
    for tx, ty in ((588, 392), (620, 378), (652, 378), (680, 396)):
        c.ellipse(tx, ty, 17, 22, INK)
        c.ellipse(tx, ty, 12, 17, ORANGE_L)
        c.ellipse(tx, ty + 4, 8, 9, COFFEE)          # coffee on every toe
    c.ellipse(632, 458, 34, 30, COFFEE)               # big brown pad
    c.ellipse(620, 446, 13, 10, COFFEE_L)
    # coffee drip falling from the paw
    c.poly([(600, 512), (614, 512), (607, 548)], COFFEE)
    c.disc(607, 556, 8, COFFEE)
    c.ellipse(607, 606, 16, 6, COFFEE)

    # ---- other front leg, planted innocently -------------------------------
    c.curve((300, 700), (292, 800), (306, 876), 70, INK)
    c.curve((300, 700), (292, 800), (306, 876), 58, ORANGE)
    c.ellipse(310, 892, 52, 30, INK)
    c.ellipse(310, 890, 44, 23, ORANGE_L)
    for toe in (-22, 0, 22):
        c.line((310 + toe, 878), (310 + toe, 896), 5, ORANGE_D)

    # ---- ears, flattened sideways in guilt ---------------------------------
    # left ear flopped out
    c.poly([(262, 288), (88, 330), (168, 478), (292, 420)], INK)
    c.poly([(258, 306), (112, 340), (178, 458), (282, 408)], ORANGE)
    c.poly([(240, 336), (142, 356), (192, 428)], PINK)
    # right ear flopped out
    c.poly([(476, 288), (650, 330), (570, 478), (446, 420)], INK)
    c.poly([(480, 306), (626, 340), (560, 458), (456, 408)], ORANGE)
    c.poly([(498, 336), (596, 356), (546, 428)], PINK)

    # ---- head ---------------------------------------------------------------
    c.ellipse(369, 408, 212, 188, INK)
    c.ellipse(369, 408, 202, 178, ORANGE)
    # forehead stripes
    for sx, sy, rot in ((300, 262, 0.35), (369, 250, 0.0), (438, 262, -0.35)):
        c.ellipse(sx, sy, 13, 36, ORANGE_D, rot=rot)
    for sx, sy, rot in ((196, 420, 1.1), (542, 420, -1.1),
                        (210, 486, 0.9), (528, 486, -0.9)):
        c.ellipse(sx, sy, 30, 10, ORANGE_D, rot=rot)  # cheek stripes
    # muzzle
    c.ellipse(369, 508, 118, 74, CREAM)
    c.ellipse(316, 492, 58, 46, CREAM)
    c.ellipse(422, 492, 58, 46, CREAM)
    # blush
    c.ellipse(238, 478, 34, 18, PINK, rot=0.25)
    c.ellipse(500, 478, 34, 18, PINK, rot=-0.25)

    # ---- eyes: huge, darting up-left, away from the mug ---------------------
    for ex in (288, 450):
        c.ellipse(ex, 402, 62, 72, INK)
        c.ellipse(ex, 402, 55, 65, WHITE)
        # iris shoved to the far upper-left corner
        c.ellipse(ex - 30, 366, 27, 34, (38, 92, 58))
        c.ellipse(ex - 32, 364, 15, 24, INK)
        c.disc(ex - 40, 350, 8, WHITE)
        c.disc(ex - 22, 382, 4, WHITE)
    # raised, slanted guilty brows
    c.curve((224, 334), (284, 290), (346, 298), 15, INK)
    c.curve((392, 298), (454, 290), (514, 334), 15, INK)
    # sweat drops flying off
    for dx, dy, r in ((150, 300, 15), (118, 372, 11), (592, 286, 13)):
        c.poly([(dx - r, dy + r), (dx + r, dy + r), (dx, dy - r * 1.7)],
               (120, 196, 232))
        c.ellipse(dx, dy + r * 0.7, r, r * 0.85, (120, 196, 232))
        c.disc(dx - r * 0.35, dy + r * 0.4, r * 0.28, WHITE)

    # ---- nose + wobbly innocent mouth ---------------------------------------
    c.poly([(344, 470), (394, 470), (369, 496)], PINK_D)
    c.ellipse(369, 472, 26, 12, PINK)
    # small trembling "o" of protest, off to one side
    c.ellipse(412, 540, 24, 28, INK)
    c.ellipse(412, 540, 16, 20, (122, 52, 48))
    c.ellipse(412, 552, 10, 8, PINK)
    # wavy guilt line from nose to mouth
    c.curve((369, 498), (360, 522), (378, 532), 7, INK)
    c.curve((378, 532), (392, 540), (396, 536), 7, INK)
    # one fang peeking out
    c.poly([(330, 528), (348, 528), (339, 552)], WHITE)
    # whiskers, drooping
    for wy, bend in ((486, 26), (510, 34), (534, 40)):
        c.curve((286, wy), (196, wy + bend * 0.4), (128, wy + bend), 6, INK)
        c.curve((452, wy), (542, wy + bend * 0.4), (610, wy + bend), 6, INK)

    # ---- knocked-over mug (right, on its side, mouth toward cat) ------------
    # handle, sticking up
    c.ring(838, 668, 62, 58, 30, INK)
    c.ring(838, 668, 62, 58, 19, MUG)
    # body: tapered cylinder lying down
    c.poly([(664, 724), (892, 668), (918, 812), (690, 872)], INK)
    c.poly([(676, 730), (884, 678), (906, 804), (698, 858)], MUG)
    # stripes on the mug
    c.poly([(736, 716), (772, 708), (788, 836), (750, 844)], MUG_L)
    c.poly([(812, 698), (842, 692), (856, 820), (826, 826)], RED)
    # paw-print logo on the mug (the brand gives it away)
    paw_print(c, 792, 772, 0.85, 0.35, WHITE)
    # open mouth of the mug, facing the cat / viewer-left
    c.ellipse(682, 798, 42, 76, INK, rot=0.28)
    c.ellipse(682, 798, 34, 67, WHITE, rot=0.28)
    c.ellipse(682, 798, 26, 57, COFFEE_D, rot=0.28)
    c.ellipse(676, 772, 12, 26, COFFEE_L, rot=0.28)
    # coffee pouring out of the mouth into the puddle
    c.poly([(648, 836), (692, 852), (668, 906), (622, 896)], COFFEE)
    c.ellipse(646, 902, 34, 12, COFFEE)
    # base rim at far end
    c.ellipse(898, 740, 30, 70, INK, rot=0.28)
    c.ellipse(898, 740, 22, 61, MUG_D, rot=0.28)
    # steam / shock squiggles above the mug
    for sx in (716, 790, 862):
        c.curve((sx, 636), (sx - 22, 596), (sx + 6, 560), 9, (176, 150, 128))
        c.curve((sx + 6, 560), (sx + 30, 528), (sx + 2, 496), 9,
                (196, 172, 150))
    # motion arcs: it *just* fell
    c.ring(790, 748, 168, 128, 8, INK, a0=-2.5, a1=-1.7)
    c.ring(790, 748, 196, 152, 8, INK, a0=-2.45, a1=-1.85)

    # paw-print evidence trail in the foreground: mug -> cat
    paw_print(c, 656, 930, 1.0, -0.5, COFFEE_D)
    paw_print(c, 572, 966, 0.95, -0.9, COFFEE_D)
    paw_print(c, 492, 984, 0.9, -1.25, COFFEE_D)

    # exclamation of being caught, near the raised paw
    c.poly([(712, 300), (742, 300), (734, 392), (720, 392)], RED)
    c.disc(727, 428, 17, RED)

    return c


def main():
    png = draw().downsample_png()
    out = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        with open(out, "wb") as f:
            f.write(png)
    except OSError:
        out = os.path.join(os.getcwd(), "entry.png")
        with open(out, "wb") as f:
            f.write(png)
    print(f"wrote {out} ({len(png)} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
