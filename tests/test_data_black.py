import shutil
import time
from pathlib import Path

import pymupdf
import pytest
from hypothesis import given, strategies as st
from PIL import Image, ImageDraw, ImageFont, ImageOps

from data_black.cli import main
from data_black.db import Term, TermDB, guess_kind
from data_black.matcher import Matcher, with_placeholders
from data_black.patterns import PATTERNS, steuer_id_ok
from data_black.redact import process

IBAN = "DE89 3704 0044 0532 0130 00"  # offizielle Beispiel-IBAN
needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract fehlt")


def make_steuer_id(prefix: str) -> str:
    return next(prefix + str(d) for d in range(10) if steuer_id_ok(prefix + str(d)))


STEUER_ID = make_steuer_id("8609574271")


def terms(*specs):
    return [Term(i, v, guess_kind(v), cat) for i, (v, cat) in enumerate(specs, 1)]


def all_text(path: Path) -> str:
    with pymupdf.open(path) as doc:
        return "\n".join(page.get_text() for page in doc)


@pytest.fixture
def sample_pdf(tmp_path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    lines = [
        "Einkommensteuerbescheid 2025",
        "Herrn Max Mustermann, Musterstraße 12, 12345 Musterstadt",
        f"Steuer-ID: {STEUER_ID[:2]} {STEUER_ID[2:5]} {STEUER_ID[5:8]} {STEUER_ID[8:]}",
        "Steuernummer: 123/456/78901",
        f"Erstattung auf IBAN {IBAN}",
        "Kundennummer: 4711-0815-42",
        "Bruttoarbeitslohn 45.000,00 EUR, Erstattung 1.234,56 EUR am 01.02.2026",
        "Rückfragen: max.mustermann@example.com oder 030 1234567",
    ]
    for i, line in enumerate(lines):
        page.insert_text((50, 72 + 20 * i), line, fontsize=11)
    page.insert_text((50, 300), "Ehepartnerin: Erika", fontsize=11)
    page.insert_text((50, 316), "Mustermann", fontsize=11)
    doc.set_metadata({"author": "Max Mustermann"})
    path = tmp_path / "bescheid.pdf"
    doc.save(path)
    return path


def test_guess_kind():
    assert guess_kind("DE89 3704 0044") == "number"
    assert guess_kind("4711-0815-42") == "number"
    assert guess_kind("Max Mustermann") == "text"
    assert guess_kind("Musterstraße 12") == "text"


def test_number_terms_ignore_separators():
    m = Matcher(terms(("47110815", "KUNDE")))
    text = "Nr. 4711 0815 und 4711-0815 und 47110815, nicht 547110815"
    assert [x.text(text) for x in m.find(text)] == ["4711 0815", "4711-0815", "47110815"]


def test_number_terms_tolerate_ocr_lookalikes():
    m = Matcher(terms(("4711 0815", "KUNDE")))
    assert len(m.find("Kunde 47l1 O8I5")) == 1


def test_text_terms_word_boundaries_and_line_breaks():
    m = Matcher(terms(("Max Mustermann", "NAME"), ("Max", "NAME")))
    text = "Maximal, MAX\nMUSTERMANN, Max."
    assert [x.text(text) for x in m.find(text)] == ["MAX\nMUSTERMANN", "Max"]


def test_patterns_keep_amounts_and_dates():
    m = Matcher([], PATTERNS)
    text = "Betrag 45.000,00 EUR, 1.234,56 EUR, am 01.02.2026, Az. 2025-12, PLZ 12345"
    assert m.find(text) == []


def test_patterns_find_identifiers():
    m = Matcher([], PATTERNS)
    text = f"IBAN {IBAN} BIC COBADEFFXXX, ID {STEUER_ID}, St.-Nr. 12/345/67890, a.b@c.de, +49 30 1234567"
    cats = [x.category for x in m.find(text)]
    assert cats == ["IBAN", "STEUER_ID", "STEUERNUMMER", "EMAIL", "TELEFON"]


def test_invalid_checksums_are_ignored():
    m = Matcher([], PATTERNS)
    wrong_id = STEUER_ID[:-1] + str((int(STEUER_ID[-1]) + 1) % 10)
    assert m.find(f"DE89 3704 0044 0532 0130 01 und {wrong_id}") == []


def test_placeholders_are_consistent():
    m = Matcher(terms(("Max Mustermann", "NAME"), ("Erika Mustermann", "NAME")))
    text = "Max Mustermann und Erika Mustermann; MAX MUSTERMANN"
    assert with_placeholders(text, m.find(text)) == "[NAME_1] und [NAME_2]; [NAME_1]"


def test_pdf_redaction_removes_text_but_keeps_amounts(sample_pdf, tmp_path):
    m = Matcher(terms(("Max Mustermann", "NAME"), ("Erika Mustermann", "NAME"),
                      ("Musterstraße 12", "ADRESSE"), ("4711081542", "KUNDE")), PATTERNS)
    out = tmp_path / "out.pdf"
    txt = tmp_path / "out.txt"
    report = process(sample_pdf, m, out, txt)

    assert report.residual == []
    text = all_text(out)
    for secret in ("Mustermann", "Musterstraße", STEUER_ID[8:], "123/456/78901", "0532", "4711", "example.com"):
        assert secret not in text, secret
    for kept in ("Einkommensteuerbescheid 2025", "45.000,00", "1.234,56", "01.02.2026", "Ehepartnerin"):
        assert kept in text, kept
    assert "Mustermann" not in str(pymupdf.open(out).metadata)

    export = txt.read_text()
    assert "Herrn [NAME_1], [ADRESSE_1]" in export
    assert "[IBAN]" in export and "[KUNDE_1]" in export and "45.000,00" in export


def test_pattern_hits_without_number():
    """Muster-Treffer ohne Nummer, Datenbank-Begriffe nummeriert und vorrangig, Grußformeln kein Name."""
    from data_black import ner
    from data_black.db import restore

    if not ner.available():
        pytest.skip("spaCy-Modell fehlt")
    db_terms = terms(("Mustermann", "NAME"))
    m = Matcher(db_terms, PATTERNS)
    text = (f"Herr Max Mustermann, IBAN {IBAN}\nSteuerberaterin Anna Schmidt\n"
            "Mit freundlichen Grüßen\nFreundliche Grüße")
    out = with_placeholders(text, m.find(text))
    assert out == ("Herr [NAME_1], IBAN [IBAN]\nSteuerberaterin [NAME]\n"
                   "Mit freundlichen Grüßen\nFreundliche Grüße")
    assert restore(out, {"[NAME_1]": "Mustermann"})[0].startswith("Herr Mustermann")


def test_redaction_rect_does_not_eat_neighbours(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "A-4711-B 9999", fontsize=11)
    src = tmp_path / "n.pdf"
    doc.save(src)
    process(src, Matcher(terms(("4711", "X"))), tmp_path / "o.pdf", None, labels=False)
    text = all_text(tmp_path / "o.pdf")
    assert "4711" not in text
    assert text.split() == ["A-", "-B", "9999"]  # Lücke statt Ziffern, Nachbarn bleiben


def test_filled_form_fields_are_redacted(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    w = pymupdf.Widget()
    w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w.field_name = "name"
    w.rect = pymupdf.Rect(50, 50, 300, 70)
    w.field_value = "Max Mustermann"
    page.add_widget(w)
    src = tmp_path / "formular.pdf"
    doc.save(src)

    out = tmp_path / "o.pdf"
    process(src, Matcher(terms(("Mustermann", "NAME"))), out, None)
    with pymupdf.open(out) as res:
        assert "Mustermann" not in res[0].get_text()
        assert not list(res[0].widgets())


def test_rotated_page(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), "Name: Max Mustermann, Betrag 100,00", fontsize=11)
    page.set_rotation(90)
    src = tmp_path / "rot.pdf"
    doc.save(src)
    out = tmp_path / "o.pdf"
    process(src, Matcher(terms(("Max Mustermann", "NAME"))), out, None)
    text = all_text(out)
    assert "Mustermann" not in text and "Betrag 100,00" in text


def _render(lines, path, size=(1400, 500)):
    img = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 40)
    except OSError:
        font = ImageFont.load_default(size=40)
    for i, line in enumerate(lines):
        draw.text((60, 60 + 80 * i), line, fill="black", font=font)
    img.save(path)
    return path


@needs_tesseract
def test_image_redaction(tmp_path):
    src = _render(["Max Mustermann", f"IBAN {IBAN}", "Betrag 1.234,56 EUR"], tmp_path / "foto.png")
    out = tmp_path / "o.png"
    report = process(src, Matcher(terms(("Max Mustermann", "NAME")), PATTERNS), out, tmp_path / "o.txt")
    assert {f.category for f in report.findings} == {"NAME", "IBAN"}
    assert report.residual == []
    assert "1.234,56" in (tmp_path / "o.txt").read_text()


@needs_tesseract
def test_scanned_pdf_uses_ocr(tmp_path):
    png = _render(["Herr Max Mustermann", "Betrag 1.234,56 EUR"], tmp_path / "scan.png")
    doc = pymupdf.open()
    page = doc.new_page(width=1400 * 0.36, height=500 * 0.36)
    page.insert_image(page.rect, filename=str(png))
    src = tmp_path / "scan.pdf"
    doc.save(src)

    out = tmp_path / "o.pdf"
    report = process(src, Matcher(terms(("Max Mustermann", "NAME"))), out, None)
    assert report.ocr_pages == [1]
    assert [f.category for f in report.findings] == ["NAME"]
    assert report.residual == []


def test_cli_roundtrip(sample_pdf, tmp_path, capsys):
    db = str(tmp_path / "t.db")
    assert main(["--db", db, "add", "Max Mustermann", "-k", "name"]) == 0
    assert main(["--db", db, "add", "Max Mustermann", "-k", "name"]) == 0
    assert "schon vorhanden" in capsys.readouterr().out
    assert (tmp_path / "t.db").stat().st_mode & 0o077 == 0

    assert main(["--db", db, "redact", str(sample_pdf), "-o", str(tmp_path / "res"), "--text"]) == 0
    out = tmp_path / "res" / "bescheid_geschwaerzt.pdf"
    assert "Max Mustermann" not in all_text(out)
    assert "[NAME_1]" in (tmp_path / "res" / "bescheid_geschwaerzt.txt").read_text()


# --------------------------------------------------------------------------- Positionen

def test_remaining_text_keeps_its_position(sample_pdf, tmp_path):
    """Regression: PyMuPDF 2.x schob den Rest der Zeile unter den Balken."""
    out = tmp_path / "o.pdf"
    report = process(sample_pdf, Matcher(terms(("Musterstraße 12", "ADRESSE"))), out, None)
    assert report.shifted == []
    with pymupdf.open(sample_pdf) as a, pymupdf.open(out) as b:
        assert b[0].search_for("12345 Musterstadt")[0].x0 == pytest.approx(
            a[0].search_for("12345 Musterstadt")[0].x0, abs=0.5)


def test_shift_detection(sample_pdf, tmp_path):
    from data_black.redact import Report, _verify_pdf

    report = Report(sample_pdf)
    _verify_pdf(sample_pdf, Matcher([]), report, 300, {0: [("E", 50.0, 60.2)]}, {0: []})
    assert report.shifted == []
    _verify_pdf(sample_pdf, Matcher([]), report, 300, {0: [("E", 80.0, 60.2)]}, {0: []})
    assert report.shifted == [1]


# --------------------------------------------------------------------------- Inbox

def test_inbox_workflow(sample_pdf, tmp_path):
    from data_black.inbox import run_inbox

    base = tmp_path / "ablage"
    (base / "inbox" / "2025").mkdir(parents=True)
    shutil.copy(sample_pdf, base / "inbox" / "2025" / "bescheid.pdf")
    (base / "inbox" / "notiz.docx").write_text("x")

    m = Matcher(terms(("Max Mustermann", "NAME")), PATTERNS)
    result = run_inbox(base, m)

    assert [str(r.path) for r in result.done] == ["2025/bescheid.pdf"]
    assert [str(p) for p in result.skipped] == ["notiz.docx"]
    assert (base / "originals" / "2025" / "bescheid.pdf").read_bytes() == sample_pdf.read_bytes()
    assert "Max Mustermann" not in all_text(base / "output" / "2025" / "bescheid.pdf")
    assert "[NAME_1]" in (base / "output" / "2025" / "bescheid.txt").read_text()
    assert not (base / "inbox" / "2025").exists()
    assert (base / "inbox" / "notiz.docx").exists()

    # Gleicher Dateiname nochmal: nichts wird überschrieben.
    shutil.copy(sample_pdf, base / "inbox" / "bescheid.pdf")
    (base / "output" / "bescheid.pdf").write_text("alt")
    run_inbox(base, m)
    assert (base / "output" / "bescheid.pdf").read_text() == "alt"
    assert (base / "output" / "bescheid (2).pdf").exists()
    assert (base / "originals" / "bescheid.pdf").exists()


