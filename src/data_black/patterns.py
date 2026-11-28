"""Eingebaute Erkennungsmuster für typische personenbezogene Daten.

Wo möglich wird eine Prüfziffer validiert, damit Beträge, Datumsangaben
und andere Zahlen in Steuerunterlagen nicht fälschlich geschwärzt werden.
In Scans (OCR) reicht eine falsch gelesene Ziffer, damit die Prüfziffer nicht
mehr stimmt – dort gilt für IBAN und Steuer-ID deshalb die Form als Treffer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterator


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

    def finditer(self, text: str, ocr: bool = False) -> Iterator[tuple[int, int]]:
        rx = self.ocr_regex if ocr and self.ocr_regex else self.regex
        check = self.ocr_validate if ocr and self.ocr_validate else self.validate
        for m in rx.finditer(text):
            length = len(m.group()) if check is None else check(m.group())
            if length:
                yield m.start(), m.start() + length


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
        "kreditkarte", "KREDITKARTE", "Kreditkartennummern (Luhn-Prüfung)",
        re.compile(r"(?<![\d,.])(?:\d[ -]?){12,18}\d(?![\d]|,\d)"),
        _accept_if(lambda s: 13 <= len(_digits(s)) <= 19 and _luhn_ok(s)),
    ),
]

PATTERNS_BY_NAME = {p.name: p for p in PATTERNS}
