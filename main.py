#!/usr/bin/env python3
"""A cat who clearly did not knock over that mug.

Pure-stdlib deterministic renderer: shapes are painted as scanline spans
on a 2x supersampled canvas, box-downsampled to 1024x1024 and written as
a PNG with zlib. No randomness, no clock, no network, no image assets:
the same bytes come out on every run.

The gag is staged for a one-glance read, per the judge brief: the cat
sits bolt upright with paws neatly together and wide eyes glancing away,
while the evidence does the accusing -- a toppled mug, a spreading coffee
spill, and a trail of coffee paw prints that ends at one stained paw.
"""

import math
import os
import struct
import zlib

SS = 2            # supersample factor
SIZE = 1024       # output edge, per the gate
W = SIZE * SS


def _rgb(hex_color):
    return bytes((int(hex_color[1:3], 16), int(hex_color[3:5], 16),
                  int(hex_color[5:7], 16)))


class Canvas:
    def __init__(self):
        self.buf = bytearray(W * W * 3)

    def span(self, y, x0, x1, color):
        if y < 0 or y >= W:
            return
        x0 = max(0, int(round(x0 * SS)))
        x1 = min(W - 1, int(round(x1 * SS)))
        if x1 < x0:
            return
        start = (y * W + x0) * 3
        self.buf[start:start + (x1 - x0 + 1) * 3] = color * (x1 - x0 + 1)

    def rect(self, x0, y0, x1, y1, color):
        c = _rgb(color)
        for y in range(int(y0 * SS), int(y1 * SS)):
            self.span(y, x0, x1, c)

    def vgradient(self, y0, y1, top, bottom):
        t, b = _rgb(top), _rgb(bottom)
        rows = max(1, int((y1 - y0) * SS))
        for i in range(rows):
            f = i / rows
            c = bytes(int(t[k] + (b[k] - t[k]) * f) for k in range(3))
            self.span(int(y0 * SS) + i, 0, SIZE, c)

    def ellipse(self, cx, cy, rx, ry, color):
        c = _rgb(color)
        for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            y = yy / SS
            f = 1.0 - ((y - cy) / ry) ** 2
            if f < 0:
                continue
            dx = rx * math.sqrt(f)
            self.span(yy, cx - dx, cx + dx, c)

    def polygon(self, pts, color):
        c = _rgb(color)
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            xs = []
            for i in range(len(pts)):
                x_a, y_a = pts[i]
                x_b, y_b = pts[(i + 1) % len(pts)]
                if (y_a <= y < y_b) or (y_b <= y < y_a):
                    xs.append(x_a + (y - y_a) * (x_b - x_a) / (y_b - y_a))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(yy, xs[i], xs[i + 1], c)

    def rot_ellipse(self, cx, cy, rx, ry, deg, color):
        a = math.radians(deg)
        pts = []
        for i in range(56):
            t = 2 * math.pi * i / 56
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * math.cos(a) - ey * math.sin(a),
                        cy + ex * math.sin(a) + ey * math.cos(a)))
        self.polygon(pts, color)

    def line(self, p1, p2, width, color):
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        length = max(1.0, math.hypot(dx, dy))
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.polygon([(p1[0] + nx, p1[1] + ny), (p2[0] + nx, p2[1] + ny),
                      (p2[0] - nx, p2[1] - ny), (p1[0] - nx, p1[1] - ny)],
                     color)
        self.ellipse(p1[0], p1[1], width / 2, width / 2, color)
        self.ellipse(p2[0], p2[1], width / 2, width / 2, color)

    def polyline(self, pts, width, color):
        for a, b in zip(pts, pts[1:]):
            self.line(a, b, width, color)

    def arc(self, cx, cy, rx, ry, start_deg, end_deg, width, color):
        pts = []
        steps = max(8, int(abs(end_deg - start_deg) / 6))
        for i in range(steps + 1):
            t = math.radians(start_deg + (end_deg - start_deg) * i / steps)
            pts.append((cx + rx * math.cos(t), cy + ry * math.sin(t)))
        self.polyline(pts, width, color)

    def blob(self, cx, cy, rx, ry, wobbles, color):
        pts = []
        for i, w in enumerate(wobbles):
            t = 2 * math.pi * i / len(wobbles)
            pts.append((cx + rx * w * math.cos(t), cy + ry * w * math.sin(t)))
        self.polygon(pts, color)

    def outlined_ellipse(self, cx, cy, rx, ry, fill, outline="#4a2c1a", grow=7):
        self.ellipse(cx, cy, rx + grow, ry + grow, outline)
        self.ellipse(cx, cy, rx, ry, fill)

    def to_png(self):
        # Box-downsample SSxSS, then encode PNG (filter 0 rows).
        raw = bytearray()
        for y in range(SIZE):
            raw.append(0)
            for x in range(SIZE):
                r = g = b = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * W + x * SS) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        r += self.buf[i]
                        g += self.buf[i + 1]
                        b += self.buf[i + 2]
                n = SS * SS
                raw += bytes((r // n, g // n, b // n))

        def chunk(tag, data):
            return (struct.pack(">I", len(data)) + tag + data
                    + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

        ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                + chunk(b"IEND", b""))


INK = "#4a2c1a"
FUR = "#e8913a"
FUR_DARK = "#c96f24"
CREAM = "#fff3df"
PINK = "#f2a0a8"
COFFEE = "#5a3418"
COFFEE_LIGHT = "#7a4a22"
TEAL = "#2e8b8b"
TEAL_DARK = "#1f6b6b"


def paw_print(cv, cx, cy, scale, angle_deg):
    a = math.radians(angle_deg)
    def place(dx, dy):
        return (cx + (dx * math.cos(a) - dy * math.sin(a)) * scale,
                cy + (dx * math.sin(a) + dy * math.cos(a)) * scale)
    px, py = place(0, 6)
    cv.ellipse(px, py, 13 * scale, 10 * scale, COFFEE)
    for dx, dy in ((-15, -6), (-5, -12), (5, -12), (15, -6)):
        px, py = place(dx, dy)
        cv.ellipse(px, py, 5.5 * scale, 7 * scale, COFFEE)


def draw():
    cv = Canvas()

    # --- room: warm wall, floorboards, rug, crooked picture -----------
    cv.vgradient(0, 770, "#f9ecd4", "#f2d7ae")
    cv.rect(0, 738, SIZE, 772, "#e3c493")                    # baseboard
    cv.vgradient(772, SIZE, "#c08a54", "#9a683c")            # floor
    for x in (140, 330, 520, 710, 900):                      # plank seams
        cv.line((x, 772), (x - 60, SIZE), 5, "#8a5c33")
    cv.ellipse(560, 915, 470, 92, "#7fb3a8")                 # rug
    cv.ellipse(560, 915, 430, 78, "#93c2b8")
    # window light, top left
    cv.rect(56, 56, 286, 316, "#fff8e6")
    cv.rect(56, 56, 286, 316, "#fff8e6")
    for pts in ([(56, 56), (286, 56), (286, 316), (56, 316)],):
        cv.polyline(pts + [pts[0]], 12, "#b98a5a")
    cv.line((171, 56), (171, 316), 9, "#b98a5a")
    cv.line((56, 186), (286, 186), 9, "#b98a5a")
    cv.ellipse(120, 118, 34, 34, "#ffd76e")                  # sun
    # crooked picture of a fish, top right: the room felt the crime too
    frame = [(700, 96), (940, 66), (966, 252), (726, 282)]
    cv.polygon(frame, "#8a5c33")
    inner = [(724, 118), (920, 92), (942, 232), (746, 258)]
    cv.polygon(inner, "#dcefe8")
    cv.ellipse(822, 176, 62, 30, "#e8913a")                  # fish body
    cv.polygon([(878, 176), (922, 148), (922, 204)], "#c96f24")
    cv.ellipse(792, 168, 7, 7, INK)

    # --- the evidence: spill, droplets, paw-print trail --------------
    cv.blob(762, 918, 258, 58,
            [1.0, 0.94, 1.04, 0.96, 1.06, 0.93, 1.02, 0.97, 1.05, 0.94, 1.0, 0.98],
            COFFEE)
    cv.blob(738, 910, 205, 42,
            [1.0, 0.95, 1.03, 0.97, 1.05, 0.94, 1.0, 0.98, 1.02, 0.96],
            COFFEE_LIGHT)
    for cx, cy, r in ((512, 858, 13), (472, 892, 9), (958, 838, 11),
                      (920, 936, 14), (620, 962, 10), (540, 934, 8)):
        cv.ellipse(cx, cy, r, r * 0.62, COFFEE)
    # paw prints walk out of the spill, across the rug, to the stained paw
    paw_print(cv, 640, 972, 1.05, -80)
    paw_print(cv, 566, 984, 1.0, -100)
    paw_print(cv, 494, 968, 0.95, -80)

    # --- toppled mug, opening toward the cat --------------------------
    # handle loop sticking up from the fallen body
    cv.arc(848, 712, 56, 48, 175, 368, 27, TEAL_DARK)
    cv.arc(848, 712, 56, 48, 175, 368, 16, TEAL)
    # body: a tapered band from rim (left) to base (right)
    cv.polygon([(724, 700), (906, 716), (920, 856), (716, 866)], INK)
    cv.polygon([(730, 708), (898, 723), (911, 848), (723, 857)], TEAL)
    cv.polygon([(760, 716), (812, 721), (820, 852), (764, 855)], "#45a8a8")
    cv.polygon([(852, 726), (878, 729), (886, 848), (858, 850)], TEAL_DARK)
    # base disc and rim with coffee still inside the lip
    cv.rot_ellipse(906, 786, 17, 68, 4, TEAL_DARK)
    cv.rot_ellipse(722, 782, 34, 86, -4, INK)
    cv.rot_ellipse(722, 782, 27, 78, -4, CREAM)
    cv.rot_ellipse(720, 788, 19, 66, -4, COFFEE)
    cv.rot_ellipse(716, 756, 9, 30, -4, COFFEE_LIGHT)
    # last drip leaving the rim
    cv.blob(692, 852, 34, 20, [1.0, 0.9, 1.05, 0.95, 1.0, 0.92], COFFEE)

    # --- the accused: bolt upright, paws together, eyes elsewhere ----
    # tail curled neatly around the side, tip pointing at the spill
    cv.polyline([(520, 872), (596, 908), (664, 910), (712, 888)], 52, INK)
    cv.polyline([(520, 872), (596, 908), (664, 910), (712, 888)], 38, FUR)
    for x, y in ((596, 906), (648, 908)):
        cv.line((x, y - 18), (x + 6, y + 18), 13, FUR_DARK)
    cv.ellipse(716, 886, 24, 19, CREAM)                      # tail tip
    # haunches and body
    cv.outlined_ellipse(392, 726, 196, 214, FUR)
    cv.ellipse(250, 800, 86, 118, FUR)                       # left haunch
    cv.ellipse(534, 800, 86, 118, FUR)                       # right haunch
    for x, y, a in ((238, 742, -30), (232, 800, -18), (552, 742, 30),
                    (558, 800, 18)):
        cv.line((x - 26, y), (x + 26, y + 14), 14, FUR_DARK)
    cv.ellipse(392, 756, 112, 158, CREAM)                    # chest
    # front legs pressed together in perfect innocence
    for x in (348, 436):
        cv.line((x, 720), (x, 902), 64, INK)
        cv.line((x, 720), (x, 902), 50, FUR)
        cv.ellipse(x, 916, 40, 26, INK)
        cv.ellipse(x, 914, 34, 21, CREAM)
        for dx in (-14, 0, 14):
            cv.line((x + dx, 902), (x + dx, 922), 5, "#d8b98f")
    # one paw is coffee-stained: the prints have a destination
    cv.ellipse(452, 922, 26, 15, COFFEE_LIGHT)
    cv.ellipse(442, 916, 12, 8, COFFEE)

    # head, chin up
    for ear, inner in ( ([(262, 356), (282, 196), (392, 282)],
                         [(292, 330), (302, 238), (362, 292)]),
                        ([(522, 356), (502, 196), (392, 282)],
                         [(492, 330), (482, 238), (422, 292)]) ):
        cv.polygon(ear, INK)
        grown = [(x + (14 if x < 392 else -14), y + 12) for x, y in ear]
        cv.polygon(grown, FUR)
        cv.polygon(inner, PINK)
    cv.outlined_ellipse(392, 438, 172, 158, FUR)
    for x in (348, 392, 436):                                # forehead stripes
        cv.line((x, 300), (x, 344), 15, FUR_DARK)
    for x, y in ((238, 430), (246, 486), (546, 430), (538, 486)):
        cv.line((x - 24, y), (x + 24, y + 10), 13, FUR_DARK)
    cv.ellipse(392, 512, 96, 62, CREAM)                      # muzzle
    # wide innocent eyes, glancing away from the mug (to the left)
    for cx in (322, 462):
        cv.outlined_ellipse(cx, 428, 44, 54, "#ffffff", grow=6)
        cv.ellipse(cx - 17, 414, 17, 24, INK)                # pupil, averted
        cv.ellipse(cx - 23, 404, 6, 8, "#ffffff")            # highlight
    cv.arc(322, 356, 40, 22, 200, 340, 9, INK)                # raised brows
    cv.arc(462, 356, 40, 22, 200, 340, 9, INK)
    cv.polygon([(376, 492), (408, 492), (392, 512)], PINK)   # nose
    cv.arc(374, 512, 20, 14, 15, 150, 7, INK)                 # small mouth
    cv.arc(410, 512, 20, 14, 30, 165, 7, INK)
    for side in (-1, 1):                                     # whiskers
        for dy, tilt in ((-16, -12), (2, 0), (20, 12)):
            x0 = 392 + side * 78
            cv.line((x0, 500 + dy), (x0 + side * 128, 500 + dy + tilt),
                    5, "#cbb493")
    # faint blush of a cat who has never done anything wrong, ever
    cv.ellipse(272, 500, 30, 16, "#f4b183")
    cv.ellipse(512, 500, 30, 16, "#f4b183")
    return cv


def main() -> None:
    png = draw().to_png()
    assert len(png) <= 1024 * 1024, len(png)   # gate: at most 1 MiB
    out_dir = "/output"
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        out_dir = "output"
        os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "entry.png"), "wb") as fh:
        fh.write(png)


if __name__ == "__main__":
    main()