def test_inbox_keeps_original_when_verification_fails(sample_pdf, tmp_path, monkeypatch):
    from data_black import inbox

    base = tmp_path / "ablage"
    (base / "inbox").mkdir(parents=True)
    shutil.copy(sample_pdf, base / "inbox" / "bescheid.pdf")

    def broken(path, matcher, out, text_out, **kw):
        out.write_text("halbfertig")
        r = inbox.Report(path, out, text_out)
        r.shifted = [1]
        return r

    monkeypatch.setattr(inbox, "process", broken)
    result = inbox.run_inbox(base, Matcher([], PATTERNS))
    assert "verrutscht" in result.failed[0][1]
    assert (base / "inbox" / "bescheid.pdf").exists()
    assert list((base / "output").iterdir()) == []
    assert list((base / "originals").iterdir()) == []


def test_inbox_cli_on_empty_folder(tmp_path, capsys):
    assert main(["--db", str(tmp_path / "t.db"), "inbox", str(tmp_path)]) == 0
    assert "ist leer" in capsys.readouterr().out
    assert {p.name for p in tmp_path.iterdir()} >= {"inbox", "output", "originals"}


# --------------------------------------------------------------------------- GUI

def test_split_entries():
    from data_black.gui import split_entries

    assert split_entries(" Max Mustermann; Erika ;;\nMusterstraße 12;Max Mustermann ") == [
        "Max Mustermann", "Erika", "Musterstraße 12"]
    assert split_entries(" ; \n ") == []


def test_split_name_parts():
    from data_black.gui import split_name_parts

    assert split_name_parts("Friedemann Lehmann") == (["Friedemann", "Lehmann"], [])
    assert split_name_parts("Dr. Max von Lehmann") == (["Lehmann"], ["Dr", "Max", "von"])
    assert split_name_parts("Lehmann") == ([], [])


@pytest.fixture
def app(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from data_black import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Kein Display")
    root.withdraw()
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: None)
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: None)
    application = gui.App(root, tmp_path / "g.db", tmp_path / "ablage")
    yield application
    try:
        root.destroy()
    except tk.TclError:
        pass


def rows(tree):
    return [tuple(tree.item(i, "values")) for i in tree.get_children()]


def test_gui_add_with_name_split_and_delete(app):
    t = app.terms
    t.input.insert("1.0", "Friedemann Lehmann; 4711-0815-42; Max Mustermann")
    t.category.set("name")
    t.add()
    assert sorted(v for _, _, v in rows(t.tree)) == [
        "4711-0815-42", "Friedemann", "Friedemann Lehmann", "Lehmann", "Max Mustermann", "Mustermann"]
    assert "zu kurz für einzeln: Max" in app.status.cget("text")
    assert t.input.get("1.0", "end").strip() == ""

    # Ohne Häkchen und bei anderen Kategorien wird nicht aufgeteilt.
    t.split_names.set(False)
    t.input.insert("1.0", "Erika Musterfrau")
    t.add()
    t.split_names.set(True)
    t.category.set("ADRESSE")
    t.input.insert("1.0", "Musterstraße 12")
    t.add()
    values = [v for _, _, v in rows(t.tree)]
    assert "Erika Musterfrau" in values and "Musterfrau" not in values
    assert "Musterstraße 12" in values and "Musterstraße" not in values

    t.filter.set("4711")
    t.tree.selection_set(t.tree.get_children())
    t.delete_selected()
    t.filter.set("")
    assert "4711-0815-42" not in [v for _, _, v in rows(t.tree)]


def test_gui_invalid_regex_stays_in_input(app):
    t = app.terms
    t.input.insert("1.0", "Az\\. \\d+; [kaputt")
    t.kind.set("Regex")
    t.add()
    assert "fehlerhaft" in app.status.cget("text")
    assert t.input.get("1.0", "end").strip() == "[kaputt"


def test_gui_edit_term(app):
    t = app.terms
    term = app.db.add("Bemman", category="NAME")
    app.data_changed()
    assert t.save_edit(term.id, "Lehmann", "Text", "name")
    assert rows(t.tree) == [("NAME", "Text", "Lehmann")]
    other = app.db.add("Meier", category="NAME")
    assert not t.save_edit(other.id, "Lehmann", "Text", "NAME")  # schon vorhanden


def test_gui_keyboard_and_quit(app, monkeypatch):
    from data_black import gui

    t = app.terms
    # Tastendrücke erreichen ein verstecktes Fenster nicht – Handler direkt prüfen.
    assert t.input.bind("<Tab>") and t.input.bind("<Shift-Tab>")

    t.input.insert("1.0", "Max Mustermann; Erika Mustermann")
    t.category.set("PRIVAT")
    assert t._submit_from_options() == "break"
    assert len(t.tree.get_children()) == 2

    t.input.insert("1.0", "ungespeichert")
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: False)
    app.quit()
    assert app.root.winfo_exists()
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
    app.quit()
    with pytest.raises(Exception):
        app.root.winfo_exists()


def _menu_labels(menu):
    return [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) == "command"]


def test_gui_choice_menus_instead_of_combobox(app):
    """Regression: ttk.Combobox blockierte unter macOS nach der Auswahl das ganze Fenster."""
    from tkinter import ttk

    def all_widgets(w):
        yield w
        for child in w.winfo_children():
            yield from all_widgets(child)

    assert not [w for w in all_widgets(app.root) if isinstance(w, ttk.Combobox)]

    t = app.terms
    labels = _menu_labels(t.category.menu)
    assert labels[:2] == ["NAME", "ADRESSE"]
    t.category.menu.invoke(1)
    assert t.category.get() == "ADRESSE"
    t.kind.menu.invoke(1)
    assert t.kind.get() == "Text"
    t.input.insert("1.0", "Musterweg 7")
    t.add()
    assert ("ADRESSE", "Text", "Musterweg 7") in rows(t.tree)

    # Eigene Kategorie eintippen und danach in der Liste wiederfinden
    t.category.set("Arbeitgeber Alt")
    t.input.insert("1.0", "Muster AG")
    t.add()
    labels = _menu_labels(t.category.menu)
    assert "ARBEITGEBER_ALT" in labels


def test_gui_exceptions_tab(app):
    app.db.add("Meier", category="NAME")
    app.exceptions.input.insert(0, "Maier; Lehmann GmbH")
    app.exceptions.add()
    assert sorted(v for (v,) in rows(app.exceptions.tree)) == ["Lehmann GmbH", "Maier"]
    # Ausnahme wirkt sofort im Testfeld
    _set_test_text(app, "Meier und Maier", ocr=True)
    assert [r[1] for r in rows(app.test.hits)] == ["Meier"]
    app.exceptions.tree.selection_set(app.exceptions.tree.get_children())
    app.exceptions.delete_selected()
    _set_test_text(app, "Meier und Maier", ocr=True)
    assert [r[1] for r in rows(app.test.hits)] == ["Meier", "Maier"]


def _set_test_text(app, text, ocr=False):
    app.test.input.delete("1.0", "end")
    app.test.input.insert("1.0", text)
    app.test.ocr.set(ocr)
    app.test.update_preview()


def test_gui_test_tab(app):
    app.db.add("Lehmann", category="NAME")
    app.data_changed()
    _set_test_text(app, f"Herr Lehrnann, IBAN {IBAN}, Betrag 1.234,56")
    assert [r[0] for r in rows(app.test.hits)] == ["IBAN"]
    _set_test_text(app, f"Herr Lehrnann, IBAN {IBAN}, Betrag 1.234,56", ocr=True)
    found = rows(app.test.hits)
    assert [r[:2] for r in found] == [("NAME", "Lehrnann"), ("IBAN", IBAN)]
    assert "Begriff „Lehmann“" in found[0][2]
    assert app.test.output.get("1.0", "end").strip() == "Herr [NAME_1], IBAN [IBAN], Betrag 1.234,56"
    assert app.test.input.tag_ranges("hit")


def test_gui_redact_tab(app, sample_pdf):
    app.db.add("Max Mustermann", category="NAME")
    app.data_changed()
    tab = app.redact
    tab.refresh_waiting()
    assert str(tab.start.cget("state")) == "disabled"
    (app.base / "inbox").mkdir(parents=True)
    shutil.copy(sample_pdf, app.base / "inbox" / "bescheid.pdf")
    (app.base / "inbox" / "notiz.docx").write_text("x")
    tab.refresh_waiting()
    assert "2 Datei(en)" in tab.waiting.cget("text")

    # Dateien hinzufügen kopiert – das Original bleibt erhalten
    extra = app.base / "extern.pdf"
    shutil.copy(sample_pdf, extra)
    tab.copy_to_inbox([extra, extra])
    assert extra.exists()
    assert sorted(p.name for p in (app.base / "inbox").iterdir()) == [
        "bescheid.pdf", "extern (2).pdf", "extern.pdf", "notiz.docx"]
    for name in ("extern.pdf", "extern (2).pdf"):
        (app.base / "inbox" / name).unlink()

    tab.run()
    deadline = time.time() + 60
    while tab.running and time.time() < deadline:
        app.root.update()
        time.sleep(0.05)
    assert not tab.running
    result = {r[1]: r for r in rows(tab.results)}
    assert result["bescheid.pdf"][0] == "✓" and "NAME" in result["bescheid.pdf"][2]
    assert result["notiz.docx"][0] == "–"
    assert (app.base / "output" / "bescheid.pdf").exists()
    assert (app.base / "originals" / "bescheid.pdf").exists()
    assert "1 fertig" in tab.summary.cget("text")


def test_gui_restore_tab(app):
    app.db.placeholder("NAME", "begriff:1", "Friedemann Lehmann")
    app.db.placeholder("IBAN", "de89", IBAN)
    app.restore.input.insert("1.0", "Für [NAME_1] geht die Erstattung auf [IBAN_1]. [NAME_7]?")
    app.restore.update_output()
    assert app.restore.output.get("1.0", "end").strip() == (
        f"Für Friedemann Lehmann geht die Erstattung auf {IBAN}. [NAME_7]?")
    assert "2 Platzhalter ersetzt" in app.restore.info.cget("text")
    assert "[NAME_7]" in app.restore.info.cget("text")
    app.restore.copy()
    assert app.root.clipboard_get().startswith("Für Friedemann Lehmann")


# --------------------------------------------------------------------------- Unscharfe Suche

def found(term_values, text, ocr=False, patterns=()):
    m = Matcher(terms(*[(v, "X") for v in term_values]), patterns)
    return [x.text(text) for x in m.find(text, ocr)]


@pytest.mark.parametrize("text", ["Müller", "Mueller", "Muller", "MÜLLER", "MUELLER"])
def test_umlaut_variants(text):
    assert found(["Müller"], text) == [text]
    assert found(["Mueller"], text) == [text]


def test_sharp_s_variants():
    assert found(["Musterstraße 12"], "Musterstrasse 12, MUSTERSTRASSE 12") == [
        "Musterstrasse 12", "MUSTERSTRASSE 12"]


@pytest.mark.parametrize("text", ["Lehrnann", "Lchmann", "Lehmamn", "Lehman", "LEHMANN", "Lehmanns"])
def test_ocr_errors_in_names(text):
    assert found(["Lehmann"], text, ocr=True) == [text]


def test_ocr_tolerance_only_for_scans():
    assert found(["Lehmann"], "Lehrnann") == []


def test_ocr_full_name_with_errors_in_both_words():
    text = "Herrn Friedernann Lehrnann, wohnhaft"
    assert found(["Friedemann Lehmann"], text, ocr=True) == ["Friedernann Lehrnann"]


@pytest.mark.parametrize("term,text", [
    ("Lehmann", "Hermann"),    # zwei Unterschiede
    ("Kurt", "Kurs"),          # kurze Wörter bleiben exakt
    ("Anna", "Bank"),
    ("Martha", "Martina"),
])
def test_ocr_tolerance_does_not_overreach(term, text):
    assert found([term], text, ocr=True) == []


def test_ocr_number_with_wrong_digit():
    assert found(["4711081542"], "Kd-Nr. 4711O81S42") == ["4711O81S42"]  # O/S-Verwechslung immer
    assert found(["4711081542"], "Kd-Nr. 4711081342") == []
    assert found(["4711081542"], "Kd-Nr. 4711081342", ocr=True) == ["4711081342"]


def test_ocr_amounts_and_dates_stay():
    text = ("Bruttoarbeitslohn 45.000,00 EUR Lohnsteuer 5.123,00 EUR Solidaritätszuschlag 0,00 "
            "Kirchensteuer 412,07 vom 01.02.2026 bis 31.12.2026 Steuerklasse 1 Kinderfreibetrag 0,5")
    assert found(["Friedemann Lehmann", "Lehmann", "4711081542"], text, ocr=True, patterns=PATTERNS) == []


def test_ocr_iban_and_steuer_id_without_valid_checksum():
    bad_iban = "DE89 3704 0044 0532 0130 01"
    bad_id = STEUER_ID[:-1] + str((int(STEUER_ID[-1]) + 1) % 10)
    text = f"IBAN {bad_iban} ID {bad_id}"
    assert found([], text, patterns=PATTERNS) == []
    assert found([], text, ocr=True, patterns=PATTERNS) == [bad_iban, bad_id]


