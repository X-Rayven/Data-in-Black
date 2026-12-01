"""Projektordner direkt schwärzen: Originale → _originale/, geschwärzte Fassung an ihre Stelle.

Gedacht für die Arbeit mit einem KI-Assistenten im Projektordner: Danach liegt außerhalb
von _originale/ nichts Ungeschwärztes mehr – auch Dateien, die sich nicht sicher
schwärzen ließen, wandern dorthin. Dateinamen werden ebenfalls geschwärzt, weil schon
das Auflisten des Ordners sie preisgibt.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .matcher import Matcher, Namer
from .redact import (IMAGE_SUFFIXES, OTHER_DOCUMENT_SUFFIXES, PDF_SUFFIXES, TEXT_SUFFIXES, Report,
                     output_suffix, process, safe_filename)

ORIGINALS_DIR = "_originale"
MANIFEST = ".data-black.json"  # geschwärzte Dateien (Pfad → Prüfsumme), damit nichts doppelt läuft
# Nur PDFs und Bilder – Textdateien eines Projekts (README, Notizen, Code) bleiben unberührt.
SUFFIXES = PDF_SUFFIXES | IMAGE_SUFFIXES


@dataclass
class FolderResult:
    done: list[tuple[Path, Report]] = field(default_factory=list)   # (neuer Pfad, Bericht)
    failed: list[tuple[Path, str]] = field(default_factory=list)    # (geschwärzter Name, Grund)
    already: list[Path] = field(default_factory=list)               # schon früher geschwärzt
    # Andere Dokumente (Word, Excel, CSV, …), die nicht geschwärzt wurden: Endung → Anzahl
    unchecked: Counter = field(default_factory=Counter)


def candidates(folder: Path, suffixes: set[str] = SUFFIXES) -> list[Path]:
    """Alle PDFs/Bilder im Ordner – ohne _originale/, versteckte Ordner und Dateien."""
    files = []
    for f in sorted(folder.rglob("*")):
        rel = f.relative_to(folder)
        if (f.is_file() and f.suffix.lower() in suffixes and rel.parts[0] != ORIGINALS_DIR
                and not any(part.startswith(".") for part in rel.parts)):
            files.append(f)
    return files


def redact_folder(folder: Path, matcher: Matcher, namer: Namer | None = None, ocr: str = "auto",
                  dpi: int = 300, on_file=None, labels: bool = True) -> FolderResult:
    folder = folder.resolve()
    store = folder / ORIGINALS_DIR
    manifest = _load_manifest(store)
    result = FolderResult()
    files = candidates(folder)
    result.unchecked.update(f.suffix.lower() for f in candidates(folder, TEXT_SUFFIXES | OTHER_DOCUMENT_SUFFIXES))

    for index, src in enumerate(files, 1):
        rel = src.relative_to(folder)
        if manifest.get(rel.as_posix()) == _sha256(src):
            result.already.append(rel)
            continue
        new_name = safe_filename(src.stem, matcher, namer) + _suffix(src)
        if on_file:
            on_file(rel.with_name(new_name), index, len(files))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / f"geschwaerzt{output_suffix(src)}"
            try:
                report = process(src, matcher, out, None, ocr=ocr, dpi=dpi, namer=namer, labels=labels)
                reason = "" if report.ok else _reason(report)
            except Exception as exc:
                report, reason = None, str(exc)

            # Das Original verlässt den Projektordner in jedem Fall – auch wenn es nicht klappte.
            backup = _free(store / rel)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(src, backup)
            if reason:
                result.failed.append((rel.with_name(new_name), reason))
                continue
            target = _free(src.with_name(new_name))
            shutil.move(out, target)
        target_rel = target.relative_to(folder)
        manifest[target_rel.as_posix()] = _sha256(target)
        result.done.append((target_rel, report))

    if result.done or result.failed:
        _save_manifest(store, manifest)
        _ignore_in_git(folder)
    return result


@dataclass
class RestoreResult:
    restored: int = 0                                   # Originale zurückgelegt
    removed: int = 0                                    # geschwärzte Fassungen entfernt
    kept: list[Path] = field(default_factory=list)      # geschwärzt, aber seitdem verändert → bleibt


def restore_folder(folder: Path) -> RestoreResult:
    """Rückgängig machen: Originale zurück an ihren Platz, unveränderte geschwärzte Fassungen löschen.

    Dateien werden nur verschoben, nie geöffnet. Geschwärzte Dateien, die seitdem bearbeitet
    wurden, bleiben liegen (Original kommt dann mit „(2)“ im Namen daneben).
    """
    folder = folder.resolve()
    store = folder / ORIGINALS_DIR
    result = RestoreResult()
    manifest = _load_manifest(store)
    for rel, digest in manifest.items():
        path = folder / rel
        if path.exists():
            if _sha256(path) == digest:
                path.unlink()
                result.removed += 1
            else:
                result.kept.append(Path(rel))
    for original in sorted(store.rglob("*")) if store.is_dir() else []:
        if original.is_file() and original.name != MANIFEST:
            target = _free(folder / original.relative_to(store))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(original, target)
            result.restored += 1
    if store.is_dir():
        shutil.rmtree(store)
    return result


def _suffix(src: Path) -> str:
    """Endung der geschwärzten Datei; bei gleichem Format bleibt die Schreibweise (".PDF") erhalten."""
    new = output_suffix(src)
    return src.suffix if new == src.suffix.lower() else new


def _reason(report: Report) -> str:
    parts = []
    if report.residual:
        parts.append("nach dem Schwärzen noch private Daten gefunden")
    if report.shifted:
        parts.append("Text verrutscht")
    return "; ".join(parts)


def _free(path: Path) -> Path:
    n = 2
    candidate = path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return candidate


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_manifest(store: Path) -> dict[str, str]:
    try:
        return json.loads((store / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_manifest(store: Path, manifest: dict[str, str]) -> None:
    store.mkdir(exist_ok=True)
    (store / MANIFEST).write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")


def _ignore_in_git(folder: Path) -> None:
    """Im Git-Projekt: _originale/ in .gitignore eintragen, damit nichts versehentlich eingecheckt wird."""
    if not (folder / ".git").exists():
        return
    gitignore = folder / ".gitignore"
    lines = gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
    if f"{ORIGINALS_DIR}/" not in lines:
        prefix = "\n" if lines and lines[-1].strip() else ""
        with gitignore.open("a", encoding="utf-8") as fh:
            fh.write(f"{prefix}# Ungeschwärzte Originale (data-black)\n{ORIGINALS_DIR}/\n")
