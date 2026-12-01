"""Schwärzen von PDFs und Bildern.

Ablauf pro Seite/Bild:
  1. Text mit Position jedes Zeichens gewinnen (PDF-Textebene, bei Scans per OCR).
  2. Matcher auf dem Text laufen lassen.
  3. Treffer auf Rechtecke abbilden und echt schwärzen: Im PDF wird der Text
     entfernt (nicht nur überdeckt), Bildpixel werden überschrieben.
  4. Ergebnis erneut durchsuchen (Verifikation).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterator

import pymupdf
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import signature
from .matcher import Match, Matcher, Namer, local_namer, merge, placeholder_for, with_placeholders

# iPhone-Fotos: werden unter macOS mit dem eingebauten sips in JPEG umgewandelt.
HEIC_SUFFIXES = {".heic", ".heif"}
TIFF_SUFFIXES = {".tif", ".tiff"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".webp"} | TIFF_SUFFIXES | HEIC_SUFFIXES
PDF_SUFFIXES = {".pdf"}
# Reiner Text, z. B. Kontoumsätze als CSV: Treffer werden durch Platzhalter ersetzt.
TEXT_SUFFIXES = {".txt", ".csv", ".tsv", ".md"}
SUPPORTED_SUFFIXES = IMAGE_SUFFIXES | PDF_SUFFIXES | TEXT_SUFFIXES
# Dokumente, die DiB nicht schwärzen kann – werden gemeldet, damit niemand sie für erledigt hält.
OTHER_DOCUMENT_SUFFIXES = {".doc", ".docx", ".odt", ".rtf", ".pages", ".xls", ".xlsx", ".xlsm", ".ods",
                           ".numbers", ".ppt", ".pptx", ".odp", ".key", ".eml", ".msg"}

Rect = tuple[float, float, float, float]


class TextLayer:
    """Text einer Seite plus Rechteck und Zeilennummer für jedes Zeichen."""

    def __init__(self, ocr: bool = False):
        self.chars: list[str] = []
        self.rects: list[Rect | None] = []
        self.lines: list[int] = []
        # OCR-Text: tolerante Suche und etwas Rand, weil die Boxen ungenau sind.
        self.ocr = ocr
        self.pad = 0.15 if ocr else 0.0
        # Durchschnittliche OCR-Sicherheit in Prozent (nur bei OCR).
        self.confidence: float | None = None
        # Mittlere Wort-Höhe in Pixeln des gelesenen Bildes (nur bei OCR) – Maß für die Schriftgröße.
        self.word_height: float | None = None
        # Voraussichtlich richtig gelesene Zeichen (Länge × Sicherheit je Wort, nur bei OCR) – vergleicht
        # Durchgänge: Ein Durchgang mit drei sicheren Zeichen ist nicht besser als einer mit 300 fast sicheren.
        self.score: float = 0.0

    def add(self, char: str, rect: Rect, line: int) -> None:
        self.chars.append(char)
        self.rects.append(rect)
        self.lines.append(line)

    def sep(self, char: str) -> None:
        self.chars.append(char)
        self.rects.append(None)
        self.lines.append(-1)

    @property
    def text(self) -> str:
        return "".join(self.chars)

    def rects_for(self, start: int, end: int) -> list[Rect]:
        """Ein Rechteck pro Zeile, die der Treffer berührt."""
        groups: list[list[float]] = []
        current_line = None
        for i in range(start, end):
            r = self.rects[i]
            if r is None:
                continue
            if self.lines[i] == current_line:
                g = groups[-1]
                g[0], g[1], g[2], g[3] = min(g[0], r[0]), min(g[1], r[1]), max(g[2], r[2]), max(g[3], r[3])
            else:
                groups.append(list(r))
                current_line = self.lines[i]
        out = []
        for x0, y0, x1, y1 in groups:
            # Rand nach der Zeilenhöhe – bei gedreht gelesenem Text ist das die schmale Seite.
            p = self.pad * min(x1 - x0, y1 - y0)
            out.append((x0 - p, y0 - p, x1 + p, y1 + p))
        return out


@dataclass
class Finding:
    page: int
    category: str
    source: str
    value: str


@dataclass
class Report:
    path: Path
    output: Path | None = None
    text_output: Path | None = None
    findings: list[Finding] = field(default_factory=list)
    residual: list[Finding] = field(default_factory=list)
    # Seiten, auf denen nicht geschwärzter Text nach dem Schwärzen woanders steht.
    shifted: list[int] = field(default_factory=list)
    ocr_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Gelesener Text je Seite (vor dem Schwärzen) – für Namens-Vorschläge in der Vorschau.
    texts: list[str] = field(default_factory=list, repr=False)
    _seen: list = field(default_factory=list, repr=False)

    @property
    def ok(self) -> bool:
        return not self.residual and not self.shifted

    def add(self, page: int, layer: TextLayer, matches: list[Match], into: list[Finding]) -> None:
        text = layer.text
        for m in matches:
            # Mehrere OCR-Durchgänge finden dieselbe Stelle leicht versetzt – nur einmal zählen.
            rects = layer.rects_for(m.start, m.end)
            if rects:
                spot = rects[0]
                if any(i == id(into) and p == page and _overlap(spot, r) > 0.3 for i, p, r in self._seen):
                    continue
                self._seen.append((id(into), page, spot))
            into.append(Finding(page, m.category, m.source, " ".join(m.text(text).split())))

    def counts(self) -> Counter:
        return Counter(f.category for f in self.findings)


def _overlap(a: Rect, b: Rect) -> float:
    """Anteil der Überschneidung an der kleineren Fläche (0–1)."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / smaller if smaller > 0 else 0.0


# --------------------------------------------------------------------------- Textgewinnung