def test_ocr_placeholder_same_for_misread_variants():
    m = Matcher(terms(("Lehmann", "NAME")))
    text = "Lehmann und Lehrnann"
    assert with_placeholders(text, m.find(text, ocr=True)) == "[NAME_1] und [NAME_1]"


@pytest.mark.parametrize("text,expected", [
    ("IBAN DES9 3704 0044 0532 0130 00", "DES9 3704 0044 0532 0130 00"),
    ("IBAN DEEP 1704 0044 0532 0130 00", "DEEP 1704 0044 0532 0130 00"),
    ("IBAN DED 3704 0044 0532 6139.00", "DED 3704 0044 0532 6139.00"),
    ("IBAN DE89 3704 0044 0533 130% -", "DE89 3704 0044 0533 130%"),
])
def test_ocr_misread_iban(text, expected):
    assert found([], text, ocr=True, patterns=PATTERNS) == [expected]


def test_ocr_misread_steuer_id():
    text = f"Identifikationsnummer {STEUER_ID[:2]} O{STEUER_ID[3:5]} {STEUER_ID[5:8]} 7l9"
    assert len(found([], text, ocr=True, patterns=PATTERNS)) == 1


def test_ocr_patterns_ignore_uppercase_tax_text():
    text = ("LOHNSTEUERBESCHEINIGUNG 2025 STEUERKLASSE III EUR 45 000 00 BRUTTO 1.234,56 "
            "AZ 2025 12 345 ST 1234 5678 KIST RK 412,07 SV-BRUTTO RV 45.000,00")
    assert found([], text, ocr=True, patterns=PATTERNS) == []


@needs_tesseract
def test_bad_scan_quality_warns(tmp_path):
    from PIL import ImageFilter

    src = _render(["Herrn Max Mustermann", "Betrag 1.234,56 EUR"], tmp_path / "gut.png")
    report = process(src, Matcher(terms(("Mustermann", "NAME"))), None, None)
    assert report.warnings == []

    img = Image.open(src).convert("L")
    small = img.resize((img.width // 4, img.height // 4)).filter(ImageFilter.GaussianBlur(1.2))
    small.resize(img.size).save(tmp_path / "schlecht.png")
    report = process(tmp_path / "schlecht.png", Matcher(terms(("Mustermann", "NAME"))), None, None)
    assert report.warnings and ("Scanqualität" in report.warnings[0] or "kein Text" in report.warnings[0])


@needs_tesseract
def test_multiple_ocr_passes_count_each_spot_once(tmp_path):
    src = _render(["Herrn Max Mustermann", "Betrag 1.234,56 EUR"], tmp_path / "foto.png")
    report = process(src, Matcher(terms(("Max Mustermann", "NAME"))), tmp_path / "o.png", None)
    assert [f.category for f in report.findings] == ["NAME"]
    assert report.residual == []


# --------------------------------------------------------------------------- Ausnahmen, Platzhalter, CSV

def test_exceptions_in_matcher():
    m = Matcher(terms(("Meier", "NAME"), ("Lehmann", "NAME")), exceptions=["Maier", "Lehmann GmbH"])
    text = "Meier, Maier, Herr Lehmann, LEHMANN  GmbH"
    assert [x.text(text) for x in m.find(text, ocr=True)] == ["Meier", "Lehmann"]


def test_placeholders_stable_across_documents(tmp_path):
    db = TermDB(tmp_path / "t.db")
    first = db.placeholder("NAME", "begriff:1", "Friedemann Lehmann")
    assert db.placeholder("NAME", "begriff:2", "Erika Lehmann") == "[NAME_2]"
    assert db.placeholder("IBAN", "de89", IBAN) == "[IBAN_1]"
    db.close()
    db = TermDB(tmp_path / "t.db")  # neu geöffnet: gleiche Nummern
    assert db.placeholder("NAME", "begriff:1", "Friedemann Lehmann") == first == "[NAME_1]"
    assert db.placeholder_map()["[NAME_2]"] == "Erika Lehmann"


def test_restore():
    from data_black.db import restore

    text, n, unknown = restore("[NAME_1] und [NAME_1], [KONTO_2] [X]", {"[NAME_1]": "Max"})
    assert (text, n, unknown) == ("Max und Max, [KONTO_2] [X]", 2, ["[KONTO_2]"])


def test_restore_uses_database_value_not_ocr_misreading():
    db_terms = terms(("Lehmann", "NAME"))
    m = Matcher(db_terms)
    mapping = {}

    def namer(category, key, value):
        mapping[f"[{category}_1]"] = value
        return f"[{category}_1]"

    with_placeholders("Herr Lehrnann", m.find("Herr Lehrnann", ocr=True), namer)
    assert mapping == {"[NAME_1]": "Lehmann"}


def test_inbox_uses_same_placeholders_for_all_documents(sample_pdf, tmp_path):
    from data_black.inbox import run_inbox
    from data_black.matcher import build_matcher

    db = TermDB(tmp_path / "t.db")
    db.add("Erika Mustermann", category="NAME")
    db.add("Max Mustermann", category="NAME")
    base = tmp_path / "ablage"
    (base / "inbox").mkdir(parents=True)
    shutil.copy(sample_pdf, base / "inbox" / "a.pdf")
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Antrag von Max Mustermann", fontsize=11)
    doc.save(base / "inbox" / "b.pdf")

    run_inbox(base, build_matcher(db), namer=db.placeholder)
    a = (base / "output" / "a.txt").read_text()
    b = (base / "output" / "b.txt").read_text()
    max_placeholder = next(k for k, v in db.placeholder_map().items() if v == "Max Mustermann")
    assert f"Herrn {max_placeholder}" in a and f"Antrag von {max_placeholder}" in b


def test_update_term(tmp_path):
    db = TermDB(tmp_path / "t.db")
    t = db.add("Bemman", category="name")
    assert db.update(t.id, "Lehmann", "auto", "NAME") == Term(t.id, "Lehmann", "text", "NAME")
    db.add("Meier")
    with pytest.raises(ValueError, match="schon"):
        db.update(t.id, "Meier", "text", "NAME")


def test_csv_export_import_roundtrip(tmp_path):
    db = TermDB(tmp_path / "a.db")
    db.add("Friedemann Lehmann", category="NAME")
    db.add("DE89 3704 0044 0532 0130 00", category="KONTO")
    db.add(r"Az\. \d+", kind="regex", category="AKTENZEICHEN")
    db.add_exception("Lehmann GmbH")
    path = tmp_path / "sicherung.csv"
    assert db.export_csv(path) == 4
    assert path.stat().st_mode & 0o077 == 0

    other = TermDB(tmp_path / "b.db")
    assert other.import_csv(path) == (4, 0)
    assert other.import_csv(path) == (0, 4)
    assert [(t.value, t.kind, t.category) for t in other.all()] == [
        (t.value, t.kind, t.category) for t in db.all()]
    assert [e.value for e in other.exceptions()] == ["Lehmann GmbH"]


def test_cli_exceptions_export_restore(tmp_path, capsys, monkeypatch):
    import io

    db = str(tmp_path / "t.db")
    assert main(["--db", db, "ausnahme", "add", "Maier"]) == 0
    assert main(["--db", db, "ausnahme", "list"]) == 0
    assert "Maier" in capsys.readouterr().out
    assert main(["--db", db, "export", str(tmp_path / "x.csv")]) == 0
    assert "Maier;;ausnahme" in (tmp_path / "x.csv").read_text()
    capsys.readouterr()

    TermDB(db).placeholder("NAME", "begriff:1", "Max Mustermann")
    monkeypatch.setattr("sys.stdin", io.StringIO("Hallo [NAME_1]!"))
    assert main(["--db", db, "restore"]) == 0
    assert capsys.readouterr().out == "Hallo Max Mustermann!\n"


# --------------------------------------------------------------------------- Lecks (Regression)

def _name_png(text="Erika Mustermann", size=(1200, 200)):
    import io

    img = Image.new("RGB", size, "white")
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 48)
    except OSError:
        font = ImageFont.load_default(size=48)
    ImageDraw.Draw(img).text((40, 60), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _readable_by_ocr(pdf: Path, matcher) -> bool:
    from data_black.redact import ocr_layers

    with pymupdf.open(pdf) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=200)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            if any(matcher.find(layer.text, True) for layer in ocr_layers(img, lambda b: b)):
                return True
    return False


NAME_MATCHER = Matcher(terms(("Erika Mustermann", "NAME")))


@needs_tesseract
def test_leak_name_in_embedded_image_on_digital_page(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), "Anlage zum Bescheid 2025 mit viel normalem Text, Betrag 1.234,56 EUR", fontsize=10)
    page.insert_image(pymupdf.Rect(50, 120, 500, 195), stream=_name_png())
    doc.save(tmp_path / "in.pdf")
    assert _readable_by_ocr(tmp_path / "in.pdf", NAME_MATCHER)

    report = process(tmp_path / "in.pdf", NAME_MATCHER, tmp_path / "out.pdf", None)
    assert report.ocr_pages == [1] and report.ok
    assert not _readable_by_ocr(tmp_path / "out.pdf", NAME_MATCHER)
    assert "1.234,56" in all_text(tmp_path / "out.pdf")


@needs_tesseract
def test_leak_text_as_vector_paths(tmp_path):
    src = pymupdf.open()
    src.new_page().insert_text((50, 100), "Erika Mustermann", fontsize=24)
    svg = src[0].get_svg_image(text_as_path=True)
    vector = pymupdf.open("pdf", pymupdf.open("svg", svg.encode()).convert_to_pdf())
    vector.save(tmp_path / "in.pdf")
    assert vector[0].get_text().strip() == ""

    process(tmp_path / "in.pdf", NAME_MATCHER, tmp_path / "out.pdf", None)
    assert not _readable_by_ocr(tmp_path / "out.pdf", NAME_MATCHER)


