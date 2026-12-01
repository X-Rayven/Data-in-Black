"""Programmfenster: Begriffe, Ausnahmen, Testen, Schwärzen, Rückübersetzen."""

from __future__ import annotations

import json
import queue
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__
from . import db as dbmod
from .db import DEFAULT_DB, PasswordRequired, Term, TermDB, WrongPassword, normalize_category, restore
from .inbox import INBOX, OUTPUT, ORIGINALS, bundle_text, ensure_folders, inbox_files, run_inbox, snapshot
from .matcher import Matcher, build_matcher, local_namer, name_suggestions, with_placeholders
from .patterns import PATTERNS_BY_NAME, iban_problem
from .redact import OTHER_DOCUMENT_SUFFIXES, SUPPORTED_SUFFIXES, process

DEFAULT_CATEGORIES = ["NAME", "ADRESSE", "GEBURTSDATUM", "IBAN", "KONTO", "VERTRAG",
                      "ARBEITGEBER", "KENNZEICHEN", "PRIVAT"]
KIND_LABELS = {"auto": "automatisch", "text": "Text", "number": "Zahlenfolge", "regex": "Regex"}
LABEL_KINDS = {v: k for k, v in KIND_LABELS.items()}
# Vornamen bis zu dieser Länge nicht einzeln eintragen – "Max" träfe sonst auch "max. 500 €".
MIN_NAME_PART = 4
FONT = ("Helvetica", 14)
HINT = {"foreground": "gray"}
APPEARANCES = {"Automatisch": "auto", "Hell": "light", "Dunkel": "dark"}
NEW_CATEGORY = "Neue Kategorie …"


def split_entries(raw: str) -> list[str]:
    """'a; b\\nc' → ['a', 'b', 'c'] – leere Einträge und Dopplungen fallen weg."""
    entries: list[str] = []
    for part in re.split(r"[;\n]", raw):
        part = part.strip()
        if part and part not in entries:
            entries.append(part)
    return entries


def split_name_parts(name: str) -> tuple[list[str], list[str]]:
    """'Dr. Erika von Mustermann' → (['Erika', 'Mustermann'], ['Dr', 'von']).

    Nur Namen aus Buchstaben werden aufgeteilt – eine IBAN oder Kundennummer in der
    Kategorie NAME zerfiele sonst in Ziffernblöcke, die dann auch Beträge treffen.
    """
    if any(c.isdigit() for c in name):
        return [], []
    tokens = [t.strip(".,") for t in name.split()]
    tokens = [t for t in tokens if t]
    if len(tokens) < 2:
        return [], []
    parts = [t for t in tokens if len(t) >= MIN_NAME_PART]
    short = [t for t in tokens if len(t) < MIN_NAME_PART]
    return parts, short


def open_path(path: Path) -> None:
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([opener, str(path)])


def reveal_path(path: Path) -> None:
    """Datei im Finder markieren (andere Systeme: Ordner öffnen)."""
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    else:
        open_path(path.parent)


def display_path(path: Path) -> str:
    """Pfad mit ~ statt Benutzerordner – kürzer und ohne den Benutzernamen."""
    try:
        return "~/" + str(path.relative_to(Path.home()))
    except ValueError:
        return str(path)


def _scrolled_text(parent, **kw) -> tk.Text:
    frame = ttk.Frame(parent)
    text = tk.Text(frame, wrap="word", font=FONT, undo=True, **kw)
    bar = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=bar.set)
    text.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    text.frame = frame  # zum Platzieren
    return text


def ask_text(parent: tk.Misc, title: str, prompt: str, secret: bool = False) -> str | None:
    """Kleines Eingabefenster – Ersatz für tkinter.simpledialog.

    simpledialog ruft unter macOS ``::tk::unsupported::MacWindowStyle`` auf, das es in Tk 9
    nicht mehr gibt – die App stürzte beim Öffnen ab. Gibt den Text zurück (None = Abbrechen).
    """
    win = tk.Toplevel(parent)
    win.title(title)
    win.resizable(False, False)
    if parent.winfo_viewable():
        win.transient(parent)
    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=prompt).pack(anchor="w")
    entry = ttk.Entry(body, width=34, show="•" if secret else "")
    entry.pack(fill="x", pady=(6, 12))
    result: list[str | None] = [None]

    def ok(_=None) -> None:
        result[0] = entry.get()
        win.destroy()

    buttons = ttk.Frame(body)
    buttons.pack(anchor="e")
    ttk.Button(buttons, text="Abbrechen", command=win.destroy).pack(side="right")
    ttk.Button(buttons, text="OK", command=ok).pack(side="right", padx=(0, 6))
    win.bind("<Return>", ok)
    win.bind("<Escape>", lambda _: win.destroy())
    win.ask_entry, win.ask_ok = entry, ok  # für Tests
    win.lift()
    win.attributes("-topmost", True)
    win.after(300, lambda: win.winfo_exists() and win.attributes("-topmost", False))
    entry.focus_force()
    win.wait_visibility()
    win.grab_set()
    parent.wait_window(win)
    return result[0]


class Choice(ttk.Frame):
    """Auswahl über ein natives Menü, optional mit Textfeld zum freien Eintippen.

    Ersetzt ttk.Combobox: deren Aufklappliste ist unter macOS ein eigenes Fenster mit
    globaler Maussperre (grab) und kann danach das ganze Fenster blockieren.
    """

    def __init__(self, parent, values: list[str], value: str, width: int = 14,
                 allow_new: bool = False, on_pick=None):
        super().__init__(parent)
        self.var = tk.StringVar(value=value)
        self.on_pick = on_pick
        # allow_new: letzter Menüeintrag „Neue Kategorie …“ fragt nach einem eigenen Wert.
        self.allow_new = allow_new
        self.button = ttk.Menubutton(self, textvariable=self.var, width=width)
        self.button.pack(side="left")
        # Das Menü muss ein Kind des Menubuttons sein.
        self.menu = tk.Menu(self.button, tearoff=False)
        self.button.configure(menu=self.menu)
        self.set_values(values)

    def set_values(self, values: list[str]) -> None:
        self.menu.delete(0, "end")
        for v in values:
            self.menu.add_command(label=v, command=lambda v=v: self.pick(v))
        if self.allow_new:
            self.menu.add_separator()
            self.menu.add_command(label=NEW_CATEGORY, command=self.ask_new)

    def ask_new(self) -> None:
        value = ask_text(self.winfo_toplevel(), "Neue Kategorie", "Name der Kategorie (z. B. KRANKENKASSE):")
        if value and value.strip():
            self.pick(normalize_category(value))

    def pick(self, value: str) -> None:
        self.var.set(value)
        if self.on_pick:
            self.on_pick()

    def get(self) -> str:
        return self.var.get()

    def set(self, value: str) -> None:
        self.var.set(value)


def describe_source(source: str, matcher: Matcher) -> str:
    """'begriff:3' → 'Begriff „Erika Mustermann“', 'muster:iban' → 'Muster: IBAN (mit Prüfsumme)'."""
    terms = {f"begriff:{t.id}": t for t in matcher.terms}
    if source in terms:
        return f"Begriff „{terms[source].value}“"
    pattern = PATTERNS_BY_NAME.get(source.removeprefix("muster:"))
    return f"Muster: {pattern.description}" if pattern else source


def _set_text(widget: tk.Text, value: str) -> None:
    state = widget.cget("state")
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", value)
    widget.configure(state=state)


# =========================================================================== Fenster