def pdf_text_layer(page: pymupdf.Page) -> TextLayer:
    """Text der Seite in Lesereihenfolge: Stücke auf derselben Höhe ergeben eine Zeile.

    PDFs speichern Tabellenzellen oft als eigene Blöcke ("3." / "Bruttoarbeitslohn" /
    "52.400,00"). Als eine Zeile mit Tabulatoren bleibt die Tabelle für die KI lesbar,
    und Namen, die in mehrere Stücke zerlegt sind, werden trotzdem gefunden.
    """
    layer = TextLayer()
    # Ohne TEXT_MEDIABOX_CLIP: auch Text außerhalb der sichtbaren Seite wird gefunden.
    raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)
    lines = [(line, [ch for span in line["spans"] for ch in span["chars"]])
             for block in raw["blocks"] if block.get("type") == 0 for line in block["lines"]]
    lines = [(line, chars) for line, chars in lines if chars]

    rows: list[list] = []
    for line, chars in _reading_order(lines):
        y0, y1 = line["bbox"][1], line["bbox"][3]
        horizontal = abs(line["dir"][1]) < 0.01
        if (rows and horizontal and rows[-1][0] and abs((y0 + y1) / 2 - rows[-1][1]) <= 0.5 * (y1 - y0)):
            rows[-1][3].append((line, chars))
        else:
            rows.append([horizontal, (y0 + y1) / 2, y1 - y0, [(line, chars)]])

    line_id = 0
    for _, _, height, parts in rows:
        if layer.chars:
            layer.sep("\n")
        prev_part_end = None
        for line, chars in sorted(parts, key=lambda p: p[0]["bbox"][0]):
            if prev_part_end is not None:
                gap = line["bbox"][0] - prev_part_end
                layer.sep("\t" if gap > 1.5 * height else " ")
            prev = None
            for ch in chars:
                c = ch["c"]
                # Manche PDFs setzen Wortabstände nur über die Position, ohne Leerzeichen.
                if (prev is not None and not c.isspace() and layer.chars[-1] not in " \t"
                        and ch["bbox"][0] - prev[2] > 0.25 * height):
                    layer.sep(" ")
                layer.add(c, tuple(ch["bbox"]), line_id)
                prev = ch["bbox"]
            prev_part_end = line["bbox"][2]
            line_id += 1
    return layer


def _reading_order(lines: list) -> list:
    """Waagerechte Zeilen von oben nach unten (gleiche Höhe: links nach rechts), Rest danach."""
    horizontal = [lc for lc in lines if abs(lc[0]["dir"][1]) < 0.01]
    other = [lc for lc in lines if abs(lc[0]["dir"][1]) >= 0.01]
    horizontal.sort(key=lambda lc: ((lc[0]["bbox"][1] + lc[0]["bbox"][3]) / 2, lc[0]["bbox"][0]))
    return horizontal + other


def text_layers(page: pymupdf.Page) -> list[TextLayer]:
    """Textebene der Seite – bei Kästchen-Feldern zusätzlich ihre zusammengefasste Lesart."""
    layers = [pdf_text_layer(page)]
    if (even := even_spacing_layer(page)) is not None:
        layers.append(even)
    return layers


# Kästchen-Felder: so viele Zeichen in gleichmäßigem Abstand mindestens.
MIN_EVEN_RUN = 5


def even_spacing_layer(page: pymupdf.Page) -> TextLayer | None:
    """Zusätzliche Textebene (nur zum Suchen) für Kästchen-Formulare wie Steuerformulare.

    Dort steht jedes Zeichen in einem eigenen Kästchen. Je nach Schriftgröße liest die normale
    Textebene das mal mit, mal ohne Leerzeichen ("MUS T ERMANN ER I K A") – hier stehen Zeichen
    in gleichmäßigem Abstand ohne Leerzeichen hintereinander, ein leeres Kästchen trennt Wörter.
    None, wenn die Seite keine solchen Folgen enthält.
    """
    raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_INHIBIT_SPACES)
    chars = [ch for block in raw["blocks"] if block.get("type") == 0 for line in block["lines"]
             if abs(line["dir"][1]) < 0.01 for span in line["spans"] for ch in span["chars"]
             if not ch["c"].isspace()]
    rows: list[list] = []  # [Mitte der Zeile, Zeichen]
    for ch in sorted(chars, key=lambda c: (c["bbox"][1] + c["bbox"][3]) / 2):
        y, h = (ch["bbox"][1] + ch["bbox"][3]) / 2, ch["bbox"][3] - ch["bbox"][1]
        if rows and abs(y - rows[-1][0]) <= 0.3 * h:
            rows[-1][1].append(ch)
        else:
            rows.append([y, [ch]])
    layer = TextLayer()
    for line_id, (_, row) in enumerate(rows):
        for run in _even_runs(sorted(row, key=lambda c: c["bbox"][0])):
            if layer.chars:
                layer.sep("\n")
            for k, (ch, cell) in enumerate(run):
                if k and cell - run[k - 1][1] > 1:  # leeres Kästchen dazwischen
                    layer.sep(" ")
                layer.add(ch["c"], tuple(ch["bbox"]), line_id)
    return layer if layer.chars else None


def _even_runs(row: list[dict]) -> list[list[tuple[dict, int]]]:
    """Folgen von Zeichen, deren Mitten gleichmäßig weit auseinander liegen – mit Kästchen-Nummer.

    Nur Folgen mit sichtbaren Lücken zwischen den Zeichen: Ziffern in normaler Schrift sind auch
    gleich breit, stoßen aber aneinander.
    """
    centers = [(c["bbox"][0] + c["bbox"][2]) / 2 for c in row]
    runs, i = [], 0
    while i < len(row) - 1:
        pitch = centers[i + 1] - centers[i]
        j, cells = i, [0]
        while pitch > 0 and j + 1 < len(row):
            steps = (centers[j + 1] - centers[j]) / pitch
            if not 1 <= round(steps) <= 3 or abs(steps - round(steps)) > 0.12:
                break
            cells.append(cells[-1] + round(steps))
            j += 1
        run = row[i:j + 1]
        gaps = [b["bbox"][0] - a["bbox"][2] for a, b in zip(run, run[1:])]
        if len(run) >= MIN_EVEN_RUN and max(gaps) > 0.1 * (run[0]["bbox"][3] - run[0]["bbox"][1]):
            runs.append(list(zip(run, cells)))
            i = j + 1
        else:
            i += 1
    return runs


# Aus Dock oder Finder gestartete Mac-Apps erben den PATH der Shell nicht – Homebrew fehlt dann.
TESSERACT_FALLBACKS = ("/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract", "/opt/local/bin/tesseract")


