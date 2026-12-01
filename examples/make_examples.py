"""Erzeugt die Beispieldokumente (alle Daten erfunden) und schwärzt sie mit data-black.

    .venv/bin/python examples/make_examples.py

Ergebnis:
    examples/vorher/              erfundene Originale (PDF, Scan, Kontoumsätze als CSV)
    examples/nachher/             geschwärzte Dateien + KI-Texte + KI-Paket.md
    examples/beispiel-begriffe.csv  die verwendeten Begriffe (zum Ausprobieren importierbar)
    assets/vorher-nachher-*.png   Vergleichsbilder für die README
"""

from __future__ import annotations

import random
import shutil
import tempfile
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from data_black.db import TermDB
from data_black.inbox import bundle_text, run_inbox
from data_black.matcher import build_matcher

HERE = Path(__file__).parent
ASSETS = HERE.parent / "assets"
TERMS = HERE / "beispiel-begriffe.csv"
STEUER_ID = "86 095 742 719"   # erfunden, gültige Prüfziffer
IBAN = "DE89 3704 0044 0532 0130 00"  # offizielle Beispiel-IBAN


def lohnsteuerbescheinigung(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()  # A4
    y = 60

    def line(text, size=10, x=50, bold=False, gap=16):
        nonlocal y
        page.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv")
        y += gap

    line("Ausdruck der elektronischen Lohnsteuerbescheinigung für 2025", 14, bold=True, gap=26)
    line("Arbeitgeber", bold=True)
    line("Mustermann & Söhne GmbH, Industriestraße 5, 54321 Beispielstadt", gap=24)
    line("Arbeitnehmer", bold=True)
    line("Name:                     Erika Mustermann")
    line("Anschrift:                Musterstr. 12, 12345 Musterstadt")
    line("Geburtsdatum:          14. März 1985")
    line(f"Identifikationsnr.:    {STEUER_ID}")
    line("Personalnummer:       PN-0815-4711")
    # Steht nicht in den Beispiel-Begriffen – wird über die Beschriftung erkannt (Kontext-Muster).
    line("Versichertennummer:  A123456780", gap=28)

    rows = [("3.", "Bruttoarbeitslohn", "52.400,00"), ("4.", "Einbehaltene Lohnsteuer", "8.215,00"),
            ("5.", "Solidaritätszuschlag", "0,00"), ("6.", "Kirchensteuer", "657,20"),
            ("22a.", "Arbeitgeberanteil Rentenversicherung", "4.873,20"),
            ("23a.", "Arbeitnehmeranteil Rentenversicherung", "4.873,20"),
            ("25.", "Arbeitnehmerbeiträge Krankenversicherung", "4.244,40")]
    page.draw_rect(pymupdf.Rect(45, y - 14, 550, y + 18 * len(rows) + 6), color=(0.6, 0.6, 0.6), width=0.6)
    head = "Betrag EUR"
    for x, text in ((52, "Zeile"), (90, "Bezeichnung"),
                    (540 - pymupdf.get_text_length(head, fontname="hebo", fontsize=10), head)):
        page.insert_text((x, y), text, fontsize=10, fontname="hebo")
    y += 18
    for nr, label, amount in rows:
        page.insert_text((52, y), nr, fontsize=10)
        page.insert_text((90, y), label, fontsize=10)
        page.insert_text((540 - pymupdf.get_text_length(amount, fontsize=10), y), amount, fontsize=10)
        y += 18
    y += 24
    line("Rückfragen an das Personalbüro: lohn@mustermann-soehne.example oder 030 1234567")
    line(f"Erstattungen erfolgen auf das hinterlegte Konto {IBAN}.")

    doc.set_toc([[1, "Lohnsteuerbescheinigung Erika Mustermann", 1]])
    doc.set_metadata({"author": "Erika Mustermann", "title": "Lohnsteuerbescheinigung 2025"})
    doc.save(path)


def steuerbescheid_scan(path: Path) -> None:
    """Ein „eingescannter“ Bescheid: leicht schief, etwas unscharf und verrauscht."""
    random.seed(7)
    img = Image.new("L", (1240, 1000), 252)
    d = ImageDraw.Draw(img)
    serif = "/System/Library/Fonts/Supplemental/Times New Roman.ttf"
    try:
        font, bold = ImageFont.truetype(serif, 30), ImageFont.truetype(serif.replace(".ttf", " Bold.ttf"), 36)
    except OSError:
        font, bold = ImageFont.load_default(size=30), ImageFont.load_default(size=36)
    lines = [
        (bold, "Finanzamt Musterstadt"), (font, "Steuernummer 123/456/78901"), (font, ""),
        (font, "Frau"), (font, "Erika Mustermann"), (font, "Musterstraße 12"), (font, "12345 Musterstadt"),
        (font, ""), (bold, "Bescheid für 2025 über Einkommensteuer"), (font, ""),
        (font, "Festgesetzt werden:          Einkommensteuer   7.402,00 EUR"),
        (font, "Bereits gezahlt:                                       8.636,56 EUR"),
        (font, "Erstattung:                                             1.234,56 EUR"), (font, ""),
        (font, f"Der Betrag wird auf das Konto {IBAN} überwiesen."),
        (font, f"Identifikationsnummer: {STEUER_ID}"),
    ]
    y = 70
    for f, text in lines:
        d.text((90, y), text, font=f, fill=25)
        y += 52
    img = img.rotate(0.7, fillcolor=252, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.6))
    px = img.load()
    for _ in range(9000):
        x, yy = random.randrange(img.width), random.randrange(img.height)
        px[x, yy] = random.choice((170, 200, 230))
    img.save(path, optimize=True)


