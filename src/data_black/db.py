"""Lokale SQLite-Datenbank: Begriffe, Ausnahmen und Platzhalter-Zuordnung."""

from __future__ import annotations

import csv
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

KINDS = ("text", "number", "regex")
# In CSV-Dateien kennzeichnet diese "Art" eine Ausnahme statt eines Begriffs.
EXCEPTION_KIND = "ausnahme"

DEFAULT_DB = Path(os.environ.get("DATA_BLACK_DB", Path.home() / ".data_black" / "terms.db"))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS terms (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    value      TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('text', 'number', 'regex')),
    category   TEXT NOT NULL DEFAULT 'PRIVAT',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (value, kind)
);
CREATE TABLE IF NOT EXISTS exceptions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    value      TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
-- Fester Platzhalter je Begriff bzw. gefundenem Wert, über alle Dokumente hinweg.
CREATE TABLE IF NOT EXISTS placeholders (
    category   TEXT NOT NULL,
    key        TEXT NOT NULL,
    number     INTEGER NOT NULL,
    value      TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (category, key),
    UNIQUE (category, number)
);
"""


@dataclass(frozen=True)
class Term:
    id: int
    value: str
    kind: str
    category: str


@dataclass(frozen=True)
class Exception_:
    id: int
    value: str


def guess_kind(value: str) -> str:
    """Zahlenfolgen (IBAN, Kundennummer, ...) bekommen tolerante Trennzeichen-Suche."""
    stripped = re.sub(r"[\s\-./:]", "", value)
    if stripped.isalnum() and sum(c.isdigit() for c in stripped) >= max(1, len(stripped) / 2):
        return "number"
    return "text"


def normalize_category(category: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "_", category.strip().upper()) or "PRIVAT"


class TermDB:
    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = Path(path).expanduser()
        if not self.path.parent.exists():
            # Nur der eigene Benutzer darf in den Ordner schauen.
            self.path.parent.mkdir(parents=True, mode=0o700)
        new = not self.path.exists()
        self.conn = sqlite3.connect(self.path)
        self.conn.executescript(_SCHEMA)
        if new:
            # Datenbank enthält genau die Daten, die geschützt werden sollen.
            os.chmod(self.path, 0o600)

    # ------------------------------------------------------------------ Begriffe

    def add(self, value: str, kind: str = "auto", category: str = "PRIVAT") -> Term | None:
        value, kind, category = self._clean(value, kind, category)
        with self.conn:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO terms (value, kind, category) VALUES (?, ?, ?)",
                (value, kind, category),
            )
        if cur.rowcount == 0:
            return None
        return Term(cur.lastrowid, value, kind, category)

    def update(self, term_id: int, value: str, kind: str = "auto", category: str = "PRIVAT") -> Term:
        value, kind, category = self._clean(value, kind, category)
        try:
            with self.conn:
                cur = self.conn.execute(
                    "UPDATE terms SET value = ?, kind = ?, category = ? WHERE id = ?",
                    (value, kind, category, term_id),
                )
        except sqlite3.IntegrityError:
            raise ValueError(f"„{value}“ ist schon als {kind} vorhanden") from None
        if cur.rowcount == 0:
            raise ValueError(f"Begriff {term_id} existiert nicht mehr")
        return Term(term_id, value, kind, category)

    def remove(self, term_id: int) -> bool:
        with self.conn:
            cur = self.conn.execute("DELETE FROM terms WHERE id = ?", (term_id,))
        return cur.rowcount > 0

    def all(self) -> list[Term]:
        rows = self.conn.execute(
            "SELECT id, value, kind, category FROM terms ORDER BY category, value"
        ).fetchall()
        return [Term(*row) for row in rows]

    @staticmethod
    def _clean(value: str, kind: str, category: str) -> tuple[str, str, str]:
        value = value.strip()
        if not value:
            raise ValueError("Leerer Begriff")
        if kind == "auto":
            kind = guess_kind(value)
        if kind not in KINDS:
            raise ValueError(f"Unbekannte Art: {kind}")
        if kind == "regex":
            re.compile(value)
        return value, kind, normalize_category(category)

    # ------------------------------------------------------------------ Ausnahmen

    def add_exception(self, value: str) -> Exception_ | None:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Leere Ausnahme")
        with self.conn:
            cur = self.conn.execute("INSERT OR IGNORE INTO exceptions (value) VALUES (?)", (value,))
        return Exception_(cur.lastrowid, value) if cur.rowcount else None

    def remove_exception(self, exception_id: int) -> bool:
        with self.conn:
            cur = self.conn.execute("DELETE FROM exceptions WHERE id = ?", (exception_id,))
        return cur.rowcount > 0

    def exceptions(self) -> list[Exception_]:
        rows = self.conn.execute("SELECT id, value FROM exceptions ORDER BY value").fetchall()
        return [Exception_(*row) for row in rows]

    # ------------------------------------------------------------------ CSV

    def export_csv(self, path: Path) -> int:
        """Begriffe und Ausnahmen als begriff;kategorie;art – wieder einlesbar mit import_csv."""
        rows = [(t.value, t.category, t.kind) for t in self.all()]
        rows += [(e.value, "", EXCEPTION_KIND) for e in self.exceptions()]
        with Path(path).open("w", encoding="utf-8", newline="") as fh:
            fh.write("# begriff;kategorie;art\n")
            csv.writer(fh, delimiter=";").writerows(rows)
        os.chmod(path, 0o600)
        return len(rows)

    def import_csv(self, path: Path, default_category: str = "PRIVAT") -> tuple[int, int]:
        """Eine Zeile pro Begriff, optional ;kategorie;art. Gibt (neu, schon vorhanden) zurück."""
        added = skipped = 0
        with Path(path).open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.reader(fh, delimiter=";"):
                if not row or not row[0].strip() or row[0].lstrip().startswith("#"):
                    continue
                value = row[0]
                category = row[1].strip() if len(row) > 1 and row[1].strip() else default_category
                kind = row[2].strip().lower() if len(row) > 2 and row[2].strip() else "auto"
                if kind == EXCEPTION_KIND:
                    new = self.add_exception(value)
                else:
                    new = self.add(value, kind=kind, category=category)
                if new:
                    added += 1
                else:
                    skipped += 1
        return added, skipped

    # ------------------------------------------------------------------ Platzhalter

    def placeholder(self, category: str, key: str, value: str) -> str:
        """Fester Platzhalter wie [NAME_3] – gleicher Begriff ergibt immer dieselbe Nummer."""
        row = self.conn.execute(
            "SELECT number FROM placeholders WHERE category = ? AND key = ?", (category, key)
        ).fetchone()
        with self.conn:
            if row:
                number = row[0]
                # Wurde der Begriff bearbeitet, soll die Rückübersetzung den neuen Wert liefern.
                self.conn.execute(
                    "UPDATE placeholders SET value = ? WHERE category = ? AND key = ?",
                    (value, category, key),
                )
            else:
                number = 1 + self.conn.execute(
                    "SELECT COALESCE(MAX(number), 0) FROM placeholders WHERE category = ?", (category,)
                ).fetchone()[0]
                self.conn.execute(
                    "INSERT INTO placeholders (category, key, number, value) VALUES (?, ?, ?, ?)",
                    (category, key, number, value),
                )
        return f"[{category}_{number}]"

    def placeholder_map(self) -> dict[str, str]:
        rows = self.conn.execute("SELECT category, number, value FROM placeholders").fetchall()
        return {f"[{c}_{n}]": v for c, n, v in rows}

    def close(self) -> None:
        self.conn.close()


_PLACEHOLDER = re.compile(r"\[([A-Z0-9_]+?)_(\d+)\]")


def restore(text: str, mapping: dict[str, str]) -> tuple[str, int, list[str]]:
    """Platzhalter in einer KI-Antwort zurück in echte Werte übersetzen.

    Gibt (Text, Anzahl ersetzt, unbekannte Platzhalter) zurück.
    """
    replaced = 0
    unknown: list[str] = []

    def sub(m: re.Match) -> str:
        nonlocal replaced
        if m.group() in mapping:
            replaced += 1
            return mapping[m.group()]
        if m.group() not in unknown:
            unknown.append(m.group())
        return m.group()

    return _PLACEHOLDER.sub(sub, text), replaced, unknown