@lru_cache(maxsize=1)
def _pytesseract():
    import pytesseract

    if not shutil.which(pytesseract.pytesseract.tesseract_cmd):
        found = next((p for p in TESSERACT_FALLBACKS if Path(p).is_file()), None)
        if found:
            pytesseract.pytesseract.tesseract_cmd = found
    return pytesseract


@lru_cache(maxsize=1)
def ocr_lang() -> str:
    pytesseract = _pytesseract()

    available = set(pytesseract.get_languages(config=""))
    langs = [l for l in ("deu", "eng") if l in available]
    return "+".join(langs) or "eng"


def ocr_text_layer(img: Image.Image, to_target: Callable[[Rect], Rect], config: str = "") -> TextLayer:
    pytesseract = _pytesseract()

    data = pytesseract.image_to_data(img, lang=ocr_lang(), config=config,
                                     output_type=pytesseract.Output.DICT)
    layer = TextLayer(ocr=True)
    line_keys: dict[tuple, int] = {}
    confidences, heights = [], []
    for i, word in enumerate(data["text"]):
        word = word.strip()
        if not word or float(data["conf"][i]) < 0:
            continue
        confidences.append(float(data["conf"][i]))
        heights.append(data["height"][i])
        layer.score += len(word) * float(data["conf"][i]) / 100
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        if key not in line_keys:
            line_keys[key] = len(line_keys)
            if layer.chars:
                layer.sep("\n")
        elif layer.chars:
            layer.sep(" ")
        left, top, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        n = len(word)
        # Tesseract liefert nur Wort-Boxen – auf die Zeichen gleichmäßig aufteilen.
        for j, c in enumerate(word):
            box = (left + w * j / n, top, left + w * (j + 1) / n, top + h)
            layer.add(c, to_target(box), line_keys[key])
    layer.confidence = sum(confidences) / len(confidences) if confidences else 0.0
    layer.word_height = sorted(heights)[len(heights) // 2] if heights else None
    return layer


# Gute 300-dpi-Scans liegen bei 90–95 %, darunter steigt das Risiko übersehener Stellen.
MIN_OCR_CONFIDENCE = 80


def _check_scan_quality(report: Report, page: int, layer: TextLayer) -> None:
    where = f"Seite {page}: " if report.path.suffix.lower() in PDF_SUFFIXES else ""
    if not layer.text.strip():
        report.warnings.append(f"{where}kein Text erkannt – Bild bitte selbst ansehen")
    elif layer.confidence is not None and layer.confidence < MIN_OCR_CONFIDENCE:
        report.warnings.append(f"{where}schlechte Scanqualität (OCR-Sicherheit {layer.confidence:.0f} %) "
                               "– Ergebnis bitte selbst ansehen")


def ocr_layers(img: Image.Image, to_target: Callable[[Rect], Rect]) -> list[TextLayer]:
    """Mehrere OCR-Durchgänge – was einer übersieht, findet oft ein anderer.

    Bei schlechten Scans fehlen sonst ganze Zeilen im erkannten Text, und was
    nicht erkannt wird, kann auch nicht geschwärzt werden. Der erste Durchgang
    liefert die beste Lesereihenfolge und wird für den KI-Text verwendet.
    """
    layers = _run_passes(_standard_passes(img), to_target)
    if _reads_well(layers[0]):
        return layers
    # Quer oder auf dem Kopf eingescannt? Dann gedreht lesen – sonst bliebe alles ungeschwärzt.
    if turned := _upright(img, layers[0], to_target):
        img, to_target, first = turned
        layers = [first] + _run_passes(_standard_passes(img)[1:], to_target) + layers
        if _reads_well(first):
            return layers
    enhanced = _enhanced_passes(img, layers[0].word_height)
    better = _run_passes(enhanced, to_target)
    # Liest eine aufbereitete Fassung besser, liefert sie den KI-Text und die Qualitätswarnung –
    # nur Durchgänge mit normalem Seitenlayout, die anderen bringen die Lesereihenfolge durcheinander.
    candidates = [layers[0]] + [l for l, (_, config, _) in zip(better, enhanced) if not config]
    layers += better
    best = max(candidates, key=lambda l: l.score)
    layers.remove(best)
    layers.insert(0, best)
    return layers


def _reads_well(layer: TextLayer) -> bool:
    return layer.confidence is not None and layer.confidence >= MIN_OCR_CONFIDENCE


def _standard_passes(img: Image.Image) -> list[tuple[Image.Image, str, Callable[[Rect], Rect] | None]]:
    sharp = img.filter(ImageFilter.UnsharpMask(radius=2, percent=150))
    return [
        (img, "", None),             # normales Seitenlayout
        (sharp, "--psm 11", None),   # verstreuter Text
        (sharp, "--psm 6", None),    # ein Textblock
    ]


def _upright(img: Image.Image, first: TextLayer, to_target: Callable[[Rect], Rect]
             ) -> tuple[Image.Image, Callable[[Rect], Rect], TextLayer] | None:
    """Liest das Bild um 90°, 180° und 270° gedreht; liefert die deutlich besser lesbare Drehung.

    Rückgabe: gedrehtes Bild, Umrechnung seiner Koordinaten auf das Ziel und der gelesene Text.
    """
    turns = _turns(*img.size)
    tries = _run_passes([(img.transpose(t), "", back) for t, back in turns], to_target)
    best = max(range(len(turns)), key=lambda i: tries[i].score)
    if tries[best].score <= max(2 * first.score, first.score + 20):
        return None
    turn, back = turns[best]
    return img.transpose(turn), lambda b: to_target(back(b)), tries[best]


def _turns(w: int, h: int) -> list[tuple[Image.Transpose, Callable[[Rect], Rect]]]:
    """Drehungen eines Bildes (Breite w, Höhe h): (PIL-Drehung, Box im gedrehten Bild → Box im Original).

    PIL dreht ROTATE_90 gegen den Uhrzeigersinn.
    """
    return [
        (Image.Transpose.ROTATE_90, lambda b: (w - b[3], b[0], w - b[1], b[2])),
        (Image.Transpose.ROTATE_180, lambda b: (w - b[2], h - b[3], w - b[0], h - b[1])),
        (Image.Transpose.ROTATE_270, lambda b: (b[1], h - b[2], b[3], h - b[0])),
    ]


def _run_passes(passes: list[tuple[Image.Image, str, Callable[[Rect], Rect] | None]],
                to_target: Callable[[Rect], Rect]) -> list[TextLayer]:
    """``passes``: (Bild, Tesseract-Optionen, Umrechnung seiner Boxen auf das Ausgangsbild oder None)."""
    def run(job) -> TextLayer:
        img, config, back = job
        return ocr_text_layer(img, to_target if back is None else lambda b: to_target(back(b)), config)

    # Tesseract läuft als eigener Prozess – parallel fast dreimal so schnell.
    with ThreadPoolExecutor(max_workers=len(passes)) as pool:
        return list(pool.map(run, passes))


# Tesseract liest am sichersten, wenn Wörter etwa 30–40 Pixel hoch sind.
TARGET_WORD_HEIGHT = 36
MAX_UPSCALE = 3.0


def _otsu(histogram: list[int]) -> int:
    """Schwellwert, der die Helligkeiten bestmöglich in zwei Gruppen teilt (Otsu-Verfahren)."""
    total = sum(histogram)
    weighted = sum(i * n for i, n in enumerate(histogram))
    best, best_var, below, below_sum = 0, -1.0, 0, 0
    for t, n in enumerate(histogram):
        below += n
        below_sum += t * n
        above = total - below
        if not below or not above:
            continue
        diff = below_sum / below - (weighted - below_sum) / above
        var = below * above * diff * diff
        if var > best_var:
            best, best_var = t, var
    return best


def _enhanced_passes(img: Image.Image, word_height: float | None
                     ) -> list[tuple[Image.Image, str, Callable[[Rect], Rect] | None]]:
    """Aufbereitete Fassungen für schlechte Scans – nur zum Lesen, geschwärzt wird im Original.

    Vergrößern (kleine Schrift), Graustufen mit Kontrastausgleich (blasse Scans, Fotos) und
    Schwarz-Weiß mit örtlicher Schwelle (ungleichmäßiges Licht, Hintergrundmuster wie auf Ausweisen).
    """
    scale = 1.0
    if word_height and word_height < TARGET_WORD_HEIGHT:
        scale = min(MAX_UPSCALE, TARGET_WORD_HEIGHT / word_height)
    gray = ImageOps.grayscale(img)
    if scale > 1.05:
        gray = gray.resize((round(gray.width * scale), round(gray.height * scale)), Image.Resampling.LANCZOS)
    else:
        scale = 1.0
    contrast = ImageOps.autocontrast(gray.filter(ImageFilter.MedianFilter(3)), cutoff=1)
    # Örtliche Schwelle: dunkler als die verwischte Umgebung = Schrift.
    background = contrast.filter(ImageFilter.GaussianBlur(radius=max(8, round(TARGET_WORD_HEIGHT * 0.6))))
    ink = ImageChops.subtract(background, contrast)
    # Schwelle aus dem Bild selbst: trennt Schrift von Hintergrundmuster und Rauschen.
    cut = max(12, _otsu(ink.histogram()))
    binary = ink.point(lambda v: 0 if v > cut else 255)
    # Einzelne Rauschpunkte entfernen (Öffnen) – kostet manchmal feine Striche, daher zusätzlich.
    opened = binary.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    # Boxen aus dem vergrößerten Bild auf das Original zurückrechnen.
    back = None if scale == 1.0 else lambda b: tuple(v / scale for v in b)
    return [
        (contrast, "", back),
        (binary, "", back),
        (binary, "--psm 11", back),
        (opened, "", back),
        (opened, "--psm 11", back),
        (opened, "--psm 6", back),
    ]


def _ocr_pdf_page(page: pymupdf.Page, dpi: int, clip: Rect | None = None) -> list[TextLayer]:
    """OCR der ganzen Seite oder nur eines Bereichs (z. B. eines eingebetteten Bildes)."""
    area = pymupdf.Rect(clip) if clip else None
    pix = page.get_pixmap(dpi=dpi, alpha=False, clip=area)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    scale = 72 / dpi
    derot = page.derotation_matrix
    dx, dy = (area.x0, area.y0) if area else (0.0, 0.0)

    def to_page(box: Rect) -> Rect:
        r = pymupdf.Rect(box[0] * scale + dx, box[1] * scale + dy,
                         box[2] * scale + dx, box[3] * scale + dy) * derot
        return tuple(r.normalize())

    return ocr_layers(img, to_page)


# Bilder ab diesem Anteil an der Seitenfläche werden auf digitalen Seiten per OCR gelesen.
MIN_IMAGE_SHARE = 0.01
# Mehr Bildbereiche (z. B. ein in Streifen gekachelter Scan) → ganze Seite lesen: schneller,
# und kein Name wird an einer Streifengrenze zerschnitten.
MAX_IMAGE_REGIONS = 4


def ocr_regions(page: pymupdf.Page, layer: TextLayer, mode: str) -> list[Rect | None]:
    """Welche Bereiche der Seite per OCR gelesen werden müssen (None = ganze Seite).

    Neben reinen Scans gibt es Stellen, an denen ein Name sichtbar ist, aber nicht in
    der Textebene steht: eingebettete Bilder (eingefügter Scan, Foto), Schrift als
    Vektorgrafik und Schriften ohne lesbare Zeichenzuordnung.
    """
    if mode == "always":
        return [None]
    if mode == "never":
        return []
    text = layer.text.strip()
    if text:
        unreadable = sum(1 for c in text if c == "\ufffd" or "\ue000" <= c <= "\uf8ff")
        if unreadable / len(text) > 0.2:
            return [None]
    if len(text) < 20 and (page.get_images() or len(page.get_drawings()) >= 10):
        return [None]
    page_area = abs(page.rect)
    regions = []
    for info in page.get_image_info():
        r = pymupdf.Rect(info["bbox"]) & page.rect
        if r.width >= 20 and r.height >= 10 and abs(r) / page_area >= MIN_IMAGE_SHARE:
            regions.append(tuple(r))
    if regions and page.rotation:
        return [None]  # Bildausschnitte auf gedrehten Seiten: sicherheitshalber ganze Seite
    covered = sum(abs(pymupdf.Rect(r)) for r in regions) / page_area
    if len(regions) > MAX_IMAGE_REGIONS or covered > 0.5:
        return [None]
    return regions


# --------------------------------------------------------------------------- PDF

def process_pdf(path: Path, matcher: Matcher, out: Path | None, text_out: Path | None,
                ocr: str = "auto", dpi: int = 300, namer: Namer | None = None, labels: bool = True) -> Report:
    """Mit ``out=None`` wird nur gesucht (Probelauf), nichts geschrieben.

    ``labels``: Platzhalter wie [NAME_1] in die Balken schreiben (derselbe wie im KI-Text).
    """
    report = Report(path, out, text_out)
    namer = namer or local_namer()  # eine Nummerierung für das ganze Dokument
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise RuntimeError("PDF ist passwortgeschützt")
    # Formularfelder und Kommentare in den Seiteninhalt übernehmen – ausgefüllte
    # Steuerformulare haben ihre Werte sonst nur in den Feldern, nicht im Text.
    try:
        doc.bake()
    except Exception as exc:  # pragma: no cover - abhängig vom PDF
        report.warnings.append(f"Formularfelder konnten nicht übernommen werden: {exc}")

    page_texts = []
    kept: dict[int, list[tuple[str, float, float]]] = {}
    regions: dict[int, list[Rect | None]] = {}
    for page in doc:
        layers = text_layers(page)
        regions[page.number] = ocr_regions(page, layers[0], ocr)
        image_texts: list[TextLayer] = []  # Text aus eingebetteten Bildern (für den KI-Text)
        for clip in regions[page.number]:
            found_layers = _ocr_pdf_page(page, dpi, clip)
            layers.extend(found_layers)
            if clip is None:  # Qualität nur bei ganzen Seiten bewerten, nicht bei Logos
                _check_scan_quality(report, page.number + 1, found_layers[0])
            else:
                image_texts.append(found_layers[0])
        if regions[page.number]:
            report.ocr_pages.append(page.number + 1)
        boxes, tags = _redaction_rects(layers, matcher, report, page.number + 1, namer)
        rects = [r for r, _ in boxes]
        signed = _signatures(layers, matcher, report, page.number + 1, lambda: _render_gray(page))
        if signed:
            # Eigener Durchgang: Gezeichnete Unterschriften sind oft Vektorgrafik – die muss weg,
            # beim normalen Schwärzen bleiben Linien dagegen erhalten (Tabellen).
            for r in signed:
                page.add_redact_annot(r, fill=(0, 0, 0))
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                                  graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)
            boxes += [(r, f"[{signature.CATEGORY}]") for r in signed]
            tags += [(r, f"[{signature.CATEGORY}]") for r in signed]
        for r in rects:
            page.add_redact_annot(r, fill=(0, 0, 0))
        kept[page.number] = _kept_chars(layers[0], rects + signed)
        report.texts.append("\n".join(l.text for l in [next((l for l in layers if l.text.strip()), layers[0])]
                                       + image_texts))
        if text_out is not None:
            page_texts.append(_page_text(layers, image_texts, matcher, namer, boxes))
        page.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
            graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,  # Tabellenlinien erhalten
        )
        for r, label in tags if labels else ():  # erst nach dem Schwärzen, damit nichts sie überdeckt
            _write_label(page, r, label)

    _redact_toc(doc, matcher, report, namer)
    if out is not None:
        doc.scrub(
            metadata=True, xml_metadata=True, attached_files=True, embedded_files=True,
            javascript=True, thumbnails=True, remove_links=True, reset_fields=True,
            hidden_text=False, redactions=False,
        )
        doc.save(out, garbage=4, deflate=True, clean=True)
        _verify_and_fix_pdf(out, matcher, report, dpi, kept, regions)
    doc.close()
    if text_out is not None:
        text_out.write_text(_join_pages(page_texts), encoding="utf-8")
    return report


