"""Unterschriften finden – über ihre Beschriftung ("Unterschrift", "Unterzeichner", ...).

Handschrift kann Tesseract nicht lesen. Geschwärzt wird deshalb kein erkannter Text,
sondern die Tinte im Feld über bzw. rechts neben der Beschriftung:
  - nur Beschriftungen in kurzen Zeilen ("Datum, Unterschrift", "(Unterschrift des Mieters)"),
    nicht "Die Unterschrift des Notars ..." im Fließtext,
  - durchgehende Linien (Unterschriftslinie, Tabellenrahmen) zählen nicht als Tinte,
  - digitaler Text (PDF-Textebene) auch nicht – er ist sicher keine Handschrift.
"""

from __future__ import annotations

import re
from typing import Callable, Iterator

from PIL import Image, ImageDraw

CATEGORY = "UNTERSCHRIFT"

LABEL = re.compile(r"\b(?:Unterschrift(?:en)?|Unterzeichne(?:r|rin|nde[rn]?)|Signatur|Signature|Handzeichen)\b",
                   re.IGNORECASE)
# Mehr Wörter in der Zeile der Beschriftung: Fließtext, kein Unterschriftsfeld.
MAX_LABEL_LINE_WORDS = 6
# Feldgröße in Zeilenhöhen der Beschriftung.
ABOVE_LINES = 6
FIELD_WIDTH_LINES = 20
# Dunkler als dieser Grauwert ist Tinte.
INK_LEVEL = 140
# Linien: Zeilen/Spalten des Feldes, die zu mehr als diesem Anteil dunkel sind.
RULE_SHARE = 0.5

Rect = tuple[float, float, float, float]


class SignaturePattern:
    """Eintrag in der Musterliste (an-/abschaltbar per --muster) – wirkt auf das Bild, nicht auf den Text."""

    name = "unterschrift"
    category = CATEGORY
    description = "Unterschriften über/neben „Unterschrift“, „Unterzeichner“, „Signatur“ (Tinte statt Text)"

    def finditer(self, text: str, ocr: bool = False) -> Iterator[tuple[int, int]]:
        return iter(())


def _overlap(a: Rect, b: Rect) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / smaller if smaller > 0 else 0.0


def _word_boxes(layer) -> Iterator[Rect]:
    box = None
    for c, r in zip(layer.chars, layer.rects):
        if r is None or c.isspace():
            if box:
                yield box
            box = None
        elif box is None:
            box = r
        else:
            box = (min(box[0], r[0]), min(box[1], r[1]), max(box[2], r[2]), max(box[3], r[3]))
    if box:
        yield box


def _words_on_line(layers, label: Rect) -> int:
    """Wörter in derselben Zeile wie die Beschriftung – nach Lage auf der Seite, nicht nach der
    Zeilennummer: Manche OCR-Durchgänge zerlegen Zeilen in Bruchstücke."""
    x0, y0, x1, y1 = label
    h = y1 - y0
    most = 0
    for layer in layers:
        n = sum(1 for b in _word_boxes(layer)
                if y0 <= (b[1] + b[3]) / 2 <= y1 and x0 - 15 * h <= b[0] <= x1 + 15 * h)
        most = max(most, n)
    return most


def labels(layers) -> list[Rect]:
    """Rechtecke der Beschriftungen in kurzen Zeilen – mehrere OCR-Durchgänge nur einmal."""
    found: list[Rect] = []
    for layer in layers:
        for m in LABEL.finditer(layer.text):
            boxes = layer.rects_for(m.start(), m.end())
            if not boxes or any(_overlap(boxes[0], r) > 0.3 for r in found):
                continue
            if _words_on_line(layers, boxes[0]) <= MAX_LABEL_LINE_WORDS:
                found.append(boxes[0])
    return found


