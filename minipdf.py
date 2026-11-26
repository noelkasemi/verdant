"""A small PDF writer with no outside packages: A4 pages, text, lines, rectangles and curves.

Coordinates are in points from the top-left corner of the page (y grows downward), which is how a page is laid out.
Text uses the built-in Helvetica fonts (Latin letters, including ë and ç); anything outside that set prints as "?".
"""
import zlib
from datetime import datetime

W_REG = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584, 761,
    556, 556, 222, 556, 333, 1000, 556, 556, 333, 1000, 667, 333, 1000, 556, 611, 556,
    556, 222, 222, 333, 333, 350, 556, 1000, 333, 1000, 500, 333, 944, 556, 500, 667,
    278, 333, 556, 556, 556, 556, 260, 556, 333, 737, 370, 556, 584, 333, 737, 333,
    400, 584, 333, 333, 333, 556, 537, 278, 333, 333, 365, 556, 834, 834, 834, 611,
    667, 667, 667, 667, 667, 667, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278,
    722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611,
    556, 556, 556, 556, 556, 556, 889, 500, 556, 556, 556, 556, 278, 278, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 584, 611, 556, 556, 556, 556, 500, 556, 500,
]
W_BOLD = [
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
    975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
    333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
    611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584, 761,
    556, 611, 278, 556, 500, 1000, 556, 556, 333, 1000, 667, 333, 1000, 611, 611, 611,
    611, 278, 278, 500, 500, 350, 556, 1000, 333, 1000, 556, 333, 944, 611, 500, 667,
    278, 333, 556, 556, 556, 556, 280, 556, 333, 737, 370, 556, 584, 333, 737, 333,
    400, 584, 333, 333, 333, 611, 556, 278, 333, 333, 365, 556, 834, 834, 834, 611,
    722, 722, 722, 722, 722, 722, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278,
    722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611,
    556, 556, 556, 556, 556, 556, 889, 556, 556, 556, 556, 556, 278, 278, 278, 278,
    611, 611, 611, 611, 611, 611, 611, 584, 611, 611, 611, 611, 611, 556, 611, 556,
]

FIRST = 32
A4 = (595.28, 841.89)


def _enc(text):
    return str(text).encode('cp1252', errors='replace')


def text_width(text, size, bold=False):
    table = W_BOLD if bold else W_REG
    return sum(table[b - FIRST] if FIRST <= b < FIRST + len(table) else 556 for b in _enc(text)) * size / 1000.0


def fit(text, size, max_w, bold=False):
    """The text shortened with … so it is no wider than max_w."""
    text = str(text)
    if text_width(text, size, bold) <= max_w: return text
    while text and text_width(text + '\u2026', size, bold) > max_w: text = text[:-1]
    return text.rstrip() + '\u2026'


def wrap(text, size, max_w, bold=False, max_lines=None):
    """Lines of text that each fit in max_w (long words are cut)."""
    lines = []
    for para in str(text).split('\n'):
        cur = ''
        for word in para.split(' '):
            trial = (cur + ' ' + word).strip() if cur else word
            if text_width(trial, size, bold) <= max_w: cur = trial; continue
            if cur: lines.append(cur)
            while text_width(word, size, bold) > max_w and len(word) > 1:
                cut = len(word)
                while cut > 1 and text_width(word[:cut], size, bold) > max_w: cut -= 1
                lines.append(word[:cut]); word = word[cut:]
            cur = word
        lines.append(cur)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]; lines[-1] = fit(lines[-1] + ' \u2026', size, max_w, bold)
    return lines


def _color(c):
    if isinstance(c, str):
        c = c.lstrip('#'); c = tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return '%.3f %.3f %.3f' % tuple(c)


def mix(a, b, t):
    """Colour a→b by t (0..1); both as #rrggbb. Used to fake transparency on white paper."""
    a = a.lstrip('#'); b = b.lstrip('#')
    return '#' + ''.join('%02x' % round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t) for i in (0, 2, 4))


def _num(v): return ('%.2f' % v).rstrip('0').rstrip('.') or '0'


