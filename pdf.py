"""A small PDF writer: A4 pages with text in Helvetica, lines and filled boxes. Enough for an invoice,
with no dependency. Text is WinAnsi (cp1252), which holds å, ä, ö, é, € and the dashes; a character it lacks
becomes '?'. The widths are Adobe's metrics for the standard fonts, so right-aligned amounts line up.
"""
import zlib

W, H = 595.28, 841.89  # A4 in points

_WIDTHS = {  # WinAnsi codes 32-255, 1/1000 em (Adobe Core14 metrics)
    "F1": [int(x) for x in (
        "278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,"
        "584,584,584,556,1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,"
        "667,667,611,278,278,278,469,556,333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,"
        "278,556,500,722,500,500,500,334,260,334,584,350,556,350,222,556,333,1000,556,556,333,1000,667,333,1000,350,611,350,"
        "350,222,222,333,333,350,556,1000,333,1000,500,333,944,350,500,667,278,333,556,556,556,556,260,556,333,737,370,556,"
        "584,333,737,333,400,584,333,333,333,556,537,278,333,333,365,556,834,834,834,611,667,667,667,667,667,667,1000,722,"
        "667,667,667,667,278,278,278,278,722,722,778,778,778,778,778,584,778,722,722,722,722,667,667,611,556,556,556,556,"
        "556,556,889,500,556,556,556,556,278,278,278,278,556,556,556,556,556,556,556,584,611,556,556,556,556,500,556,500"
    ).split(",")],
    "F2": [int(x) for x in (
        "278,333,474,556,556,889,722,238,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,333,333,"
        "584,584,584,611,975,722,722,722,722,667,611,778,722,278,556,722,611,833,722,778,667,778,722,667,611,722,667,944,"
        "667,667,611,333,278,333,584,556,333,556,611,556,611,556,333,611,611,278,278,556,278,889,611,611,611,611,389,556,"
        "333,611,556,778,556,556,500,389,280,389,584,350,556,350,278,556,500,1000,556,556,333,1000,667,333,1000,350,611,350,"
        "350,278,278,500,500,350,556,1000,333,1000,556,333,944,350,500,667,278,333,556,556,556,556,280,556,333,737,370,556,"
        "584,333,737,333,400,584,333,333,333,611,556,278,333,333,365,556,834,834,834,611,722,722,722,722,722,722,1000,722,"
        "667,667,667,667,278,278,278,278,722,722,778,778,778,778,778,584,778,722,722,722,722,667,667,611,556,556,556,556,"
        "556,556,889,556,556,556,556,556,278,278,278,278,611,611,611,611,611,611,611,584,611,611,611,611,611,556,611,556"
    ).split(",")],
}


def _enc(text):
    return str(text).encode("cp1252", "replace")


def width(text, size, bold=False):
    w = _WIDTHS["F2" if bold else "F1"]
    return sum(w[c - 32] if 32 <= c < 256 else 500 for c in _enc(text)) * size / 1000


def wrap(text, max_width, size, bold=False):
    """Lines of text that fit max_width points; a word longer than the line is cut."""
    out = []
    for para in str(text or "").split("\n"):
        line = ""
        for word in para.split(" "):
            cand = (line + " " + word) if line else word
            if width(cand, size, bold) <= max_width:
                line = cand
                continue
            if line:
                out.append(line)
            while width(word, size, bold) > max_width and len(word) > 1:
                cut = len(word)
                while cut > 1 and width(word[:cut], size, bold) > max_width:
                    cut -= 1
                out.append(word[:cut])
                word = word[cut:]
            line = word
        out.append(line)
    return out


def _lit(text):
    out = bytearray(b"(")
    for c in _enc(text):
        if c in (40, 41, 92):
            out += b"\\" + bytes([c])
        elif 32 <= c < 127:
            out.append(c)
        else:
            out += b"\\%03o" % c
    return bytes(out + b")")


def _rgb(color):
    if isinstance(color, str):
        color = tuple(int(color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return " ".join(f"{c:.3f}" for c in color)


class Pdf:
    """Coordinates are points from the TOP left of the page, as one lays out a document."""

    def __init__(self, title="", author=""):
        self.pages, self.title, self.author = [], title, author
        self.new_page()

    def new_page(self):
        self.ops = []
        self.pages.append(self.ops)

    def text(self, x, y, text, size=10, bold=False, color=(0, 0, 0), align="left"):
        if text in (None, ""):
            return
        if align != "left":
            w = width(text, size, bold)
            x -= w if align == "right" else w / 2
        self.ops.append(f"BT /{'F2' if bold else 'F1'} {size:g} Tf {_rgb(color)} rg {x:.2f} {H - y:.2f} Td ".encode()
                        + _lit(text) + b" Tj ET")

    def line(self, x1, y1, x2, y2, w=0.5, color=(0.8, 0.8, 0.8)):
        self.ops.append(f"{_rgb(color)} RG {w:g} w {x1:.2f} {H - y1:.2f} m {x2:.2f} {H - y2:.2f} l S".encode())

    def rect(self, x, y, w, h, fill=(0.95, 0.95, 0.95)):
        self.ops.append(f"{_rgb(fill)} rg {x:.2f} {H - y - h:.2f} {w:.2f} {h:.2f} re f".encode())

    def watermark(self, text, size=96, color=(0.93, 0.94, 0.93)):
        """Large diagonal text behind the page, e.g. DRAFT."""
        w = width(text, size, True)
        c, s = 0.8192, 0.5736  # 35 degrees
        x, y = W / 2 - (w / 2) * c, H / 2 - (w / 2) * s
        self.ops.append(f"BT /F2 {size} Tf {_rgb(color)} rg {c} {s} {-s} {c} {x:.2f} {y:.2f} Tm ".encode()
                        + _lit(text) + b" Tj ET")

    def render(self, when=None):
        """The file. when (YYYYMMDDHHMMSS) is the creation date; given, the same document gives the same bytes."""
        objs = [None, None, None, None]  # 1 catalog, 2 pages, 3 F1, 4 F2
        objs[2] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        objs[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
        kids = []
        for ops in self.pages:
            data = zlib.compress(b"\n".join(ops), 9)
            objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(data) + data + b"\nendstream")
            content = len(objs)
            objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                        b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % (W, H, content))
            kids.append(len(objs))
        objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objs[1] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
        info = b"<< /Producer (AgentBook) /Title " + _lit(self.title) + b" /Author " + _lit(self.author)
        if when:
            info += b" /CreationDate (D:" + when.encode() + b"Z)"
        objs.append(info + b" >>")
        out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for i, body in enumerate(objs, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
        out += b"trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, len(objs), xref)
        return bytes(out)