def _redaction_rects(layers: list[TextLayer], matcher: Matcher, report: Report, page: int,
                     namer: Namer) -> tuple[list[tuple[Rect, str]], list[tuple[Rect, str]]]:
    """Alle zu schwärzenden Rechtecke mit dem Platzhalter ihres Treffers – und die Beschriftungen.

    Mehrere OCR-Durchgänge finden dieselbe Stelle leicht versetzt; beschriftet wird sie nur einmal.
    """
    boxes: list[tuple[Rect, str]] = []
    tags: list[tuple[Rect, str]] = []
    for layer in layers:
        matches = matcher.find(layer.text, layer.ocr)
        report.add(page, layer, matches, report.findings)
        for m in matches:
            rects = layer.rects_for(m.start, m.end)
            if not rects:
                continue
            label = placeholder_for(m, layer.text, namer)
            boxes += [(r, label) for r in rects]
            if not any(_overlap(rects[0], r) > 0.3 for r, _ in tags):
                tags.append((rects[0], label))
    return boxes, tags


def _signatures(layers: list[TextLayer], matcher: Matcher, report: Report, page: int,
                render: Callable[[], tuple[Image.Image, Callable[[Rect], Rect], Callable[[Rect], Rect]]]
                ) -> list[Rect]:
    if not matcher.signatures:
        return []
    found = signature.find(layers, render)
    report.findings += [Finding(page, signature.CATEGORY, "muster:unterschrift", "Unterschrift") for _ in found]
    return found