class App:
    def __init__(self, root: tk.Tk, db_path: Path = DEFAULT_DB, base: Path | None = None,
                 db: TermDB | None = None):
        self.root = root
        self.db_path = Path(db_path)
        self.db = db or TermDB(db_path)  # bereits entsperrte Datenbank (Passwort) oder neu öffnen
        # Ordner: ausdrücklich angegeben > zuletzt gewählt > aktueller Ordner
        saved = self.db.setting("ordner")
        if base:
            self.base = Path(base)
            self.db.set_setting("ordner", str(self.base))
        elif saved and Path(saved).is_dir():
            self.base = Path(saved)
        else:
            self.base = Path.cwd()
        self._matcher: Matcher | None = None

        root.title("DiB")
        root.geometry(self.db.setting("fenster", "920x760"))
        root.minsize(700, 560)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        self._build_header()

        self.notebook = ttk.Notebook(root)
        self.notebook.grid(row=1, column=0, sticky="nsew", padx=10, pady=(4, 0))
        self.terms = TermsTab(self)
        self.exceptions = ExceptionsTab(self)
        self.test = TestTab(self)
        self.redact = RedactTab(self)
        self.restore = RestoreTab(self)
        for tab, title in ((self.terms, "Begriffe"), (self.exceptions, "Ausnahmen"),
                           (self.test, "Testen"), (self.redact, "Schwärzen"),
                           (self.restore, "Rückübersetzen")):
            self.notebook.add(tab, text=f"  {title}  ")
        self.notebook.bind("<<NotebookTabChanged>>", lambda _: self._on_tab())

        bottom = ttk.Frame(root)
        bottom.grid(row=2, column=0, sticky="ew", padx=12, pady=10)
        self.status = ttk.Label(bottom, text="")
        self.status.pack(side="left")
        ttk.Button(bottom, text="Beenden", command=self.quit).pack(side="right")
        ttk.Button(bottom, text="Passwort …", command=lambda: PasswordDialog(self)).pack(side="right", padx=(0, 12))
        saved = self.db.setting("darstellung", "auto")
        label = next((k for k, v in APPEARANCES.items() if v == saved), "Automatisch")
        self.appearance = Choice(bottom, list(APPEARANCES), label, width=11,
                                 on_pick=lambda: self.set_appearance(APPEARANCES[self.appearance.get()]))
        self.appearance.pack(side="right", padx=(0, 12))
        ttk.Label(bottom, text="Darstellung:").pack(side="right", padx=(0, 4))
        self.set_appearance(saved)

        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.createcommand("tk::mac::Quit", self.quit)  # Cmd+Q
        # Dateien aufs App-Symbol ziehen (oder „Öffnen mit …“) → in die Inbox kopieren
        root.createcommand("::tk::mac::OpenDocument", self.open_documents)
        root.bind_all("<Command-w>", lambda _: self.quit())
        for i, tab in enumerate(self.notebook.tabs()):  # Cmd+1 … Cmd+5 wechselt den Reiter
            root.bind_all(f"<Command-Key-{i + 1}>", lambda _, t=tab: self.notebook.select(t))
        root.bind_all("<Command-f>", lambda _: self.terms.focus_search())
        self.data_changed()
        self.terms.input.focus_set()

    def _build_header(self) -> None:
        header = ttk.Frame(self.root)
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 0))
        try:
            from PIL import ImageTk

            from .icon import make_icon

            self._logo = ImageTk.PhotoImage(make_icon(96).resize((48, 48)))  # Referenz halten
            ttk.Label(header, image=self._logo).pack(side="left")
        except Exception:  # pragma: no cover - nur Kosmetik
            pass
        words = ttk.Frame(header)
        words.pack(side="left", padx=(10, 0))
        title = ttk.Frame(words)
        title.pack(anchor="w")
        ttk.Label(title, text="DiB", font=("Helvetica", 24, "bold")).pack(side="left")
        ttk.Label(title, text="Data in", font=("Helvetica", 16, "bold")).pack(side="left", padx=(12, 4))
        # „Black“ im Schwärzungsbalken; 1 px grauer Rand, damit er auch im Dunkelmodus sichtbar bleibt
        bar = tk.Frame(title, bg="#6e6e73", padx=1, pady=1)
        bar.pack(side="left")
        tk.Label(bar, text=" Black ", font=("Helvetica", 16, "bold"), bg="#141416", fg="#faf9f5",
                 padx=2, pady=0).pack()
        ttk.Label(words, text="Private Daten schwärzen – lokal, bevor die KI sie sieht.", **HINT).pack(anchor="w")

    def set_appearance(self, mode: str) -> None:
        """Hell, Dunkel oder wie macOS (auto) – für alle Fenster des Programms."""
        self.db.set_setting("darstellung", mode)
        for window in [self.root] + [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]:
            self.style_window(window)

    def style_window(self, window: tk.Misc) -> None:
        try:
            window.wm_attributes("-appearance", self.db.setting("darstellung", "auto"))
        except tk.TclError:  # ältere Tk-Versionen oder andere Systeme: einfach Systemdarstellung
            pass

    def open_documents(self, *paths: str) -> None:
        files = [Path(p) for p in paths if Path(p).is_file()]
        if files:
            self.notebook.select(self.redact)
            self.redact.copy_to_inbox(files)

    def matcher(self) -> Matcher:
        if self._matcher is None:
            self._matcher = build_matcher(self.db)
        return self._matcher

    def data_changed(self) -> None:
        """Nach jeder Änderung an Begriffen oder Ausnahmen."""
        self._matcher = None
        self.terms.refresh()
        self.exceptions.refresh()
        self.test.update_preview()
        n_terms, n_ex = len(self.db.all()), len(self.db.exceptions())
        lock = " · 🔒 verschlüsselt" if self.db.encrypted else ""
        self.root.title(f"DiB – Data in Black {__version__} · {n_terms} Begriffe, {n_ex} Ausnahmen{lock}")

    def say(self, text: str) -> None:
        self.status.configure(text=text)

    def _on_tab(self) -> None:
        self.say("")
        current = self.notebook.nametowidget(self.notebook.select())
        if hasattr(current, "on_show"):
            current.on_show()

    def quit(self) -> None:
        if self.redact.running:
            messagebox.showinfo("Bitte warten", "Das Schwärzen läuft noch.", parent=self.root)
            return
        pending = self.terms.input.get("1.0", "end").strip()
        if pending and not messagebox.askyesno(
                "Beenden?", f"Diese Eingabe ist noch nicht gespeichert:\n\n{pending}\n\nTrotzdem beenden?",
                parent=self.root):
            self.notebook.select(self.terms)
            self.terms.input.focus_set()
            return
        self.db.set_setting("fenster", self.root.geometry())
        self.db.close()
        self.root.destroy()


# =========================================================================== Begriffe