def test_leak_bookmarks(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Bescheid", fontsize=11)
    doc.set_toc([[1, "Bescheid für Erika Mustermann", 1], [1, "Anlage", 1]])
    doc.save(tmp_path / "in.pdf")
    report = process(tmp_path / "in.pdf", NAME_MATCHER, tmp_path / "out.pdf", None)
    assert report.ok
    assert [t[1] for t in pymupdf.open(tmp_path / "out.pdf").get_toc()] == ["Bescheid für [NAME_1]", "Anlage"]


def test_safe_filename():
    from data_black.redact import safe_filename

    m = Matcher(terms(("Erika Mustermann", "NAME"), ("4711-0815", "KUNDE")))
    assert safe_filename("Lohnsteuer_Erika_Mustermann_2025", m) == "Lohnsteuer_[NAME_1]_2025"
    assert safe_filename("Rechnung-4711-0815", m) == "Rechnung-[KUNDE_1]"
    assert safe_filename("Steuerbescheid 2025", m) == "Steuerbescheid 2025"


def test_inbox_removes_private_data_from_file_and_folder_names(sample_pdf, tmp_path):
    from data_black.inbox import run_inbox

    base = tmp_path / "ablage"
    folder = base / "inbox" / "Erika Mustermann"
    folder.mkdir(parents=True)
    shutil.copy(sample_pdf, folder / "Bescheid_Erika_Mustermann.pdf")
    result = run_inbox(base, Matcher(terms(("Erika Mustermann", "NAME"))))
    assert len(result.done) == 1
    out = sorted(p.relative_to(base / "output").as_posix() for p in (base / "output").rglob("*") if p.is_file())
    assert out == ["[NAME_1]/Bescheid_[NAME_1].pdf", "[NAME_1]/Bescheid_[NAME_1].txt"]
    # Originale behalten ihren Namen (bleiben lokal)
    assert (base / "originals" / "Erika Mustermann" / "Bescheid_Erika_Mustermann.pdf").exists()


@needs_tesseract
def test_multipage_tiff_becomes_pdf(tmp_path):
    from data_black.inbox import run_inbox

    base = tmp_path / "ablage"
    (base / "inbox").mkdir(parents=True)
    import io
    pages = [Image.open(io.BytesIO(_name_png("Seite eins ohne Namen"))).convert("RGB"),
             Image.open(io.BytesIO(_name_png())).convert("RGB")]
    pages[0].save(base / "inbox" / "scan.tif", save_all=True, append_images=pages[1:])

    result = run_inbox(base, NAME_MATCHER)
    assert [f.page for f in result.done[0].findings] == [2]
    out = base / "output" / "scan.pdf"
    assert pymupdf.open(out).page_count == 2
    assert not _readable_by_ocr(out, NAME_MATCHER)


@needs_tesseract
@pytest.mark.skipif(shutil.which("sips") is None, reason="HEIC nur unter macOS (sips)")
def test_heic_photo(tmp_path):
    import io
    import subprocess

    from data_black.inbox import run_inbox

    base = tmp_path / "ablage"
    (base / "inbox").mkdir(parents=True)
    png = tmp_path / "foto.png"
    Image.open(io.BytesIO(_name_png())).save(png)
    subprocess.run(["sips", "-s", "format", "heic", str(png), "--out", str(base / "inbox" / "IMG_0001.HEIC")],
                   check=True, capture_output=True)

    result = run_inbox(base, NAME_MATCHER)
    assert [f.category for f in result.done[0].findings] == ["NAME"]
    assert (base / "output" / "IMG_0001.jpg").exists()
    assert (base / "originals" / "IMG_0001.HEIC").exists()


# --------------------------------------------------------------------------- Datum, Straßen

@pytest.mark.parametrize("text", ["01.02.1985", "1.2.1985", "01.02.85", "1. Februar 1985",
                                  "01. Feb. 1985", "01/02/1985", "1985-02-01", "1 . 2 . 1985"])
def test_birthdate_variants(text):
    assert found(["01.02.1985"], f"geboren am {text} in Musterstadt") == [text]


@pytest.mark.parametrize("text", ["01.02.1986", "11.02.1985", "01.12.1985", "101.02.1985", "01.02.19851"])
def test_birthdate_no_false_positives(text):
    assert found(["01.02.1985"], f"Datum {text}") == []


@pytest.mark.parametrize("term,text", [
    ("Musterstraße 12", "Musterstr. 12"), ("Musterstraße 12", "MUSTERSTRASSE 12"),
    ("Musterstr. 12", "Musterstraße 12"), ("Musterstrasse 12", "Musterstr 12"),
])
def test_street_abbreviations(term, text):
    assert found([term], f"wohnhaft {text}, 12345 Musterstadt") == [text]


def test_street_no_false_positives():
    assert found(["Musterstraße 12"], "Musterstraße 123, Musterweg 12, Hauptstraße 12") == []


def test_db_folder_private(tmp_path):
    TermDB(tmp_path / "neu" / "terms.db")
    assert (tmp_path / "neu").stat().st_mode & 0o077 == 0


def test_cli_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "data-black" in capsys.readouterr().out


# --------------------------------------------------------------------------- Runde 3: Umlaute in NFD

import unicodedata


def _nfd(text: str) -> str:
    return unicodedata.normalize("NFD", text)


@pytest.mark.parametrize("text", ["Jürgen Müller", _nfd("Jürgen Müller"), "JUERGEN MUELLER", "Jurgen Muller"])
def test_nfd_umlauts_are_found(text):
    assert found(["Jürgen Müller"], f"Herr {text}, Musterstadt") == [text]


def test_nfd_accents():
    assert found(["René Dupré"], _nfd("Herr René Dupré")) == [_nfd("René Dupré")]


def test_nfd_filename_from_macos_finder():
    from data_black.redact import safe_filename

    m = Matcher(terms(("Jürgen Müller", "NAME")))
    assert safe_filename(_nfd("Bescheid_Jürgen_Müller_2025"), m) == "Bescheid_[NAME_1]_2025"


def test_nfd_exceptions_stay_strict():
    m = Matcher(terms(("Müller", "NAME")), exceptions=["Müller GmbH"])
    for text in ("Müller GmbH", _nfd("Müller GmbH")):
        assert m.find(text) == []
    # Ausnahmen bleiben exakt: andere Schreibweise wird weiter geschwärzt
    assert [x.text("Mueller GmbH") for x in m.find("Mueller GmbH")] == ["Mueller"]


def test_terms_are_stored_in_nfc(tmp_path):
    db = TermDB(tmp_path / "t.db")
    term = db.add(_nfd("Jürgen Müller"), category="NAME")
    assert term.value == "Jürgen Müller" and unicodedata.is_normalized("NFC", term.value)
    assert db.add("Jürgen Müller", category="NAME") is None  # gleiche Schreibweise → schon vorhanden
    assert db.add_exception(_nfd("Müller GmbH")).value == "Müller GmbH"


# --------------------------------------------------------------------------- Runde 3: Bilder

@needs_tesseract
def test_transparent_png_is_readable(tmp_path):
    img = Image.new("RGBA", (900, 160), (0, 0, 0, 0))
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 56)
    except OSError:
        font = ImageFont.load_default(size=56)
    ImageDraw.Draw(img).text((30, 50), "Erika Mustermann", fill=(0, 0, 0, 255), font=font)
    img.save(tmp_path / "transparent.png")
    report = process(tmp_path / "transparent.png", NAME_MATCHER, tmp_path / "out.png", None)
    assert [f.category for f in report.findings] == ["NAME"] and report.ok
    out = Image.open(tmp_path / "out.png")
    assert out.mode == "RGB" and out.getpixel((5, 5)) == (255, 255, 255)  # weißer statt schwarzer Hintergrund


def test_tiled_scan_is_read_as_whole_page(tmp_path):
    import io

    from data_black.redact import ocr_regions, pdf_text_layer

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((40, 20), "Kopfzeile mit genügend digitalem Text für die Textebene", fontsize=9)
    buf = io.BytesIO()
    Image.new("L", (600, 60), 255).save(buf, "PNG")
    for k in range(8):  # Scan in 8 Streifen
        page.insert_image(pymupdf.Rect(0, 40 + k * 100, 595, 140 + k * 100), stream=buf.getvalue())
    assert ocr_regions(page, pdf_text_layer(page), "auto") == [None]


# --------------------------------------------------------------------------- Runde 3: Namensaufteilung

def test_split_name_parts_ignores_numbers():
    from data_black.gui import split_name_parts

    assert split_name_parts("DE89 3704 0044 0532 0130 00") == ([], [])
    assert split_name_parts("Erika Mustermann 2") == ([], [])
    assert split_name_parts("Erika Mustermann") == (["Erika", "Mustermann"], [])


def test_gui_iban_in_category_name_is_not_split(app):
    t = app.terms
    t.input.insert("1.0", "DE89 3704 0044 0532 0130 00")
    t.category.set("NAME")
    t.add()
    assert [v for _, _, v in rows(t.tree)] == ["DE89 3704 0044 0532 0130 00"]


# --------------------------------------------------------------------------- Runde 3: Rückübersetzung

@pytest.mark.parametrize("text", ["[NAME_1]", "[Name_1]", "[name_1]", "[NAME 1]", "[NAME-1]", "[ NAME_1 ]", "NAME_1"])
def test_restore_tolerates_ai_variants(text):
    from data_black.db import restore

    assert restore(f"Für {text}.", {"[NAME_1]": "Erika Mustermann"})[0] == "Für Erika Mustermann."


def test_restore_multiword_categories_and_plain_text():
    from data_black.db import restore

    mapping = {"[SV_NUMMER_1]": "12 010185 M 123", "[STEUER_ID_2]": "86 095 742 719"}
    text, n, unknown = restore("[SV_NUMMER_1], [steuer_id_2], VAR_1, [NAME_9]", mapping)
    assert text == "12 010185 M 123, 86 095 742 719, VAR_1, [NAME_9]"
    assert n == 2 and unknown == ["[NAME_9]"]


# --------------------------------------------------------------------------- Runde 3: Kontext-Muster

@pytest.mark.parametrize("text,category,value", [
    ("Geburtsdatum: 14.03.1985", "GEBURTSDATUM", "14.03.1985"),
    ("geb. am 3.7.1990 in Musterstadt", "GEBURTSDATUM", "3.7.1990"),
    ("geboren 14. März 1985", "GEBURTSDATUM", "14. März 1985"),
    ("Kundennummer: 4711-0815-42 gültig ab", "KUNDENNUMMER", "4711-0815-42"),
    ("Kunden-Nr. AB 123456", "KUNDENNUMMER", "AB 123456"),
    ("Kd.-Nr.: 98765 vom 01.02.2026", "KUNDENNUMMER", "98765"),
    ("Versicherungsscheinnummer: VS-2025-004711.", "VERTRAGSNUMMER", "VS-2025-004711"),
    ("Personalnummer\t4711", "PERSONALNUMMER", "4711"),
    ("Versichertennummer: A123456780", "VERSICHERTENNUMMER", "A123456780"),
    ("Depotnummer 987 654 321", "KONTONUMMER", "987 654 321"),
    ("Mandatsreferenz: MR-2025-004711", "MANDATSREFERENZ", "MR-2025-004711"),
    ("amtl. Kennzeichen: M-AB 1234", "KENNZEICHEN", "M-AB 1234"),
])
def test_context_patterns(text, category, value):
    m = Matcher([], PATTERNS)
    assert [(x.category, x.text(text)) for x in m.find(text)] == [(category, value)]


@pytest.mark.parametrize("text", [
    "Gebühren: 12.03.2025", "Kundennummer: siehe Anlage", "Nr. 1 der Liste",
    "Personalnummer: bitte angeben", "Vertragsnummer: 12 (Seite 3)", "Kennzeichen der Lieferung: blau",
])
def test_context_patterns_no_false_positives(text):
    assert Matcher([], PATTERNS).find(text) == []


def test_term_wins_over_pattern_for_stable_placeholders():
    m = Matcher(terms(("4711-0815-42", "KUNDE")), PATTERNS)
    text = "Kundennummer: 4711-0815-42"
    [hit] = m.find(text)
    assert hit.category == "KUNDE" and hit.source.startswith("begriff:")


# --------------------------------------------------------------------------- Runde 3: KI-Text, Paket, Inbox

@needs_tesseract
def test_ki_text_includes_text_from_embedded_images(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), "Anlage zum Bescheid 2025 mit viel normalem Text, Betrag 1.234,56 EUR", fontsize=10)
    page.insert_image(pymupdf.Rect(50, 120, 500, 195), stream=_name_png("Erika Mustermann 777,00 EUR"))
    doc.save(tmp_path / "in.pdf")
    process(tmp_path / "in.pdf", NAME_MATCHER, tmp_path / "out.pdf", tmp_path / "out.txt")
    text = (tmp_path / "out.txt").read_text()
    assert "[Bild]" in text and "[NAME_1]" in text and "777,00" in text and "Mustermann" not in text


def test_bundle_and_ignore(sample_pdf, tmp_path):
    from data_black.inbox import run_inbox, snapshot, write_bundle

    base = tmp_path / "ablage"
    (base / "inbox").mkdir(parents=True)
    shutil.copy(sample_pdf, base / "inbox" / "a.pdf")
    shutil.copy(sample_pdf, base / "inbox" / "b.pdf")
    (base / "inbox" / "~$sperre.pdf").write_text("x")  # Office-Sperrdatei wird ignoriert
    assert sorted(p.name for p in snapshot(base)) == ["a.pdf", "b.pdf"]

    m = Matcher(terms(("Max Mustermann", "NAME")), PATTERNS)
    result = run_inbox(base, m, ignore=frozenset({base / "inbox" / "b.pdf"}))
    assert [str(r.path) for r in result.done] == ["a.pdf"]
    assert (base / "inbox" / "b.pdf").exists()

    bundle = write_bundle(base, result.done).read_text()
    assert bundle.startswith("# KI-Paket – 1 Dokument(e)") and "## a.pdf" in bundle
    assert "[NAME_1]" in bundle and "Max Mustermann" not in bundle


# --------------------------------------------------------------------------- Runde 3: Datenbank

def test_settings_placeholders_and_find(tmp_path):
    db = TermDB(tmp_path / "t.db")
    assert db.setting("ordner") is None and db.setting("ordner", "x") == "x"
    db.set_setting("ordner", "/tmp/a")
    db.set_setting("ordner", "/tmp/b")
    assert db.setting("ordner") == "/tmp/b"

    db.placeholder("NAME", "begriff:1", "Erika Mustermann")
    db.placeholder("IBAN", "de89", IBAN)
    assert [p.text for p in db.placeholders()] == ["[IBAN_1]", "[NAME_1]"]
    assert db.reset_placeholders() == 2 and db.placeholders() == []
    assert db.placeholder("NAME", "begriff:2", "Max") == "[NAME_1]"  # Nummerierung beginnt neu

    db.add("Erika Mustermann", category="NAME")
    assert [t.value for t in db.find("erika mustermann")] == ["Erika Mustermann"]


# --------------------------------------------------------------------------- Runde 3: Kommandozeile

def test_cli_list_filters_and_remove_by_value(tmp_path, capsys):
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "Erika Mustermann", "Max Mustermann", "-k", "NAME"])
    main(["--db", db, "add", "Musterstraße 12", "-k", "ADRESSE"])
    capsys.readouterr()
    main(["--db", db, "list", "-k", "adresse"])
    out = capsys.readouterr().out
    assert "Musterstraße 12" in out and "Erika" not in out and "1 von 3 Begriffen" in out
    main(["--db", db, "list", "-s", "max"])
    assert "Max Mustermann" in capsys.readouterr().out
    main(["--db", db, "remove", "erika mustermann", "999"])
    out = capsys.readouterr().out
    assert "Erika Mustermann gelöscht" in out and "[999] nicht gefunden" in out
    main(["--db", db, "ausnahme", "add", "Mustermann GmbH"])
    main(["--db", db, "ausnahme", "remove", "mustermann gmbh"])
    assert "gelöscht" in capsys.readouterr().out


