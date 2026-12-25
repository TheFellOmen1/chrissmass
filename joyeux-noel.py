import math
import os
import random
import select
import shutil
import signal
import sys
import termios
import time
import tty

BG = (3, 7, 18)

FONT = {
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10101", "10011", "10001", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
}

STOPS = (
    (0.00, (125, 211, 252)),
    (0.38, (59, 130, 246)),
    (0.74, (29, 78, 216)),
    (1.00, (30, 45, 140)),
)
ORNAMENTS = ((253, 230, 138), (251, 191, 36), (249, 168, 212), (255, 255, 255), (165, 243, 252))


def mix(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def tree_color(t):
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    for i in range(len(STOPS) - 1):
        p0, c0 = STOPS[i]
        p1, c1 = STOPS[i + 1]
        if t <= p1:
            return mix(c0, c1, (t - p0) / (p1 - p0))
    return STOPS[-1][1]


def star_poly(cx, cy, outer, inner, n=5):
    pts = []
    for i in range(n * 2):
        rad = inner if i % 2 else outer
        a = -math.pi / 2 + i * math.pi / n
        pts.append((cx + math.cos(a) * rad, cy + math.sin(a) * rad))
    return pts


def in_poly(x, y, pts):
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class Card:
    def __init__(self):
        self.t0 = time.time()
        self.bursts = []
        self.resize()

    def resize(self):
        sz = shutil.get_terminal_size((80, 24))
        self.cols = max(40, sz.columns)
        self.rows = max(14, sz.lines)
        self.W = self.cols
        self.H = (self.rows - 3) * 2
        self.buf = [0.0] * (self.W * self.H * 3)
        self.build()
        self.snow = [
            [random.uniform(0, self.W), random.uniform(0, self.H),
             random.uniform(3.5, 11.0), random.uniform(0, 6.28), random.uniform(0.8, 2.6)]
            for _ in range(max(18, self.W * self.H // 230))
        ]
        self.dust = [
            [random.uniform(0, self.W), random.uniform(0, self.H),
             random.uniform(1.5, 5.0), random.uniform(0, 6.28),
             random.choice(((96, 165, 250), (147, 197, 253), (59, 130, 246)))]
            for _ in range(max(14, self.W * self.H // 320))
        ]
        self.dirty = True

    def build(self):
        W, H = self.W, self.H
        pix = {}

        scale = 2 if W >= 170 else 1
        lines = ["JOYEUX NOËL"]
        if len(lines[0]) * 7 * scale - 2 * scale > W - 2:
            lines = ["JOYEUX", "NOËL"]
        # flaque de lumière sous le sapin
        # flaque de lumière sous le sapin
        y = 2 * scale
        for line in lines:
            wpx = len(line) * 7 * scale - 2 * scale
            x0 = (W - wpx) // 2
            self.draw_text(pix, line, x0, y, scale)
            y += 9 * scale
        title_bottom = y - 2 * scale

        band_top = title_bottom + 1
        band_bot = H - 5
        band = band_bot - band_top
        th = min(band / 1.14, (W - 8) / 0.96)
        if th < 10:
            th = max(6, band)
        top_y = band_top + (band - th * 1.18) / 2 + th * 0.18
        self.base_y = top_y + th
        self.cx = W / 2.0
        self.th = th

        for i in range(3):
            y_t = top_y + th * 0.22 * i
            y_b = top_y + th * (0.44 + 0.25 * i)
            hw = th * (0.21 + 0.135 * i)
            for yy in range(int(y_t), int(y_b) + 1):
                f = (yy - y_t) / max(1e-6, (y_b - y_t))
                span = hw * f
                for xx in range(int(self.cx - span), int(self.cx + span) + 1):
                    if 0 <= xx < W and 0 <= yy < H:
                        pix[(xx, yy)] = (tree_color((yy - top_y) / th), 0)

        tw = max(1, int(th * 0.05))
        for yy in range(int(top_y + th * 0.93), int(self.base_y) + 1):
            for xx in range(int(self.cx - tw), int(self.cx + tw) + 1):
                if 0 <= xx < W and 0 <= yy < H:
                    pix[(xx, yy)] = ((36, 62, 148), 0)

        body = [k for k, v in pix.items() if v[1] == 0 and k[1] > top_y + th * 0.1]
        random.shuffle(body)
        for k in body[: max(6, len(body) // 42)]:
            pix[k] = (random.choice(ORNAMENTS), 1)

        sr = max(2.5, th * 0.135)
        self.star = (self.cx, top_y - sr * 0.55)
        poly = star_poly(self.star[0], self.star[1], sr, sr * 0.42)
        for yy in range(int(self.star[1] - sr) - 1, int(self.star[1] + sr) + 2):
            for xx in range(int(self.star[0] - sr) - 1, int(self.star[0] + sr) + 2):
                if 0 <= xx < W and 0 <= yy < H and in_poly(xx + 0.5, yy + 0.5, poly):
                    d = math.hypot(xx - self.star[0], yy - self.star[1]) / sr
                    pix[(xx, yy)] = (mix((255, 251, 235), (245, 158, 11), min(1, d)), 2)

    #i miss u if ur reading it 
        self.parts = []
        for (x, y_), (col, kind) in pix.items():
            self.parts.append([
                random.uniform(-W * 0.2, W * 1.2), random.uniform(-H * 0.4, H * 1.4),
                0.0, 0.0, float(x), float(y_),
                col[0], col[1], col[2], kind,
                random.uniform(0, 6.28), random.uniform(0.4, 1.3),
                0.0 if kind == 3 else random.uniform(0.3, 0.9),
                random.uniform(0.014, 0.03),
            ])

    def draw_text(self, pix, text, x0, y0, s):
        cx = x0
        for ch in text:
            glyph = FONT.get("E" if ch == "Ë" else ch)
            if glyph is None:
                cx += 7 * s
                continue
            for row in range(7):
                col_rgb = mix((255, 255, 255), (96, 165, 250), row / 6.0)
                for col in range(5):
                    if glyph[row][col] == "1":
                        for dy in range(s):
                            for dx in range(s):
                                pix[(cx + col * s + dx, y0 + row * s + dy)] = (col_rgb, 3)
            if ch == "Ë":
                for col in (1, 3):
                    for dy in range(s):
                        for dx in range(s):
                            pix[(cx + col * s + dx, y0 - 2 * s + dy)] = ((255, 255, 255), 3)
            cx += 7 * s
        return cx

    #im gay but there is too much code to see it 
    def add(self, x, y, r, g, b, a=1.0):
        xi, yi = int(x + 0.5), int(y + 0.5)
        if 0 <= xi < self.W and 0 <= yi < self.H:
            i = (yi * self.W + xi) * 3
            buf = self.buf
            buf[i] += r * a
            buf[i + 1] += g * a
            buf[i + 2] += b * a

    def soft(self, x, y, r, g, b, a):
        self.add(x, y, r, g, b, a)
        self.add(x + 1, y, r, g, b, a * 0.22)
        self.add(x - 1, y, r, g, b, a * 0.22)
        self.add(x, y + 1, r, g, b, a * 0.22)
        self.add(x, y - 1, r, g, b, a * 0.22)

    def wish(self, x=None, y=None, warm=True, n=60):
        if x is None:
            x, y = self.star
        for _ in range(n):
            a = random.uniform(0, 6.28)
            sp = random.uniform(4, 26)
            col = random.choice(((255, 251, 235), (253, 230, 138), (251, 191, 36), (255, 255, 255))
                                if warm else ((147, 197, 253), (96, 165, 250), (191, 219, 254)))
            self.bursts.append([x, y, math.cos(a) * sp, math.sin(a) * sp * 0.6,
                                0.0, random.uniform(0.7, 1.7), col])

    def step(self, dt, T):
        buf = self.buf
        for i in range(len(buf)):
            buf[i] = 0.0

        pulse = 0.5 + 0.5 * math.sin(T * 1.6)
        gw = self.th * 0.62
        gh = max(1.6, self.th * 0.1)
        for yy in range(int(self.base_y - gh), int(self.base_y + gh) + 1):
            for xx in range(int(self.cx - gw), int(self.cx + gw) + 1):
                dx = (xx - self.cx) / gw
                dy = (yy - self.base_y) / gh
                d = dx * dx + dy * dy
                if d < 1.0:
                    k = (1.0 - d) ** 2 * (0.55 + 0.2 * pulse)
                    self.add(xx, yy, 120, 230, 250, k)

        for f in self.dust:
            f[1] -= f[2] * dt
            f[3] += dt
            if f[1] < -1:
                f[1] = self.H + 1
                f[0] = random.uniform(0, self.W)
            a = 0.25 + 0.3 * math.sin(f[3] * 1.8)
            self.add(f[0] + math.sin(f[3] * 0.7) * 2, f[1], f[4][0], f[4][1], f[4][2], max(0, a))
        for s in self.snow:
            s[1] += s[2] * dt
            s[3] += dt
            if s[1] > self.H + 1:
                s[1] = -1
                s[0] = random.uniform(0, self.W)
            self.add(s[0] + math.sin(s[3]) * s[4], s[1], 219, 234, 254, 0.5)

        intro = min(1.0, (T / 1.1))
        for p in self.parts:
            tx = p[4] + math.sin(T * p[11] + p[10]) * p[12]
            ty = p[5] + math.cos(T * p[11] * 0.8 + p[10]) * p[12] * 0.6
            p[2] = (p[2] + (tx - p[0]) * p[13] * intro) * 0.9
            p[3] = (p[3] + (ty - p[1]) * p[13] * intro) * 0.9
            p[0] += p[2]
            p[1] += p[3]
            a = 1.0
            if p[9] == 1:                      
                a = 0.55 + 0.45 * math.sin(T * 2.2 + p[10])
            elif p[9] == 2:                    #nigger
                a = 0.8 + 0.2 * math.sin(T * 3.0 + p[10])
            if p[9] == 3:                      
                self.add(p[0], p[1], p[6], p[7], p[8], a)
            else:
                self.soft(p[0], p[1], p[6], p[7], p[8], a)

        alive = []
        for b in self.bursts:
            b[4] += dt
            if b[4] >= b[5]:
                continue
            b[3] += 7 * dt
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            a = 1.0 - b[4] / b[5]
            self.soft(b[0], b[1], b[6][0], b[6][1], b[6][2], a)
            alive.append(b)
        self.bursts = alive

    def paint(self, T):
        W, H, buf = self.W, self.H, self.buf
        out = ["\x1b[H"]
        cur_fg = cur_bg = None
        br, bgc, bb = BG
        for cy in range(H // 2):
            out.append("\x1b[%d;1H" % (cy + 1))
            i0 = (2 * cy) * W * 3
            i1 = (2 * cy + 1) * W * 3
            for x in range(W):
                i = i0 + x * 3
                j = i1 + x * 3
                tr = buf[i]; tg = buf[i + 1]; tb = buf[i + 2]
                lr = buf[j]; lg = buf[j + 1]; lb = buf[j + 2]
                if tr + tg + tb < 6 and lr + lg + lb < 6:
                    if cur_bg != BG:
                        out.append("\x1b[48;2;%d;%d;%dm" % BG)
                        cur_bg = BG
                    out.append(" ")
                    continue
                top = (min(255, int(tr + br)), min(255, int(tg + bgc)), min(255, int(tb + bb)))
                bot = (min(255, int(lr + br)), min(255, int(lg + bgc)), min(255, int(lb + bb)))
                if top != cur_fg:
                    out.append("\x1b[38;2;%d;%d;%dm" % top)
                    cur_fg = top
                if bot != cur_bg:
                    out.append("\x1b[48;2;%d;%d;%dm" % bot)
                    cur_bg = bot
                out.append("▀")

        base = H // 2 + 1
        msgs = [
            (base, "Merry Christmas <3", (231, 241, 255), 1.4, True),
            (base + 1, "зимы с тобой самые теплые потому что ты греешь", (147, 197, 253), 2.1, False),
            (base + 2, " with love", (63, 107, 168), 3.0, False),
        ]
        for row, text, col, delay, bold in msgs:
            if row > self.rows:
                break
            fade = max(0.0, min(1.0, (T - delay) / 1.2))
            if fade <= 0:
                out.append("\x1b[%d;1H\x1b[48;2;%d;%d;%dm%s" % (row, BG[0], BG[1], BG[2], " " * (self.cols - 1)))
                continue
            if text.endswith("✨"):
                fade *= 0.75 + 0.25 * math.sin(T * 2.0)
            c = tuple(int(BG[k] + (col[k] - BG[k]) * fade) for k in range(3))
            pad = max(0, (self.cols - len(text) - 1) // 2)
            out.append("\x1b[%d;1H\x1b[48;2;%d;%d;%dm\x1b[38;2;%d;%d;%dm%s%s%s%s" % (
                row, BG[0], BG[1], BG[2], c[0], c[1], c[2],
                "\x1b[1m" if bold else "", " " * pad, text,
                "\x1b[0m" if bold else ""))
            cur_fg = cur_bg = None
        out.append("\x1b[0m")
        return "".join(out)


def main():
    card = Card()
    fd = sys.stdin.fileno()
    raw = sys.stdin.isatty()
    old = termios.tcgetattr(fd) if raw else None

    def on_resize(*_):
        card.resize()
        sys.stdout.write("\x1b[2J")

    try:
        signal.signal(signal.SIGWINCH, on_resize)
    except (AttributeError, ValueError):
        pass

    sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[48;2;%d;%d;%dm\x1b[2J" % BG)
    sys.stdout.flush()
    if raw:
        tty.setcbreak(fd)

    last = time.time()
    next_spark = 1.2
    try:
        card.wish(n=70)
        while True:
            now = time.time()
            dt = min(0.06, now - last)
            last = now
            T = now - card.t0
            if T > next_spark:
                card.wish(n=22)
                next_spark = T + 2.3
            card.step(dt, T)
            sys.stdout.write(card.paint(T))
            sys.stdout.flush()
            if raw and select.select([sys.stdin], [], [], 0)[0]:
                ch = sys.stdin.read(1)
                if ch in ("q", "Q", "\x1b", "\x03"):
                    break
                if ch == " ":
                    card.wish(random.uniform(card.W * 0.2, card.W * 0.8),
                              random.uniform(card.H * 0.2, card.H * 0.8),
                              random.random() < 0.5, 50)
            rest = 0.042 - (time.time() - now)
            if rest > 0:
                time.sleep(rest)
    except KeyboardInterrupt:
        pass
    finally:
        if raw:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\x1b[0m\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
