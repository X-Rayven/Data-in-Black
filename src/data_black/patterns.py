"""Eingebaute Erkennungsmuster für typische personenbezogene Daten.

Wo möglich wird eine Prüfziffer validiert, damit Beträge, Datumsangaben
und andere Zahlen in Steuerunterlagen nicht fälschlich geschwärzt werden.
In Scans (OCR) reicht eine falsch gelesene Ziffer, damit die Prüfziffer nicht
mehr stimmt – dort gilt für IBAN und Steuer-ID deshalb die Form als Treffer.

Kontext-Muster erkennen Werte an ihrer Beschriftung ("Kundennummer: 4711-0815",
"geb. am 14.03.1985") – auch wenn der Wert nicht in der Datenbank steht.
Geschwärzt wird nur der Wert, die Beschriftung bleibt für die KI lesbar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterator

from .ner import NamePattern
from .signature import SignaturePattern


@dataclass(frozen=True)
class Pattern:
    name: str
    category: str
    description: str
    regex: re.Pattern
    # Liefert die tatsächlich gültige Länge des Treffers (0 = verwerfen).
    validate: Callable[[str], int] | None = None
    # Großzügigere Variante für OCR-Text: Muster (Obermenge von regex) und Prüfung.
    ocr_regex: re.Pattern | None = None
    ocr_validate: Callable[[str], int] | None = None
    # Nur diese Gruppe des Treffers schwärzen (Kontext-Muster: der Wert, nicht die Beschriftung).
    group: str | None = None

    def finditer(self, text: str, ocr: bool = False) -> Iterator[tuple[int, int]]:
        rx = self.ocr_regex if ocr and self.ocr_regex else self.regex
        check = self.ocr_validate if ocr and self.ocr_validate else self.validate
        for m in rx.finditer(text):
            start, end = m.span(self.group) if self.group else m.span()
            if start < 0:
                continue
            length = end - start if check is None else check(text[start:end])
            if length:
                yield start, start + length


def _digits(s: str) -> list[int]:
    return [int(c) for c in s if c.isdigit()]


def _iban_ok(raw: str) -> bool:
    iban = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    if not 15 <= len(iban) <= 34:
        return False
    rearranged = iban[4:] + iban[:4]
    return int("".join(str(int(c, 36)) for c in rearranged)) % 97 == 1


def _validate_iban(match: str) -> int:
    # Der Regex kann ein Folgewort mitnehmen – von hinten kürzen bis die Prüfsumme passt.
    candidate = match
    while len(re.sub(r"[^A-Za-z0-9]", "", candidate)) >= 15:
        if _iban_ok(candidate):
            return len(candidate.rstrip())
        candidate = candidate[:-1]
    return 0


_IBAN_LIKE = re.compile(r"[A-Za-z]{2}\d{2}(?:[ \-]?[A-Za-z0-9]){11,30}")


def iban_problem(value: str) -> str | None:
    """Für Begriffe, die wie eine IBAN aussehen: Tippfehler erkennen (sonst None).

    Eine falsch eingetragene eigene IBAN wäre gefährlich – gesucht würde eine IBAN,
    die so nirgends steht, und die echte bliebe ungeschwärzt.
    """
    if not _IBAN_LIKE.fullmatch(value.strip()):
        return None
    compact = re.sub(r"[^A-Za-z0-9]", "", value).upper()
    if compact.startswith("DE") and len(compact) != 22:
        return f"Deutsche IBANs haben 22 Zeichen, hier sind es {len(compact)} – Tippfehler?"
    if not _iban_ok(compact):
        return "Die IBAN-Prüfsumme stimmt nicht – bitte auf Tippfehler prüfen."
    return None


def _validate_iban_ocr(match: str) -> int:
    if valid := _validate_iban(match):
        return valid
    chars = re.sub(r"[^A-Za-z0-9]", "", match)
    return len(match) if 15 <= len(chars) <= 34 and len(_digits(chars)) >= 10 else 0


# Ziffer oder ein Zeichen, das OCR typischerweise statt einer Ziffer liest.
_D = r"[\dOoIlSB]"


def steuer_id_ok(raw: str) -> bool:
    """Prüfziffer der steuerlichen Identifikationsnummer (ISO 7064, MOD 11,10)."""
    d = _digits(raw)
    if len(d) != 11 or d[0] == 0:
        return False
    product = 10
    for digit in d[:10]:
        total = (digit + product) % 10 or 10
        product = (total * 2) % 11
    check = (11 - product) % 10
    return check == d[10]


def _luhn_ok(raw: str) -> bool:
    d = _digits(raw)
    total = 0
    for i, digit in enumerate(reversed(d)):
        if i % 2:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _accept_if(pred: Callable[[str], bool]) -> Callable[[str], int]:
    return lambda s: len(s) if pred(s) else 0


# --------------------------------------------------------------------------- Kontext-Muster

# Wert hinter einer Beschriftung: Blöcke aus Buchstaben/Ziffern/-/./, jeder Block mit Ziffer,
# damit kein folgendes Wort ("vom", "gültig") mitgeschwärzt wird.
_ID_VALUE = (r"(?:[A-Z]{1,4} (?=[A-Z0-9\-/.]*\d))?"   # Präfix wie "AB 123456"
             r"(?=[A-Z0-9\-/.]*\d)[A-Z0-9][A-Z0-9\-/.]*"
             r"(?:[ ](?=[A-Z0-9\-/.]*\d)[A-Z0-9][A-Z0-9\-/.]*){0,3}")
_DATE_VALUE = (r"\d{1,2}\s?\.\s?\d{1,2}\s?\.\s?(?:\d{4}|\d{2})(?!\d)"
               r"|\d{1,2}\.?\s*(?:jan|feb|m(?:ä|ae|a)r|apr|mai|jun|jul|aug|sep|okt|nov|dez)[a-zä]*\.?\s+\d{4}")
# Ein bis vier Namenswörter auf derselben Zeile ("Erika Mustermann", "Mustermann, Erika").
_NAME_VALUE = (r"[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)*"
               r"(?:,?[ ](?:(?:von|van|de|zu|der|den)[ ])*[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)*){0,3}")
_PLATE_VALUE = r"[A-ZÄÖÜ]{1,3}[ -][A-Z]{1,2}[ -]?\d{1,4}[EH]?(?!\w)"
_NR = r"[\s-]?(?:nummer|nr\.?)"


def id_card_ok(raw: str) -> bool:
    """Prüfziffer von Personalausweis/Reisepass (ICAO 9303: Gewichte 7, 3, 1; A=10 … Z=35)."""
    code = raw.strip().upper()
    if len(code) != 10 or not code[9].isdigit():
        return False
    total = sum((int(c) if c.isdigit() else ord(c) - 55) * (7, 3, 1)[i % 3] for i, c in enumerate(code[:9]))
    return total % 10 == int(code[9])


def _id_card(value: str) -> int:
    # 10 Zeichen (mit Prüfziffer, z. B. aus der maschinenlesbaren Zone): Prüfziffer muss stimmen.
    # 9 Zeichen: so steht die Nummer vorn auf dem Ausweis – dann reicht die Beschriftung.
    if len(value) == 10:
        return 10 if id_card_ok(value) else 0
    return len(value) if len(value) == 9 else 0


def _id_value(value: str) -> int:
    """Satzzeichen am Ende weglassen, mindestens 3 Ziffern verlangen ("Nr. 1" ist keine Kennung)."""
    trimmed = value.rstrip(".-/ ")
    return len(trimmed) if len(_digits(trimmed)) >= 3 else 0


def _labelled(name: str, category: str, description: str, label: str, value: str = _ID_VALUE,
              validate: Callable[[str], int] | None = _id_value) -> Pattern:
    rx = re.compile(rf"(?<!\w)(?:{label})\s*(?:[:#]\s*)?(?P<wert>{value})", re.IGNORECASE)
    return Pattern(name, category, description, rx, validate, group="wert")


PATTERNS: list[Pattern] = [
    Pattern(
        "iban", "IBAN", "IBAN (mit Prüfsumme)",
        re.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,3})?(?![A-Z0-9])"),
        _validate_iban,
        # OCR: "DES9 3704 ..." oder "DEEP 1704 ..." – Länder-/Prüfziffern oft verlesen.
        # Jeder Block braucht eine Ziffer, sonst wird ein folgendes Wort ("ID") mitgenommen.
        re.compile(r"(?<![A-Za-z0-9])(?!I?BAN)[A-Z]{2}[A-Z0-9]{1,2}"
                   r"(?:[ .]?(?=[A-Z0-9%]{0,3}\d)[A-Z0-9%]{2,4}){3,8}(?![A-Za-z0-9])"),
        _validate_iban_ocr,
    ),
    Pattern(
        "email", "EMAIL", "E-Mail-Adressen",
        re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}"),
    ),
    Pattern(
        "steuer_id", "STEUER_ID", "Steuerliche Identifikationsnummer (11 Ziffern, Prüfziffer)",
        re.compile(r"(?<![\d,.])[1-9]\d\s?\d{3}\s?\d{3}\s?\d{3}(?![\d]|,\d)"),
        _accept_if(steuer_id_ok),
        re.compile(rf"(?<![\w,.])[1-9Il]{_D}\s?{_D}{{3}}\s?{_D}{{3}}\s?{_D}{{3}}(?!\w|,\d)"),
        _accept_if(lambda s: len(_digits(s)) >= 8),
    ),
    Pattern(
        "steuernummer", "STEUERNUMMER", "Steuernummer im Format 12/345/67890 oder 123/456/78901",
        re.compile(r"(?<![\d/])\d{2,3}/\d{3,4}/\d{4,5}(?![\d/])"),
    ),
    Pattern(
        "svnr", "SV_NUMMER", "Sozialversicherungs-/Rentenversicherungsnummer",
        re.compile(r"(?<![\dA-Z])\d{2}\s?[0-3]\d[01]\d\d{2}\s?[A-Z]\s?\d{3}(?!\d)"),
    ),
    Pattern(
        "telefon", "TELEFON", "Telefonnummern (+49 …, 0049 …, 0…)",
        re.compile(
            r"(?<![\w,.])(?<!\d\s)(?:(?:\+|00)\d{2}[\s\-/]?(?:\(0\)[\s\-/]?)?|0)"
            r"\d{2,5}(?:[\s\-/]?\d{2,}){1,3}(?![\d,.]\d)"
        ),
        _accept_if(lambda s: 7 <= len(_digits(s)) <= 15),
    ),
    Pattern(
        "strasse", "ADRESSE", "Straße mit Hausnummer (…straße, …str., …weg, …allee, …platz, … 12a, … 5-7)",
        re.compile(r"(?<!\w)[A-ZÄÖÜ][a-zäöüß]*(?:-[A-ZÄÖÜ]?[a-zäöüß]+)*"
                   r"-?(?i:straße|strasse|str\.|weg|allee|platz|ring|gasse|damm|ufer|chaussee|steig|stieg|pfad)"
                   # "Musterstr.5", Hausnummern "12a", "12 a", "5-7", "5/7"
                   r"(?:(?<=\.)[ ]*|[ ]+)\d{1,4}(?:[ ]?[a-zA-Z])?(?:[ ]?[-–/][ ]?\d{1,4}(?:[ ]?[a-zA-Z])?)?(?!\w)"),
    ),
    Pattern(
        "kreditkarte", "KREDITKARTE", "Kreditkartennummern (Luhn-Prüfung)",
        re.compile(r"(?<![\d,.])(?:\d[ -]?){12,18}\d(?![\d]|,\d)"),
        _accept_if(lambda s: 13 <= len(_digits(s)) <= 19 and _luhn_ok(s)),
    ),
]

def _labelled_name() -> Pattern:
    # Nur mit Doppelpunkt – "Name des Arbeitgebers" ist keine Beschriftung eines Werts.
    # Beschriftung case-sensitiv, damit "name:" in Fließtext nicht greift.
    label = (r"(?:Vor|Nach|Familien|Geburts)?[Nn]ame|Kontoinhaber(?:in)?|Steuerpflichtige[r]?|"
             r"Ehegatte|Ehefrau|Ehemann|Arbeitnehmer(?:in)?|Versicherte[r]?|Antragsteller(?:in)?|"
             r"Mieter(?:in)?|Vermieter(?:in)?|Patient(?:in)?")
    title = r"(?:(?:Dr|Prof|Dipl)\.(?:-\w+\.)?[ \t]*)*"  # Titel bleiben stehen, nur der Name wird geschwärzt
    rx = re.compile(rf"(?<!\w)(?:{label})[ \t]*:[ \t]*{title}(?P<wert>{_NAME_VALUE})")
    return Pattern("name_kontext", "NAME",
                   "Namen hinter „Name:“, „Vorname:“, „Arbeitnehmer:“, „Kontoinhaber:“ …", rx, group="wert")


CONTEXT_PATTERNS: list[Pattern] = [
    _labelled_name(),
    _labelled("geburtsdatum", "GEBURTSDATUM", "Datum hinter „geb.“, „geboren am“, „Geburtsdatum“",
              r"geb(?:oren)?\.?(?:\s*am)?|geburts(?:datum|tag)|geb\.-?\s?datum",
              _DATE_VALUE, None),
    _labelled("kundennummer", "KUNDENNUMMER", "Wert hinter „Kundennummer“, „Kunden-Nr.“, „Kd.-Nr.“",
              rf"kunden{_NR}|kd\.?[\s-]?nr\.?"),
    _labelled("vertragsnummer", "VERTRAGSNUMMER",
              "Wert hinter „Vertragsnummer“, „Versicherungsscheinnummer“, „Policen-Nr.“",
              rf"(?:vertrags|versicherungsschein|policen|police){_NR}"),
    _labelled("personalnummer", "PERSONALNUMMER", "Wert hinter „Personalnummer“, „Pers.-Nr.“",
              rf"personal{_NR}|pers\.?[\s-]?nr\.?"),
    _labelled("versichertennummer", "VERSICHERTENNUMMER",
              "Wert hinter „Versichertennummer“, „Mitgliedsnummer“, „KVNR“",
              rf"(?:kranken)?versicherten{_NR}|mitglieds{_NR}|kvnr\.?"),
    _labelled("kontonummer", "KONTONUMMER", "Wert hinter „Kontonummer“, „Depotnummer“, „Kto.-Nr.“",
              rf"(?:konto|depot){_NR}|kto\.?[\s-]?nr\.?"),
    _labelled("mandatsreferenz", "MANDATSREFERENZ", "Wert hinter „Mandatsreferenz“ (SEPA-Lastschrift)",
              r"mandats[\s-]?referenz(?:nummer)?"),
    # Ausweise verwenden keine leicht verwechselbaren Buchstaben (B, D, I, O, Q, S, U, …).
    _labelled("ausweisnummer", "AUSWEISNUMMER",
              "Personalausweis-/Reisepassnummer hinter „Ausweisnummer“, „Reisepass“, „Pass-Nr.“ (Prüfziffer)",
              rf"(?:personal)?ausweis(?:{_NR})?|reisepass(?:{_NR})?|pass{_NR}|dokumentennummer",
              r"[CFGHJKLMNPRTVWXYZ][CFGHJKLMNPRTVWXYZ0-9]{8}\d?(?![A-Z0-9])", _id_card),
    _labelled("kennzeichen", "KENNZEICHEN", "Kfz-Kennzeichen hinter „Kennzeichen“, „amtl. Kennzeichen“",
              r"(?:amtl\.?\s*|kfz[\s-]?)?kennzeichen", _PLATE_VALUE, None),
]

# Namenserkennung per Sprachmodell – lädt spaCy erst beim ersten Gebrauch, ohne Modell inaktiv.
PATTERNS = PATTERNS + CONTEXT_PATTERNS + [NamePattern(), SignaturePattern()]
PATTERNS_BY_NAME = {p.name: p for p in PATTERNS}