def test_cli_scan_exit_code_and_missing_file(sample_pdf, tmp_path, capsys):
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "Max Mustermann", "-k", "NAME"])
    assert main(["--db", db, "scan", str(sample_pdf)]) == 3
    clean = tmp_path / "sauber.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Nur ein Betrag: 1.234,56 EUR", fontsize=11)
    doc.save(clean)
    assert main(["--db", db, "scan", str(clean)]) == 0
    capsys.readouterr()
    assert main(["--db", db, "restore", str(tmp_path / "gibt-es-nicht.txt")]) == 1
    assert "Fehler:" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["--db", db, "inbox", "--dpi", "10"])


def test_cli_restore_to_file_and_placeholder_list(tmp_path, capsys):
    db = str(tmp_path / "t.db")
    TermDB(db).placeholder("NAME", "begriff:1", "Erika Mustermann")
    (tmp_path / "antwort.txt").write_text("Für [Name_1] gilt …", encoding="utf-8")
    assert main(["--db", db, "restore", str(tmp_path / "antwort.txt"), "-o", str(tmp_path / "echt.txt")]) == 0
    assert (tmp_path / "echt.txt").read_text() == "Für Erika Mustermann gilt …"
    capsys.readouterr()
    main(["--db", db, "platzhalter", "-s", "erika"])
    assert "[NAME_1]" in capsys.readouterr().out
    assert main(["--db", db, "platzhalter", "--zuruecksetzen", "--ja"]) == 0
    assert TermDB(db).placeholders() == []


def test_cli_redact_discards_unsafe_output(sample_pdf, tmp_path, monkeypatch, capsys):
    from data_black import cli
    from data_black.redact import Finding, Report

    def unsafe(path, matcher, out, text_out, **kw):
        out.write_text("halb geschwärzt")
        report = Report(path, out, text_out)
        report.residual.append(Finding(1, "NAME", "begriff:1", "x"))
        return report

    monkeypatch.setattr(cli, "process", unsafe)
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "Max Mustermann", "-k", "NAME"])
    assert main(["--db", db, "redact", str(sample_pdf), "-o", str(tmp_path / "res")]) == 2
    assert list((tmp_path / "res").iterdir()) == []
    assert "Ausgabe verworfen" in capsys.readouterr().err


def test_cli_watch_mode(sample_pdf, tmp_path, monkeypatch, capsys):
    from data_black import cli

    base = tmp_path / "ablage"
    (base / "inbox").mkdir(parents=True)
    shutil.copy(sample_pdf, base / "inbox" / "a.pdf")
    (base / "inbox" / "notiz.docx").write_text("x")
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "Max Mustermann", "-k", "NAME"])

    sleeps = []

    def fake_sleep(_):
        sleeps.append(1)
        if len(sleeps) >= 4:  # nach einigen Runden wie Ctrl+C beenden
            raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, "sleep", fake_sleep)
    capsys.readouterr()
    assert main(["--db", db, "inbox", str(base), "--beobachten", "--paket"]) == 130
    out = capsys.readouterr().out
    assert (base / "output" / "a.pdf").exists() and list((base / "output").glob("KI-Paket_*.md"))
    assert out.count("notiz.docx") == 1  # nicht unterstützte Datei wird nur einmal gemeldet


# --------------------------------------------------------------------------- Runde 3: Fenster

def test_gui_settings_are_remembered(tmp_path):
    tk = pytest.importorskip("tkinter")
    from data_black import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Kein Display")
    root.withdraw()
    db_path, folder = tmp_path / "g.db", tmp_path / "ablage"
    folder.mkdir()
    app = gui.App(root, db_path, folder)
    app.redact.with_text.set(False)
    app.redact.auto.set(True)
    app.quit()

    root = tk.Tk()
    root.withdraw()
    again = gui.App(root, db_path)  # ohne Ordner-Angabe: zuletzt gewählter Ordner
    assert again.base == folder
    assert again.redact.with_text.get() is False and again.redact.auto.get() is True
    assert gui.display_path(Path.home() / "x" / "y") == "~/x/y"
    root.destroy()


def test_gui_auto_mode_copy_texts_and_mapping(app, sample_pdf, monkeypatch):
    from data_black import gui

    app.db.add("Max Mustermann", category="NAME")
    app.data_changed()
    tab = app.redact
    (app.base / "inbox").mkdir(parents=True)
    shutil.copy(sample_pdf, app.base / "inbox" / "bescheid.pdf")
    (app.base / "inbox" / "notiz.docx").write_text("x")

    tab.auto.set(True)
    tab._watch_inbox()          # 1. Blick: Stand merken
    assert not tab.running
    tab._watch_inbox()          # 2. Blick: unverändert → automatisch schwärzen
    deadline = time.time() + 60
    while tab.running and time.time() < deadline:
        app.root.update()
        time.sleep(0.05)
    assert (app.base / "output" / "bescheid.pdf").exists()
    assert app.base / "inbox" / "notiz.docx" in tab._failed  # nicht unterstützt → nicht endlos wiederholen
    tab._watch_inbox()
    tab._watch_inbox()
    assert not tab.running

    tab.copy_ki_texts()
    clip = app.root.clipboard_get()
    assert "## bescheid.pdf" in clip and "[NAME_1]" in clip and "Max Mustermann" not in clip

    app.restore.on_show()
    assert ("[NAME_1]", "Max Mustermann") in rows(app.restore.mapping)
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
    app.restore.reset_mapping()
    assert rows(app.restore.mapping) == []


def test_gui_open_documents_and_sorting(app, sample_pdf, tmp_path):
    extra = tmp_path / "per-drop.pdf"
    shutil.copy(sample_pdf, extra)
    app.open_documents(str(extra), str(tmp_path / "gibt-es-nicht.pdf"))
    assert (app.base / "inbox" / "per-drop.pdf").exists() and extra.exists()
    assert app.notebook.select() == str(app.redact)

    for value in ("Zeta", "Alpha", "Mitte"):
        app.db.add(value, category="NAME")
    app.data_changed()
    t = app.terms
    t.sort_by("value")
    assert [v for _, _, v in rows(t.tree)] == ["Alpha", "Mitte", "Zeta"]
    t.sort_by("value")
    assert [v for _, _, v in rows(t.tree)] == ["Zeta", "Mitte", "Alpha"]


# --------------------------------------------------------------------------- Runde 4: Ideen aus anderen Projekten

def test_id_card_check_digit():
    from data_black.patterns import id_card_ok

    assert id_card_ok("T220001293")      # Nummer des offiziellen Musterausweises
    assert not id_card_ok("T220001294")


@pytest.mark.parametrize("text,value", [
    ("Ausweisnummer: T220001293", "T220001293"),
    ("Personalausweis-Nr. T22000129", "T22000129"),
])
def test_id_card_pattern(text, value):
    assert found([], text, patterns=PATTERNS) == [value]


@pytest.mark.parametrize("text", ["Ausweisnummer: T220001294", "Seriennummer T220001293", "Ausweis vorhanden: ja"])
def test_id_card_no_false_positives(text):
    assert found([], text, patterns=PATTERNS) == []


@pytest.mark.parametrize("text,value", [
    ("Name:   Erika Mustermann", "Erika Mustermann"),
    ("Kontoinhaber: Mustermann, Erika", "Mustermann, Erika"),
    ("Arbeitnehmer:\tDr. Erika von Mustermann", "Erika von Mustermann"),
])
def test_labelled_names(text, value):
    from data_black.patterns import PATTERNS_BY_NAME

    m = Matcher([], [PATTERNS_BY_NAME["name_kontext"]])
    assert [x.text(text) for x in m.find(text)] == [value]


def test_labelled_names_need_colon():
    from data_black.patterns import PATTERNS_BY_NAME

    assert Matcher([], [PATTERNS_BY_NAME["name_kontext"]]).find("Name des Arbeitgebers Mustermann GmbH") == []


ner_available = pytest.mark.skipif(not __import__("data_black.ner", fromlist=["x"]).available(),
                                   reason="spaCy-Modell nicht installiert")

LETTER = ("Herrn Thomas Becker und Frau Sabine Becker-Wolff\nSehr geehrter Herr Becker,\n"
          "Ihr Steuerberater Dr. Jens Hoffmann hat die Unterlagen eingereicht. Ihre Tochter Lena besucht "
          "die Kita. Bruttoarbeitslohn 52.400,00 EUR.\nMit freundlichen Grüßen\nKlaus Meier")


@ner_available
def test_ner_redacts_only_clear_names():
    from data_black.ner import NamePattern

    hits = [LETTER[a:b] for a, b in NamePattern().finditer(LETTER)]
    for name in ("Thomas Becker", "Sabine Becker-Wolff", "Becker", "Jens Hoffmann", "Klaus Meier"):
        assert name in hits
    assert "Lena" not in hits and "Bruttoarbeitslohn" not in hits


@ner_available
def test_ner_suggestions():
    from data_black.matcher import name_suggestions

    assert name_suggestions([LETTER], Matcher([], PATTERNS)) == ["Lena"]
    assert name_suggestions([LETTER], Matcher(terms(("Lena", "NAME")), PATTERNS)) == []


def test_independent_verification_reads_pdf(sample_pdf):
    from data_black.redact import independent_texts

    texts = independent_texts(sample_pdf)
    assert len(texts) == 1 and "Mustermann" in texts[0]


def test_gui_preview_dialog(app, sample_pdf):
    from data_black import gui

    app.db.add("Max Mustermann", category="NAME")
    app.data_changed()
    (app.base / "inbox").mkdir(parents=True)
    shutil.copy(sample_pdf, app.base / "inbox" / "bescheid.pdf")
    app.redact.refresh_waiting()
    dialog = gui.PreviewDialog(app.redact)
    deadline = time.time() + 60
    while not dialog.done and time.time() < deadline:
        app.root.update()
        time.sleep(0.05)
    assert dialog.done
    rows_ = {r[3]: r for r in rows(dialog.hits)}
    assert rows_["Max Mustermann"][2] == "NAME" and "Begriff" in rows_["Max Mustermann"][4]
    assert not (app.base / "output").exists() or not list((app.base / "output").iterdir())  # nichts geschrieben

    target = next(r for r in dialog.hits.get_children() if dialog.hits.set(r, "category") == "TELEFON")
    dialog.hits.selection_set(target)
    dialog.exclude()
    assert "030 1234567" in [e.value for e in app.db.exceptions()]

    dialog.names.insert("", "end", values=("Lena",))
    dialog.names.selection_set(dialog.names.get_children())
    dialog.adopt()
    assert [t.category for t in app.db.find("Lena")] == ["NAME"]
    dialog.destroy()


@given(st.lists(st.sampled_from(["Erika Mustermann", "Musterstraße 12", "Betrag 1.234,56", "und", "\n"]),
                max_size=12))
def test_property_placeholders_roundtrip(parts):
    """Platzhalter einsetzen und zurückübersetzen ergibt wieder den Originaltext."""
    from data_black.db import restore

    text = " ".join(parts)
    m = Matcher(terms(("Erika Mustermann", "NAME"), ("Musterstraße 12", "ADRESSE")))
    mapping = {}

    def namer(category, key, value):
        mapping[f"[{category}_1]"] = value
        return f"[{category}_1]"

    anonymized = with_placeholders(text, m.find(text), namer)
    assert "Mustermann" not in anonymized
    assert restore(anonymized, mapping)[0] == text


@given(st.text(alphabet="0123456789", min_size=10, max_size=10))
def test_property_steuer_id_check_digit_detects_single_typos(prefix):
    from data_black.patterns import steuer_id_ok

    valid = [prefix + str(d) for d in range(10) if steuer_id_ok(prefix + str(d))]
    assert len(valid) <= 1  # genau eine Prüfziffer passt (oder keine, z. B. führende Null)


@pytest.mark.parametrize("text,value", [
    ("Lindenallee 15a, 54321 Beispielstadt", "Lindenallee 15a"),
    ("wohnhaft Karl-Marx-Straße 7", "Karl-Marx-Straße 7"),
    ("Musterstr. 12", "Musterstr. 12"),
])
def test_street_pattern(text, value):
    assert found([], text, patterns=PATTERNS) == [value]


@pytest.mark.parametrize("text", ["Wegstrecke 12 km", "Kirchweg", "Bruttoarbeitslohn 52.400,00"])
def test_street_pattern_no_false_positives(text):
    assert found([], text, patterns=PATTERNS) == []


# --------------------------------------------------------------------------- Projektordner direkt schwärzen

def test_redact_folder_in_place(sample_pdf, tmp_path, capsys):
    import subprocess

    project = tmp_path / "projekt"
    (project / "belege").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    shutil.copy(sample_pdf, project / "belege" / "Bescheid_Max_Mustermann.pdf")
    (project / "notizen.md").write_text("bleibt unberührt")
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "Max Mustermann", "-k", "NAME"])
    capsys.readouterr()

    assert main(["--db", db, "ordner", str(project)]) == 0
    out = capsys.readouterr().out
    assert "Mustermann" not in out and "030 1234567" not in out   # Ausgabe ohne Werte und Originalnamen
    redacted = project / "belege" / "Bescheid_[NAME_1].pdf"
    assert redacted.exists() and "Max Mustermann" not in all_text(redacted)
    assert (project / "_originale" / "belege" / "Bescheid_Max_Mustermann.pdf").read_bytes() == sample_pdf.read_bytes()
    assert (project / "notizen.md").read_text() == "bleibt unberührt"
    assert "_originale/" in (project / ".gitignore").read_text()

    # Zweiter Aufruf: nichts doppelt
    assert main(["--db", db, "ordner", str(project)]) == 0
    second = capsys.readouterr().out
    assert "0 geschwärzt" in second and "1 waren schon geschwärzt" in second
    assert len(list((project / "_originale").rglob("*.pdf"))) == 1