class TermsTab(ttk.Frame):
    def __init__(self, app: App):
        super().__init__(app.notebook, padding=10)
        self.app = app
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        new = ttk.LabelFrame(self, text="Neue Begriffe – mehrere mit ; trennen", padding=10)
        new.grid(row=0, column=0, sticky="ew")
        new.columnconfigure(0, weight=1)
        self.input = tk.Text(new, height=3, wrap="word", font=FONT, undo=True)
        self.input.grid(row=0, column=0, sticky="ew")
        ttk.Label(new, text="z. B.  Erika Mustermann; Musterstraße 12; DE89 3704 0044 0532 0130 00   "
                            "(Enter = hinzufügen, Shift+Enter = neue Zeile)", **HINT
                  ).grid(row=1, column=0, sticky="w", pady=(4, 8))

        opts = ttk.Frame(new)
        opts.grid(row=2, column=0, sticky="ew")
        ttk.Label(opts, text="Kategorie:").pack(side="left")
        self.category = Choice(opts, DEFAULT_CATEGORIES, "NAME", width=16, allow_new=True,
                               on_pick=lambda: self._move_focus(self.input))
        self.category.pack(side="left", padx=(4, 14))
        ttk.Label(opts, text="Art:").pack(side="left")
        self.kind = Choice(opts, list(KIND_LABELS.values()), KIND_LABELS["auto"], width=11,
                           on_pick=lambda: self._move_focus(self.input))
        self.kind.pack(side="left", padx=(4, 14))
        ttk.Button(opts, text="Hinzufügen", command=self.add).pack(side="right")
        self.split_names = tk.BooleanVar(value=True)
        ttk.Checkbutton(new, text="Bei Kategorie NAME: Vor- und Nachname zusätzlich einzeln eintragen",
                        variable=self.split_names).grid(row=3, column=0, sticky="w", pady=(8, 0))

        listing = ttk.LabelFrame(self, text="Gespeicherte Begriffe", padding=10)
        listing.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        listing.columnconfigure(0, weight=1)
        listing.rowconfigure(1, weight=1)

        search = ttk.Frame(listing)
        search.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Label(search, text="Suchen:").pack(side="left")
        self.filter = tk.StringVar()
        self.filter.trace_add("write", lambda *_: self.refresh())
        self.search = ttk.Entry(search, textvariable=self.filter)
        self.search.pack(side="left", fill="x", expand=True, padx=(4, 0))

        self.tree = ttk.Treeview(listing, columns=("category", "kind", "value"), show="headings")
        self._sort = ("category", False)  # Spalte, absteigend
        self._titles = {"category": "Kategorie", "kind": "Art", "value": "Begriff"}
        for col, width, stretch in (("category", 130, False), ("kind", 100, False), ("value", 400, True)):
            self.tree.heading(col, text=self._titles[col], command=lambda c=col: self.sort_by(c))
            self.tree.column(col, width=width, stretch=stretch)
        self.tree.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(listing, orient="vertical", command=self.tree.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)

        buttons = ttk.Frame(listing)
        buttons.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(buttons, text="Importieren …", command=self.import_csv).pack(side="left")
        ttk.Button(buttons, text="Sichern (CSV) …", command=self.export_csv).pack(side="left", padx=6)
        ttk.Button(buttons, text="Ausgewählte löschen", command=self.delete_selected).pack(side="right")
        ttk.Button(buttons, text="Bearbeiten …", command=self.edit_selected).pack(side="right", padx=6)

        self._bind_keys()

    def _bind_keys(self) -> None:
        self.input.bind("<Return>", self._on_return)
        # Tab springt weiter statt ein Tabulatorzeichen einzufügen.
        self.input.bind("<Tab>", lambda e: self._move_focus(e.widget.tk_focusNext()))
        self.input.bind("<Shift-Tab>", lambda e: self._move_focus(e.widget.tk_focusPrev()))
        self.tree.bind("<Double-1>", lambda _: self.edit_selected())
        self.tree.bind("<Return>", lambda _: self.edit_selected())
        self.tree.bind("<BackSpace>", lambda _: self.delete_selected())
        self.tree.bind("<Delete>", lambda _: self.delete_selected())

    def _move_focus(self, widget) -> str:
        widget.focus_set()
        return "break"

    def focus_search(self) -> None:
        self.app.notebook.select(self)
        self.search.focus_set()

    def sort_by(self, column: str) -> None:
        current, descending = self._sort
        self._sort = (column, not descending if column == current else False)
        self.refresh()

    def _on_return(self, event) -> str | None:
        if event.state & 0x1:  # Shift gedrückt → normale neue Zeile
            return None
        self.add()
        return "break"

    def _submit_from_options(self) -> str:
        """Enter in Kategorie/Art: Eingabe speichern und zurück ins Eingabefeld."""
        if self.input.get("1.0", "end").strip():
            self.add()
        return self._move_focus(self.input)

    # ------------------------------------------------------------------ Aktionen

    def add(self) -> None:
        entries = split_entries(self.input.get("1.0", "end"))
        if not entries:
            self.app.say("Nichts eingegeben.")
            return
        kind = LABEL_KINDS[self.kind.get()]
        category = self.category.get() or "PRIVAT"
        split = self.split_names.get() and category.strip().upper() == "NAME" and kind in ("auto", "text")

        to_add: list[str] = []
        skipped_short: list[str] = []
        for entry in entries:
            to_add.append(entry)
            if split:
                parts, short = split_name_parts(entry)
                to_add.extend(p for p in parts if p not in to_add)
                skipped_short.extend(s for s in short if s not in skipped_short)

        added, duplicates, failed = [], 0, []
        for value in to_add:
            if kind in ("auto", "number") and (problem := iban_problem(value)):
                failed.append((value, problem))
                continue
            try:
                term = self.app.db.add(value, kind=kind, category=category)
            except (ValueError, re.error) as exc:
                failed.append((value, exc))
                continue
            if term:
                added.append(term.id)
            else:
                duplicates += 1

        # Fehlgeschlagene Einträge bleiben zum Korrigieren stehen.
        _set_text(self.input, "; ".join(v for v, _ in failed))
        self.app.data_changed()
        self.refresh(select=added)

        parts = [f"{len(added)} hinzugefügt"]
        if duplicates:
            parts.append(f"{duplicates} schon vorhanden")
        if skipped_short:
            parts.append(f"zu kurz für einzeln: {', '.join(skipped_short)}")
        if failed:
            parts.append(f"{len(failed)} fehlerhaft")
            messagebox.showerror("Nicht gespeichert",
                                 "\n".join(f"{v}: {exc}" for v, exc in failed), parent=self)
        self.app.say(", ".join(parts) + ".")
        self.input.focus_set()

    def selected_terms(self) -> list[Term]:
        by_id = {t.id: t for t in self.app.db.all()}
        return [by_id[int(i)] for i in self.tree.selection() if int(i) in by_id]

    def delete_selected(self) -> None:
        terms = self.selected_terms()
        if not terms:
            self.app.say("Erst Einträge in der Liste auswählen.")
            return
        names = [t.value for t in terms]
        preview = "\n".join(names[:10]) + (f"\n… und {len(names) - 10} weitere" if len(names) > 10 else "")
        if not messagebox.askyesno("Löschen?", f"{len(terms)} Begriff(e) löschen?\n\n{preview}", parent=self):
            return
        for t in terms:
            self.app.db.remove(t.id)
        self.app.data_changed()
        self.app.say(f"{len(terms)} gelöscht.")

    def edit_selected(self) -> None:
        terms = self.selected_terms()
        if len(terms) != 1:
            self.app.say("Zum Bearbeiten genau einen Eintrag auswählen.")
            return
        EditDialog(self, terms[0])

    def save_edit(self, term_id: int, value: str, kind_label: str, category: str) -> bool:
        try:
            self.app.db.update(term_id, value, LABEL_KINDS[kind_label], category)
        except (ValueError, re.error) as exc:
            messagebox.showerror("Nicht gespeichert", str(exc), parent=self)
            return False
        self.app.data_changed()
        self.refresh(select=[term_id])
        self.app.say("Geändert.")
        return True

    def export_csv(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self, title="Begriffe sichern", defaultextension=".csv",
            initialfile="DiB-begriffe.csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        count = self.app.db.export_csv(Path(path))
        messagebox.showinfo("Gesichert", f"{count} Einträge gesichert in\n{path}\n\n"
                            "Die Datei enthält deine privaten Daten – bitte sicher aufbewahren "
                            "und nicht an eine KI geben.", parent=self)

    def import_csv(self) -> None:
        path = filedialog.askopenfilename(
            parent=self, title="Begriffe importieren",
            filetypes=[("CSV oder Text", "*.csv *.txt"), ("Alle Dateien", "*")])
        if not path:
            return
        try:
            added, skipped = self.app.db.import_csv(Path(path), self.category.get() or "PRIVAT")
        except (ValueError, re.error, OSError, UnicodeDecodeError) as exc:
            messagebox.showerror("Import fehlgeschlagen", str(exc), parent=self)
            return
        self.app.data_changed()
        self.app.say(f"{added} importiert, {skipped} waren schon vorhanden.")

    def refresh(self, select: list[int] = ()) -> None:
        terms = self.app.db.all()
        needle = self.filter.get().strip().lower()
        column, descending = self._sort
        key = {"category": lambda t: (t.category, t.value.casefold()),
               "kind": lambda t: (KIND_LABELS[t.kind], t.value.casefold()),
               "value": lambda t: t.value.casefold()}[column]
        for col, title in self._titles.items():
            arrow = (" ▼" if descending else " ▲") if col == column else ""
            self.tree.heading(col, text=title + arrow)
        self.tree.delete(*self.tree.get_children())
        for t in sorted(terms, key=key, reverse=descending):
            if needle and needle not in f"{t.value} {t.category}".lower():
                continue
            self.tree.insert("", "end", iid=str(t.id), values=(t.category, KIND_LABELS[t.kind], t.value))
        visible = [str(i) for i in select if self.tree.exists(str(i))]
        if visible:
            self.tree.selection_set(visible)
            self.tree.see(visible[-1])
        self.category.set_values(self.categories(terms))

    @staticmethod
    def categories(terms: list[Term]) -> list[str]:
        return DEFAULT_CATEGORIES + sorted({t.category for t in terms} - set(DEFAULT_CATEGORIES))


class EditDialog(tk.Toplevel):
    def __init__(self, tab: TermsTab, term: Term):
        super().__init__(tab)
        self.tab, self.term = tab, term
        self.title("Begriff bearbeiten")
        self.transient(tab.winfo_toplevel())
        tab.app.style_window(self)
        self.resizable(False, False)
        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)

        ttk.Label(body, text="Begriff:").grid(row=0, column=0, sticky="w")
        self.value = ttk.Entry(body, width=44, font=FONT)
        self.value.insert(0, term.value)
        self.value.grid(row=0, column=1, columnspan=3, sticky="ew", pady=4)
        ttk.Label(body, text="Kategorie:").grid(row=1, column=0, sticky="w")
        self.category = Choice(body, tab.categories(tab.app.db.all()), term.category, width=16,
                               allow_new=True)
        self.category.grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(body, text="Art:").grid(row=1, column=2, sticky="e", padx=(12, 4))
        self.kind = Choice(body, list(KIND_LABELS.values()), KIND_LABELS[term.kind], width=11)
        self.kind.grid(row=1, column=3, sticky="w", pady=4)

        buttons = ttk.Frame(body)
        buttons.grid(row=2, column=0, columnspan=4, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Abbrechen", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Speichern", command=self.save).pack(side="right", padx=6)

        self.bind("<Return>", lambda _: self.save())
        self.bind("<Escape>", lambda _: self.destroy())
        self.value.focus_set()
        self.value.select_range(0, "end")
        self.grab_set()

    def save(self) -> None:
        if self.tab.save_edit(self.term.id, self.value.get(), self.kind.get(), self.category.get()):
            self.destroy()