# Für die Suche nach Tinte genügt eine mittlere Auflösung.
SIGNATURE_DPI = 150


def _render_gray(page: pymupdf.Page) -> tuple[Image.Image, Callable[[Rect], Rect], Callable[[Rect], Rect]]:
    pix = page.get_pixmap(dpi=SIGNATURE_DPI, colorspace=pymupdf.csGRAY, alpha=False)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    zoom = SIGNATURE_DPI / 72

    def to_px(r: Rect) -> Rect:
        return tuple(pymupdf.Rect(r) * page.rotation_matrix * pymupdf.Matrix(zoom, zoom))

    def from_px(r: Rect) -> Rect:
        return tuple(pymupdf.Rect(r) * pymupdf.Matrix(1 / zoom, 1 / zoom) * page.derotation_matrix)

    return img, to_px, from_px


def _write_label(page: pymupdf.Page, rect: Rect, label: str) -> None:
    """Weißer Platzhalter mittig im schwarzen Balken – Schrift passend verkleinert, Balken bleibt gleich groß.

    Passt der Text nicht, wird die Schrift schrittweise kleiner (unter 1 pt: nur Balken –
    der KI-Text enthält den Platzhalter trotzdem).
    """
    r = pymupdf.Rect(rect)
    per_point = pymupdf.get_text_length(label, fontname="helv", fontsize=1)
    size = min(r.height * 0.7, r.width * 0.94 / per_point) if per_point else 0
    box = pymupdf.Rect(r.x0, r.y0 + (r.height - size * 1.3) / 2, r.x1, r.y1 + size)  # vertikal mittig
    while size >= 1:
        shape = page.new_shape()
        if shape.insert_textbox(box, label, fontname="helv", fontsize=size, color=(1, 1, 1),
                                align=pymupdf.TEXT_ALIGN_CENTER) >= 0:
            shape.commit()
            return
        size *= 0.9