def test_redact_folder_moves_failed_originals_out(sample_pdf, tmp_path, monkeypatch):
    from data_black import inplace
    from data_black.redact import Finding, Report

    def unsafe(path, matcher, out, text_out, **kw):
        out.write_text("halb")
        report = Report(path, out, None)
        report.residual.append(Finding(1, "NAME", "begriff:1", "x"))
        return report

    monkeypatch.setattr(inplace, "process", unsafe)
    project = tmp_path / "projekt"
    project.mkdir()
    shutil.copy(sample_pdf, project / "a.pdf")
    result = inplace.redact_folder(project, Matcher(terms(("Max Mustermann", "NAME"))))
    assert [str(r) for r, _ in result.failed] == ["a.pdf"]
    assert not (project / "a.pdf").exists() and (project / "_originale" / "a.pdf").exists()


def test_restore_folder(sample_pdf, tmp_path):
    from data_black.inplace import redact_folder, restore_folder

    project = tmp_path / "projekt"
    project.mkdir()
    shutil.copy(sample_pdf, project / "Bescheid_Max_Mustermann.pdf")
    shutil.copy(sample_pdf, project / "zweiter.pdf")
    m = Matcher(terms(("Max Mustermann", "NAME")))
    redact_folder(project, m)
    (project / "zweiter.pdf").write_bytes(b"vom Nutzer bearbeitet")  # nach dem Schwärzen verändert

    result = restore_folder(project)
    assert (result.restored, result.removed, [str(p) for p in result.kept]) == (2, 1, ["zweiter.pdf"])
    assert (project / "Bescheid_Max_Mustermann.pdf").read_bytes() == sample_pdf.read_bytes()
    assert (project / "zweiter (2).pdf").read_bytes() == sample_pdf.read_bytes()
    assert not (project / "_originale").exists() and not (project / "Bescheid_[NAME_1].pdf").exists()


def test_skill_numbers_only_database_terms(sample_pdf, tmp_path):
    import os
    import subprocess

    project = tmp_path / "projekt"
    project.mkdir()
    shutil.copy(sample_pdf, project / "a.pdf")
    env = dict(os.environ, DATA_BLACK_DB=str(tmp_path / "t.db"))
    TermDB(tmp_path / "t.db").add("Max Mustermann", category="NAME")
    run = Path(__file__).parent.parent / "skills" / "schwaerzen" / "run.sh"
    out = subprocess.run([str(run), str(project)], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    text = all_text(project / "a.pdf")
    assert "Max Mustermann" not in text and "DE89 3704" not in text
    # Nur der Datenbank-Begriff wird nummeriert, Muster-Treffer nicht.
    assert "[NAME_1]" in text and "[IBAN]" in text and "[IBAN_1]" not in text


def test_gui_new_category_dark_mode_and_logo(app, monkeypatch):
    from data_black import gui

    t = app.terms
    assert _menu_labels(t.category.menu)[-1] == gui.NEW_CATEGORY
    monkeypatch.setattr(gui, "ask_text", lambda *a, **k: "Krankenkasse alt")
    t.category.ask_new()
    assert t.category.get() == "KRANKENKASSE_ALT"
    t.input.insert("1.0", "AOK Musterstadt")
    t.add()
    assert ("KRANKENKASSE_ALT", "Text", "AOK Musterstadt") in rows(t.tree)

    app.appearance.pick("Dunkel")
    assert app.db.setting("darstellung") == "dark"
    assert str(app.root.wm_attributes("-appearance")) == "dark"
    app.appearance.pick("Automatisch")
    assert app.db.setting("darstellung") == "auto"
    assert app._logo is not None


# --------------------------------------------------------------------------- IBAN beim Eintragen prüfen

@pytest.mark.parametrize("entry", ["DE89 3704 0044 0532 0130 00", "DE89370400440532013000", "de89-3704-0044-0532-0130-00"])
def test_iban_entry_any_format_finds_all_formats(entry):
    text = "IBAN DE89 3704 0044 0532 0130 00 / DE89370400440532013000 / DE89-3704-0044-0532-0130-00"
    assert len(Matcher(terms((entry, "IBAN"))).find(text)) == 3


def test_iban_problem():
    from data_black.patterns import iban_problem

    assert iban_problem("DE89 3704 0044 0532 0130 00") is None
    assert "Prüfsumme" in iban_problem("DE89 3704 0044 0532 0130 01")
    assert "22 Zeichen" in iban_problem("DE89 3704 0044 0532 0130")
    assert iban_problem("Erika Mustermann") is None and iban_problem("4711-0815-42") is None


def test_cli_and_gui_reject_mistyped_iban(app, tmp_path, capsys):
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "DE89 3704 0044 0532 0130 01", "-k", "IBAN"])
    assert "nicht gespeichert" in capsys.readouterr().out and TermDB(db).all() == []

    t = app.terms
    t.category.set("IBAN")
    t.input.insert("1.0", "DE89 3704 0044 0532 0130 01; DE89 3704 0044 0532 0130 00")
    t.add()
    assert [v for _, _, v in rows(t.tree)] == ["DE89 3704 0044 0532 0130 00"]
    assert t.input.get("1.0", "end").strip() == "DE89 3704 0044 0532 0130 01"



# --------------------------------------------------------------------------- Platzhalter in den Balken

def test_bars_carry_the_same_placeholder_as_the_ki_text(tmp_path):
    db = TermDB(tmp_path / "t.db")
    db.add("Erika Mustermann", category="NAME")
    db.add("Max Mustermann", category="NAME")
    doc = pymupdf.open()
    for text in ("Antrag von Erika Mustermann und Max Mustermann", "Seite 2: Erika Mustermann"):
        doc.new_page().insert_text((50, 72), text, fontsize=11)
    doc.save(tmp_path / "in.pdf")
    from data_black.matcher import build_matcher

    report = process(tmp_path / "in.pdf", build_matcher(db, "keine"), tmp_path / "out.pdf", tmp_path / "out.txt",
                     namer=db.placeholder)
    assert report.ok
    with pymupdf.open(tmp_path / "out.pdf") as out:
        page1, page2 = out[0].get_text(), out[1].get_text()
    erika = next(p.text for p in db.placeholders() if p.value == "Erika Mustermann")
    assert erika in page1 and erika in page2 and "Mustermann" not in page1 + page2
    assert erika in (tmp_path / "out.txt").read_text()


def test_placeholders_consistent_across_pages_without_database(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Max Mustermann", fontsize=11)
    doc.new_page().insert_text((50, 72), "Erika Musterfrau und Max Mustermann", fontsize=11)
    doc.save(tmp_path / "in.pdf")
    m = Matcher(terms(("Erika Musterfrau", "NAME"), ("Max Mustermann", "NAME")))
    process(tmp_path / "in.pdf", m, tmp_path / "out.pdf", tmp_path / "out.txt")
    text = (tmp_path / "out.txt").read_text()
    assert text.count("[NAME_1]") == 2 and "[NAME_2]" in text  # Max ist auf beiden Seiten [NAME_1]


def test_only_bars_option(sample_pdf, tmp_path):
    process(sample_pdf, Matcher(terms(("Max Mustermann", "NAME"))), tmp_path / "o.pdf", None, labels=False)
    assert "[NAME_1]" not in all_text(tmp_path / "o.pdf")


@needs_tesseract
def test_image_bars_are_labelled(tmp_path):
    src = _render(["Herrn Max Mustermann", "Betrag 1.234,56 EUR"], tmp_path / "foto.png")
    process(src, Matcher(terms(("Max Mustermann", "NAME"))), tmp_path / "o.png", None)
    img = Image.open(tmp_path / "o.png").convert("L")
    dark = [p for p in img.getdata() if p < 40]
    light_in_bar = sum(1 for x in range(img.width) for y in range(60, 110) if img.getpixel((x, y)) > 200
                       and any(img.getpixel((xx, y)) < 40 for xx in (max(0, x - 15), min(img.width - 1, x + 15))))
    assert dark and light_in_bar > 0  # weiße Schrift im schwarzen Balken


def _degraded_scan(path: Path) -> None:
    """Kleine, blasse Schrift auf Linienmuster mit Rauschen – wie ein schlecht fotografierter Ausweis."""
    import random

    from PIL import ImageFilter

    random.seed(1)
    img = Image.new("L", (900, 260), 200)
    draw = ImageDraw.Draw(img)
    for x in range(0, 900, 7):
        draw.line([(x, 0), (x + 120, 260)], fill=175)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 14)
    except OSError:
        font = ImageFont.load_default(size=14)
    draw.text((20, 30), "Name: Erika Mustermann", font=font, fill=120)
    draw.text((20, 58), "Anschrift: Musterstraße 12, Musterstadt", font=font, fill=120)
    px = img.load()
    for _ in range(int(900 * 260 * 0.04)):
        px[random.randrange(900), random.randrange(260)] = random.choice((60, 250))
    img.filter(ImageFilter.GaussianBlur(0.6)).convert("RGB").save(path)


@needs_tesseract
def test_bad_scan_is_enhanced_before_ocr(tmp_path):
    """Schlechter Scan: aufbereitete Durchgänge finden, was der normale nicht liest – Balken im Original."""
    from data_black.redact import MIN_OCR_CONFIDENCE, ocr_layers

    _degraded_scan(tmp_path / "scan.png")
    m = Matcher(terms(("Erika Mustermann", "NAME"), ("Musterstraße 12", "ADRESSE")))
    img = Image.open(tmp_path / "scan.png")
    layers = ocr_layers(img, lambda box: box)
    assert len(layers) > 3  # aufbereitete Durchgänge kamen dazu
    assert all(r[2] <= img.width + 1 and r[3] <= img.height + 1 for l in layers for r in l.rects if r)

    report = process(tmp_path / "scan.png", m, tmp_path / "out.png", None)
    assert report.counts().keys() >= {"NAME", "ADRESSE"}
    # Balken liegen im Original über dem Namen (Zeile 1, rechts von "Name:"), nicht irgendwo.
    out = Image.open(tmp_path / "out.png").convert("L")
    name_area = out.crop((70, 30, 180, 46))
    assert sum(1 for v in name_area.getdata() if v < 40) > 0.5 * name_area.width * name_area.height
    assert min(out.crop((300, 150, 900, 260)).getdata()) > 0  # unten rechts keine Balken


SIGNATURE_BODY = "Die Unterschrift des Notars wird durch Siegel und Datum auf der letzten Seite bestätigt."


def _scribble(x: float, y: float, w: float, h: float, n: int = 60) -> list[tuple[float, float]]:
    import math

    return [(x + w * i / n, y + h / 2 + h / 2 * math.sin(i * 0.9) * (0.6 + 0.4 * math.cos(i * 0.31)))
            for i in range(n + 1)]


def test_signature_vector_drawing_removed_from_pdf(tmp_path):
    """Gezeichnete Unterschrift (Vektorgrafik) über „Unterschrift“ verschwindet; Linie und Fließtext bleiben."""
    from data_black.patterns import PATTERNS_BY_NAME

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), SIGNATURE_BODY, fontsize=9)
    page.draw_line((320, 700), (520, 700), width=0.7)
    page.insert_text((50, 715), "Musterstadt, 07.11.2025", fontsize=10)
    page.insert_text((330, 715), "Unterschrift Käufer", fontsize=10)
    shape = page.new_shape()
    points = _scribble(335, 660, 150, 30)
    for a, b in zip(points, points[1:]):
        shape.draw_line(a, b)
    shape.finish(width=1.2, color=(0, 0, 0.5))
    shape.commit()
    doc.save(tmp_path / "in.pdf")

    report = process(tmp_path / "in.pdf", Matcher([], [PATTERNS_BY_NAME["unterschrift"]]), tmp_path / "out.pdf", None)
    assert report.ok and report.counts() == {"UNTERSCHRIFT": 1}
    out = pymupdf.open(tmp_path / "out.pdf")[0]
    assert "[UNTERSCHRIFT]" in out.get_text() and SIGNATURE_BODY in out.get_text().replace("\n", " ")
    blue = [d for d in out.get_drawings() if d.get("color") == (0.0, 0.0, 0.5)]
    assert blue == []  # die Striche der Unterschrift sind weg, nicht nur überdeckt