# =========================================================================== Ausnahmen

class ExceptionsTab(ttk.Frame):
    def __init__(self, app: App):
        super().__init__(app.notebook, padding=10)
        self.app = app
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        ttk.Label(self, wraplength=820, justify="left", text=(
            "Ausnahmen werden nie geschwärzt, auch wenn sie einem Begriff oder Muster entsprechen. "
            "Beispiele: „Maier“, wenn die tolerante Scan-Suche es für „Meier“ hält, oder "
            "„Mustermann GmbH“, wenn der Firmenname stehen bleiben soll, obwohl „Mustermann“ geschwärzt wird."
        )).grid(row=0, column=0, sticky="w", pady=(0, 10))

        new = ttk.Frame(self)
        new.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.input = ttk.Entry(new, font=FONT)
        self.input.pack(side="left", fill="x", expand=True)
        self.input.bind("<Return>", lambda _: self.add())
        ttk.Button(new, text="Hinzufügen", command=self.add).pack(side="left", padx=(8, 0))
        ttk.Label(self, text="Mehrere mit ; trennen, Enter = hinzufügen", **HINT).grid(
            row=2, column=0, sticky="w", pady=(0, 8))

        self.tree = ttk.Treeview(self, columns=("value",), show="headings")
        self.tree.heading("value", text="Ausnahme")
        self.tree.grid(row=3, column=0, sticky="nsew")
        self.tree.bind("<BackSpace>", lambda _: self.delete_selected())
        self.tree.bind("<Delete>", lambda _: self.delete_selected())
        ttk.Button(self, text="Ausgewählte löschen", command=self.delete_selected).grid(
            row=4, column=0, sticky="e", pady=(8, 0))

    def on_show(self) -> None:
        self.input.focus_set()

    def add(self) -> None:
        entries = split_entries(self.input.get())
        if not entries:
            self.app.say("Nichts eingegeben.")
            return
        added = [ex for ex in (self.app.db.add_exception(e) for e in entries) if ex]
        self.input.delete(0, "end")
        self.app.data_changed()
        if added:
            self.tree.selection_set([str(ex.id) for ex in added])
        dup = len(entries) - len(added)
        self.app.say(f"{len(added)} Ausnahme(n) hinzugefügt" + (f", {dup} schon vorhanden." if dup else "."))

    def delete_selected(self) -> None:
        ids = [int(i) for i in self.tree.selection()]
        if not ids:
            self.app.say("Erst Einträge in der Liste auswählen.")
            return
        for ex_id in ids:
            self.app.db.remove_exception(ex_id)
        self.app.data_changed()
        self.app.say(f"{len(ids)} Ausnahme(n) gelöscht.")

    def refresh(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for ex in self.app.db.exceptions():
            self.tree.insert("", "end", iid=str(ex.id), values=(ex.value,))


# =========================================================================== Testen

class TestTab(ttk.Frame):
    def __init__(self, app: App):
        super().__init__(app.notebook, padding=10)
        self.app = app
        self._pending = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=2)
        self.rowconfigure(4, weight=1)
        self.rowconfigure(6, weight=1)

        head = ttk.Frame(self)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(head, text="Text eintippen oder einfügen – markiert wird, was geschwärzt würde:").pack(side="left")
        self.ocr = tk.BooleanVar(value=False)
        ttk.Checkbutton(head, text="wie in einem Scan (OCR-tolerant)", variable=self.ocr,
                        command=self.update_preview).pack(side="right")

        self.input = _scrolled_text(self, height=7)
        self.input.frame.grid(row=1, column=0, sticky="nsew")
        self.input.tag_configure("hit", background="#ffd54f", foreground="black")
        self.input.bind("<KeyRelease>", lambda _: self._schedule())
        self.input.bind("<<Paste>>", lambda _: self._schedule())
        self.input.insert("1.0", "Frau Erika Mustermann, IBAN DE89 3704 0044 0532 0130 00, "
                                 "Erstattung 1.234,56 EUR")

        self.summary = ttk.Label(self, text="")
        self.summary.grid(row=2, column=0, sticky="w", pady=(6, 0))

        ttk.Label(self, text="Gefunden:").grid(row=3, column=0, sticky="w", pady=(8, 2))
        self.hits = ttk.Treeview(self, columns=("category", "text", "source"), show="headings", height=5)
        for col, title, width in (("category", "Kategorie", 130), ("text", "Im Text", 260),
                                  ("source", "Erkannt durch", 300)):
            self.hits.heading(col, text=title)
            self.hits.column(col, width=width)
        self.hits.grid(row=4, column=0, sticky="nsew")

        ttk.Label(self, text="So sieht es die KI:").grid(row=5, column=0, sticky="w", pady=(8, 2))
        self.output = _scrolled_text(self, height=4, state="disabled")
        self.output.frame.grid(row=6, column=0, sticky="nsew")

    def on_show(self) -> None:
        self.update_preview()
        self.input.focus_set()

    def _schedule(self) -> None:
        if self._pending:
            self.after_cancel(self._pending)
        self._pending = self.after(250, self.update_preview)

    def update_preview(self) -> None:
        self._pending = None
        text = self.input.get("1.0", "end-1c")
        try:
            matcher = self.app.matcher()
        except ValueError as exc:
            self.summary.configure(text=str(exc))
            return
        matches = matcher.find(text, ocr=self.ocr.get())

        self.input.tag_remove("hit", "1.0", "end")
        for m in matches:
            self.input.tag_add("hit", f"1.0+{m.start}c", f"1.0+{m.end}c")

        self.hits.delete(*self.hits.get_children())
        for m in matches:
            self.hits.insert("", "end", values=(m.category, " ".join(m.text(text).split()),
                                                describe_source(m.source, matcher)))

        _set_text(self.output, with_placeholders(text, matches, local_namer()))
        self.summary.configure(text=f"{len(matches)} Stelle(n) würden geschwärzt." if matches
                               else "Nichts gefunden – dieser Text bliebe unverändert.")