class Page:
    def __init__(self, width, height):
        self.w, self.h = width, height; self.ops = []

    def _y(self, y): return self.h - y

    def text(self, x, y, text, size=10, bold=False, color='#172e28', align='l', max_w=None):
        """Write text with its baseline at y. align: l, c (centred on x) or r (ends at x)."""
        text = fit(text, size, max_w, bold) if max_w else str(text)
        if not text: return
        w = text_width(text, size, bold)
        if align == 'c': x -= w / 2
        elif align == 'r': x -= w
        raw = _enc(text).replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')
        self.ops.append(b'BT /%s %s Tf %s rg %s %s Td (%s) Tj ET' % (b'F2' if bold else b'F1', _num(size).encode(), _color(color).encode(), _num(x).encode(), _num(self._y(y)).encode(), raw))

    def paragraph(self, x, y, text, size, max_w, color='#172e28', bold=False, leading=None, max_lines=None):
        """Wrapped text; returns the y below the last line."""
        leading = leading or size * 1.35
        for line in wrap(text, size, max_w, bold, max_lines):
            self.text(x, y + size, line, size, bold, color); y += leading
        return y

    def rect(self, x, y, w, h, fill=None, stroke=None, lw=0.6, radius=0, round_top_only=False):
        if w <= 0 or h <= 0: return
        top = self._y(y)
        ops = []
        if fill: ops.append('%s rg' % _color(fill))
        if stroke: ops.append('%s RG %s w' % (_color(stroke), _num(lw)))
        r = min(radius, w / 2, h / 2)
        if r <= 0:
            ops.append('%s %s %s %s re' % (_num(x), _num(top - h), _num(w), _num(h)))
        else:
            k = 0.5523 * r; x0, y0, x1, y1 = x, top - h, x + w, top
            rb = 0 if round_top_only else r; kb = 0.5523 * rb
            ops.append('%s %s m' % (_num(x0 + rb), _num(y0)))
            ops.append('%s %s l' % (_num(x1 - rb), _num(y0)))
            if rb: ops.append('%s %s %s %s %s %s c' % (_num(x1 - rb + kb), _num(y0), _num(x1), _num(y0 + rb - kb), _num(x1), _num(y0 + rb)))
            ops.append('%s %s l' % (_num(x1), _num(y1 - r)))
            ops.append('%s %s %s %s %s %s c' % (_num(x1), _num(y1 - r + k), _num(x1 - r + k), _num(y1), _num(x1 - r), _num(y1)))
            ops.append('%s %s l' % (_num(x0 + r), _num(y1)))
            ops.append('%s %s %s %s %s %s c' % (_num(x0 + r - k), _num(y1), _num(x0), _num(y1 - r + k), _num(x0), _num(y1 - r)))
            ops.append('%s %s l' % (_num(x0), _num(y0 + rb)))
            if rb: ops.append('%s %s %s %s %s %s c' % (_num(x0), _num(y0 + rb - kb), _num(x0 + rb - kb), _num(y0), _num(x0 + rb), _num(y0)))
            ops.append('h')
        ops.append('B' if fill and stroke else 'f' if fill else 'S')
        self.ops.append(' '.join(ops).encode())

    def line(self, x1, y1, x2, y2, color='#e3e9e3', lw=0.6, dash=None):
        d = ('[%s] 0 d ' % ' '.join(_num(v) for v in dash)) if dash else ''
        self.ops.append(('q %s%s RG %s w %s %s m %s %s l S Q' % (d, _color(color), _num(lw), _num(x1), _num(self._y(y1)), _num(x2), _num(self._y(y2)))).encode())

    def path(self, points, color='#176b4a', lw=1.5, fill=None, close=False):
        """A connected line through points [(x, y), …]; with fill it is a filled shape."""
        if len(points) < 2: return
        ops = ['%s %s m' % (_num(points[0][0]), _num(self._y(points[0][1])))]
        ops += ['%s %s l' % (_num(x), _num(self._y(y))) for x, y in points[1:]]
        if close or fill: ops.append('h')
        pre = 'q 1 j 1 J '
        if fill: pre += '%s rg ' % _color(fill)
        if color: pre += '%s RG %s w ' % (_color(color), _num(lw))
        op = 'B' if fill and color else 'f' if fill else 'S'
        self.ops.append((pre + ' '.join(ops) + ' ' + op + ' Q').encode())

    def circle(self, cx, cy, r, fill='#176b4a', stroke=None, lw=1):
        k = 0.5523 * r; y = self._y(cy)
        ops = ['%s %s m' % (_num(cx + r), _num(y)),
               '%s %s %s %s %s %s c' % (_num(cx + r), _num(y + k), _num(cx + k), _num(y + r), _num(cx), _num(y + r)),
               '%s %s %s %s %s %s c' % (_num(cx - k), _num(y + r), _num(cx - r), _num(y + k), _num(cx - r), _num(y)),
               '%s %s %s %s %s %s c' % (_num(cx - r), _num(y - k), _num(cx - k), _num(y - r), _num(cx), _num(y - r)),
               '%s %s %s %s %s %s c' % (_num(cx + k), _num(y - r), _num(cx + r), _num(y - k), _num(cx + r), _num(y)), 'h']
        pre = 'q '
        if fill: pre += '%s rg ' % _color(fill)
        if stroke: pre += '%s RG %s w ' % (_color(stroke), _num(lw))
        self.ops.append((pre + ' '.join(ops) + (' B' if fill and stroke else ' f' if fill else ' S') + ' Q').encode())


class Pdf:
    def __init__(self, title='Report', author='Verdant'):
        self.title, self.author = title, author; self.pages = []; self.footer = None

    def page(self, landscape=False):
        w, h = A4[::-1] if landscape else A4
        p = Page(w, h); self.pages.append(p); return p

    def render(self):
        total = len(self.pages)
        if self.footer:
            for i, p in enumerate(self.pages, 1): self.footer(p, i, total)
        objs = []                              # object bodies, numbered from 1
        add = lambda body: (objs.append(body), len(objs))[1]
        add(b'')                               # 1: catalog (filled below)
        add(b'')                               # 2: pages
        f1 = add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
        f2 = add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>')
        kids = []
        for p in self.pages:
            data = zlib.compress(b'\n'.join(p.ops))
            content = add(b'<< /Length %d /Filter /FlateDecode >>\nstream\n' % len(data) + data + b'\nendstream')
            kids.append(add(('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %s %s] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>' % (_num(p.w), _num(p.h), f1, f2, content)).encode()))
        objs[0] = b'<< /Type /Catalog /Pages 2 0 R >>'
        objs[1] = ('<< /Type /Pages /Count %d /Kids [%s] >>' % (len(kids), ' '.join('%d 0 R' % k for k in kids))).encode()
        stamp = datetime.now().strftime('D:%Y%m%d%H%M%S')
        info = add(b'<< /Title (' + _enc(self.title).replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)') + b') /Author (' + _enc(self.author) + b') /Producer (Verdant) /CreationDate (' + stamp.encode() + b') >>')
        out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n'); offsets = []
        for i, body in enumerate(objs, 1):
            offsets.append(len(out)); out += b'%d 0 obj\n' % i + body + b'\nendobj\n'
        start = len(out)
        out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)
        for o in offsets: out += b'%010d 00000 n \n' % o
        out += b'trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, info, start)
        return bytes(out)