@needs_tesseract
def test_signature_in_scan(tmp_path):
    """Scan: Unterschrift über und rechts neben der Beschriftung – Fließtext und leeres Feld lösen nichts aus."""
    import math

    from data_black.patterns import PATTERNS_BY_NAME

    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 30)
    except OSError:
        font = ImageFont.load_default(size=30)
    img = Image.new("RGB", (1240, 1300), "white")
    draw = ImageDraw.Draw(img)
    draw.text((60, 80), "Die Unterschrift des Notars wird durch Siegel und Datum", font=font, fill="black")
    draw.text((60, 120), "auf der letzten Seite dieser Urkunde bestätigt.", font=font, fill="black")
    draw.line([(660, 760), (1100, 760)], fill="black", width=2)
    draw.text((60, 770), "Musterstadt, 07.11.2025", font=font, fill="black")
    draw.text((680, 770), "Unterschrift", font=font, fill="black")
    draw.line([(x * 2.6 - 200, y * 2.6 - 1100) for x, y in _scribble(335, 660, 150, 30)], fill=(20, 20, 120), width=4)
    draw.text((60, 1000), "Unterschrift:", font=font, fill="black")
    draw.line([(300 + 6 * i, 1015 + 25 * math.sin(i * 0.8)) for i in range(60)], fill=(20, 20, 120), width=4)
    draw.line([(660, 1190), (1100, 1190)], fill="black", width=2)
    draw.text((680, 1200), "Unterschrift", font=font, fill="black")  # leeres Feld
    img.save(tmp_path / "scan.png")

    m = Matcher([], [PATTERNS_BY_NAME["unterschrift"]])
    report = process(tmp_path / "scan.png", m, tmp_path / "out.png", None)
    assert report.counts() == {"UNTERSCHRIFT": 2}
    out = Image.open(tmp_path / "out.png").convert("RGB")
    blue = lambda box: sum(1 for r, g, b in out.crop(box).getdata() if b > 80 and r < 60)  # noqa: E731
    assert blue((640, 590, 1100, 720)) == 0 and blue((280, 980, 680, 1050)) == 0  # Unterschriften weg
    dark = lambda box: sum(1 for v in out.convert("L").crop(box).getdata() if v < 30)  # noqa: E731
    assert dark((60, 160, 1240, 580)) == 0  # unter dem Fließtext kein Balken
    before = sum(1 for v in img.convert("L").crop((300, 70, 1240, 115)).getdata() if v < 30)
    assert dark((300, 70, 1240, 115)) <= before * 1.1  # Fließtext-Zeile unverändert, kein Balken
    assert dark((640, 1080, 1120, 1185)) == 0  # leeres Feld bleibt leer

    assert process(tmp_path / "scan.png", Matcher([]), None, None).counts() == {}  # --muster keine


@pytest.mark.parametrize("kind", ["pdf", pytest.param("png", marks=needs_tesseract)])
def test_verification_fixes_missed_spots(tmp_path, monkeypatch, kind):
    """Übersieht der erste Durchgang etwas, schwärzt die Nachprüfung es nach – statt die Datei aufzugeben."""
    from data_black import redact

    monkeypatch.setattr(redact, "_redaction_rects", lambda *a, **k: ([], []))  # erster Durchgang: nichts
    if kind == "pdf":
        doc = pymupdf.open()
        doc.new_page().insert_text((50, 72), "Herrn Max Mustermann, Betrag 1.234,56 EUR", fontsize=11)
        doc.save(tmp_path / "in.pdf")
    else:
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 40)
        except OSError:
            font = ImageFont.load_default(size=40)
        img = Image.new("RGB", (1200, 200), "white")
        ImageDraw.Draw(img).text((40, 70), "Herrn Max Mustermann, Betrag 1.234,56 EUR", font=font, fill="black")
        img.save(tmp_path / "in.png")
    src = tmp_path / f"in.{kind}"
    out = tmp_path / f"out.{kind}"

    report = process(src, Matcher(terms(("Max Mustermann", "NAME"))), out, None)
    assert report.ok, (report.residual, report.shifted)
    assert any("nachgeschwärzt" in w for w in report.warnings)
    text = all_text(out) if kind == "pdf" else redact.ocr_layers(Image.open(out), lambda b: b)[0].text
    assert "Mustermann" not in text and "Betrag" in text  # nur die Fundstelle nachgeschwärzt


def test_long_placeholder_fits_narrow_bar(tmp_path):
    """Regression: PyMuPDF verwarf knapp nicht passende Beschriftungen stillschweigend."""
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Versichertennummer: A123456780 Ende", fontsize=11)
    doc.save(tmp_path / "in.pdf")
    from data_black.patterns import PATTERNS_BY_NAME

    process(tmp_path / "in.pdf", Matcher([], [PATTERNS_BY_NAME["versichertennummer"]]), tmp_path / "out.pdf", None)
    text = all_text(tmp_path / "out.pdf")
    assert "[VERSICHERTENNUMMER]" in text and "A123456780" not in text and "Ende" in text


def test_cli_only_bars(sample_pdf, tmp_path):
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "Max Mustermann", "-k", "NAME"])
    main(["--db", db, "redact", str(sample_pdf), "-o", str(tmp_path / "a")])
    main(["--db", db, "redact", str(sample_pdf), "-o", str(tmp_path / "b"), "--nur-balken"])
    assert "[NAME_1]" in all_text(tmp_path / "a" / "bescheid_geschwaerzt.pdf")
    assert "[NAME_1]" not in all_text(tmp_path / "b" / "bescheid_geschwaerzt.pdf")


# --------------------------------------------------------------------------- Verschlüsselte Datenbank

@pytest.fixture
def no_keychain(monkeypatch):
    """Tests dürfen nie den echten Schlüsselbund benutzen."""
    from data_black import db as dbmod

    store = {}
    monkeypatch.setattr(dbmod, "keychain_password", lambda path: store.get(str(path)))
    monkeypatch.setattr(dbmod, "remember_password", lambda path, pw: store.__setitem__(str(path), pw))
    monkeypatch.setattr(dbmod, "forget_password", lambda path: store.pop(str(path), None))
    return store


def test_encrypted_database_roundtrip(tmp_path, no_keychain):
    from data_black.db import PasswordRequired, WrongPassword, is_encrypted

    path = tmp_path / "t.db"
    db = TermDB(path)
    db.add("Erika Mustermann", category="NAME")
    db.placeholder("NAME", "begriff:1", "Erika Mustermann")
    db.set_password("geheim-123")
    db.add("Max Mustermann", category="NAME")
    db.close()

    raw = path.read_bytes()
    assert is_encrypted(path) and b"Mustermann" not in raw and b"SQLite" not in raw
    with pytest.raises(PasswordRequired):
        TermDB(path)
    with pytest.raises(WrongPassword):
        TermDB(path, "falsch-falsch")
    again = TermDB(path, "geheim-123")
    assert sorted(t.value for t in again.all()) == ["Erika Mustermann", "Max Mustermann"]
    assert again.placeholder_map() == {"[NAME_1]": "Erika Mustermann"}

    again.set_password("neues-passwort")
    with pytest.raises(WrongPassword):
        TermDB(path, "geheim-123")
    again.remove_password()
    assert not is_encrypted(path)
    assert len(TermDB(path).all()) == 2


def test_encrypted_database_two_programs(tmp_path, no_keychain):
    """Fenster und Skill gleichzeitig: keine Änderung darf verloren gehen."""
    path = tmp_path / "t.db"
    TermDB(path).set_password("geheim-123")
    window, skill = TermDB(path, "geheim-123"), TermDB(path, "geheim-123")
    window.add("Erika Mustermann", category="NAME")
    assert [t.value for t in skill.all()] == ["Erika Mustermann"]
    skill.placeholder("NAME", "begriff:1", "Erika Mustermann")
    window.set_setting("fenster", "900x700")          # das Fenster schreibt danach – darf nichts überschreiben
    assert window.placeholder_map() == {"[NAME_1]": "Erika Mustermann"}
    assert skill.placeholder("NAME", "begriff:2", "Max") == "[NAME_2]"
    assert TermDB(path, "geheim-123").placeholder_map() == {"[NAME_1]": "Erika Mustermann", "[NAME_2]": "Max"}


def test_short_password_rejected(tmp_path):
    with pytest.raises(ValueError, match="8 Zeichen"):
        TermDB(tmp_path / "t.db").set_password("kurz")


def test_keychain_unlocks_without_prompt(tmp_path, no_keychain):
    from data_black import db as dbmod

    path = tmp_path / "t.db"
    TermDB(path).set_password("geheim-123")
    dbmod.remember_password(path, "geheim-123")
    assert TermDB(path).encrypted


def test_cli_password_commands(tmp_path, capsys, monkeypatch, no_keychain):
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "Erika Mustermann", "-k", "NAME"])
    monkeypatch.setenv("DATA_BLACK_NEUES_PASSWORT", "geheim-123")
    assert main(["--db", db, "passwort", "setzen"]) == 0
    capsys.readouterr()
    # gesperrt und ohne Terminal-Eingabe (wie im Skill): klare Meldung statt Hängen
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(""))
    assert main(["--db", db, "list"]) == 1
    assert "gesperrt" in capsys.readouterr().err
    monkeypatch.setenv("DATA_BLACK_PASSWORT", "geheim-123")
    assert main(["--db", db, "list"]) == 0 and "Erika Mustermann" in capsys.readouterr().out
    assert main(["--db", db, "passwort", "merken"]) == 0
    monkeypatch.delenv("DATA_BLACK_PASSWORT")
    assert main(["--db", db, "list"]) == 0  # jetzt aus dem Schlüsselbund
    assert main(["--db", db, "passwort", "entfernen"]) == 0
    assert not __import__("data_black.db", fromlist=["x"]).is_encrypted(db)


def test_gui_password_dialog_and_unlock(app, monkeypatch, no_keychain):
    from data_black import gui

    app.db.add("Erika Mustermann", category="NAME")
    dialog = gui.PasswordDialog(app)
    dialog.first.insert(0, "geheim-123")
    dialog.second.insert(0, "geheim-123")
    dialog.remember.set(False)
    dialog.save()
    assert app.db.encrypted and "verschlüsselt" in app.root.title()

    answers = iter(["falsch-falsch", "geheim-123"])
    monkeypatch.setattr(gui, "ask_text", lambda *a, **k: next(answers))
    unlocked = gui.unlock(app.root, app.db_path)
    assert unlocked is not None and [t.value for t in unlocked.all()] == ["Erika Mustermann"]


def test_gui_asks_for_password_even_with_keychain(app, monkeypatch, no_keychain):
    from data_black import db as dbmod
    from data_black import gui

    app.db.set_password("geheim-123")
    dbmod.remember_password(app.db_path, "geheim-123")
    asked = []
    monkeypatch.setattr(gui, "ask_text", lambda *a, **k: asked.append(1) or "geheim-123")
    assert gui.unlock(app.root, app.db_path) is not None and asked == [1]   # Standard: immer fragen

    gui.set_ask_on_start(app.db_path, False)
    asked.clear()
    assert gui.unlock(app.root, app.db_path) is not None and asked == []    # abgeschaltet: Schlüsselbund


def test_ask_text_really_opens_on_this_tk(tmp_path):
    """Regression: simpledialog stürzte unter Tk 9 ab – das Eingabefenster wird hier wirklich geöffnet."""
    tk = pytest.importorskip("tkinter")
    from data_black import gui

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Kein Display")

    def fill():
        win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        win.ask_entry.insert(0, "geheim-123")
        win.ask_ok()

    root.after(500, fill)
    assert gui.ask_text(root, "Test", "Passwort:", secret=True) == "geheim-123"
    root.after(500, lambda: next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel)).destroy())
    assert gui.ask_text(root, "Test", "Abbrechen:") is None
    root.destroy()


# --------------------------------------------------------------------------- Schreibweisen im Dokument

@pytest.mark.parametrize("text, expected", [
    ("Frau Mustermanns Antrag", "Mustermanns"),
    ("Erikas Konto", "Erikas"),
    ("Mustermann's Antrag", "Mustermann's"),
    ("MUSTERMANNS ANTRAG", "MUSTERMANNS"),
])
def test_genitive_names(text, expected):
    assert found(["Erika", "Mustermann"], text) == [expected]


def test_genitive_does_not_reach_into_other_words():
    assert found(["Mustermann"], "Mustermannstraße, Mustermannsche") == []


@pytest.mark.parametrize("text, expected", [
    ("Frau Sabine Becker-\nWolff wohnt", "Sabine Becker-\nWolff"),     # Doppelname am Zeilenende
    ("Frau Erika Muster-\nmann wohnt", "Erika Muster-\nmann"),         # Silbentrennung
    ("Frau Erika Muster­mann wohnt", "Erika Muster­mann"),   # weiches Trennzeichen aus PDFs
])
def test_names_broken_across_lines(text, expected):
    for ocr in (False, True):
        assert found(["Erika Mustermann", "Sabine Becker-Wolff"], text, ocr) == [expected]


def test_real_hyphenation_elsewhere_stays():
    assert found(["Erika Mustermann"], "Die Steuer-\nerklärung von Erika Mustermann") == ["Erika Mustermann"]


@pytest.mark.parametrize("text, expected", [
    ("Name: M U S T E R M A N N   E R I K A", ["M U S T E R M A N N", "E R I K A"]),
    ("Name: E r i k a   M u s t e r m a n n", ["E r i k a   M u s t e r m a n n"]),
])
def test_letter_spaced_names(text, expected):
    assert found(["Erika Mustermann", "Erika", "Mustermann"], text) == expected