# =========================================================================== Schwärzen

class RedactTab(ttk.Frame):
    def __init__(self, app: App):
        super().__init__(app.notebook, padding=10)
        self.app = app
        self.running = False
        self._events: queue.Queue = queue.Queue()
        self._done: list = []          # Berichte des letzten Durchlaufs (für „KI-Texte kopieren“)
        self._failed: dict = {}        # Automatik: fehlgeschlagene Dateien nicht endlos wiederholen
        self._previous: dict = {}      # Automatik: Stand beim letzten Blick (fertig kopiert?)
        self._auto_run = False
        self.columnconfigure(0, weight=1)
        self.rowconfigure(5, weight=1)

        where = ttk.Frame(self)
        where.grid(row=0, column=0, sticky="ew")
        self.where = ttk.Label(where, text="", wraplength=680)
        self.where.pack(side="left")
        ttk.Button(where, text="Anderer Ordner …", command=self.choose_base).pack(side="right")

        folders = ttk.Frame(self)
        folders.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        for label, name in (("Inbox öffnen", INBOX), ("Output öffnen", OUTPUT), ("Originale öffnen", ORIGINALS)):
            ttk.Button(folders, text=label,
                       command=lambda n=name: self._open_folder(n)).pack(side="left", padx=(0, 6))
        ttk.Button(folders, text="Dateien hinzufügen …", command=self.add_files).pack(side="right")

        run = ttk.Frame(self)
        run.grid(row=2, column=0, sticky="ew", pady=(14, 0))
        self.waiting = ttk.Label(run, text="", font=("Helvetica", 15, "bold"))
        self.waiting.pack(side="left")
        self.start = ttk.Button(run, text="Jetzt schwärzen", command=self.run)
        self.start.pack(side="right")
        self.preview = ttk.Button(run, text="Vorschau …", command=lambda: PreviewDialog(self))
        self.preview.pack(side="right", padx=(0, 6))
        self.with_text = self._remembered("ki_text", True)
        ttk.Checkbutton(run, text="KI-Text (.txt) erzeugen", variable=self.with_text).pack(side="right", padx=12)
        self.auto = self._remembered("automatisch", False)
        ttk.Checkbutton(run, text="Automatisch", variable=self.auto).pack(side="right")

        self.progress = ttk.Progressbar(self, mode="determinate")
        self.progress.grid(row=3, column=0, sticky="ew", pady=(12, 2))
        self.current = ttk.Label(self, text="", **HINT)
        self.current.grid(row=4, column=0, sticky="w")

        self.results = ttk.Treeview(self, columns=("status", "file", "info"), show="headings")
        for col, title, width, stretch in (("status", "", 40, False), ("file", "Datei", 330, False),
                                           ("info", "Ergebnis", 500, True)):
            self.results.heading(col, text=title)
            self.results.column(col, width=width, stretch=stretch, anchor="center" if col == "status" else "w")
        self.results.grid(row=5, column=0, sticky="nsew", pady=(8, 0))
        self.results.bind("<Double-1>", lambda _: self.open_selected())
        # Lange Ergebnisse passen nicht in die Spalte – beim Anklicken ganz anzeigen.
        self.results.bind("<<TreeviewSelect>>", lambda _: self._show_selected())
        self._paths: dict[str, Path] = {}

        after = ttk.Frame(self)
        after.grid(row=6, column=0, sticky="ew", pady=(6, 0))
        self.summary = ttk.Label(after, text="Doppelklick auf ein Ergebnis öffnet die Datei.", **HINT)
        self.summary.pack(side="left")
        self.copy_texts = ttk.Button(after, text="KI-Texte kopieren", command=self.copy_ki_texts,
                                     state="disabled")
        self.copy_texts.pack(side="right")
        ttk.Button(after, text="Im Finder zeigen", command=self.reveal_selected).pack(side="right", padx=6)
        self.detail = ttk.Label(self, text="", wraplength=820, justify="left")
        self.detail.grid(row=7, column=0, sticky="w", pady=(4, 0))
        self.refresh_waiting()
        self._watch_inbox()

    def on_show(self) -> None:
        self.refresh_waiting()

    def _remembered(self, key: str, default: bool) -> tk.BooleanVar:
        """Häkchen, das sich über Programmstarts hinweg merkt."""
        var = tk.BooleanVar(value=self.app.db.setting(key, "1" if default else "0") == "1")
        var.trace_add("write", lambda *_: self.app.db.set_setting(key, "1" if var.get() else "0"))
        return var

    def _open_folder(self, name: str) -> None:
        ensure_folders(self.app.base)
        open_path(self.app.base / name)

    def add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self, title="Dateien in die Inbox kopieren",
            filetypes=[("PDFs, Bilder, Text", " ".join(f"*{s} *{s.upper()}" for s in sorted(SUPPORTED_SUFFIXES))),
                       ("Alle Dateien", "*")])
        self.copy_to_inbox([Path(p) for p in paths])

    def copy_to_inbox(self, paths: list[Path]) -> None:
        """Kopiert (nicht verschiebt) – das Original bleibt, wo es war."""
        if not paths:
            return
        inbox = ensure_folders(self.app.base)[0]
        for src in paths:
            target, n = inbox / src.name, 2
            while target.exists():
                target = inbox / f"{src.stem} ({n}){src.suffix}"
                n += 1
            shutil.copy2(src, target)
        self.refresh_waiting()
        self.app.say(f"{len(paths)} Datei(en) in die Inbox kopiert.")

    def choose_base(self) -> None:
        path = filedialog.askdirectory(parent=self, initialdir=self.app.base,
                                       title=f"Ordner für {INBOX}/, {OUTPUT}/, {ORIGINALS}/ wählen")
        if path:
            self.app.base = Path(path)
            self.app.db.set_setting("ordner", path)
            self._failed.clear()
            self.refresh_waiting()

    def refresh_waiting(self) -> None:
        self.where.configure(text=f"Ordner: {display_path(self.app.base)}")
        if self.running:
            return
        n = len(inbox_files(self.app.base)) if (self.app.base / INBOX).is_dir() else 0
        self.waiting.configure(text=f"{n} Datei(en) in der Inbox" if n else "Die Inbox ist leer")
        self.start.configure(state="normal" if n else "disabled")
        self.preview.configure(state="normal" if n else "disabled")

    def _watch_inbox(self) -> None:
        # Neue Dateien in der Inbox ohne Neustart anzeigen – und im Automatik-Modus schwärzen.
        self.refresh_waiting()
        if self.auto.get() and not self.running:
            current = snapshot(self.app.base)
            self._failed = {f: sig for f, sig in self._failed.items() if current.get(f) == sig}
            ready = {f: sig for f, sig in current.items() if f not in self._failed}
            # Erst schwärzen, wenn sich seit dem letzten Blick nichts geändert hat (fertig kopiert).
            if ready and ready == self._previous:
                self.run(auto=True)
                self._previous = {}
            else:
                self._previous = ready
        self.after(2000, self._watch_inbox)

    def run(self, auto: bool = False) -> None:
        if self.running:
            return
        try:
            matcher = self.app.matcher()
        except ValueError as exc:
            if not auto:
                messagebox.showerror("Nichts zu tun", str(exc), parent=self)
            return
        self._auto_run = auto
        self.running = True
        self.start.configure(state="disabled")
        self.results.delete(*self.results.get_children())
        self._paths.clear()
        self.detail.configure(text="")
        self.progress.configure(value=0, maximum=max(1, len(inbox_files(self.app.base))))
        self.summary.configure(text="")
        self.copy_texts.configure(state="disabled")
        # Automatik: schon fehlgeschlagene Dateien überspringen; von Hand: alles neu versuchen.
        ignore = frozenset(self._failed) if auto else frozenset()
        args = (self.app.base, matcher, self.app.db, self.with_text.get(), ignore)
        threading.Thread(target=self._work, args=args, daemon=True).start()
        self.after(100, self._poll)

    def _work(self, base: Path, matcher: Matcher, db: TermDB, with_text: bool,
              ignore: frozenset) -> None:
        # Läuft im Hintergrund – die Datenbank-Verbindung ist threadsicher (Sperre in TermDB).
        try:
            result = run_inbox(base, matcher, text=with_text, namer=db.placeholder, ignore=ignore,
                               on_file=lambda rel, i, n: self._events.put(("file", rel, i, n)))
            self._events.put(("done", result))
        except Exception as exc:  # pragma: no cover - unerwartete Fehler sichtbar machen
            self._events.put(("error", str(exc)))

    def _poll(self) -> None:
        try:
            while True:
                event = self._events.get_nowait()
                if event[0] == "file":
                    _, rel, i, n = event
                    self.progress.configure(value=i - 1, maximum=n)
                    self.current.configure(text=f"[{i}/{n}] {rel} …")
                elif event[0] == "done":
                    self._finish(event[1])
                    return
                else:
                    self._finish(None, error=event[1])
                    return
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _finish(self, result, error: str | None = None) -> None:
        self.running = False
        self.progress.configure(value=self.progress.cget("maximum"))
        self.current.configure(text="")
        if error:
            messagebox.showerror("Fehler beim Schwärzen", error, parent=self)
        else:
            self.show_result(result)
        self.refresh_waiting()

    def show_result(self, result) -> None:
        base = self.app.base
        # Fehlgeschlagene/nicht unterstützte Dateien merken, damit die Automatik sie nicht endlos wiederholt.
        current = snapshot(base)
        for rel in [rel for rel, _ in result.failed] + list(result.skipped):
            if (path := base / INBOX / rel) in current:
                self._failed[path] = current[path]
        self._done = list(result.done)
        if any(r.text_output for r in self._done):
            self.copy_texts.configure(state="normal")
        for report in result.done:
            counts = ", ".join(f"{n}× {c}" for c, n in sorted(report.counts().items())) or "keine Treffer"
            status, info = ("⚠", f"{counts} – " + " · ".join(report.warnings)) if report.warnings \
                else ("✓", counts)
            self._row(status, report.path, info, report.output)
        for rel, reason in result.failed:
            self._row("✗", rel, f"{reason} – bleibt in der Inbox", base / INBOX / rel)
        for rel in result.skipped:
            hint = " (bitte als PDF speichern)" if rel.suffix.lower() in OTHER_DOCUMENT_SUFFIXES else ""
            self._row("–", rel, f"Format nicht unterstützt{hint} – bleibt in der Inbox", base / INBOX / rel)
        checks = sum(1 for r in result.done if r.warnings)
        parts = [f"{len(result.done)} fertig"]
        if checks:
            parts.append(f"{checks} bitte selbst ansehen (⚠)")
        if result.failed:
            parts.append(f"{len(result.failed)} fehlgeschlagen")
        self.summary.configure(text=", ".join(parts) + ". Doppelklick öffnet die Datei.")
        self.app.say(("Automatisch: " if self._auto_run else "") + ", ".join(parts) + ".")

    def _row(self, status: str, rel: Path, info: str, path: Path | None) -> None:
        iid = self.results.insert("", "end", values=(status, str(rel), info))
        if path is not None:
            self._paths[iid] = path

    def _show_selected(self) -> None:
        sel = self.results.selection()
        if sel:
            status, file, info = self.results.item(sel[0], "values")
            self.detail.configure(text=f"{status} {file}: {info}")

    def open_selected(self) -> None:
        for iid in self.results.selection():
            path = self._paths.get(iid)
            if path and path.exists():
                open_path(path)

    def reveal_selected(self) -> None:
        paths = [self._paths.get(iid) for iid in self.results.selection()]
        paths = [p for p in paths if p and p.exists()]
        if not paths:
            self.app.say("Erst ein Ergebnis in der Liste auswählen.")
        for path in paths:
            reveal_path(path)

    def copy_ki_texts(self) -> None:
        """Alle KI-Texte des letzten Durchlaufs in die Zwischenablage – zum Einfügen in den KI-Chat."""
        text = bundle_text(self._done)
        if not text:
            self.app.say("Keine KI-Texte vorhanden.")
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self.app.say(f"KI-Texte von {len(self._done)} Datei(en) kopiert – nur Platzhalter, keine echten Daten.")