def _page_text(layers: list[TextLayer], image_texts: list[TextLayer], matcher: Matcher,
               namer: Namer, boxes: list[tuple[Rect, str]]) -> str:
    """KI-Text einer Seite: Textebene (oder OCR bei Scans) plus Text aus eingebetteten Bildern."""
    main = next((l for l in layers if l.text.strip()), layers[0])
    parts = [ki_text(main, matcher, namer, boxes)]
    if main is layers[0]:
        parts += [f"[Bild]\n{ki_text(l, matcher, namer, boxes)}" for l in image_texts if l.text.strip()]
    return "\n".join(parts)


def ki_text(layer: TextLayer, matcher: Matcher, namer: Namer, boxes: list[tuple[Rect, str]]) -> str:
    """Text für die KI: Treffer als Platzhalter – und alles, was im Dokument unter einem Balken liegt.

    Bei Scans liefert jeder OCR-Durchgang eigenen Text. Hat ein anderer Durchgang dort einen
    Namen gefunden, steht in diesem Text oft eine verlesene Fassung ("Enika Musternarm") –
    sie bekommt den Platzhalter des Balkens, statt halb lesbar an die KI zu gehen.
    """
    text = layer.text
    spans = [(m.start, m.end, placeholder_for(m, text, namer), False) for m in matcher.find(text, layer.ocr)]
    for start, end, box in _word_spans(layer):
        if any(s < end and start < e for s, e, *_ in spans):
            continue
        best = max(boxes, key=lambda b: _overlap(box, b[0]), default=None)
        if best is not None and _overlap(box, best[0]) > 0.5:
            spans.append((start, end, best[1], True))
    out, pos, prev_covered = [], 0, False
    for start, end, label, covered in sorted(spans):
        # Verlesene Wörter unter demselben Balken ("Enika, Musternarm") → ein Platzhalter.
        if not ((covered or prev_covered) and out and out[-1] == label and not text[pos:start].strip(" ,")):
            out += [text[pos:start], label]
        pos, prev_covered = end, covered
    out.append(text[pos:])
    return "".join(out)


def _word_spans(layer: TextLayer) -> Iterator[tuple[int, int, Rect]]:
    """(Anfang, Ende, Umriss) jedes Wortes – Wörter sind Zeichenfolgen ohne Leerraum."""
    start = box = None
    for i, (c, r) in enumerate(zip(layer.chars + [" "], layer.rects + [None])):
        if r is None or c.isspace():
            if box is not None:
                yield start, i, box
            start = box = None
        elif box is None:
            start, box = i, r
        else:
            box = (min(box[0], r[0]), min(box[1], r[1]), max(box[2], r[2]), max(box[3], r[3]))


def _redact_toc(doc: pymupdf.Document, matcher: Matcher, report: Report, namer: Namer | None) -> None:
    """Lesezeichen (Inhaltsverzeichnis) können Namen enthalten – durch Platzhalter ersetzen."""
    toc = doc.get_toc(simple=False)
    changed = False
    for entry in toc:
        title = entry[1]
        matches = matcher.find(title)
        if matches:
            for m in matches:
                report.findings.append(Finding(entry[2], m.category, m.source, m.value(title)))
            entry[1] = with_placeholders(title, matches, namer)
            changed = True
    if changed:
        doc.set_toc(toc)


def _check_toc(doc: pymupdf.Document, matcher: Matcher, report: Report) -> None:
    for level, title, page, *_ in doc.get_toc(simple=False):
        for m in matcher.find(title):
            report.residual.append(Finding(page, m.category, m.source, m.value(title)))


def _kept_chars(layer: TextLayer, rects: list[Rect]) -> list[tuple[str, float, float]]:
    """Zeichen, die das Schwärzen unverändert überstehen müssen."""
    def hit(b: Rect) -> bool:
        return any(b[0] < r[2] and b[2] > r[0] and b[1] < r[3] and b[3] > r[1] for r in rects)

    return [(c, b[0], b[1]) for c, b in zip(layer.chars, layer.rects)
            if b is not None and not c.isspace() and not hit(b)]


# Findet die Nachprüfung noch etwas an bekannter Stelle (anders gelesen als beim ersten Mal),
# wird dort nachgeschwärzt und erneut geprüft – so oft, danach gilt die Datei als fehlgeschlagen.
FIX_ROUNDS = 2


def _fixed_warning(report: Report, n: int) -> None:
    if n:
        report.warnings.append(f"{n} Stelle(n) erst bei der Nachprüfung gefunden und nachgeschwärzt "
                               "– Ergebnis bitte selbst ansehen")


