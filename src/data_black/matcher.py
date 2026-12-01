"""Sucht Begriffe aus der Datenbank und eingebaute Muster in einem Text.

Zwei Modi:
  exakt – für digitale PDFs: Text steht exakt in der Datei.
  OCR   – für Scans/Fotos: typische OCR-Verwechslungen (rn statt m, l statt I, ...)
          und zusätzlich 1–2 falsche Zeichen pro Wort werden toleriert.
Umlaut-Schreibweisen (ü/ue/u, ß/ss) werden in beiden Modi gleich behandelt, ebenso
Umlaute in zerlegter Form (NFD: "u" + Trema), wie macOS sie in Dateinamen speichert.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from typing import Callable, Iterable, Iterator

import regex

from .db import Term, TermDB
from .patterns import PATTERNS, PATTERNS_BY_NAME, Pattern

# Trennzeichen, die in Zahlenfolgen beliebig vorkommen dürfen (IBAN in 4er-Blöcken, 12/345/678 ...).
_NUMBER_SEP = r"[\s\-./:]{0,2}"
_SEPARATORS = re.compile(r"[\s\-./:]")

# Typische OCR-Verwechslungen in eingescannten Zahlenfolgen (gelten immer).
_DIGIT_LOOKALIKES = {"0": "0Oo", "1": "1lI|", "5": "5S", "8": "8B"}

# Umlaute und ß in allen gängigen Ersatzschreibweisen.
_UMLAUTS = {"ä": ["ä", "ae", "a"], "ö": ["ö", "oe", "o"], "ü": ["ü", "ue", "u"], "ß": ["ß", "ss"]}
_UMLAUT_PAIRS = {"ae": "ä", "oe": "ö", "ue": "ü", "ss": "ß"}

# Buchstaben, die OCR typischerweise verwechselt – nur im OCR-Modus.
_LETTER_LOOKALIKES = {
    "m": ["m", "rn", "nn", "rr"],
    "w": ["w", "vv"],
    "l": ["l", "I", "1", "|"],
    "i": ["i", "l", "1", "!"],
    "o": ["o", "0"],
    "ß": ["ß", "ss", "B"],
}


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    category: str
    source: str  # "begriff:<id>" oder "muster:<name>"
    # Gleicher Schlüssel → gleicher Platzhalter im KI-Text.
    key: str = ""
    # Wert für die Rückübersetzung: der Begriff aus der Datenbank, nicht die
    # (evtl. verlesene) Schreibweise im Dokument. Leer = gefundener Text.
    canonical: str = ""

    def text(self, full: str) -> str:
        return full[self.start:self.end]

    def value(self, full: str) -> str:
        return self.canonical or " ".join(self.text(full).split())


def allowed_errors(token: str) -> int:
    """Wie viele falsche Zeichen im OCR-Modus toleriert werden."""
    n = sum(c.isalnum() for c in token)
    if n <= 4:  # kurze Wörter: sonst trifft "Kurt" auch "Kurs"
        return 0
    return 1 if n <= 8 else 2


def _alternatives(options: list[str]) -> str:
    options = sorted(set(options), key=len, reverse=True)
    if all(len(o) == 1 for o in options):
        return "[" + "".join(regex.escape(o) for o in options) + "]"
    return "(?:" + "|".join(regex.escape(o) for o in options) + ")"


# "Musterstraße", "Musterstrasse" und "Musterstr." – Behörden kürzen ständig ab.
_STREET_SUFFIX = re.compile(r"(?:stra(?:ß|ss)e|str\.)$", re.IGNORECASE)
_STREET_PATTERN = r"(?:stra(?:ß|ss)e|str\.?)"
# Nach jedem Buchstaben dürfen kombinierende Zeichen folgen (NFD: "u" + "\u0308" statt "ü").
_MARKS = r"\p{M}*"


# Bindestrich im Doppelnamen ("Becker-Wolff") – am Zeilenende darf danach ein Umbruch folgen.
_HYPHENS = "-\u2010\u2011\u2013"
_HYPHEN = r"[\-\u2010\u2011\u2013]\s*"


def _chars_pattern(token: str, ocr: bool) -> str:
    parts, i = [], 0
    low = token.lower()
    while i < len(token):
        pair = low[i:i + 2]
        char = low[i]
        if char in _HYPHENS:
            parts.append(_HYPHEN)
            i += 1
            continue
        if pair in _UMLAUT_PAIRS:
            options = list(_UMLAUTS[_UMLAUT_PAIRS[pair]])  # "ue" → ü, ue, u
            i += 2
        elif char in _UMLAUTS:
            options = list(_UMLAUTS[char])
            i += 1
        else:
            options = [token[i]]
            # "é" auch als "e" + Akzent (NFD) bzw. ohne Akzent
            base = unicodedata.normalize("NFD", token[i])[0]
            if base != token[i]:
                options.append(base)
            i += 1
        if ocr:
            for o in list(options):
                options.extend(_LETTER_LOOKALIKES.get(o.lower(), ()))
        parts.append((_alternatives(options) if len(options) > 1 else regex.escape(options[0])) + _MARKS)
    return "".join(parts)


def _token_pattern(token: str, ocr: bool) -> str:
    street = _STREET_SUFFIX.search(token)
    if street and street.start() > 0:
        body = _chars_pattern(token[:street.start()], ocr) + _STREET_PATTERN
    else:
        body = _chars_pattern(token, ocr)
    errors = allowed_errors(token) if ocr else 0
    return f"(?:{body}){{e<={errors}}}" if errors else body


_DATE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})$")
_MONTHS = ["jan(?:uar)?", "feb(?:ruar)?", r"m(?:ä|ae|a)\p{M}*r(?:z)?", "apr(?:il)?", "mai", "jun(?:i)?",
           "jul(?:i)?", "aug(?:ust)?", "sep(?:t(?:ember)?)?", "okt(?:ober)?", "nov(?:ember)?",
           "dez(?:ember)?"]


def _date_pattern(value: str) -> str | None:
    """'01.02.1985' → findet auch 1.2.1985, 01.02.85, 1. Februar 1985, 01/02/1985, 1985-02-01."""
    m = _DATE.match(value.strip())
    if not m:
        return None
    day, month, year = int(m.group(1)), int(m.group(2)), m.group(3)
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return None
    d, mo = f"0?{day}", f"0?{month}"
    y = f"(?:{year[:2]})?{year[2:]}" if len(year) == 4 else f"(?:\\d\\d)?{year}"
    sep = r"\s*[./-]\s*"
    numeric = f"{d}{sep}{mo}{sep}{y}"
    written = f"{d}\\.?\\s*{_MONTHS[month - 1]}\\.?\\s+{y}"
    iso = f"{year}-{mo}-{d}" if len(year) == 4 else None
    alternatives = [numeric, written] + ([iso] if iso else [])
    return "(?:" + "|".join(alternatives) + ")"


def nfc(value: str) -> str:
    """Einheitliche Schreibweise: "ü" als ein Zeichen, nicht "u" + Trema."""
    return unicodedata.normalize("NFC", value)


# Deutsche Telefonnummer in beliebiger Schreibweise: "+49 171 …", "0049 171 …", "+49 (0)171 …", "0171 …".
_PHONE = re.compile(r"^(?:\+49|0049|0(?!0))0?([1-9]\d{5,13})$")  # auf Ziffern ohne Klammern
_PHONE_PREFIX = r"(?:(?:\+|00)\s?49[\s\-./:]{0,2}(?:\(0\))?|\(?0)"
_PHONE_SEP = r"[\s\-./:()]{0,3}"  # auch "(0171) 1234567"
# Genitiv hinter Namen: "Mustermanns Antrag", "Erikas Konto", "Hans' Wohnung".
_GENITIVE = r"(?:s|['’´`]s?)?"


def _number_body(chars: str, sep: str = _NUMBER_SEP) -> str:
    return sep.join(
        f"[{regex.escape(_DIGIT_LOOKALIKES[c])}]" if c in _DIGIT_LOOKALIKES else regex.escape(c)
        for c in chars
    )


def compile_term(term: Term, ocr: bool = False) -> regex.Pattern:
    flags = regex.IGNORECASE | regex.ENHANCEMATCH
    if term.kind == "regex":
        return regex.compile(term.value, regex.IGNORECASE)
    value = nfc(term.value)
    if term.kind == "number" and (date := _date_pattern(value)):
        body = f"(?:{date}){{e<=1}}" if ocr else date
        return regex.compile(rf"(?<![0-9A-Za-z]){body}(?![0-9])", flags)
    chars = _SEPARATORS.sub("", value)
    phone = _PHONE.match(chars.replace("(", "").replace(")", ""))
    # Früher als Text gespeicherte Telefonnummern ("+49 171 …") ebenfalls als Zahlenfolge suchen.
    if term.kind == "number" or phone:
        digits = sum(c.isdigit() for c in chars)
        if phone:
            # Wer "+49 171 …" einträgt, meint auch "0171 …" – und umgekehrt.
            body = _PHONE_PREFIX + _PHONE_SEP + _number_body(phone.group(1), _PHONE_SEP)
        else:
            body = _number_body(chars)
        if ocr and digits >= 8:
            body = f"(?:{body}){{e<={1 if digits < 16 else 2}}}"
        return regex.compile(rf"(?<![0-9A-Za-z]){body}(?![0-9A-Za-z])", flags)
    # Text: Wortgrenzen, beliebiger Leerraum (auch Zeilenumbruch) zwischen den Wörtern.
    body = r"\s+".join(_token_pattern(tok, ocr) for tok in value.split())
    if value[-1].isalpha():
        body += _GENITIVE
    return regex.compile(rf"(?<!\w){body}(?!\w)", flags)


def build_matcher(db: TermDB, patterns: str = "alle") -> Matcher:
    """Matcher aus Datenbank-Begriffen, Ausnahmen und eingebauten Mustern.

    ``patterns``: "alle", "keine" oder eine Liste wie "iban,email,steuer_id".
    """
    if patterns == "alle":
        selected = PATTERNS
    elif patterns == "keine":
        selected = []
    else:
        names = [n.strip() for n in patterns.split(",") if n.strip()]
        unknown = [n for n in names if n not in PATTERNS_BY_NAME]
        if unknown:
            raise ValueError(f"Unbekannte Muster: {', '.join(unknown)} (siehe: data-black patterns)")
        selected = [PATTERNS_BY_NAME[n] for n in names]
    terms = db.all()
    if not terms and not selected:
        raise ValueError("Keine Begriffe und keine Muster aktiv – es gäbe nichts zu schwärzen.")
    return Matcher(terms, selected, [e.value for e in db.exceptions()])


def name_suggestions(texts: list[str], matcher: Matcher) -> list[str]:
    """Mögliche Namen laut Sprachmodell, die (noch) nicht geschwärzt würden – zum Prüfen."""
    from . import ner

    found: list[str] = []
    for text in texts:
        for name in ner.suggestions(text):
            if name not in found and not matcher.find(name):
                found.append(name)
    return found


class Matcher:
    def __init__(self, terms: Iterable[Term], patterns: Iterable[Pattern] = (),
                 exceptions: Iterable[str] = ()):
        self.terms = list(terms)
        self.patterns = list(patterns)
        self.exceptions = [regex.compile(_exception_pattern(e), regex.IGNORECASE)
                           for e in exceptions if e.strip()]
        self._compiled: dict[bool, list[tuple[Term, regex.Pattern]]] = {}

    @property
    def signatures(self) -> bool:
        """Unterschriften schwärzen? (Muster "unterschrift" – wirkt auf das Bild, nicht auf den Text)"""
        return any(p.name == "unterschrift" for p in self.patterns)

    def _rules(self, ocr: bool) -> list[tuple[Term, regex.Pattern]]:
        if ocr not in self._compiled:
            self._compiled[ocr] = [(t, compile_term(t, ocr)) for t in self.terms]
        return self._compiled[ocr]

    def find(self, text: str, ocr: bool = False) -> list[Match]:
        found = self._find(text, ocr)
        # Kästchen-Formulare, gesperrte Schrift, Silbentrennung: zusätzlich in abgewandelten
        # Fassungen suchen – Begriffe und Muster – und die Treffer aufs Original zurückrechnen.
        for view, origin in _views(text):
            found += [replace(m, start=origin[m.start], end=origin[m.end - 1] + 1)
                      for m in self._find(view, ocr)]
        return merge(found)

    def _find(self, text: str, ocr: bool) -> list[Match]:
        found: list[Match] = []
        for term, rx in self._rules(ocr):
            for m in rx.finditer(text, overlapped=False):
                if m.end() > m.start():
                    if term.kind == "regex":
                        key, canonical = _normalize(m.group()), ""
                    else:
                        key, canonical = f"begriff:{term.id}", term.value
                    found.append(Match(m.start(), m.end(), term.category, f"begriff:{term.id}",
                                       key, canonical))
        for pattern in self.patterns:
            for start, end in pattern.finditer(text, ocr=ocr):
                found.append(Match(start, end, pattern.category, f"muster:{pattern.name}",
                                   _normalize(text[start:end])))
        return self._drop_exceptions(text, found)

    def _drop_exceptions(self, text: str, matches: list[Match]) -> list[Match]:
        """Treffer, die vollständig in einer Ausnahme liegen, nicht schwärzen."""
        if not self.exceptions:
            return matches
        spans = [(m.start(), m.end()) for rx in self.exceptions for m in rx.finditer(text)]
        return [m for m in matches if not any(s <= m.start and m.end <= e for s, e in spans)]


# Mindestens vier einzelne Zeichen mit je genau einem Leerzeichen dazwischen.
_SPACED_RUN = regex.compile(r"(?<!\S)\S(?: \S){3,}(?!\S)")
# Silbentrennung am Zeilenende ("Muster-⏎mann": danach klein weiter) und weiche Trennzeichen
# (U+00AD), die manche PDFs mitten im Wort enthalten.
_SYLLABLE_BREAK = regex.compile(r"(?<=\p{L})(?:[\-\u00ad\u2010][ \t]*\n\s*(?=\p{Ll})|\u00ad)")
# So viel Umgebung einer Trennstelle wird mitdurchsucht (mehrteilige Begriffe davor und danach).
_BREAK_CONTEXT = 60


def _views(text: str) -> Iterator[tuple[str, list[int]]]:
    """Abgewandelte Fassungen des Textes – jeweils mit der Position jedes Zeichens im Original.

    - Kästchen-Formulare und gesperrte Schrift ("M U S T E R M A N N"): ohne die Leerzeichen.
    - Silbentrennung ("Muster-⏎mann"): nur die Umgebung der Trennstellen, ohne die Trennung.
    """
    gaps = {m.start() + i for m in _SPACED_RUN.finditer(text) for i in range(1, m.end() - m.start(), 2)}
    if gaps:
        origin = [i for i in range(len(text)) if i not in gaps]
        yield "".join(text[i] for i in origin), origin
    breaks = [range(*m.span()) for m in _SYLLABLE_BREAK.finditer(text)]
    regions: list[list[int]] = []
    for b in breaks:
        start, end = _word_start(text, b.start - _BREAK_CONTEXT), _word_end(text, b.stop + _BREAK_CONTEXT)
        if regions and start <= regions[-1][1]:
            regions[-1][1] = end
        else:
            regions.append([start, end])
    dropped = {i for b in breaks for i in b}
    for start, end in regions:
        origin = [i for i in range(start, end) if i not in dropped]
        yield "".join(text[i] for i in origin), origin


def _word_start(text: str, pos: int) -> int:
    """Ausschnitte zerschneiden keine Wörter: bis zum Leerraum davor zurückgehen."""
    pos = max(pos, 0)
    while pos > 0 and not text[pos - 1].isspace():
        pos -= 1
    return pos


def _word_end(text: str, pos: int) -> int:
    pos = min(pos, len(text))
    while pos < len(text) and not text[pos].isspace():
        pos += 1
    return pos


def _exception_pattern(value: str) -> str:
    # Bewusst exakt (keine Umlaut-Varianten, keine OCR-Toleranz): Eine zu großzügige
    # Ausnahme würde echte Namen verschonen. Nur die NFD-Schreibweise wird toleriert.
    def char(c: str) -> str:
        decomposed = unicodedata.normalize("NFD", c)
        if decomposed == c:
            return regex.escape(c)
        return f"(?:{regex.escape(c)}|{regex.escape(decomposed)})"

    body = r"\s+".join("".join(char(c) for c in tok) for tok in nfc(value).split())
    return rf"(?<!\w){body}(?!\w)"


def _normalize(value: str) -> str:
    return re.sub(r"[\W_]", "", value).lower()


def merge(matches: list[Match]) -> list[Match]:
    """Überlappende Treffer zusammenfassen; Kategorie und Platzhalter bestimmt ein Treffer (siehe _leads)."""
    merged: list[tuple[Match, Match]] = []  # (zusammengefasster Treffer, bestimmender Treffer)
    for m in sorted(matches, key=lambda m: (m.start, -(m.end - m.start))):
        if merged and m.start < merged[-1][0].end:
            prev, lead = merged[-1]
            lead = m if _leads(m, lead) else lead
            merged[-1] = (Match(prev.start, max(prev.end, m.end), lead.category, lead.source, lead.key,
                                lead.canonical), lead)
        else:
            merged.append((m, m))
    return [m for m, _ in merged]


def _leads(a: Match, b: Match) -> bool:
    """Bestimmt ``a`` statt ``b`` den zusammengefassten Treffer?

    Ein Datenbank-Begriff gewinnt vor einem Muster, auch wenn das Muster mehr Text erfasst
    ("Herr Max Mustermann" um den Begriff "Mustermann") – so behält der Begriff seinen
    nummerierten Platzhalter und bleibt rückübersetzbar. Ausnahme: Der Begriff ist nur ein kleiner
    Teil eines Musters anderer Art – "info@mustermann-gmbh.example" bleibt [EMAIL], nicht [NAME_1].
    Sonst gewinnt der längere Treffer.
    """
    a_term, b_term = a.source.startswith("begriff:"), b.source.startswith("begriff:")
    if a_term != b_term:
        term, pattern = (a, b) if a_term else (b, a)
        term_wins = (term.category == pattern.category
                     or 2 * (term.end - term.start) >= pattern.end - pattern.start)
        return term_wins == a_term
    return a.end - a.start > b.end - b.start


# Liefert für (Kategorie, Schlüssel, Wert) einen Platzhalter, z. B. TermDB.placeholder.
Namer = Callable[[str, str, str], str]


def local_namer() -> Namer:
    """Nummerierung nur innerhalb eines Textes – ohne Datenbank (z. B. im Testfeld)."""
    ids: dict[tuple[str, str], str] = {}
    counters: dict[str, int] = {}

    def name(category: str, key: str, value: str) -> str:
        if (category, key) not in ids:
            counters[category] = counters.get(category, 0) + 1
            ids[(category, key)] = f"[{category}_{counters[category]}]"
        return ids[(category, key)]

    return name


def placeholder_for(match: Match, text: str, namer: Namer) -> str:
    # Muster-Treffer (Steuerberater, fremde IBAN, ...) stehen nicht in der Datenbank: geschwärzt,
    # aber ohne Nummer und ohne Eintrag in der Zuordnung – [NAME] statt [NAME_7]. Nummeriert und
    # rückübersetzbar ist nur, was in der Datenbank steht.
    if match.source.startswith("muster:"):
        return f"[{match.category}]"
    return namer(match.category, match.key or _normalize(match.text(text)), match.value(text))


def with_placeholders(text: str, matches: list[Match], namer: Namer | None = None) -> str:
    """Ersetzt Treffer durch Platzhalter wie [NAME_1] – gleicher Begriff, gleicher Platzhalter."""
    namer = namer or local_namer()
    out, pos = [], 0
    for m in matches:
        out.append(text[pos:m.start])
        out.append(placeholder_for(m, text, namer))
        pos = m.end
    out.append(text[pos:])
    return "".join(out)
