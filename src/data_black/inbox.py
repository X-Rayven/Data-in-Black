"""Ordner-Workflow: inbox/ → output/ (geschwärzt) + originals/ (erledigte Originale).

Ein Original wird nur verschoben, wenn das Schwärzen vollständig geklappt hat.
Alles, was in inbox/ liegen bleibt, ist also noch nicht fertig.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .matcher import Matcher, Namer
from .redact import SUPPORTED_SUFFIXES, Report, decode_text, output_suffix, process, safe_filename

INBOX, OUTPUT, ORIGINALS = "inbox", "output", "originals"


@dataclass
class InboxResult:
    done: list[Report] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)


def ensure_folders(base: Path) -> tuple[Path, Path, Path]:
    folders = tuple(base / name for name in (INBOX, OUTPUT, ORIGINALS))
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)
    return folders


def inbox_files(base: Path) -> list[Path]:
    # Versteckte Dateien und Office-Sperrdateien ("~$Brief.docx") überspringen.
    return sorted(f for f in (base / INBOX).rglob("*")
                  if f.is_file() and not f.name.startswith((".", "~$")))


def snapshot(base: Path) -> dict[Path, tuple[int, float]]:
    """Größe und Änderungszeit aller Inbox-Dateien – zum Erkennen fertig kopierter Dateien."""
    result = {}
    for f in inbox_files(base) if (base / INBOX).is_dir() else []:
        try:
            st = f.stat()
        except OSError:  # gerade verschoben oder gelöscht
            continue
        result[f] = (st.st_size, st.st_mtime)
    return result


def run_inbox(base: Path, matcher: Matcher, text: bool = True, ocr: str = "auto", dpi: int = 300,
              on_file=None, namer: Namer | None = None, ignore: frozenset[Path] = frozenset(),
              labels: bool = True) -> InboxResult:
    """``on_file(rel, nummer, gesamt)`` wird vor jeder Datei aufgerufen (Fortschritt).

    ``ignore``: Dateien, die übersprungen werden (im Beobachten-Modus: schon fehlgeschlagene).
    """
    inbox, output, originals = ensure_folders(base)
    result = InboxResult()
    files = [f for f in inbox_files(base) if f not in ignore]

    for index, src in enumerate(files, 1):
        rel = src.relative_to(inbox)
        if src.suffix.lower() not in SUPPORTED_SUFFIXES:
            result.skipped.append(rel)
            continue
        if on_file:
            on_file(rel, index, len(files))
        out, text_out = _free_names(output / safe_relpath(rel, matcher, namer, output_suffix(src)), text)
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            report = process(src, matcher, out, text_out, ocr=ocr, dpi=dpi, namer=namer, labels=labels)
        except Exception as exc:
            _discard(out, text_out)
            result.failed.append((rel, str(exc)))
            continue
        if not report.ok:
            _discard(out, text_out)
            reason = []
            if report.residual:
                reason.append("nach dem Schwärzen noch private Daten gefunden")
            if report.shifted:
                reason.append(f"Text verrutscht auf Seite {', '.join(map(str, report.shifted))}")
            result.failed.append((rel, "; ".join(reason)))
            continue
        dest = _free_names(originals / rel, False)[0]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(src, dest)
        report.path = rel
        result.done.append(report)

    _remove_empty_dirs(inbox)
    return result


def bundle_text(reports: list[Report]) -> str:
    """Alle KI-Texte eines Durchlaufs in einem Text – zum Einfügen in einen KI-Chat."""
    parts = []
    for report in reports:
        if report.text_output and report.text_output.exists():
            name = report.output.name if report.output else report.text_output.name
            text, _ = decode_text(report.text_output.read_bytes())  # CSV-Exporte: oft Windows-1252
            parts.append(f"## {name}\n\n{text.strip()}\n")
    return "\n".join(parts)


def write_bundle(base: Path, reports: list[Report]) -> Path | None:
    """KI-Paket als Markdown-Datei in output/ (enthält nur Platzhalter, keine echten Daten)."""
    text = bundle_text(reports)
    if not text:
        return None
    path, _ = _free_names(base / OUTPUT / f"KI-Paket_{datetime.now():%Y-%m-%d_%H-%M}.md", False)
    path.write_text(f"# KI-Paket – {len(reports)} Dokument(e)\n\n{text}", encoding="utf-8")
    return path


def safe_relpath(rel: Path, matcher: Matcher, namer: Namer | None, suffix: str) -> Path:
    """Ordner- und Dateinamen für output/ ohne private Daten."""
    parts = [safe_filename(part, matcher, namer) for part in rel.parent.parts]
    parts.append(safe_filename(rel.stem, matcher, namer) + suffix)
    return Path(*parts)


def _free_names(path: Path, with_text: bool) -> tuple[Path, Path | None]:
    """Freien Dateinamen finden – vorhandene Ergebnisse werden nie überschrieben."""
    n = 1
    while True:
        stem = path.stem if n == 1 else f"{path.stem} ({n})"
        out = path.with_name(stem + path.suffix.lower())
        txt = out.with_suffix(".txt") if with_text else None
        if not out.exists() and (txt is None or not txt.exists()):
            return out, txt
        n += 1


def _discard(*paths: Path | None) -> None:
    for p in paths:
        if p is not None:
            p.unlink(missing_ok=True)


def _remove_empty_dirs(root: Path) -> None:
    for d in sorted((d for d in root.rglob("*") if d.is_dir()), key=lambda d: len(d.parts), reverse=True):
        leftovers = [f for f in d.iterdir() if f.name != ".DS_Store"]
        if not leftovers:
            shutil.rmtree(d)