def _verify_and_fix_pdf(out: Path, matcher: Matcher, report: Report, dpi: int,
                        kept: dict[int, list[tuple[str, float, float]]],
                        regions: dict[int, list[Rect | None]]) -> None:
    fixed = 0
    for round_ in range(FIX_ROUNDS + 1):
        check = Report(out)
        spots = _verify_pdf(out, matcher, check, dpi, kept, regions)
        if not check.residual or not spots or round_ == FIX_ROUNDS:
            break
        with pymupdf.open(out) as doc:
            for number, rects in spots.items():
                page = doc[number]
                for r in rects:
                    page.add_redact_annot(r, fill=(0, 0, 0))
                page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                                      graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
                # Was jetzt unter den neuen Balken liegt, darf fehlen.
                kept[number] = [k for k in kept[number]
                                if not any(r[0] - 1 <= k[1] <= r[2] + 1 and r[1] - 1 <= k[2] <= r[3] + 1
                                           for r in rects)]
                fixed += len(rects)
            tmp = out.with_name(out.stem + ".nachschwaerzen" + out.suffix)
            doc.save(tmp, garbage=4, deflate=True, clean=True)
        tmp.replace(out)
    report.residual += check.residual
    report.shifted += check.shifted
    _fixed_warning(report, fixed)


def _verify_pdf(out: Path, matcher: Matcher, report: Report, dpi: int,
                kept: dict[int, list[tuple[str, float, float]]],
                regions: dict[int, list[Rect | None]]) -> dict[int, list[Rect]]:
    """Prüft die geschwärzte Datei; liefert die Stellen der Funde je Seite (zum Nachschwärzen)."""
    spots: dict[int, list[Rect]] = {}
    with pymupdf.open(out) as doc:
        _check_toc(doc, matcher, report)
        for page in doc:
            layers = text_layers(page)
            for clip in regions[page.number]:
                layers.extend(_ocr_pdf_page(page, dpi, clip))
            for layer in layers:
                matches = matcher.find(layer.text, layer.ocr)
                report.add(page.number + 1, layer, matches, report.residual)
                for m in matches:
                    spots.setdefault(page.number, []).extend(layer.rects_for(m.start, m.end))
            # Manche MuPDF-Versionen verschieben beim Entfernen den Rest der Zeile –
            # dann landet Text unter den Balken (z. B. Ziffern eines Betrags).
            now: dict[str, list[tuple[float, float]]] = {}
            for c, b in zip(layers[0].chars, layers[0].rects):
                if b is not None:
                    now.setdefault(c, []).append((b[0], b[1]))
            if any(not any(abs(x - nx) < 0.6 and abs(y - ny) < 0.6 for nx, ny in now.get(c, ()))
                   for c, x, y in kept[page.number]):
                report.shifted.append(page.number + 1)
    # Zweite Meinung: eine unabhängige PDF-Bibliothek liest Text anders aus als PyMuPDF.
    # Nur Datenbank-Begriffe – Muster könnten auf anders zusammengesetzten Zahlen anschlagen.
    for number, text in enumerate(independent_texts(out), 1):
        for m in matcher.find(text):
            if m.source.startswith("begriff:"):
                report.residual.append(Finding(number, m.category, m.source, m.value(text)))
    return spots