class PreviewDialog(tk.Toplevel):
    """Vorschau: was würde in den Inbox-Dateien geschwärzt? Schreibt nichts.

    Fehltreffer lassen sich als Ausnahme speichern, Namens-Vorschläge des Sprachmodells
    als Begriff übernehmen – danach mit „Jetzt schwärzen“ verarbeiten.
    """

    def __init__(self, tab: RedactTab):
        super().__init__(tab)
        self.tab, self.app = tab, tab.app
        self.title("Vorschau – was würde geschwärzt?")
        self.geometry("900x620")
        self.transient(tab.winfo_toplevel())
        self.app.style_window(self)
        self.done = False
        self._events: queue.Queue = queue.Queue()

        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=3)
        body.rowconfigure(4, weight=1)

        self.status = ttk.Label(body, text="Dateien werden gelesen …")
        self.status.grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.hits = ttk.Treeview(body, columns=("file", "page", "category", "value", "source"), show="headings")
        for col, title, width in (("file", "Datei", 200), ("page", "S.", 40), ("category", "Kategorie", 140),
                                  ("value", "Wird geschwärzt", 190), ("source", "Erkannt durch", 280)):
            self.hits.heading(col, text=title)
            self.hits.column(col, width=width, stretch=col in ("value", "source"))
        self.hits.grid(row=1, column=0, sticky="nsew")
        row = ttk.Frame(body)
        row.grid(row=2, column=0, sticky="ew", pady=(6, 12))
        ttk.Label(row, text="Fehltreffer markieren →", **HINT).pack(side="left")
        ttk.Button(row, text="Nicht schwärzen (als Ausnahme)", command=self.exclude).pack(side="right")

        ttk.Label(body, text="Mögliche weitere Namen (Sprachmodell) – werden bisher NICHT geschwärzt:").grid(
            row=3, column=0, sticky="w")
        self.names = ttk.Treeview(body, columns=("name",), show="headings", height=5)
        self.names.heading("name", text="Name")
        self.names.grid(row=4, column=0, sticky="nsew", pady=(4, 0))
        row = ttk.Frame(body)
        row.grid(row=5, column=0, sticky="ew", pady=(6, 0))
        ttk.Button(row, text="Schließen", command=self.destroy).pack(side="right")
        ttk.Button(row, text="Als Begriff übernehmen (NAME)", command=self.adopt).pack(side="right", padx=6)

        try:
            matcher = self.app.matcher()
        except ValueError as exc:
            self.status.configure(text=str(exc))
            return
        self._matcher = matcher
        files = [f for f in inbox_files(self.app.base) if f.suffix.lower() in SUPPORTED_SUFFIXES]
        threading.Thread(target=self._work, args=(files, matcher), daemon=True).start()
        self.after(100, self._poll)

    def _work(self, files: list[Path], matcher: Matcher) -> None:
        texts: list[str] = []
        for i, path in enumerate(files, 1):
            try:
                report = process(path, matcher, None, None)
            except Exception as exc:  # z. B. passwortgeschützt – in der Liste anzeigen
                self._events.put(("error", path, str(exc)))
                continue
            texts += report.texts
            self._events.put(("file", path, report, i, len(files)))
        self._events.put(("done", name_suggestions(texts, matcher)))

    def _poll(self) -> None:
        if not self.winfo_exists():
            return
        try:
            while True:
                event = self._events.get_nowait()
                if event[0] == "file":
                    _, path, report, i, n = event
                    self.status.configure(text=f"Gelesen: {i} von {n} …")
                    for f in report.findings:
                        self.hits.insert("", "end", values=(path.name, f.page, f.category, f.value,
                                                            describe_source(f.source, self._matcher)))
                elif event[0] == "error":
                    self.hits.insert("", "end", values=(event[1].name, "", "FEHLER", event[2], ""))
                else:
                    for name in event[1]:
                        self.names.insert("", "end", values=(name,))
                    n = len(self.hits.get_children())
                    self.status.configure(text=f"{n} Stelle(n) würden geschwärzt. Nichts wurde verändert.")
                    self.done = True
                    return
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def exclude(self) -> None:
        rows = self.hits.selection()
        values = sorted({self.hits.set(r, "value") for r in rows if self.hits.set(r, "category") != "FEHLER"})
        if not values:
            self.status.configure(text="Erst Fehltreffer in der oberen Liste markieren.")
            return
        for value in values:
            self.app.db.add_exception(value)
        for r in self.hits.get_children():
            if self.hits.set(r, "value") in values:
                self.hits.delete(r)
        self.app.data_changed()
        self.status.configure(text=f"{len(values)} Ausnahme(n) gespeichert – wird nicht geschwärzt.")

    def adopt(self) -> None:
        rows = self.names.selection()
        if not rows:
            self.status.configure(text="Erst Namen in der unteren Liste markieren.")
            return
        names = [self.names.set(r, "name") for r in rows]
        for name in names:
            self.app.db.add(name, kind="text", category="NAME")
        self.names.delete(*rows)
        self.app.data_changed()
        self.status.configure(text=f"{len(names)} Name(n) als Begriff übernommen – werden ab jetzt geschwärzt.")


