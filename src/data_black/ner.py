"""Namenserkennung per Sprachmodell (spaCy, Deutsch) – optional.

Findet Namen, die nicht in der Datenbank stehen. Das Modell irrt sich aber auch
("Bruttoarbeitslohn" als Person) – deshalb wird nur automatisch geschwärzt, was
eindeutig nach einem Namen aussieht:
  - zwei oder mehr Namenswörter ("Thomas Becker", "Sabine Becker-Wolff") oder
  - ein Namenswort direkt nach einer Anrede ("Herr Becker", "Frau Dr. Wolff").
Einzelne Wörter ohne Anrede ("Lena") gibt ``suggestions`` als Vorschlag zurück.

Ohne installiertes spaCy-Modell ist die Erkennung einfach nicht verfügbar.
"""

from __future__ import annotations

import re
import threading
from functools import lru_cache
from typing import Iterator

MODEL = "de_core_news_md"
CATEGORY = "NAME"

_NAME_WORD = re.compile(r"^[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)*$")
# Fachbegriffe, die das Modell gern für Personen hält ("Bruttoarbeitslohn", "Identifikationsnr").
_NOT_A_NAME = re.compile(
    r"(?:ung|lohn|steuer|nr|nummer|betrag|kosten|geld|bescheid|schaft|heit|keit|amt|stelle|"
    r"gesetz|zahl|datum|zuschlag|beitrag|anteil|pauschale|freibetrag|erklärung|abrechnung)$",
    re.IGNORECASE,
)
# Grußformeln sehen aus wie Vor- + Nachname ("Freundliche Grüße").
_GREETING_WORDS = {"freundliche", "freundlichen", "grüße", "grüßen", "gruß", "viele", "beste", "besten",
                   "liebe", "lieben", "herzliche", "herzlichen", "mit", "hochachtungsvoll"}
_SALUTATION = re.compile(r"(?:\b(?:Herrn?|Frau|Fr\.|Hr\.)\s+(?:(?:Dr|Prof)\.\s*)*|\b(?:Dr|Prof)\.\s*)$")
_lock = threading.Lock()


@lru_cache(maxsize=1)
def _nlp():
    try:
        import spacy

        return spacy.load(MODEL, disable=["parser", "lemmatizer", "morphologizer", "attribute_ruler"])
    except (ImportError, OSError):
        return None


def available() -> bool:
    return _nlp() is not None


def _persons(text: str) -> Iterator[tuple[int, int, str]]:
    """Personen laut Modell, auf die erste Zeile gekürzt und ohne Satzzeichen am Rand."""
    nlp = _nlp()
    if nlp is None or not text.strip():
        return
    with _lock:  # spaCy-Pipelines sind nicht garantiert threadsicher (Fenster + Hintergrund)
        doc = nlp(text)
    for ent in doc.ents:
        if ent.label_ != "PER":
            continue
        start, raw = ent.start_char, ent.text
        raw = raw.split("\n")[0]
        lead = len(raw) - len(raw.lstrip(" ,.;:()"))
        name = raw.strip(" ,.;:()")
        if name:
            yield start + lead, start + lead + len(name), name


def _verdict(text: str, start: int, name: str) -> str:
    """'sicher', 'vorschlag' oder 'nein'."""
    words = name.split()
    if not words or not all(_NAME_WORD.match(w) and not _NOT_A_NAME.search(w) for w in words):
        return "nein"
    if any(w.casefold() in _GREETING_WORDS for w in words):
        return "nein"
    if len(words) >= 2 or _SALUTATION.search(text[max(0, start - 30):start]):
        return "sicher"
    return "vorschlag"


class NamePattern:
    """Verhält sich wie ein eingebautes Muster (siehe patterns.Pattern)."""

    name = "namen_ki"
    category = CATEGORY
    description = "Namen per Sprachmodell (spaCy) – nur eindeutige: Vor- + Nachname oder nach Anrede"

    def finditer(self, text: str, ocr: bool = False) -> Iterator[tuple[int, int]]:
        for start, end, name in _persons(text):
            if _verdict(text, start, name) == "sicher":
                yield start, end


def suggestions(text: str) -> list[str]:
    """Mögliche Namen, die nicht automatisch geschwärzt werden (zum Übernehmen als Begriff)."""
    found: list[str] = []
    for start, _, name in _persons(text):
        if _verdict(text, start, name) == "vorschlag" and name not in found:
            found.append(name)
    return found