def independent_texts(path: Path) -> list[str]:
    """Seitentexte laut pypdf (leer, wenn pypdf fehlt oder die Datei nicht lesen kann)."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return []
    try:
        return [page.extract_text() or "" for page in PdfReader(str(path)).pages]
    except Exception:  # pragma: no cover - beschädigte PDFs: PyMuPDF-Prüfung bleibt maßgeblich
        return []


# --------------------------------------------------------------------------- Bilder

def process_image(path: Path, matcher: Matcher, out: Path | None, text_out: Path | None,
                  namer: Namer | None = None, labels: bool = True) -> Report:
    report = Report(path, out, text_out, ocr_pages=[1])
    namer = namer or local_namer()
    src = Image.open(path)
    if getattr(src, "n_frames", 1) > 1:
        raise RuntimeError("Mehrseitige Bilder werden nicht unterstützt – bitte vorher in PDF umwandeln")
    img = _flatten(ImageOps.exif_transpose(src))

    layers = ocr_layers(img, lambda box: box)
    _check_scan_quality(report, 1, layers[0])
    report.texts.append(layers[0].text)
    boxes, tags = _redaction_rects(layers, matcher, report, 1, namer)
    same = lambda box: box  # noqa: E731
    signed = _signatures(layers, matcher, report, 1, lambda: (ImageOps.grayscale(img), same, same))
    boxes += [(r, f"[{signature.CATEGORY}]") for r in signed]
    tags += [(r, f"[{signature.CATEGORY}]") for r in signed]
    rects = [r for r, _ in boxes]

    if out is not None:
        draw = ImageDraw.Draw(img)
        for r in rects:
            draw.rectangle(r, fill=0)
        for r, label in tags if labels else ():
            _draw_label(draw, r, label, "white" if img.mode == "RGB" else 255)
        # Ohne exif=/pnginfo= schreibt Pillow keine Metadaten (GPS, Kamera, ...).
        save_kwargs = {"quality": 95} if out.suffix.lower() in (".jpg", ".jpeg") else {}
        img.save(out, **save_kwargs)
        fixed = 0
        for round_ in range(FIX_ROUNDS + 1):
            check = Report(out)
            spots: list[Rect] = []
            for layer in ocr_layers(Image.open(out), lambda box: box):
                matches = matcher.find(layer.text, layer.ocr)
                check.add(1, layer, matches, check.residual)
                for m in matches:
                    spots.extend(layer.rects_for(m.start, m.end))
            if not check.residual or not spots or round_ == FIX_ROUNDS:
                break
            for r in spots:
                draw.rectangle(r, fill=0)
            img.save(out, **save_kwargs)
            fixed += len(spots)
        report.residual += check.residual
        _fixed_warning(report, fixed)
    if text_out is not None:
        text_out.write_text(ki_text(layers[0], matcher, namer, boxes) + "\n", encoding="utf-8")
    return report


# --------------------------------------------------------------------------- Einstieg

def process(path: Path, matcher: Matcher, out: Path | None, text_out: Path | None,
            ocr: str = "auto", dpi: int = 300, namer: Namer | None = None, labels: bool = True) -> Report:
    """``namer`` vergibt die Platzhalter im KI-Text, z. B. TermDB.placeholder für feste Nummern.

    ``out`` sollte die Endung aus ``output_suffix`` haben (HEIC → .jpg, mehrseitiges TIFF → .pdf).
    """
    suffix = path.suffix.lower()
    if suffix in PDF_SUFFIXES:
        return process_pdf(path, matcher, out, text_out, ocr=ocr, dpi=dpi, namer=namer, labels=labels)
    if suffix in HEIC_SUFFIXES or (suffix in TIFF_SUFFIXES and _frames(path) > 1):
        with tempfile.TemporaryDirectory() as tmp:
            if suffix in HEIC_SUFFIXES:
                converted = _heic_to_jpeg(path, Path(tmp))
                report = process_image(converted, matcher, out, text_out, namer=namer, labels=labels)
            else:
                converted = Path(tmp) / "seiten.pdf"
                with pymupdf.open(path) as pages:
                    converted.write_bytes(pages.convert_to_pdf())
                report = process_pdf(converted, matcher, out, text_out, ocr=ocr, dpi=dpi, namer=namer, labels=labels)
        report.path = path
        return report
    if suffix in IMAGE_SUFFIXES:
        return process_image(path, matcher, out, text_out, namer=namer, labels=labels)
    if suffix in TEXT_SUFFIXES:
        return process_text(path, matcher, out, namer=namer)
    raise RuntimeError(f"Nicht unterstütztes Format: {suffix}")


# --------------------------------------------------------------------------- Textdateien

def process_text(path: Path, matcher: Matcher, out: Path | None, namer: Namer | None = None) -> Report:
    """Textdatei (.txt, .csv, .md): Treffer durch Platzhalter ersetzen – das Ergebnis ist zugleich der KI-Text.

    Zeichensatz und Zeilenenden bleiben erhalten (Bank-Exporte sind oft Windows-1252).
    """
    report = Report(path, out, out)
    namer = namer or local_namer()
    text, encoding = decode_text(path.read_bytes())
    matches = matcher.find(text)
    report.findings += [Finding(1, m.category, m.source, " ".join(m.text(text).split())) for m in matches]
    report.texts.append(text)
    if out is not None:
        out.write_bytes(with_placeholders(text, matches, namer).encode(encoding, errors="replace"))
        written, _ = decode_text(out.read_bytes())
        report.residual += [Finding(1, m.category, m.source, m.value(written)) for m in matcher.find(written)]
    return report


def decode_text(raw: bytes) -> tuple[str, str]:
    """(Text, Zeichensatz) – mit BOM bleibt die BOM beim Zurückschreiben erhalten, ohne kommt keine dazu."""
    for encoding in ("utf-8-sig",) if raw.startswith(b"\xef\xbb\xbf") else ("utf-8", "cp1252"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1"), "latin-1"


def _draw_label(draw: ImageDraw.ImageDraw, rect: Rect, label: str, color) -> None:
    """Platzhalter mittig in den Balken, Schrift passend zur Balkengröße."""
    from PIL import ImageFont

    x0, y0, x1, y1 = rect
    size = max(1, int((y1 - y0) * 0.7))
    font = ImageFont.load_default(size=size)
    while size > 6 and draw.textlength(label, font=font) > (x1 - x0) * 0.94:
        size -= 1
        font = ImageFont.load_default(size=size)
    if draw.textlength(label, font=font) <= (x1 - x0):
        draw.text(((x0 + x1) / 2, (y0 + y1) / 2), label, font=font, fill=color, anchor="mm")


def _flatten(img: Image.Image) -> Image.Image:
    """Bild für OCR und Ausgabe vorbereiten: Graustufen oder RGB, ohne Transparenz.

    Transparente Bereiche würden sonst schwarz – Text darauf wäre unlesbar und
    würde nicht gefunden (Screenshots, Exporte mit transparentem Hintergrund).
    """
    if img.mode in ("I", "I;16", "I;16B", "I;16L", "F"):  # 16-Bit-Scans
        img = img.convert("I").point(lambda v: v / 256).convert("L")
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return img.convert("L" if img.mode in ("1", "L") else "RGB")


def output_suffix(path: Path) -> str:
    """Endung der geschwärzten Datei – nicht jedes Eingangsformat lässt sich so schreiben."""
    suffix = path.suffix.lower()
    if suffix in HEIC_SUFFIXES:
        return ".jpg"
    if suffix in TIFF_SUFFIXES and _frames(path) > 1:
        return ".pdf"
    return suffix


def safe_filename(name: str, matcher: Matcher, namer: Namer | None = None) -> str:
    """Private Daten im Dateinamen ersetzen: 'Bescheid_Erika_Mustermann' → 'Bescheid_[NAME_1]'.

    Der Dateiname geht mit an die KI – er darf nicht verraten, was im Dokument geschwärzt ist.
    """
    # Trenner als Leerzeichen lesen (gleiche Länge → gleiche Positionen im Original) – und zusätzlich
    # unverändert, denn Datumsangaben brauchen ihre Punkte und Bindestriche ("Scan_14.03.1985").
    search = re.sub(r"[_\-.+]", " ", name)
    matches = merge(matcher.find(search) + matcher.find(name))
    return with_placeholders(name, matches, namer) if matches else name


def _frames(path: Path) -> int:
    try:
        with Image.open(path) as img:
            return getattr(img, "n_frames", 1)
    except OSError:
        return 1


def _heic_to_jpeg(path: Path, folder: Path) -> Path:
    if not shutil.which("sips"):
        raise RuntimeError("HEIC-Fotos werden nur unter macOS unterstützt – bitte vorher in JPEG umwandeln")
    target = folder / f"{path.stem}.jpg"
    result = subprocess.run(["sips", "-s", "format", "jpeg", str(path), "--out", str(target)],
                            capture_output=True, text=True)
    if result.returncode or not target.exists():
        raise RuntimeError(f"HEIC konnte nicht umgewandelt werden: {result.stderr.strip()}")
    return target


def _join_pages(texts: list[str]) -> str:
    return "\n\n".join(f"--- Seite {i} ---\n{t}" for i, t in enumerate(texts, 1)) + "\n"
