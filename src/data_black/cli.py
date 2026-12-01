"""Kommandozeile: Begriffe verwalten, Dokumente prüfen und schwärzen.

Exit-Codes: 0 = alles gut, 1 = Fehler (z. B. Datei fehlt), 2 = Schwärzen fehlgeschlagen
(Ausgabe verworfen), 3 = ``scan`` hat private Daten gefunden.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
from pathlib import Path

from . import __version__
from . import db as dbmod
from .db import DEFAULT_DB, KINDS, PasswordRequired, TermDB, WrongPassword, restore
from .inbox import INBOX, OUTPUT, ORIGINALS, InboxResult, run_inbox, snapshot, write_bundle
from .inplace import ORIGINALS_DIR, redact_folder, restore_folder
from .matcher import build_matcher, name_suggestions
from .patterns import PATTERNS, iban_problem
from .redact import OTHER_DOCUMENT_SUFFIXES, SUPPORTED_SUFFIXES, Report, output_suffix, process, safe_filename

SUFFIX = "_geschwaerzt"
FOUND = 3


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 1
    try:
        return args.func(args) or 0
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nAbgebrochen.", file=sys.stderr)
        return 130


def _db(args) -> TermDB:
    """Datenbank öffnen – verschlüsselt: Passwort aus Schlüsselbund, DATA_BLACK_PASSWORT oder Eingabe."""
    try:
        return TermDB(args.db)
    except PasswordRequired:
        password = os.environ.get("DATA_BLACK_PASSWORT")
        if password is None:
            if not sys.stdin.isatty():
                raise RuntimeError(
                    "Die Datenbank ist mit einem Passwort geschützt und gesperrt. Entweder das Passwort im "
                    "Schlüsselbund merken (data-black passwort merken) oder DiB im Terminal/Fenster nutzen."
                ) from None
            password = getpass.getpass("Passwort der DiB-Datenbank: ")
    try:
        return TermDB(args.db, password)
    except WrongPassword:
        raise RuntimeError("Falsches Passwort.") from None


def _ask_new_password() -> str:
    password = os.environ.get("DATA_BLACK_NEUES_PASSWORT")
    if password is not None:
        return password
    password = getpass.getpass("Neues Passwort (mind. 8 Zeichen): ")
    if getpass.getpass("Wiederholen: ") != password:
        raise ValueError("Die Passwörter stimmen nicht überein.")
    return password


def _dpi(value: str) -> int:
    dpi = int(value)
    if not 72 <= dpi <= 1200:
        raise argparse.ArgumentTypeError("DPI muss zwischen 72 und 1200 liegen")
    return dpi


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="data-black",
        description="DiB (Data in Black) – schwärzt private Daten in PDFs und Bildern anhand deiner Begriffs-Datenbank, lokal.",
        epilog="Hilfe zu einem Befehl: data-black BEFEHL --help",
    )
    shown = f"~/{DEFAULT_DB.relative_to(Path.home())}" if DEFAULT_DB.is_relative_to(Path.home()) else DEFAULT_DB
    p.add_argument("--db", type=Path, default=DEFAULT_DB, help=f"Datenbank (Standard: {shown})")
    p.add_argument("--version", action="version", version=f"DiB (Data in Black) {__version__} – Befehl: data-black")
    sub = p.add_subparsers(metavar="BEFEHL")

    # ------------------------------------------------------------------ Begriffe
    a = sub.add_parser("add", help="Begriffe hinzufügen (Name, Adresse, IBAN, Kundennummer, …)")
    a.add_argument("value", nargs="+", help="Ein oder mehrere Begriffe (je in Anführungszeichen)")
    a.add_argument("-k", "--kategorie", default="PRIVAT",
                   help="z. B. NAME, ADRESSE, KONTO – wird zum Platzhalter im KI-Text (Standard: PRIVAT)")
    a.add_argument("--art", choices=("auto",) + KINDS, default="auto",
                   help="text = Wörter, number = Zahlenfolge mit beliebigen Trennzeichen, regex = eigenes Muster")
    a.set_defaults(func=cmd_add)

    l = sub.add_parser("list", help="Begriffe anzeigen")
    l.add_argument("-k", "--kategorie", help="Nur diese Kategorie")
    l.add_argument("-s", "--suche", help="Nur Begriffe, die diesen Text enthalten")
    l.set_defaults(func=cmd_list)

    r = sub.add_parser("remove", help="Begriffe löschen – per ID (siehe list) oder Wert")
    r.add_argument("items", nargs="+", metavar="ID_ODER_WERT",
                   help="ID aus „list“ oder der Begriff selbst (Groß-/Kleinschreibung egal)")
    r.set_defaults(func=cmd_remove)

    i = sub.add_parser("import", help="Begriffe/Ausnahmen aus Datei importieren (begriff;kategorie;art)")
    i.add_argument("file", type=Path, help="CSV oder Textdatei: eine Zeile pro Begriff, optional ;kategorie;art")
    i.add_argument("-k", "--kategorie", default="PRIVAT", help="Kategorie, wenn die Datei keine angibt")
    i.set_defaults(func=cmd_import)

    e = sub.add_parser("export", help="Begriffe und Ausnahmen als CSV sichern (wieder einlesbar mit import)")
    e.add_argument("file", type=Path, help="Zieldatei, z. B. sicherung.csv")
    e.set_defaults(func=cmd_export)

    au = sub.add_parser("ausnahme", help="Ausnahmen: Wörter, die nie geschwärzt werden")
    au_sub = au.add_subparsers(metavar="AKTION", required=True)
    aa = au_sub.add_parser("add", help="Ausnahme hinzufügen")
    aa.add_argument("value", nargs="+", help="Ein oder mehrere Ausnahmen (je in Anführungszeichen)")
    aa.set_defaults(func=cmd_exception_add)
    al = au_sub.add_parser("list", help="Ausnahmen anzeigen")
    al.set_defaults(func=cmd_exception_list)
    ar = au_sub.add_parser("remove", help="Ausnahmen löschen – per ID oder Wert")
    ar.add_argument("items", nargs="+", metavar="ID_ODER_WERT", help="ID aus „ausnahme list“ oder der Wert")
    ar.set_defaults(func=cmd_exception_remove)

    m = sub.add_parser("patterns", help="Eingebaute Erkennungsmuster anzeigen")
    m.set_defaults(func=cmd_patterns)

    # ------------------------------------------------------------------ Dokumente
    ib = sub.add_parser("inbox", help=f"Alles aus {INBOX}/ schwärzen → {OUTPUT}/, Originale → {ORIGINALS}/")
    ib.add_argument("ordner", nargs="?", type=Path, default=Path.cwd(),
                    help=f"Ordner mit {INBOX}/, {OUTPUT}/ und {ORIGINALS}/ (Standard: aktueller Ordner)")
    ib.add_argument("--ohne-text", action="store_true", help="Keine .txt-Datei für die KI erzeugen")
    ib.add_argument("--paket", action="store_true",
                    help="Zusätzlich alle KI-Texte in einer Datei output/KI-Paket_….md bündeln")
    ib.add_argument("--beobachten", action="store_true",
                    help="Weiterlaufen und neue Dateien automatisch schwärzen (Ende mit Ctrl+C)")
    ib.add_argument("--intervall", type=int, default=5, help="Sekunden zwischen zwei Blicken in die Inbox")
    _add_doc_options(ib)
    ib.set_defaults(func=cmd_inbox)

    od = sub.add_parser("ordner", help=f"Projektordner direkt schwärzen – Originale → {ORIGINALS_DIR}/")
    od.add_argument("ordner", type=Path, help="Projektordner (alle Unterordner werden mit verarbeitet)")
    od.add_argument("--wiederherstellen", action="store_true",
                    help=f"Rückgängig: Originale aus {ORIGINALS_DIR}/ zurücklegen, geschwärzte Fassungen entfernen")
    _add_doc_options(od)
    od.set_defaults(func=cmd_folder)

    sc = sub.add_parser("scan", help="Nur anzeigen, was geschwärzt würde (schreibt nichts)")
    sc.add_argument("inputs", nargs="+", type=Path, help="PDFs, Bilder oder Ordner")
    _add_doc_options(sc)
    sc.set_defaults(func=cmd_scan)

    rd = sub.add_parser("redact", help="Einzelne Dokumente schwärzen (Ergebnis daneben als …_geschwaerzt)")
    rd.add_argument("inputs", nargs="+", type=Path, help="PDFs, Bilder oder Ordner")
    rd.add_argument("-o", "--out", type=Path, help="Zielordner (Standard: neben der Originaldatei)")
    rd.add_argument("--text", action="store_true",
                    help="Zusätzlich .txt mit Platzhaltern wie [NAME_1] für die KI erzeugen")
    _add_doc_options(rd)
    rd.set_defaults(func=cmd_redact)

    # ------------------------------------------------------------------ KI-Antworten
    rs = sub.add_parser("restore", help="Platzhalter in einer KI-Antwort zurück in echte Werte übersetzen")
    rs.add_argument("file", nargs="?", type=Path, help="Textdatei (ohne Angabe: von der Eingabe lesen)")
    rs.add_argument("-o", "--out", type=Path, help="Ergebnis in diese Datei schreiben statt anzeigen")
    rs.set_defaults(func=cmd_restore)

    ph = sub.add_parser("platzhalter", help="Zuordnung Platzhalter → echter Wert anzeigen oder zurücksetzen")
    ph.add_argument("-s", "--suche", help="Nur Einträge, die diesen Text enthalten")
    ph.add_argument("--zuruecksetzen", action="store_true",
                    help="Zuordnung löschen (ältere KI-Antworten sind danach nicht mehr rückübersetzbar)")
    ph.add_argument("--ja", action="store_true", help="Ohne Rückfrage zurücksetzen")
    ph.set_defaults(func=cmd_placeholders)

    pw = sub.add_parser("passwort", help="Datenbank mit Passwort verschlüsseln, Passwort ändern oder entfernen")
    pw.add_argument("aktion", choices=("status", "setzen", "entfernen", "merken", "vergessen"),
                    help="setzen = verschlüsseln oder Passwort ändern, entfernen = Verschlüsselung aus, "
                         "merken/vergessen = Passwort im macOS-Schlüsselbund (nötig für /schwaerzen)")
    pw.add_argument("--merken", action="store_true", help="beim Setzen gleich im Schlüsselbund merken")
    pw.set_defaults(func=cmd_password)

    g = sub.add_parser("gui", help="Programmfenster öffnen")
    g.add_argument("ordner", nargs="?", type=Path,
                   help=f"Ordner mit {INBOX}/, {OUTPUT}/, {ORIGINALS}/ (Standard: zuletzt gewählter Ordner)")
    g.set_defaults(func=cmd_gui)
    return p


def _add_doc_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--muster", default="alle",
                   help="Eingebaute Muster: 'alle', 'keine' oder Liste, z. B. iban,email,steuer_id")
    p.add_argument("--ocr", choices=("auto", "always", "never"), default="auto",
                   help="OCR für PDF-Seiten: auto = Scans und Bilder auf Seiten, always = jede Seite, never = nie")
    p.add_argument("--dpi", type=_dpi, default=300, help="Auflösung für OCR von PDF-Seiten (Standard: 300)")
    p.add_argument("--nur-balken", action="store_true",
                   help="Balken ohne Platzhalter-Beschriftung (Standard: [NAME_1] usw. steht im Balken)")


# --------------------------------------------------------------------------- Begriffe

def cmd_add(args) -> int:
    db = _db(args)
    for value in args.value:
        if args.art in ("auto", "number") and (problem := iban_problem(value)):
            print(f"! {value} nicht gespeichert: {problem}")
            continue
        term = db.add(value, kind=args.art, category=args.kategorie)
        if term:
            print(f"+ [{term.id}] {term.value}  ({term.kind}, {term.category})")
        else:
            print(f"= {value} ist schon vorhanden")
    return 0


def cmd_list(args) -> int:
    db = _db(args)
    terms = db.all()
    if args.kategorie:
        terms = [t for t in terms if t.category == args.kategorie.strip().upper()]
    if args.suche:
        terms = [t for t in terms if args.suche.casefold() in t.value.casefold()]
    if not terms:
        print("Keine passenden Begriffe." if (args.kategorie or args.suche)
              else "Noch keine Begriffe. Hinzufügen mit: data-black add \"Erika Mustermann\" -k NAME")
        return 0
    width = max(len(str(t.id)) for t in terms)
    for t in terms:
        print(f"[{t.id:>{width}}] {t.category:<14} {t.kind:<6} {t.value}")
    print(f"\n{len(terms)} von {len(db.all())} Begriffen · Datenbank: {args.db}")
    return 0


def cmd_remove(args) -> int:
    db = _db(args)
    for item in args.items:
        if item.isdigit():
            print(f"- [{item}] gelöscht" if db.remove(int(item)) else f"? [{item}] nicht gefunden")
            continue
        matches = db.find(item)
        for t in matches:
            db.remove(t.id)
            print(f"- [{t.id}] {t.value} gelöscht")
        if not matches:
            print(f"? „{item}“ nicht gefunden")
    return 0


def cmd_import(args) -> int:
    added, skipped = _db(args).import_csv(args.file, args.kategorie)
    print(f"{added} Einträge importiert, {skipped} waren schon vorhanden.")
    return 0


def cmd_export(args) -> int:
    count = _db(args).export_csv(args.file)
    print(f"{count} Einträge gesichert in {args.file}")
    print("Die Datei enthält deine privaten Daten – sicher aufbewahren, nicht an eine KI geben.")
    return 0


def cmd_exception_add(args) -> int:
    db = _db(args)
    for value in args.value:
        ex = db.add_exception(value)
        print(f"+ [{ex.id}] {ex.value}" if ex else f"= {value} ist schon vorhanden")
    return 0


def cmd_exception_list(args) -> int:
    exceptions = _db(args).exceptions()
    for ex in exceptions:
        print(f"[{ex.id}] {ex.value}")
    if not exceptions:
        print("Keine Ausnahmen.")
    return 0


def cmd_exception_remove(args) -> int:
    db = _db(args)
    for item in args.items:
        if item.isdigit():
            ok = db.remove_exception(int(item))
            print(f"- [{item}] gelöscht" if ok else f"? [{item}] nicht gefunden")
            continue
        matches = [ex for ex in db.exceptions() if ex.value.casefold() == " ".join(item.split()).casefold()]
        for ex in matches:
            db.remove_exception(ex.id)
            print(f"- [{ex.id}] {ex.value} gelöscht")
        if not matches:
            print(f"? „{item}“ nicht gefunden")
    return 0


def cmd_patterns(args) -> int:
    from . import ner

    for p in PATTERNS:
        missing = "  (nicht installiert – siehe README)" if p.name == "namen_ki" and not ner.available() else ""
        print(f"{p.name:<19} [{p.category}]  {p.description}{missing}")
    print("\nAuswahl beim Schwärzen: --muster alle | keine | name1,name2,…")
    return 0


# --------------------------------------------------------------------------- KI-Antworten

def cmd_restore(args) -> int:
    text = args.file.read_text(encoding="utf-8") if args.file else sys.stdin.read()
    restored, replaced, unknown = restore(text, _db(args).placeholder_map())
    if args.out:
        args.out.write_text(restored, encoding="utf-8")
        print(f"{replaced} Platzhalter ersetzt → {args.out}", file=sys.stderr)
    else:
        print(restored, end="" if restored.endswith("\n") else "\n")
    if unknown:
        print(f"Unbekannte Platzhalter: {', '.join(unknown)}", file=sys.stderr)
    return 0


def cmd_placeholders(args) -> int:
    db = _db(args)
    if args.zuruecksetzen:
        count = len(db.placeholders())
        if not args.ja:
            answer = input(f"{count} Zuordnungen löschen? Ältere KI-Antworten lassen sich danach "
                           "nicht mehr zurückübersetzen. [j/N] ")
            if answer.strip().lower() not in ("j", "ja", "y", "yes"):
                print("Nichts geändert.")
                return 0
        print(f"{db.reset_placeholders()} Zuordnungen gelöscht.")
        return 0
    entries = db.placeholders()
    if args.suche:
        needle = args.suche.casefold()
        entries = [e for e in entries if needle in e.text.casefold() or needle in e.value.casefold()]
    for e in entries:
        print(f"{e.text:<24} {e.value}")
    if not entries:
        print("Noch keine Platzhalter vergeben." if not args.suche else "Keine passenden Einträge.")
    return 0


def cmd_password(args) -> int:
    if args.aktion == "vergessen":
        dbmod.forget_password(args.db)
        print("Passwort aus dem Schlüsselbund entfernt.")
        return 0
    db = _db(args)
    if args.aktion == "status":
        if not db.encrypted:
            print("Die Datenbank ist NICHT verschlüsselt.  Einschalten: data-black passwort setzen")
        else:
            remembered = dbmod.keychain_password(args.db) is not None
            print("Die Datenbank ist mit einem Passwort verschlüsselt (AES-256-GCM).")
            print("Passwort im Schlüsselbund: " + ("ja" if remembered else "nein – /schwaerzen kann sie nicht öffnen"))
    elif args.aktion == "setzen":
        changed = db.encrypted
        password = _ask_new_password()
        db.set_password(password)
        if args.merken or (changed and dbmod.keychain_password(args.db) is not None):
            dbmod.remember_password(args.db, password)
        print("Passwort geändert." if changed else "Datenbank ist jetzt verschlüsselt.")
    elif args.aktion == "entfernen":
        db.remove_password()
        dbmod.forget_password(args.db)
        print("Verschlüsselung entfernt – die Datenbank ist wieder eine normale Datei.")
    elif args.aktion == "merken":
        db.remember_in_keychain()
        print("Passwort im macOS-Schlüsselbund gemerkt – DiB und /schwaerzen öffnen die Datenbank jetzt ohne Nachfrage.")
    return 0


def cmd_gui(args) -> int:
    from .gui import main as gui_main

    gui_main(args.db, args.ordner.resolve() if args.ordner else None)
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
    matcher = build_matcher(_db(args), args.muster)
    found_any = False
    for path in _collect(args.inputs):
        report = process(path, matcher, None, None, ocr=args.ocr, dpi=args.dpi)
        print(f"\n{path}")
        if report.ocr_pages:
            print(f"  (OCR auf Seite {', '.join(map(str, report.ocr_pages))})")
        for f in report.findings:
            print(f"  S.{f.page:<3} {f.category:<18} {f.value}")
        for w in report.warnings:
            print(f"  ⚠ {w}")
        if not report.findings:
            print("  keine Treffer")
        if hints := name_suggestions(report.texts, matcher):
            print(f"  ? mögliche weitere Namen (nicht geschwärzt): {', '.join(hints)}")
        found_any = found_any or bool(report.findings)
    return FOUND if found_any else 0


def cmd_redact(args) -> int:
    db = _db(args)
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
                             namer=db.placeholder, labels=not args.nur_balken)
        except Exception as exc:
            _discard(out, text_out)
            print(f"✗ {path}: {exc}", file=sys.stderr)
            exit_code = 1
            continue
        _print_report(report)
        if not report.ok:
            # Eine unvollständig geschwärzte Datei darf nicht liegen bleiben.
            _discard(out, text_out)
            print("    → Ausgabe verworfen.", file=sys.stderr)
            exit_code = 2
    return exit_code


def cmd_inbox(args) -> int:
    db = _db(args)
    matcher = build_matcher(db, args.muster)
    base = args.ordner.resolve()
    if not args.beobachten:
        return 2 if _inbox_once(args, db, matcher, base).failed else 0

    print(f"Beobachte {base / INBOX} – neue Dateien werden automatisch geschwärzt. Ende mit Ctrl+C.")
    failed: dict[Path, tuple[int, float]] = {}
    previous: dict[Path, tuple[int, float]] = {}
    while True:
        current = snapshot(base)
        # Fehlgeschlagene Dateien erst wieder versuchen, wenn sie sich geändert haben.
        failed = {f: sig for f, sig in failed.items() if current.get(f) == sig}
        ready = {f: sig for f, sig in current.items() if f not in failed}
        # Nur Dateien verarbeiten, die seit dem letzten Blick unverändert sind (fertig kopiert).
        if ready and all(previous.get(f) == sig for f, sig in ready.items()):
            result = _inbox_once(args, db, matcher, base, ignore=frozenset(failed))
            # Fehlgeschlagene und nicht unterstützte Dateien nur einmal melden.
            for rel in [rel for rel, _ in result.failed] + result.skipped:
                path = base / INBOX / rel
                if path in current:
                    failed[path] = current[path]
            previous = {}
        else:
            previous = current
        time.sleep(max(1, args.intervall))


def cmd_folder(args) -> int:
    """Ausgabe ohne gefundene Werte und ohne ursprüngliche Dateinamen – sie wird ggf. von einer KI gelesen."""
    folder = args.ordner.resolve()
    if not folder.is_dir():
        raise ValueError(f"Kein Ordner: {args.ordner}")
    if args.wiederherstellen:
        restored = restore_folder(folder)
        print(f"{restored.restored} Original(e) zurückgelegt, {restored.removed} geschwärzte Fassung(en) entfernt.")
        for rel in restored.kept:
            print(f"  ! {rel} wurde nach dem Schwärzen verändert und bleibt liegen")
        return 0
    db = _db(args)
    matcher = build_matcher(db, args.muster)
    if not db.all() and args.muster != "keine":
        print("Hinweis: Die Begriffs-Datenbank ist leer – nur eingebaute Muster sind aktiv.")
    result = redact_folder(folder, matcher, db.placeholder, ocr=args.ocr, dpi=args.dpi, labels=not args.nur_balken,
                           on_file=lambda rel, i, n: print(f"… [{i}/{n}] {rel}", flush=True))
    for rel, report in result.done:
        counts = ", ".join(f"{n}× {c}" for c, n in sorted(report.counts().items())) or "keine Treffer"
        print(f"✓ {rel}: {counts}")
        for w in report.warnings:
            print(f"    ⚠ {w}")
    for rel, reason in result.failed:
        print(f"✗ {rel}: {reason} – Original liegt nur in {ORIGINALS_DIR}/, NICHT öffnen")
    print(f"\n{len(result.done)} geschwärzt, {len(result.failed)} fehlgeschlagen, "
          f"{len(result.already)} waren schon geschwärzt. Originale: {ORIGINALS_DIR}/")
    if result.unchecked:
        # Nur Endungen und Anzahl – Dateinamen könnten private Daten enthalten.
        kinds = ", ".join(f"{n}× {suffix}" for suffix, n in sorted(result.unchecked.items()))
        print(f"⚠ Nicht geschwärzt (anderes Format): {kinds} – können private Daten enthalten, NICHT öffnen. "
              "Als PDF speichern und erneut schwärzen; CSV/TXT/MD gehen über die Inbox von DiB.")
    return 2 if result.failed else 0


def _inbox_once(args, db: TermDB, matcher, base: Path, ignore: frozenset[Path] = frozenset()) -> InboxResult:
    result = run_inbox(base, matcher, text=not args.ohne_text, ocr=args.ocr, dpi=args.dpi,
                       on_file=lambda rel, i, n: print(f"… [{i}/{n}] {rel}", flush=True),
                       namer=db.placeholder, ignore=ignore, labels=not args.nur_balken)
    for report in result.done:
        counts = ", ".join(f"{n}× {c}" for c, n in sorted(report.counts().items())) or "keine Treffer"
        print(f"✓ {report.path}: {counts}")
        for w in report.warnings:
            print(f"    ⚠ {w}")
    for rel, reason in result.failed:
        print(f"✗ {rel}: {reason} – bleibt in {INBOX}/", file=sys.stderr)
    for rel in result.skipped:
        print(f"– {rel}: Format nicht unterstützt{_pdf_hint(rel)} – bleibt in {INBOX}/")
    if not (result.done or result.failed or result.skipped):
        if not args.beobachten:
            print(f"{INBOX}/ ist leer. Dateien hineinlegen: {base / INBOX}")
    else:
        checks = sum(1 for r in result.done if r.warnings)
        print(f"\n{len(result.done)} fertig → {base / OUTPUT}"
              + (f", davon {checks} bitte selbst ansehen (⚠)" if checks else "")
              + (f", {len(result.failed)} fehlgeschlagen" if result.failed else ""))
    if args.paket and result.done and (bundle := write_bundle(base, result.done)):
        print(f"KI-Paket: {bundle}")
    return result


def _discard(*paths: Path | None) -> None:
    for p in paths:
        if p is not None:
            p.unlink(missing_ok=True)


def _pdf_hint(path: Path) -> str:
    return " (bitte als PDF speichern)" if path.suffix.lower() in OTHER_DOCUMENT_SUFFIXES else ""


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
        print("    ⚠ ACHTUNG – nach dem Schwärzen noch gefunden:")
        for f in report.residual:
            print(f"      S.{f.page} {f.category}")
    if report.shifted:
        print(f"    ⚠ ACHTUNG – Text verrutscht auf Seite {', '.join(map(str, report.shifted))}"
              " (PyMuPDF-Version prüfen)")


if __name__ == "__main__":
    sys.exit(main())
