"""Kommandozeile: Begriffe verwalten, Dokumente prüfen und schwärzen."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .db import DEFAULT_DB, KINDS, TermDB, restore
from .inbox import INBOX, OUTPUT, ORIGINALS, run_inbox
from .matcher import build_matcher
from .patterns import PATTERNS
from .redact import SUPPORTED_SUFFIXES, Report, output_suffix, process, safe_filename

SUFFIX = "_geschwaerzt"


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 1
    try:
        return args.func(args) or 0
    except (RuntimeError, ValueError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="data-black",
        description="Schwärzt private Daten in PDFs und Bildern anhand deiner Begriffs-Datenbank.",
    )
    p.add_argument("--db", type=Path, default=DEFAULT_DB, help=f"Datenbank (Standard: {DEFAULT_DB})")
    p.add_argument("--version", action="version", version=f"data-black {__version__}")
    sub = p.add_subparsers(metavar="BEFEHL")

    a = sub.add_parser("add", help="Begriff hinzufügen (Name, IBAN, Adresse, Kundennummer, ...)")
    a.add_argument("value", nargs="+", help="Ein oder mehrere Begriffe")
    a.add_argument("-k", "--kategorie", default="PRIVAT", help="z. B. NAME, ADRESSE, KONTO (Platzhalter im Text)")
    a.add_argument("--art", choices=("auto",) + KINDS, default="auto",
                   help="text = Wörter, number = Zahlenfolge mit beliebigen Trennzeichen, regex = eigenes Muster")
    a.set_defaults(func=cmd_add)

    l = sub.add_parser("list", help="Alle Begriffe anzeigen")
    l.set_defaults(func=cmd_list)

    r = sub.add_parser("remove", help="Begriffe per ID löschen")
    r.add_argument("ids", nargs="+", type=int)
    r.set_defaults(func=cmd_remove)

    i = sub.add_parser("import", help="Begriffe aus Datei importieren (eine Zeile pro Begriff oder CSV: begriff;kategorie;art)")
    i.add_argument("file", type=Path)
    i.add_argument("-k", "--kategorie", default="PRIVAT", help="Kategorie, wenn die Datei keine angibt")
    i.set_defaults(func=cmd_import)

    e = sub.add_parser("export", help="Begriffe und Ausnahmen als CSV sichern (wieder einlesbar mit import)")
    e.add_argument("file", type=Path)
    e.set_defaults(func=cmd_export)

    au = sub.add_parser("ausnahme", help="Ausnahmen: Wörter, die nie geschwärzt werden")
    au_sub = au.add_subparsers(metavar="AKTION", required=True)
    aa = au_sub.add_parser("add", help="Ausnahme hinzufügen")
    aa.add_argument("value", nargs="+")
    aa.set_defaults(func=cmd_exception_add)
    al = au_sub.add_parser("list", help="Ausnahmen anzeigen")
    al.set_defaults(func=cmd_exception_list)
    ar = au_sub.add_parser("remove", help="Ausnahmen per ID löschen")
    ar.add_argument("ids", nargs="+", type=int)
    ar.set_defaults(func=cmd_exception_remove)

    rs = sub.add_parser("restore", help="Platzhalter in einer KI-Antwort zurück in echte Werte übersetzen")
    rs.add_argument("file", nargs="?", type=Path, help="Textdatei (ohne Angabe: von der Eingabe lesen)")
    rs.set_defaults(func=cmd_restore)

    m = sub.add_parser("patterns", help="Eingebaute Erkennungsmuster anzeigen")
    m.set_defaults(func=cmd_patterns)

    g = sub.add_parser("gui", help="Programmfenster öffnen")
    g.add_argument("ordner", nargs="?", type=Path, default=Path.cwd(),
                   help=f"Ordner mit {INBOX}/, {OUTPUT}/ und {ORIGINALS}/ (Standard: aktueller Ordner)")
    g.set_defaults(func=cmd_gui)

    ib = sub.add_parser("inbox", help=f"Alles aus {INBOX}/ schwärzen → {OUTPUT}/, Originale → {ORIGINALS}/")
    ib.add_argument("ordner", nargs="?", type=Path, default=Path.cwd(),
                    help=f"Ordner, der {INBOX}/, {OUTPUT}/ und {ORIGINALS}/ enthält (Standard: aktueller Ordner)")
    ib.add_argument("--ohne-text", action="store_true", help="Keine .txt-Datei für die KI erzeugen")
    _add_doc_options(ib)
    ib.set_defaults(func=cmd_inbox)

    sc = sub.add_parser("scan", help="Nur anzeigen, was geschwärzt würde (schreibt nichts)")
    sc.add_argument("inputs", nargs="+", type=Path, help="PDFs, Bilder oder Ordner")
    _add_doc_options(sc)
    sc.set_defaults(func=cmd_scan)

    rd = sub.add_parser("redact", help="Einzelne Dokumente schwärzen")
    rd.add_argument("inputs", nargs="+", type=Path, help="PDFs, Bilder oder Ordner")
    rd.add_argument("-o", "--out", type=Path, help="Zielordner (Standard: neben der Originaldatei)")
    rd.add_argument("--text", action="store_true",
                    help="Zusätzlich .txt mit Platzhaltern wie [NAME_1] für die KI erzeugen")
    _add_doc_options(rd)
    rd.set_defaults(func=cmd_redact)
    return p


def _add_doc_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--muster", default="alle",
                   help="Eingebaute Muster: 'alle', 'keine' oder Liste, z. B. iban,email,steuer_id")
    p.add_argument("--ocr", choices=("auto", "always", "never"), default="auto",
                   help="OCR für PDF-Seiten: auto = nur bei Scans ohne Textebene")
    p.add_argument("--dpi", type=int, default=300, help="Auflösung für OCR von PDF-Seiten")


# --------------------------------------------------------------------------- Begriffe

def cmd_add(args) -> int:
    db = TermDB(args.db)
    for value in args.value:
        term = db.add(value, kind=args.art, category=args.kategorie)
        if term:
            print(f"+ [{term.id}] {term.value}  ({term.kind}, {term.category})")
        else:
            print(f"= {value} ist schon vorhanden")
    return 0


def cmd_list(args) -> int:
    terms = TermDB(args.db).all()
    if not terms:
        print("Noch keine Begriffe. Hinzufügen mit: data-black add \"Max Mustermann\" -k NAME")
        return 0
    width = max(len(str(t.id)) for t in terms)
    for t in terms:
        print(f"[{t.id:>{width}}] {t.category:<12} {t.kind:<6} {t.value}")
    print(f"\n{len(terms)} Begriffe in {args.db}")
    return 0


def cmd_remove(args) -> int:
    db = TermDB(args.db)
    for term_id in args.ids:
        print(f"- [{term_id}] gelöscht" if db.remove(term_id) else f"? [{term_id}] nicht gefunden")
    return 0


def cmd_import(args) -> int:
    added, skipped = TermDB(args.db).import_csv(args.file, args.kategorie)
    print(f"{added} Einträge importiert, {skipped} waren schon vorhanden.")
    return 0


def cmd_export(args) -> int:
    count = TermDB(args.db).export_csv(args.file)
    print(f"{count} Einträge gesichert in {args.file}")
    return 0


def cmd_exception_add(args) -> int:
    db = TermDB(args.db)
    for value in args.value:
        ex = db.add_exception(value)
        print(f"+ [{ex.id}] {ex.value}" if ex else f"= {value} ist schon vorhanden")
    return 0


def cmd_exception_list(args) -> int:
    exceptions = TermDB(args.db).exceptions()
    for ex in exceptions:
        print(f"[{ex.id}] {ex.value}")
    if not exceptions:
        print("Keine Ausnahmen.")
    return 0


def cmd_exception_remove(args) -> int:
    db = TermDB(args.db)
    for ex_id in args.ids:
        print(f"- [{ex_id}] gelöscht" if db.remove_exception(ex_id) else f"? [{ex_id}] nicht gefunden")
    return 0


def cmd_restore(args) -> int:
    text = args.file.read_text(encoding="utf-8") if args.file else sys.stdin.read()
    restored, replaced, unknown = restore(text, TermDB(args.db).placeholder_map())
    print(restored, end="" if restored.endswith("\n") else "\n")
    if unknown:
        print(f"Unbekannte Platzhalter: {', '.join(unknown)}", file=sys.stderr)
    return 0


def cmd_gui(args) -> int:
    from .gui import main as gui_main

    gui_main(args.db, args.ordner.resolve())
    return 0


def cmd_patterns(args) -> int:
    for p in PATTERNS:
        print(f"{p.name:<13} [{p.category}]  {p.description}")
    return 0


# --------------------------------------------------------------------------- Dokumente

def _collect(inputs: list[Path]) -> list[Path]:
    files: list[Path] = []
    for inp in inputs:
        if inp.is_dir():
            files.extend(sorted(
                f for f in inp.rglob("*")
                if f.is_file() and f.suffix.lower() in SUPPORTED_SUFFIXES and not f.stem.endswith(SUFFIX)
            ))
        elif inp.is_file():
            files.append(inp)
        else:
            raise ValueError(f"Nicht gefunden: {inp}")
    return files


def cmd_scan(args) -> int:
    matcher = build_matcher(TermDB(args.db), args.muster)
    for path in _collect(args.inputs):
        report = process(path, matcher, None, None, ocr=args.ocr, dpi=args.dpi)
        print(f"\n{path}")
        if report.ocr_pages:
            print(f"  (OCR auf Seite {', '.join(map(str, report.ocr_pages))})")
        for f in report.findings:
            print(f"  S.{f.page:<3} {f.category:<13} {f.value}")
        if not report.findings:
            print("  keine Treffer")
    return 0


def cmd_redact(args) -> int:
    db = TermDB(args.db)
    matcher = build_matcher(db, args.muster)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    exit_code = 0
    for path in _collect(args.inputs):
        target_dir = args.out or path.parent
        stem = safe_filename(path.stem, matcher, db.placeholder)
        out = target_dir / f"{stem}{SUFFIX}{output_suffix(path)}"
        text_out = out.with_suffix(".txt") if args.text else None
        try:
            report = process(path, matcher, out, text_out, ocr=args.ocr, dpi=args.dpi,
                             namer=db.placeholder)
        except Exception as exc:
            print(f"✗ {path}: {exc}", file=sys.stderr)
            exit_code = 1
            continue
        _print_report(report)
        if not report.ok:
            exit_code = 2
    return exit_code


def cmd_inbox(args) -> int:
    db = TermDB(args.db)
    matcher = build_matcher(db, args.muster)
    base = args.ordner.resolve()
    result = run_inbox(base, matcher, text=not args.ohne_text, ocr=args.ocr, dpi=args.dpi,
                       on_file=lambda rel, i, n: print(f"… [{i}/{n}] {rel}", flush=True),
                       namer=db.placeholder)
    for report in result.done:
        counts = ", ".join(f"{n}× {c}" for c, n in sorted(report.counts().items())) or "keine Treffer"
        print(f"✓ {report.path}: {counts}")
        for w in report.warnings:
            print(f"    ⚠ {w}")
    for rel, reason in result.failed:
        print(f"✗ {rel}: {reason} – bleibt in {INBOX}/", file=sys.stderr)
    for rel in result.skipped:
        print(f"– {rel}: Format nicht unterstützt – bleibt in {INBOX}/")
    if not (result.done or result.failed or result.skipped):
        print(f"{INBOX}/ ist leer. Dateien hineinlegen: {base / INBOX}")
    else:
        checks = sum(1 for r in result.done if r.warnings)
        print(f"\n{len(result.done)} fertig → {base / OUTPUT}"
              + (f", davon {checks} bitte selbst ansehen (⚠)" if checks else "")
              + (f", {len(result.failed)} fehlgeschlagen" if result.failed else ""))
    return 2 if result.failed else 0


def _print_report(report: Report) -> None:
    counts = ", ".join(f"{n}× {c}" for c, n in sorted(report.counts().items())) or "keine Treffer"
    print(f"✓ {report.path} → {report.output}")
    print(f"    geschwärzt: {counts}")
    if report.ocr_pages:
        print(f"    OCR auf Seite {', '.join(map(str, report.ocr_pages))}")
    if report.text_output:
        print(f"    KI-Text:    {report.text_output}")
    for w in report.warnings:
        print(f"    Hinweis: {w}")
    if report.residual:
        print("    ⚠ ACHTUNG – nach dem Schwärzen noch gefunden (Datei NICHT weitergeben):")
        for f in report.residual:
            print(f"      S.{f.page} {f.category}")
    if report.shifted:
        print(f"    ⚠ ACHTUNG – Text verrutscht auf Seite {', '.join(map(str, report.shifted))}"
              " (PyMuPDF-Version prüfen, Datei NICHT verwenden)")


if __name__ == "__main__":
    sys.exit(main())