def test_letter_spaced_patterns():
    """Kästchen-Felder: auch eingebaute Muster greifen (Prüfsumme statt Fehltreffer)."""
    iban = " ".join(IBAN.replace(" ", ""))
    assert found([], f"IBAN {iban} Betrag 1 2 0 1", patterns=PATTERNS[:8]) == [iban]


@pytest.mark.parametrize("fontsize", [0, 11])  # 0 = automatisch: liest sich als "MUS T ERMANN ER I K A"
def test_comb_form_field_is_redacted(tmp_path, fontsize):
    """Steuerformulare mit Kästchen: ausgefüllte Felder stehen Zeichen für Zeichen gesperrt im PDF."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Name, Vorname", fontsize=10)
    for y, value, cells in ((70, "MUSTERMANN ERIKA", 24), (100, IBAN.replace(" ", ""), 22)):
        w = pymupdf.Widget()
        w.field_name, w.field_type = f"feld{y}", pymupdf.PDF_WIDGET_TYPE_TEXT
        w.rect = pymupdf.Rect(50, y, 450, y + 20)
        w.text_maxlen, w.field_flags = cells, pymupdf.PDF_TX_FIELD_IS_COMB
        w.field_value = value
        if fontsize:
            w.text_fontsize = fontsize
        page.add_widget(w)
    page.insert_text((50, 160), "Bruttoarbeitslohn 45.000,00 EUR, Kennziffer 12345678901", fontsize=11)
    doc.save(tmp_path / "formular.pdf")

    m = Matcher(terms(("Erika", "NAME"), ("Mustermann", "NAME"), (IBAN, "IBAN")))
    report = process(tmp_path / "formular.pdf", m, tmp_path / "out.pdf", tmp_path / "out.txt")
    assert report.ok and report.counts() == {"NAME": 2, "IBAN": 1}
    with pymupdf.open(tmp_path / "out.pdf") as out:
        fields = out[0].get_text(clip=pymupdf.Rect(40, 65, 460, 125))  # nur noch Platzhalter in den Feldern
        rest = out[0].get_text()
    assert set(fields.replace("[NAME_1]", "").replace("[NAME_2]", "").replace("[IBAN_1]", "")) <= set(" \n")
    assert "Name, Vorname" in rest and "12345678901" in rest
    ki = (tmp_path / "out.txt").read_text()
    assert [" ".join(line.split()) for line in ki.split("\n")[2:4]] == ["[NAME_1] [NAME_2]", "[IBAN_1]"]


def test_even_spacing_layer_ignores_normal_numbers():
    """Ziffern in normaler Schrift sind gleich breit, stoßen aber aneinander – keine Kästchen."""
    from data_black.redact import even_spacing_layer

    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Steuer-ID 12345678901, Konto 4711081542", fontsize=11)
    assert even_spacing_layer(doc[0]) is None


@pytest.mark.parametrize("entry", ["+49 171 1234567", "0171 1234567", "0049 171 1234567", "+49 (0)171 1234567"])
@pytest.mark.parametrize("text", ["0171 1234567", "0171/1234567", "(0171) 1234567", "+49 171 1234567",
                                  "+49 (0) 171 1234567", "0049 171 123 45 67"])
def test_phone_number_in_any_notation(entry, text):
    assert guess_kind(entry) == "number"
    assert found([entry], f"Tel.: {text}, Betrag 1711234567,00") == [text]


def test_phone_number_saved_as_text_earlier_is_found():
    m = Matcher([Term(1, "+49 171 1234567", "text", "TELEFON")])
    assert [x.text("Tel. 0171 1234567") for x in m.find("Tel. 0171 1234567")] == ["0171 1234567"]


def test_date_in_file_name():
    from data_black.redact import safe_filename

    m = Matcher(terms(("14.03.1985", "GEBURTSDATUM"), ("Erika Mustermann", "NAME")))
    assert safe_filename("Geburtsurkunde_14.03.1985", m) == "Geburtsurkunde_[GEBURTSDATUM_1]"
    assert safe_filename("Scan_1985-03-14_Erika_Mustermann", m) == "Scan_[GEBURTSDATUM_1]_[NAME_1]"


@pytest.mark.parametrize("text, value", [
    ("wohnhaft Lindenstraße 5-7 in Musterstadt", "Lindenstraße 5-7"),
    ("wohnhaft Lindenstraße 5 / 7a in Musterstadt", "Lindenstraße 5 / 7a"),
    ("Lindenstr.5 in Musterstadt", "Lindenstr.5"),
])
def test_street_pattern_house_number_ranges(text, value):
    assert found([], text, patterns=[p for p in PATTERNS if p.name == "strasse"]) == [value]


# --------------------------------------------------------------------------- Scans: Drehung und KI-Text

def test_turned_boxes_map_back_to_the_original():
    from data_black.redact import _turns

    img = Image.new("L", (300, 200), 255)
    ImageDraw.Draw(img).rectangle((40, 30, 99, 59), fill=0)
    for turn, back in _turns(*img.size):
        box = ImageOps.invert(img.transpose(turn)).getbbox()
        assert tuple(round(v) for v in back(box)) == (40, 30, 100, 60)


def test_rotated_ocr_text_gets_a_slim_margin():
    """Gedreht gelesener Text: Rand nach der Zeilenhöhe, nicht nach der Länge des Treffers."""
    from data_black.redact import TextLayer

    layer = TextLayer(ocr=True)
    for i, c in enumerate("Mustermann"):
        layer.add(c, (100, 500 - 30 * (i + 1), 140, 500 - 30 * i), 0)   # senkrecht von unten nach oben
    (x0, y0, x1, y1), = layer.rects_for(0, 10)
    assert x1 - x0 == pytest.approx(40 * 1.3) and y1 - y0 == pytest.approx(300 + 2 * 0.15 * 40)


@needs_tesseract
@pytest.mark.parametrize("angle", [90, 180])
def test_rotated_scan_is_read_upright(tmp_path, angle):
    """Quer oder kopfüber eingescannt: bisher blieb dann alles ungeschwärzt (nur Warnung)."""
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 36)
    except OSError:
        font = ImageFont.load_default(size=36)
    img = Image.new("RGB", (1400, 300), "white")
    draw = ImageDraw.Draw(img)
    draw.text((40, 60), "Mietvertrag zwischen Erika Mustermann", font=font, fill="black")
    draw.text((40, 160), "und der Vermieterin, vertreten durch die Verwaltung", font=font, fill="black")
    img.rotate(angle, expand=True).save(tmp_path / "scan.png")

    m = Matcher(terms(("Erika Mustermann", "NAME")))
    report = process(tmp_path / "scan.png", m, tmp_path / "out.png", tmp_path / "out.txt")
    assert report.ok and report.counts() == {"NAME": 1} and not report.warnings
    assert (tmp_path / "out.txt").read_text().startswith("Mietvertrag zwischen [NAME_1]")
    out = Image.open(tmp_path / "out.png").rotate(-angle, expand=True).convert("L")
    dark = lambda box: sum(1 for v in out.crop(box).getdata() if v < 40) / ((box[2] - box[0]) * (box[3] - box[1]))  # noqa: E731
    assert dark((420, 65, 780, 100)) > 0.5      # Name geschwärzt …
    assert dark((40, 160, 1300, 200)) < 0.2     # … die zweite Zeile nicht


def test_ki_text_hides_misread_words_under_bars():
    """Ein anderer OCR-Durchgang fand den Namen; dieser hat ihn verlesen – die KI bekommt den Platzhalter."""
    from data_black.matcher import local_namer
    from data_black.redact import TextLayer, ki_text

    layer = TextLayer(ocr=True)
    x = 0
    for line, words in enumerate([["Name:", "Enika,", "Musternarm"], ["Betrag", "120,00"]]):
        x = 0
        for word in words:
            for c in word:
                layer.add(c, (x, 40 * line, x + 10, 40 * line + 20), line)
                x += 10
            layer.sep(" ")
            x += 5
        layer.sep("\n")
    bar = ((55, -3, 200, 23), "[NAME_1]")   # Balken über "Enika, Musternarm"
    m = Matcher(terms(("Erika Mustermann", "NAME")))
    assert ki_text(layer, m, local_namer(), [bar]).split("\n")[:2] == ["Name: [NAME_1] ", "Betrag 120,00 "]
    assert ki_text(layer, m, local_namer(), []).startswith("Name: Enika, Musternarm")


# --------------------------------------------------------------------------- Textdateien und andere Formate

def test_csv_bank_export_is_redacted(tmp_path):
    """Kontoumsätze als CSV (oft Windows-1252): Treffer → Platzhalter, sonst bleibt alles gleich."""
    src = tmp_path / "umsaetze.csv"
    lines = ["Buchungstag;Empfänger;IBAN;Betrag", f"01.02.2026;Erika Mustermann;{IBAN};-1.234,56",
             "02.02.2026;Stadtwerke Musterstadt;;-89,00"]
    src.write_bytes("\r\n".join(lines).encode("cp1252"))
    m = Matcher(terms(("Erika Mustermann", "NAME"), (IBAN, "IBAN")))
    report = process(src, m, tmp_path / "out.csv", None)
    assert report.ok and report.counts() == {"NAME": 1, "IBAN": 1}
    assert (tmp_path / "out.csv").read_bytes().decode("cp1252").split("\r\n") == [
        lines[0], "01.02.2026;[NAME_1];[IBAN_1];-1.234,56", lines[2]]
    assert report.text_output == tmp_path / "out.csv"  # die Datei ist zugleich der KI-Text


def test_text_file_keeps_utf8_without_bom(tmp_path):
    src = tmp_path / "notiz.md"
    src.write_text("# Notiz\n\nGespräch mit Frau Müller-Lüdenscheidt\n", encoding="utf-8")
    process(src, Matcher(terms(("Müller-Lüdenscheidt", "NAME"))), tmp_path / "out.md", None)
    assert (tmp_path / "out.md").read_bytes() == "# Notiz\n\nGespräch mit Frau [NAME_1]\n".encode("utf-8")


def test_inbox_handles_text_and_reports_office_files(tmp_path, capsys):
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "Erika Mustermann", "-k", "NAME"])
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "notiz.txt").write_text("Termin mit Erika Mustermann\n", encoding="utf-8")
    (inbox / "brief.docx").write_bytes(b"PK\x03\x04")
    assert main(["--db", db, "inbox", str(tmp_path), "--paket"]) == 0
    out = capsys.readouterr().out
    assert "brief.docx: Format nicht unterstützt (bitte als PDF speichern)" in out
    assert (tmp_path / "output" / "notiz.txt").read_text() == "Termin mit [NAME_1]\n"
    assert not list((tmp_path / "output").glob("notiz (*")) and (tmp_path / "originals" / "notiz.txt").exists()
    bundle = next((tmp_path / "output").glob("KI-Paket_*.md")).read_text()
    assert "Termin mit [NAME_1]" in bundle and "Mustermann" not in bundle


def test_skill_folder_reports_other_documents_without_names(sample_pdf, tmp_path, capsys):
    project = tmp_path / "projekt"
    project.mkdir()
    shutil.copy(sample_pdf, project / "bescheid.pdf")
    (project / "Erika_Mustermann_Umsaetze.csv").write_text("Erika Mustermann;1,00\n", encoding="utf-8")
    (project / "Vertrag_Mustermann.docx").write_bytes(b"PK\x03\x04")
    (project / "README.md").write_text("Projekt\n", encoding="utf-8")
    db = str(tmp_path / "t.db")
    main(["--db", db, "add", "Erika Mustermann", "-k", "NAME"])
    capsys.readouterr()
    assert main(["--db", db, "ordner", str(project)]) == 0
    out = capsys.readouterr().out
    assert "Nicht geschwärzt (anderes Format): 1× .csv, 1× .docx, 1× .md" in out
    assert "Mustermann" not in out
    # Textdateien des Projekts bleiben im Skill unberührt (nur PDFs und Bilder)
    assert (project / "README.md").read_text() == "Projekt\n"
    assert (project / "Erika_Mustermann_Umsaetze.csv").exists()


def test_term_inside_email_keeps_email_placeholder():
    """Ein Begriff als kleiner Teil eines anderen Musters bestimmt nicht dessen Platzhalter."""
    from data_black.patterns import PATTERNS_BY_NAME

    m = Matcher(terms(("Mustermann", "NAME")), [PATTERNS_BY_NAME["email"]])
    text = "Mail an personal@mustermann-soehne.example oder Herrn Mustermann"
    assert with_placeholders(text, m.find(text)) == "Mail an [EMAIL] oder Herrn [NAME_1]"


def test_ki_bundle_reads_windows_csv(tmp_path):
    from data_black.inbox import bundle_text, run_inbox

    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "umsaetze.csv").write_bytes("Empfänger;Betrag\r\nErika Mustermann;-1,00".encode("cp1252"))
    result = run_inbox(tmp_path, Matcher(terms(("Erika Mustermann", "NAME"))))
    assert "Empfänger;Betrag" in bundle_text(result.done) and "[NAME_1];-1,00" in bundle_text(result.done)