def _iban(bank_code: str, account: str) -> str:
    """Erfundene deutsche IBAN mit gültiger Prüfsumme, in 4er-Blöcken."""
    bban = bank_code + account.zfill(10)
    check = 98 - int(bban + "131400") % 97  # "DE" = 13 14, Prüfziffern zunächst 00
    raw = f"DE{check:02d}{bban}"
    return " ".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def kontoumsaetze(path: Path) -> None:
    """Kontoumsätze, wie Banken sie als CSV exportieren (Semikolon, Windows-1252)."""
    rows = [
        "Auftragskonto;Buchungstag;Beguenstigter/Zahlungspflichtiger;IBAN;Verwendungszweck;Betrag;Waehrung",
        f"{IBAN};30.12.2025;Mustermann & Söhne GmbH;{_iban('54321000', '7700112')};Lohn/Gehalt 12/2025;3.215,40;EUR",
        f"{IBAN};02.01.2026;Stadtwerke Musterstadt;{_iban('12030000', '202051')};Abschlag Strom Kd.-Nr. 98765;-89,00;EUR",
        f"{IBAN};05.01.2026;Max Mustermann;{_iban('10010010', '4433221')};Miete Garage Januar;-60,00;EUR",
        f"{IBAN};09.01.2026;Fachbuchhandlung Beispiel;{_iban('20050550', '1234567')};Steuerrecht Fachbuch;-49,90;EUR",
    ]
    path.write_bytes("\r\n".join(rows).encode("cp1252"))


def write_terms() -> None:
    TERMS.write_text(
        "# begriff;kategorie;art – alle Daten erfunden\n"
        "Erika Mustermann;NAME\nErika;NAME\nMustermann;NAME\n"
        "Musterstraße 12;ADRESSE\n12345 Musterstadt;ADRESSE\n"
        "14.03.1985;GEBURTSDATUM\nPN-0815-4711;PERSONALNUMMER\n"
        f"{IBAN};IBAN\n"
        "Mustermann & Söhne GmbH;;ausnahme\n",
        encoding="utf-8",
    )


def _render(path: Path, height: int) -> Image.Image:
    if path.suffix == ".pdf":
        pix = pymupdf.open(path)[0].get_pixmap(dpi=110)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    else:
        img = Image.open(path).convert("RGB")
        img = img.resize((round(img.width * 0.55), round(img.height * 0.55)), Image.LANCZOS)
    return img.crop((0, 0, img.width, min(height, img.height)))


def comparison(before: Path, after: Path, target: Path, height: int) -> None:
    a, b = _render(before, height), _render(after, height)
    pad, head = 28, 64
    out = Image.new("RGB", (a.width + b.width + 3 * pad, max(a.height, b.height) + head + pad), (246, 244, 238))
    d = ImageDraw.Draw(out)
    try:
        label = ImageFont.truetype("/System/Library/Fonts/Avenir Next.ttc", 30, index=0)
    except OSError:
        label = ImageFont.load_default(size=30)
    for i, (img, text) in enumerate(((a, "Vorher"), (b, "Nachher"))):
        x = pad + i * (a.width + pad)
        d.text((x, 16), text, font=label, fill=(20, 20, 22))
        out.paste(img, (x, head))
        d.rectangle([x - 1, head - 1, x + img.width, head + img.height], outline=(200, 198, 190))
    out.save(target, optimize=True)


def main() -> None:
    before, after = HERE / "vorher", HERE / "nachher"
    for folder in (before, after):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    lohn = before / "Lohnsteuerbescheinigung_Erika_Mustermann_2025.pdf"
    scan = before / "Steuerbescheid_Scan.png"
    lohnsteuerbescheinigung(lohn)
    steuerbescheid_scan(scan)
    kontoumsaetze(before / "Umsaetze_Girokonto_2025.csv")
    write_terms()

    with tempfile.TemporaryDirectory() as tmp:
        db = TermDB(Path(tmp) / "beispiel.db")
        db.import_csv(TERMS)
        base = Path(tmp) / "ablage"
        shutil.copytree(before, base / "inbox")
        result = run_inbox(base, build_matcher(db), namer=db.placeholder)
        for report in result.done:
            counts = ", ".join(f"{n}× {c}" for c, n in sorted(report.counts().items()))
            print(f"✓ {report.path}: {counts}")
        for rel, reason in result.failed:
            raise SystemExit(f"✗ {rel}: {reason}")
        for f in (base / "output").iterdir():
            shutil.copy(f, after / f.name)
        (after / "KI-Paket.md").write_text(
            f"# KI-Paket – {len(result.done)} Dokument(e)\n\n{bundle_text(result.done)}", encoding="utf-8")

    ASSETS.mkdir(exist_ok=True)
    comparison(lohn, after / "Lohnsteuerbescheinigung_[NAME_1]_2025.pdf",
               ASSETS / "vorher-nachher-pdf.png", height=560)
    comparison(scan, after / "Steuerbescheid_Scan.png", ASSETS / "vorher-nachher-scan.png", height=520)
    print("Fertig:", after)


if __name__ == "__main__":
    main()