def fields(label: Rect, bounds: Rect) -> list[Rect]:
    """Wo die Unterschrift zur Beschriftung stehen kann: darüber und rechts daneben."""
    x0, y0, x1, y1 = label
    h = y1 - y0
    above = (x0 - 2 * h, y0 - ABOVE_LINES * h, x0 + FIELD_WIDTH_LINES * h, y0 - 0.1 * h)
    right = (x1 + 0.2 * h, y0 - 2 * h, x1 + FIELD_WIDTH_LINES * h, y1 + 0.5 * h)
    clipped = []
    for f in (above, right):
        f = (max(f[0], bounds[0]), max(f[1], bounds[1]), min(f[2], bounds[2]), min(f[3], bounds[3]))
        if f[2] - f[0] > h and f[3] - f[1] > h / 2:
            clipped.append(f)
    return clipped


def ink_box(gray: Image.Image, field: Rect, ignore: list[Rect], line_height: float) -> Rect | None:
    """Umriss der Tinte im Feld (Pixel) – ohne Linien und ohne die ``ignore``-Bereiche."""
    left, top = round(field[0]), round(field[1])
    crop = gray.crop((left, top, round(field[2]), round(field[3])))
    mask = crop.point(lambda v: 255 if v < INK_LEVEL else 0)
    w, h = mask.size
    px = mask.load()
    draw = ImageDraw.Draw(mask)
    for y in range(h):
        if sum(1 for x in range(w) if px[x, y]) > RULE_SHARE * w:
            draw.line([(0, y), (w, y)], fill=0, width=3)
    for x in range(w):
        if sum(1 for y in range(h) if px[x, y]) > RULE_SHARE * h:
            draw.line([(x, 0), (x, h)], fill=0, width=3)
    for r in ignore:
        draw.rectangle((r[0] - left, r[1] - top, r[2] - left, r[3] - top), fill=0)
    box = mask.getbbox()
    if box is None:
        return None
    ink = mask.crop(box).histogram()[255]
    # Ein paar Staubkörner sind keine Unterschrift: mindestens ein Strich von ~3 Zeilenhöhen.
    if ink < 3 * line_height or box[2] - box[0] < line_height:
        return None
    pad = line_height * 0.3
    return (box[0] + left - pad, box[1] + top - pad, box[2] + left + pad, box[3] + top + pad)


def find(layers, render: Callable[[], tuple[Image.Image, Callable[[Rect], Rect], Callable[[Rect], Rect]]]
         ) -> list[Rect]:
    """Unterschriften auf einer Seite (in Seitenkoordinaten der ``layers``).

    ``render`` liefert erst bei Bedarf (nur wenn eine Beschriftung da ist) das Seitenbild in
    Graustufen und die Umrechnungen Seite → Pixel und Pixel → Seite.
    """
    found = labels(layers)
    if not found:
        return []
    gray, to_px, from_px = render()
    bounds = (0.0, 0.0, float(gray.width), float(gray.height))
    # Digitaler Text ist keine Handschrift; die Beschriftungen selbst auch nicht.
    ignore = [to_px(r) for layer in layers if not layer.ocr for r in layer.rects if r]
    ignore += [to_px(r) for r in found]
    result: list[Rect] = []
    for label in found:
        label_px = to_px(label)
        line_height = label_px[3] - label_px[1]
        for field in fields(label_px, bounds):
            box = ink_box(gray, field, ignore, line_height)
            if box is not None:
                result.append(from_px(box))
    return _union_overlapping(result)


def _union_overlapping(rects: list[Rect]) -> list[Rect]:
    """Überlappende Funde zu einem Rechteck vereinen – eine Unterschrift kann in zwei Felder ragen."""
    merged: list[Rect] = []
    for r in rects:
        while (hit := next((m for m in merged if _overlap(r, m) > 0), None)) is not None:
            merged.remove(hit)
            r = (min(r[0], hit[0]), min(r[1], hit[1]), max(r[2], hit[2]), max(r[3], hit[3]))
        merged.append(r)
    return merged