# =========================================================================== Rückübersetzen

class RestoreTab(ttk.Frame):
    def __init__(self, app: App):
        super().__init__(app.notebook, padding=10)
        self.app = app
        self._pending = None
        self.columnconfigure(0, weight=5)
        self.columnconfigure(1, weight=4)
        self.rowconfigure(1, weight=1)
        self.rowconfigure(4, weight=1)

        ttk.Label(self, text="Antwort der KI hier einfügen – [NAME_1] usw. werden ersetzt:").grid(
            row=0, column=0, sticky="w", pady=(0, 4))
        self.input = _scrolled_text(self, height=8)
        self.input.frame.grid(row=1, column=0, sticky="nsew")
        self.input.bind("<KeyRelease>", lambda _: self._schedule())
        self.input.bind("<<Paste>>", lambda _: self._schedule())

        self.info = ttk.Label(self, text="")
        self.info.grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Label(self, text="Mit echten Werten:").grid(row=3, column=0, sticky="w", pady=(8, 2))
        self.output = _scrolled_text(self, height=8, state="disabled")
        self.output.frame.grid(row=4, column=0, sticky="nsew")

        buttons = ttk.Frame(self)
        buttons.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(buttons, text="Leeren", command=self.clear).pack(side="left")
        ttk.Button(buttons, text="Ergebnis kopieren", command=self.copy).pack(side="right")

        # Rechts: welche Platzhalter gibt es und wofür stehen sie?
        mapping = ttk.LabelFrame(self, text="Zuordnung", padding=8)
        mapping.grid(row=0, column=1, rowspan=6, sticky="nsew", padx=(12, 0))
        mapping.columnconfigure(0, weight=1)
        mapping.rowconfigure(1, weight=1)
        search = ttk.Frame(mapping)
        search.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Label(search, text="Suchen:").pack(side="left")
        self.filter = tk.StringVar()
        self.filter.trace_add("write", lambda *_: self.refresh_mapping())
        ttk.Entry(search, textvariable=self.filter).pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.mapping = ttk.Treeview(mapping, columns=("placeholder", "value"), show="headings")
        self.mapping.heading("placeholder", text="Platzhalter")
        self.mapping.heading("value", text="Echter Wert")
        self.mapping.column("placeholder", width=190, stretch=False)
        self.mapping.column("value", width=190)
        self.mapping.grid(row=1, column=0, sticky="nsew")
        bar = ttk.Scrollbar(mapping, orient="vertical", command=self.mapping.yview)
        bar.grid(row=1, column=1, sticky="ns")
        self.mapping.configure(yscrollcommand=bar.set)
        ttk.Button(mapping, text="Zuordnung zurücksetzen …", command=self.reset_mapping).grid(
            row=2, column=0, columnspan=2, sticky="e", pady=(8, 0))

    def on_show(self) -> None:
        self.refresh_mapping()
        self.input.focus_set()

    def refresh_mapping(self) -> None:
        needle = self.filter.get().strip().casefold()
        self.mapping.delete(*self.mapping.get_children())
        for p in self.app.db.placeholders():
            if needle and needle not in p.text.casefold() and needle not in p.value.casefold():
                continue
            self.mapping.insert("", "end", values=(p.text, p.value))

    def reset_mapping(self) -> None:
        count = len(self.app.db.placeholders())
        if not count:
            self.app.say("Es gibt noch keine Zuordnung.")
            return
        if not messagebox.askyesno(
                "Zuordnung zurücksetzen?",
                f"{count} Zuordnungen löschen?\n\nDie Nummerierung beginnt danach wieder bei 1. "
                "Ältere KI-Antworten lassen sich dann nicht mehr zurückübersetzen.", parent=self):
            return
        self.app.db.reset_placeholders()
        self.refresh_mapping()
        self.update_output()
        self.app.say(f"{count} Zuordnungen gelöscht.")

    def _schedule(self) -> None:
        if self._pending:
            self.after_cancel(self._pending)
        self._pending = self.after(250, self.update_output)

    def update_output(self) -> None:
        self._pending = None
        restored, replaced, unknown = restore(self.input.get("1.0", "end-1c"), self.app.db.placeholder_map())
        _set_text(self.output, restored)
        info = f"{replaced} Platzhalter ersetzt."
        if unknown:
            info += f"  Unbekannt: {', '.join(unknown)}"
        self.info.configure(text=info)

    def clear(self) -> None:
        self.input.delete("1.0", "end")
        self.update_output()
        self.input.focus_set()

    def copy(self) -> None:
        self.update_output()
        self.clipboard_clear()
        self.clipboard_append(self.output.get("1.0", "end-1c"))
        self.app.say("Ergebnis in die Zwischenablage kopiert.")


