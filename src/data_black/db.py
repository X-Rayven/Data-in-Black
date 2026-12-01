"""Lokale SQLite-Datenbank: Begriffe, Ausnahmen und Platzhalter-Zuordnung.

Optional mit Passwort verschlüsselt: Dann liegt auf der Festplatte nur eine mit
AES-256-GCM verschlüsselte Datei (Schlüssel per scrypt aus dem Passwort); entschlüsselt
existiert die Datenbank ausschließlich im Arbeitsspeicher. Mehrere Programme (Fenster,
Terminal, Skill) dürfen gleichzeitig darauf zugreifen: Vor jedem Schreiben wird die
Datei neu geladen, falls ein anderes Programm sie geändert hat, und eine Dateisperre
verhindert, dass sich zwei Schreibvorgänge überholen.
"""

from __future__ import annotations

import csv
import fcntl
import hashlib
import os
import re
import sqlite3
import threading
import unicodedata
from contextlib import contextmanager, nullcontext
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
-- Einstellungen des Programmfensters (zuletzt gewählter Ordner, Fenstergröße, ...).
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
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


@dataclass(frozen=True)
class Placeholder:
    text: str       # "[NAME_1]"
    category: str
    number: int
    value: str      # echter Wert für die Rückübersetzung


def guess_kind(value: str) -> str:
    """Zahlenfolgen (IBAN, Kundennummer, Telefon, ...) bekommen tolerante Trennzeichen-Suche."""
    stripped = re.sub(r"[\s\-./:()]", "", value).removeprefix("+")
    if stripped.isalnum() and sum(c.isdigit() for c in stripped) >= max(1, len(stripped) / 2):
        return "number"
    return "text"


def normalize_category(category: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "_", category.strip().upper()) or "PRIVAT"


# --------------------------------------------------------------------------- Verschlüsselung

MAGIC = b"DIBENC1\n"
_SALT, _NONCE = 16, 12
KEYCHAIN_SERVICE = "DiB – Data in Black"


class PasswordRequired(Exception):
    """Die Datenbank ist verschlüsselt und es wurde kein Passwort angegeben."""


class WrongPassword(Exception):
    """Das Passwort passt nicht zur Datenbank."""


def is_encrypted(path: Path | str) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 15, r=8, p=1,
                          maxmem=128 * 1024 * 1024, dklen=32)


