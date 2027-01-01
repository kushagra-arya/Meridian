"""A4 drawing primitives. Coordinates are points measured down from the top edge."""

from io import BytesIO
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

W, H = A4
L = 44
R = W - L
INK = "#112E2A"
TEAL = "#026C5C"
CLAY = "#BA4C1B"
BLUE = "#395CB0"
SUB = "#455E59"
EDGE = "#D7E1DC"
WASH = "#F1F6F2"
WHITE = "#FFFFFF"
ROMAN = "Times-Roman"
ITALIC = "Times-Italic"
SANS = "Helvetica"
BOLD = "Helvetica-Bold"
MONO = "Courier-Bold"
ART = Path(__file__).resolve().parents[3] / "frontend" / "public"


def fmt(v, digits=2, unit=""):
    return "-" if v is None else f"{v:,.{digits}f}" + unit


def pct(v):
    return fmt(v, 2, "%")


class Book:
    def __init__(self, scope):
        self.raw = BytesIO()
        self.c = Canvas(self.raw, pagesize=A4, pageCompression=1, invariant=True)
        self.c.setTitle(f"Meridian | {scope}")
        self.c.setAuthor("MERIDIAN Research")
        self.scope = scope
        self.n = 0

    def text(self, x, y, label, size=10, font=SANS, color=INK, right=False):
        value = str(label)
        width = stringWidth(value, font, size)
        if y > H - 12 or x - width * right < 10 or x + width * (not right) > W - 10:
            raise ValueError("Report text outside page")
        self.c.setFont(font, size)
        self.c.setFillColor(HexColor(color))
        (self.c.drawRightString if right else self.c.drawString)(x, H - y, value)

    def para(self, y, value, x=L, width=R - L, size=11, leading=16, limit=4, color=SUB):
        lines = simpleSplit(value, SANS, size, width)
        if len(lines) > limit:
            raise ValueError("Report copy exceeds frame")
        for i, line in enumerate(lines):
            self.text(x, y + leading * i, line, size, SANS, color)
        return y + len(lines) * leading

    def box(self, x, y, w, h, color):
        self.c.setFillColor(HexColor(color))
        self.c.rect(x, H - y - h, w, h, stroke=0, fill=1)

    def line(self, x, y, b, d, color=EDGE, width=0.6):
        self.c.setLineWidth(width)
        self.c.setStrokeColor(HexColor(color))
        self.c.line(x, H - y, b, H - d)

    def dot(self, x, y, color, r=2):
        self.c.setFillColor(HexColor(color))
        self.c.circle(x, H - y, r, fill=1, stroke=0)

    def page(self, section, title=None):
        if self.n:
            self.c.showPage()
        self.n += 1
        self.text(L, 40, "M E R I D I A N", 11, BOLD)
        self.dot(L + 102, 36, CLAY, 2.5)
        self.text(R, 40, section.upper(), 9, MONO, TEAL, True)
        self.line(L, 54, R, 54)
        self.line(L, 790, R, 790)
        self.text(L, 810, "MERIDIAN", 8, MONO, SUB)
        self.text(R, 810, f"{self.scope}     /     {self.n:02}", 9, BOLD, TEAL, True)
        if title:
            self.text(L, 100, title, 30, ROMAN)

    def cover(self, items, summary):
        self.page("Quantitative Economic Intelligence")
        art = ART / "atlas.webp"
        if art.is_file():
            self.c.drawImage(
                ImageReader(str(art)),
                (W - 404) / 2,
                H - 347,
                width=404,
                height=404 * 2 / 3,
            )
        self.text(L, 384, "ECONOMIC BRIEF", 10, MONO, CLAY)
        self.text(L, 445, self.scope, 46, ROMAN)
        self.text(L, 485, "Growth, prices and the outlook", 26, ITALIC, TEAL)
        self.para(527, summary, size=12, leading=18, limit=4)
        self.stats(608, items)
        self.para(
            733,
            "Each chart carries its own reporting period. Model estimates are uncertain and are separate from official releases.",
            size=10,
        )

    def stats(self, y, items):
        step = (R - L) / len(items)
        self.box(L, y, R - L, 87, INK)
        for i, (key, value, detail) in enumerate(items):
            x = L + step * i
            if i:
                self.line(x, y + 15, x, y + 72, "#42645B")
            self.text(x + 11, y + 21, key, 9, BOLD, "#BBDED3")
            self.text(x + 11, y + 49, value, 21, ROMAN, WHITE)
            self.text(x + 11, y + 69, detail, 8, SANS, "#D6EBE4")

    def heading(self, y, title, unit=""):
        self.text(L, y, title, 13, BOLD)
        self.text(R, y, unit, 9, SANS, SUB, True)

    def table(self, y, header, rows, cols, height=23):
        if y + (len(rows) + 1) * height > 784:
            raise ValueError("Report table exceeds frame")
        for i, row in enumerate([header, *rows]):
            top = y + i * height
            if not i:
                self.box(L, top, R - L, height, WASH)
            else:
                self.line(L, top + height, R, top + height)
            last = L
            for j, (x, cell) in enumerate(zip(cols, row, strict=True)):
                font = BOLD if not i else SANS
                size = 9 if not i else 9.5
                width = stringWidth(str(cell), font, size)
                if j and x - width < last + 4:
                    raise ValueError("Report column collision")
                self.text(
                    x,
                    top + height / 2 + 3,
                    cell,
                    size,
                    font,
                    TEAL if not i else INK,
                    j > 0,
                )
                last = x if j else x + width

        return y + (len(rows) + 1) * height

    def plot(self, y, h, labels, lines, unit="%", marks=(), intervals=None):
        """Curves break at absent periods. Whiskers apply only to genuine model estimates."""
        vals = [float(v) for _, values, _ in lines for v in values if v is not None]
        if not vals:
            self.para(y + 30, "No compatible readings in this window.")
            return
        for pair in intervals or ():
            if pair:
                vals.extend(pair)
        lo, hi = min(vals), max(vals)
        pad = max((hi - lo) * 0.10, 0.025)
        lo, hi = lo - pad, hi + pad
        a = L + 47
        b = R - 22

        def X(i):
            return (
                a + (b - a) * i / (len(labels) - 1) if len(labels) > 1 else (a + b) / 2
            )

        def Y(v):
            return y + 24 + (h - 47) * (hi - float(v)) / (hi - lo)

        x = L
        for name, _, color in lines:
            self.line(x, y, x + 14, y, color, 2)
            self.text(x + 19, y + 3, name, 9, SANS, color)
            x += stringWidth(name, SANS, 9) + 36
        for j in range(5):
            v = lo + (hi - lo) * j / 4
            self.line(a, Y(v), b, Y(v))
            self.text(
                a - 7,
                Y(v) + 3,
                fmt(v, 3 if hi - lo < 0.1 else 2 if hi - lo < 1 else 1, unit),
                8,
                SANS,
                SUB,
                True,
            )
        for i in marks:
            self.c.setDash(2, 2)
            self.line(X(i), Y(lo), X(i), Y(hi), CLAY, 1)
            self.c.setDash()
        if intervals:
            for i, pair in enumerate(intervals):
                if pair:
                    self.line(X(i), Y(pair[0]), X(i), Y(pair[1]), "#ADD4C8", 9)
        for _, values, color in lines:
            prev = None
            for i, v in enumerate(values):
                if v is None:
                    prev = None
                    continue
                pt = X(i), Y(v)
                if prev:
                    self.line(*prev, *pt, color, 1.6)
                if len(labels) <= 16 or i == len(labels) - 1 or not prev:
                    self.dot(*pt, color, 2.2)
                prev = pt
        for i in sorted({round((len(labels) - 1) * j / 4) for j in range(5)}):
            t = labels[i]
            self.text(X(i) - stringWidth(t, SANS, 8) / 2, y + h - 5, t, 8, SANS, SUB)

    def bars(self, y, rows, unit, step=25):
        a = L + 207
        width = R - a - 62
        lo = min([0] + [v for _, v in rows])
        hi = max([0] + [v for _, v in rows])
        scale = width / ((hi - lo) or 1)
        zero = a - lo * scale
        for i, (name, v) in enumerate(rows):
            pos = y + i * step
            self.text(L, pos, name, 9.5)
            self.box(a, pos - 8, width, 9, WASH)
            self.box(
                min(zero, zero + v * scale),
                pos - 8,
                abs(v) * scale,
                9,
                TEAL if v >= 0 else CLAY,
            )
            self.text(
                R,
                pos,
                fmt(v, 3 if unit == " pp" else 2 if unit else 0, unit),
                9.5,
                BOLD,
                INK,
                True,
            )

    def finish(self):
        self.c.save()
        return self.raw.getvalue()