# =========================================================================== Passwort

class PasswordDialog(tk.Toplevel):
    """Verschlüsselung der Datenbank: Passwort festlegen, ändern, entfernen, im Schlüsselbund merken."""

    def __init__(self, app: App):
        super().__init__(app.root)
        self.app = app
        self.title("Datenbank-Passwort")
        self.transient(app.root)
        self.resizable(False, False)
        app.style_window(self)
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        encrypted = app.db.encrypted
        ttk.Label(body, wraplength=420, justify="left", text=(
            "Die Datenbank ist mit einem Passwort verschlüsselt (AES-256). Auf der Festplatte liegt nur "
            "unlesbarer Inhalt." if encrypted else
            "Die Datenbank ist nicht verschlüsselt. Mit einem Passwort liegt auf der Festplatte nur noch "
            "unlesbarer Inhalt – auch in Backups und Kopien.")).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(body, text="Neues Passwort:").grid(row=1, column=0, sticky="w", pady=(14, 4))
        self.first = ttk.Entry(body, show="•", width=28)
        self.first.grid(row=1, column=1, sticky="w", pady=(14, 4))
        ttk.Label(body, text="Wiederholen:").grid(row=2, column=0, sticky="w")
        self.second = ttk.Entry(body, show="•", width=28)
        self.second.grid(row=2, column=1, sticky="w")
        self.remember = tk.BooleanVar(value=dbmod.keychain_password(app.db_path) is not None)
        ttk.Checkbutton(body, text="Im macOS-Schlüsselbund merken (nötig für /schwaerzen in Claude Code)",
                        variable=self.remember).grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.ask = tk.BooleanVar(value=ask_on_start(app.db_path))
        ttk.Checkbutton(body, text="Beim Start der App immer nach dem Passwort fragen",
                        variable=self.ask).grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
        buttons = ttk.Frame(body)
        buttons.grid(row=5, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(buttons, text="Schließen", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Passwort ändern" if encrypted else "Verschlüsseln",
                   command=self.save).pack(side="right", padx=6)
        if encrypted:
            ttk.Button(buttons, text="Verschlüsselung entfernen …", command=self.remove).pack(side="right")
        self.first.focus_set()
        self.bind("<Return>", lambda _: self.save())
        self.bind("<Escape>", lambda _: self.destroy())

    def save(self) -> None:
        first, second = self.first.get(), self.second.get()
        if not first and self.app.db.encrypted:  # nur Schlüsselbund-Häkchen geändert
            self._apply_keychain()
            self.destroy()
            return
        if first != second:
            messagebox.showerror("Passwort", "Die Passwörter stimmen nicht überein.", parent=self)
            return
        try:
            self.app.db.set_password(first)
        except ValueError as exc:
            messagebox.showerror("Passwort", str(exc), parent=self)
            return
        self._apply_keychain()
        self.app.data_changed()
        self.app.say("Datenbank ist verschlüsselt.")
        self.destroy()

    def _apply_keychain(self) -> None:
        set_ask_on_start(self.app.db_path, self.ask.get())
        if self.remember.get():
            self.app.db.remember_in_keychain()
        else:
            dbmod.forget_password(self.app.db_path)

    def remove(self) -> None:
        if not messagebox.askyesno("Verschlüsselung entfernen?",
                                   "Die Datenbank wird wieder als normale, lesbare Datei gespeichert.",
                                   parent=self):
            return
        self.app.db.remove_password()
        dbmod.forget_password(self.app.db_path)
        self.app.data_changed()
        self.app.say("Verschlüsselung entfernt.")
        self.destroy()


def _app_settings_file(db_path: Path) -> Path:
    # Muss vor dem Entsperren lesbar sein – deshalb außerhalb der (verschlüsselten) Datenbank.
    # Enthält nur Schalter, keine privaten Daten.
    return Path(db_path).expanduser().with_name("app.json")


def ask_on_start(db_path: Path) -> bool:
    """Soll die App beim Start nach dem Passwort fragen, auch wenn es im Schlüsselbund liegt? (Standard: ja)"""
    try:
        return bool(json.loads(_app_settings_file(db_path).read_text()).get("passwort_beim_start", True))
    except (OSError, ValueError):
        return True


def set_ask_on_start(db_path: Path, value: bool) -> None:
    path = _app_settings_file(db_path)
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        data = {}
    data["passwort_beim_start"] = value
    path.write_text(json.dumps(data, indent=1))


def unlock(root: tk.Tk, db_path: Path) -> TermDB | None:
    """Datenbank öffnen – verschlüsselt: nach dem Passwort fragen.

    Liegt das Passwort im Schlüsselbund (für /schwaerzen), fragt die App trotzdem, solange
    „Beim Start immer fragen“ an ist – sonst sähe jeder am entsperrten Mac alle Begriffe.
    """
    if not dbmod.is_encrypted(db_path) or not ask_on_start(db_path):
        try:
            return TermDB(db_path)
        except PasswordRequired:
            pass
    prompt = "Passwort der DiB-Datenbank:"
    for _ in range(5):
        password = ask_text(root, "DiB – gesperrt", prompt, secret=True)
        if password is None:
            return None
        try:
            return TermDB(db_path, password)
        except WrongPassword:
            prompt = "Falsches Passwort – bitte erneut eingeben:"
    return None


# =========================================================================== Start

def _set_icon(root: tk.Tk) -> None:
    try:
        from PIL import ImageTk

        from .icon import make_icon

        root._icon = ImageTk.PhotoImage(make_icon(256))  # Referenz halten, sonst verschwindet es
        root.iconphoto(True, root._icon)  # macOS: Symbol im Dock
    except Exception:  # pragma: no cover - nur Kosmetik
        pass


def main(db_path: Path = DEFAULT_DB, base: Path | None = None) -> None:
    root = tk.Tk()
    _set_icon(root)
    root.withdraw()  # leeres Hauptfenster während der Passwortabfrage verstecken
    db = unlock(root, Path(db_path))
    if db is None:  # abgebrochen oder zu oft falsch
        root.destroy()
        return
    root.deiconify()
    app = App(root, db_path, base, db=db)
    # Beim Start per Doppelklick sonst oft hinter anderen Fenstern versteckt.
    root.lift()
    root.attributes("-topmost", True)

    def settle() -> None:
        root.attributes("-topmost", False)
        root.focus_force()              # Fenster aktivieren …
        app.terms.input.focus_set()     # … und danach den Fokus ins Eingabefeld (sonst liegt er auf dem Fenster)

    root.after(300, settle)
    root.mainloop()