def _seal(data: bytes, key: bytes, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(_NONCE)
    return MAGIC + salt + nonce + AESGCM(key).encrypt(nonce, data, MAGIC)


def _open_sealed(blob: bytes, password: str) -> tuple[bytes, bytes, bytes]:
    """(Klartext, Schlüssel, Salz) – WrongPassword bei falschem Passwort."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = blob[len(MAGIC):len(MAGIC) + _SALT]
    nonce = blob[len(MAGIC) + _SALT:len(MAGIC) + _SALT + _NONCE]
    key = _derive(password, salt)
    try:
        return AESGCM(key).decrypt(nonce, blob[len(MAGIC) + _SALT + _NONCE:], MAGIC), key, salt
    except InvalidTag:
        raise WrongPassword("Falsches Passwort") from None


def keychain_password(path: Path) -> str | None:
    """Im macOS-Schlüsselbund gemerktes Passwort (None, wenn keins oder kein Schlüsselbund)."""
    try:
        import keyring

        return keyring.get_password(KEYCHAIN_SERVICE, str(Path(path).expanduser().resolve()))
    except Exception:
        return None


def remember_password(path: Path, password: str) -> None:
    import keyring

    keyring.set_password(KEYCHAIN_SERVICE, str(Path(path).expanduser().resolve()), password)


def forget_password(path: Path) -> None:
    try:
        import keyring

        keyring.delete_password(KEYCHAIN_SERVICE, str(Path(path).expanduser().resolve()))
    except Exception:
        pass


class TermDB:
    def __init__(self, path: Path | str = DEFAULT_DB, password: str | None = None):
        """``password``: für verschlüsselte Datenbanken; ohne Angabe wird der Schlüsselbund gefragt."""
        self.path = Path(path).expanduser()
        if not self.path.parent.exists():
            # Nur der eigene Benutzer darf in den Ordner schauen.
            self.path.parent.mkdir(parents=True, mode=0o700)
        # Fenster und Hintergrund-Schwärzen teilen sich eine Verbindung.
        self._lock = threading.RLock()
        self._key: bytes | None = None
        if is_encrypted(self.path):
            password = password or keychain_password(self.path)
            if password is None:
                raise PasswordRequired("Die Datenbank ist mit einem Passwort geschützt.")
            self._unlock(password)
        else:
            new = not self.path.exists()
            self.conn = sqlite3.connect(self.path, check_same_thread=False)
            self.conn.executescript(_SCHEMA)
            if new:
                # Datenbank enthält genau die Daten, die geschützt werden sollen.
                os.chmod(self.path, 0o600)

    # ------------------------------------------------------------------ Verschlüsselung

    @property
    def encrypted(self) -> bool:
        return self._key is not None

    def _signature(self) -> tuple[int, int]:
        st = self.path.stat()
        return st.st_mtime_ns, st.st_size

    def _unlock(self, password: str) -> None:
        data, self._key, self._salt = _open_sealed(self.path.read_bytes(), password)
        self._password = password  # nur im Arbeitsspeicher – zum Nachladen nach einem Passwortwechsel
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.conn.deserialize(data)
        self._loaded = self._signature()
        before = self.conn.total_changes
        self.conn.executescript(_SCHEMA)
        if self.conn.total_changes != before:
            self._save()

    def _sync(self) -> None:
        """Verschlüsselt: neu laden, wenn ein anderes Programm die Datei geändert hat."""
        if self._key is None or self._signature() == self._loaded:
            return
        data, self._key, self._salt = _open_sealed(self.path.read_bytes(), self._password)
        self.conn.deserialize(data)
        self._loaded = self._signature()

    def _save(self) -> None:
        blob = _seal(self.conn.serialize(), self._key, self._salt)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_bytes(blob)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)
        self._loaded = self._signature()

    @contextmanager
    def _file_lock(self):
        with open(self.path.with_name(self.path.name + ".lock"), "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    @contextmanager
    def _write(self):
        """Eine Änderung: bei Verschlüsselung gesperrt, frisch geladen und danach verschlüsselt gespeichert."""
        with self._lock, (self._file_lock() if self._key else nullcontext()):
            self._sync()
            with self.conn:  # Transaktion
                yield
            if self._key:
                self._save()

    @contextmanager
    def _read(self):
        with self._lock:
            self._sync()
            yield

    def set_password(self, password: str) -> None:
        """Verschlüsselung einschalten oder Passwort ändern."""
        if len(password) < 8:
            raise ValueError("Das Passwort muss mindestens 8 Zeichen haben.")
        with self._lock, self._file_lock():
            self._sync()
            was_plain = self._key is None
            data = self.conn.serialize()
            self._salt = os.urandom(_SALT)
            self._key, self._password = _derive(password, self._salt), password
            if was_plain:  # bisher normale Datei: Datenbank in den Arbeitsspeicher holen
                self.conn.close()
                self.conn = sqlite3.connect(":memory:", check_same_thread=False)
                self.conn.deserialize(data)
            self._save()  # ersetzt die Klartext-Datei durch die verschlüsselte
        self.path.with_name(self.path.name + "-journal").unlink(missing_ok=True)

    def remember_in_keychain(self) -> None:
        """Passwort im macOS-Schlüsselbund merken – dann öffnen DiB und /schwaerzen ohne Nachfrage."""
        if not self._key:
            raise ValueError("Die Datenbank ist nicht verschlüsselt – nichts zu merken.")
        remember_password(self.path, self._password)

    def remove_password(self) -> None:
        """Verschlüsselung ausschalten: Datenbank wieder als normale Datei speichern."""
        if not self._key:
            return
        with self._lock, self._file_lock():
            self._sync()
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.unlink(missing_ok=True)
            plain = sqlite3.connect(tmp)
            self.conn.backup(plain)  # schreibt die Datenbank aus dem Arbeitsspeicher in die Datei
            plain.close()
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
            self.conn.close()
            self.conn = sqlite3.connect(self.path, check_same_thread=False)
            self._key = None

    # ------------------------------------------------------------------ Begriffe

    def add(self, value: str, kind: str = "auto", category: str = "PRIVAT") -> Term | None:
        value, kind, category = self._clean(value, kind, category)
        with self._write():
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
            with self._write():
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
        with self._write():
            cur = self.conn.execute("DELETE FROM terms WHERE id = ?", (term_id,))
        return cur.rowcount > 0

    def find(self, value: str) -> list[Term]:
        """Begriffe mit genau diesem Wert (Groß-/Kleinschreibung egal)."""
        wanted = unicodedata.normalize("NFC", value.strip()).casefold()
        return [t for t in self.all() if t.value.casefold() == wanted]

    def all(self) -> list[Term]:
        with self._read():
            rows = self.conn.execute(
                "SELECT id, value, kind, category FROM terms ORDER BY category, value"
            ).fetchall()
        return [Term(*row) for row in rows]

    @staticmethod
    def _clean(value: str, kind: str, category: str) -> tuple[str, str, str]:
        # NFC: "ü" als ein Zeichen – auch wenn der Begriff aus einem Mac-Dateinamen kopiert wurde.
        value = unicodedata.normalize("NFC", value.strip())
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
        value = unicodedata.normalize("NFC", " ".join(value.split()))
        if not value:
            raise ValueError("Leere Ausnahme")
        with self._write():
            cur = self.conn.execute("INSERT OR IGNORE INTO exceptions (value) VALUES (?)", (value,))
        return Exception_(cur.lastrowid, value) if cur.rowcount else None

    def remove_exception(self, exception_id: int) -> bool:
        with self._write():
            cur = self.conn.execute("DELETE FROM exceptions WHERE id = ?", (exception_id,))
        return cur.rowcount > 0

    def exceptions(self) -> list[Exception_]:
        with self._read():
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
        with self._read():
            row = self.conn.execute(
                "SELECT number, value FROM placeholders WHERE category = ? AND key = ?", (category, key)
            ).fetchone()
        if row and row[1] == value:
            return f"[{category}_{row[0]}]"  # nichts zu ändern – kein Schreiben nötig
        with self._write():
            # Erneut innerhalb der Sperre lesen – ein anderes Programm könnte inzwischen vergeben haben.
            row = self.conn.execute(
                "SELECT number FROM placeholders WHERE category = ? AND key = ?", (category, key)
            ).fetchone()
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
        return {p.text: p.value for p in self.placeholders()}

    def placeholders(self) -> list[Placeholder]:
        with self._read():
            rows = self.conn.execute(
                "SELECT category, number, value FROM placeholders ORDER BY category, number"
            ).fetchall()
        return [Placeholder(f"[{c}_{n}]", c, n, v) for c, n, v in rows]

    def reset_placeholders(self) -> int:
        """Zuordnung löschen – ältere KI-Antworten lassen sich danach nicht mehr zurückübersetzen."""
        with self._write():
            cur = self.conn.execute("DELETE FROM placeholders")
        return cur.rowcount

    # ------------------------------------------------------------------ Einstellungen

    def setting(self, key: str, default: str | None = None) -> str | None:
        with self._read():
            row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._write():
            self.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))

    def close(self) -> None:
        self.conn.close()


# KI-Antworten verändern Platzhalter gern: [Name_1], [NAME 1], [ NAME_1 ], NAME_1.
_PLACEHOLDER = re.compile(
    r"\[\s*(?P<cat>[A-Za-zÄÖÜäöü][A-Za-zÄÖÜäöü0-9_]*?)[ _-](?P<num>\d+)\s*\]"
    r"|(?<![\w\[])(?P<bcat>[A-ZÄÖÜ][A-ZÄÖÜ0-9_]*?)_(?P<bnum>\d+)(?![\w\]])"
)


def restore(text: str, mapping: dict[str, str]) -> tuple[str, int, list[str]]:
    """Platzhalter in einer KI-Antwort zurück in echte Werte übersetzen.

    Toleriert Varianten wie [Name_1], [NAME 1] oder NAME_1 ohne Klammern.
    Gibt (Text, Anzahl ersetzt, unbekannte Platzhalter) zurück.
    """
    replaced = 0
    unknown: list[str] = []

    def sub(m: re.Match) -> str:
        nonlocal replaced
        bracketed = m.group("cat") is not None
        category = (m.group("cat") if bracketed else m.group("bcat")).upper()
        key = f"[{category}_{m.group('num') if bracketed else m.group('bnum')}]"
        if key in mapping:
            replaced += 1
            return mapping[key]
        # Ohne Klammern könnte es normaler Text sein (z. B. "VAR_1") – dann nicht melden.
        if bracketed and m.group() not in unknown:
            unknown.append(m.group())
        return m.group()

    return _PLACEHOLDER.sub(sub, text), replaced, unknown
