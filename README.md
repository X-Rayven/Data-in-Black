<p align="center">
  <img src="assets/banner.png" alt="DiB – Data in Black – Private Daten schwärzen, lokal, bevor die KI sie sieht" width="800">
</p>

<p align="center">
  <b>Schwärzt private Daten in PDFs, Scans und Fotos – automatisch und komplett lokal.</b><br>
  Damit Steuerunterlagen, Verträge &amp; Co. gefahrlos an ChatGPT, Claude &amp; Co. gehen können.<br>
  <sub>Local, automatic redaction of personal data in PDFs and images before sharing them with AI tools (German UI).</sub>
</p>

<p align="center"><sub>DiB = <b>D</b>ata <b>i</b>n <b>B</b>lack · Befehl im Terminal: <code>data-black</code></sub></p>

---

<p align="center">
  <img src="assets/vorher-nachher-pdf.png" alt="Lohnsteuerbescheinigung vorher und nachher" width="900">
</p>

## Inhalt

- [Warum?](#warum) · [Programm](#programm) · [Beispiele](#beispiele) · [Installation](#installation-macos) · [Schnellstart](#schnellstart)
- [Das Programmfenster](#das-programmfenster) – Begriffe, Ausnahmen, Testen, Schwärzen, Rückübersetzen, Tastenkürzel
- [Begriffe und Suche](#begriffe-und-suche) · [Eingebaute Muster](#eingebaute-muster) · [Platzhalter](#platzhalter-und-rückübersetzung)
- [Inbox-Workflow](#inbox-workflow) · [Claude-Code-Skill /schwaerzen](#claude-code-skill-schwaerzen) · [Was alles geschwärzt wird](#was-alles-geschwärzt-wird)
- [Kommandozeile – alle Befehle](#kommandozeile--alle-befehle) · [Dateien und Speicherorte](#dateien-und-speicherorte)
- [Datenschutz](#datenschutz) · [Grenzen](#grenzen--bitte-lesen) · [Fehlerbehebung](#fehlerbehebung)
- [Vergleich mit ähnlichen Projekten](#vergleich-mit-ähnlichen-projekten) · [Entwicklung](#entwicklung)

## Warum?

KI-Assistenten sind großartig für Steuererklärung, Nebenkostenabrechnung oder Vertragsfragen – aber die
Dokumente dafür strotzen vor Namen, Adressen, IBANs und Steuer-IDs. **DiB** entfernt diese Daten,
*bevor* irgendetwas deinen Rechner verlässt:

- 🗂️ **Eigene Begriffs-Datenbank** – Namen, Adresse, Geburtsdatum, Vertrags- und Kundennummern …
- 🔎 **Erkennt typische Daten automatisch**: IBAN, Steuer-ID, Steuernummer, Sozialversicherungsnummer,
  E-Mail, Telefon, Kreditkarte – mit **Prüfziffern**, damit **Beträge und Datumsangaben stehen bleiben**.
- 🏷️ **Kontext-Erkennung**: Werte hinter Beschriftungen wie „Name:“, „Kundennummer:“, „Ausweisnummer:“
  oder „geb. am“ werden geschwärzt – auch ohne Eintrag in der Datenbank.
- 🧠 **Namenserkennung per Sprachmodell** (lokal, spaCy): findet Namen, die du nie eingetragen hast –
  „Herr Becker“, „Dr. Jens Hoffmann“. Unsichere Fälle kommen als Vorschlag, nicht blind in den Balken.
- 👀 **Vorschau vor dem Schwärzen**: sehen, was passieren würde, Fehltreffer mit einem Klick ausnehmen.
- ⬛ **Echte Schwärzung**: Im PDF wird der Text *entfernt*, nicht nur überdeckt. Bildpixel werden überschrieben.
- 📷 **Scans und Handyfotos** (auch iPhone-HEIC) per OCR – mit toleranter Suche für Lesefehler, auch
  quer oder kopfüber eingescannt.
- 🧮 **Kästchen-Formulare** (z. B. Steuerformulare, `M U S T E R M A N N`) und **CSV-Kontoauszüge**.
- 🧾 **KI-Text mit Platzhaltern**: `Herrn [NAME_1], IBAN [IBAN_1]` – fest über alle Dokumente.
- ↩️ **Rückübersetzung**: Die Antwort der KI bekommt mit einem Klick wieder die echten Namen.
- 🔒 **100 % lokal** – kein Netzwerk, keine Cloud, keine Telemetrie.

## Programm

Ein Fenster mit fünf Reitern – als Mac-App ohne Terminal startbar.

| Begriffe | Testen |
|---|---|
| ![Begriffe](assets/screenshots/1-begriffe.png) | ![Testen](assets/screenshots/2-testen.png) |
| **Schwärzen** | **Rückübersetzen** |
| ![Schwärzen](assets/screenshots/3-schwaerzen.png) | ![Rückübersetzen](assets/screenshots/4-rueckuebersetzen.png) |
| **Vorschau** (im Reiter Schwärzen) | |
| ![Vorschau](assets/screenshots/5-vorschau.png) | |

## Beispiele

Im Ordner [`examples/`](examples) liegen drei **erfundene** Dokumente – jeweils vorher und nachher:

| Original | Geschwärzt | KI-Text |
|---|---|---|
| [Lohnsteuerbescheinigung (PDF)](examples/vorher/Lohnsteuerbescheinigung_Erika_Mustermann_2025.pdf) | [PDF](examples/nachher/Lohnsteuerbescheinigung_%5BNAME_1%5D_2025.pdf) | [.txt](examples/nachher/Lohnsteuerbescheinigung_%5BNAME_1%5D_2025.txt) |
| [Steuerbescheid (Scan)](examples/vorher/Steuerbescheid_Scan.png) | [PNG](examples/nachher/Steuerbescheid_Scan.png) | [.txt](examples/nachher/Steuerbescheid_Scan.txt) |
| [Kontoumsätze (CSV)](examples/vorher/Umsaetze_Girokonto_2025.csv) | [CSV](examples/nachher/Umsaetze_Girokonto_2025.csv) | die CSV selbst |
| | | [KI-Paket (alle drei)](examples/nachher/KI-Paket.md) |

Achte auf die Details:

- Der **Dateiname** verliert den Namen: `…_Erika_Mustermann_…` → `…_[NAME_1]_…`
- „Musterstr. 12“ wird über den Begriff „Musterstraße 12“ gefunden, „14. März 1985“ über „14.03.1985“.
- Die **Versichertennummer** steht in keiner Begriffsliste – sie wird über ihre Beschriftung erkannt.
- Der Arbeitgeber „Mustermann &amp; Söhne GmbH“ bleibt dank **Ausnahme** stehen.
- `[NAME_1]` und `[IBAN_1]` sind in allen Dokumenten **dieselben** – die KI erkennt den Zusammenhang.
- Die eigene IBAN steht in der Datenbank → `[IBAN_1]` (rückübersetzbar). Fremde IBANs in den Kontoumsätzen
  findet das Muster → `[IBAN]` ohne Nummer; Beträge, Daten und Verwendungszwecke bleiben lesbar.

<p align="center">
  <img src="assets/vorher-nachher-scan.png" alt="Gescannter Steuerbescheid vorher und nachher" width="760">
</p>

**Selbst ausprobieren:** `examples/beispiel-begriffe.csv` im Reiter „Begriffe“ importieren, die Dateien aus
`examples/vorher/` per „Dateien hinzufügen …“ in die Inbox legen und schwärzen.

## Installation (macOS)

```sh
git clone <repo-url> dib
cd dib
./setup.sh
```

`setup.sh` prüft Homebrew, installiert **Python 3.13 mit aktuellem Tk** (Fensterbibliothek) und
**Tesseract** (OCR) inkl. Deutsch, legt die Python-Umgebung `.venv` an, lädt das deutsche **Sprachmodell** für die Namenserkennung (~60 MB, einmalig)
und baut **`DiB.app`** im Projektordner. Die App einfach ins Dock ziehen.

| Voraussetzung | |
|---|---|
| macOS 11 oder neuer | für App, HEIC und „Im Finder zeigen“ |
| [Homebrew](https://brew.sh) | installiert Tesseract |
| Python 3.13 mit Tk | installiert `setup.sh` selbst (`brew install python-tk@3.13`) |

- **Aktualisieren:** `git pull && ./setup.sh`
- **Projektordner verschoben?** App neu bauen: `./make_app.sh`
- **Linux:** alles außer App, HEIC und Dock-Funktionen – `pip install -e '.[ki]'`, Tesseract mit Deutsch
  (`apt install tesseract-ocr tesseract-ocr-deu`), `python -m spacy download de_core_news_md`,
  dann `data-black gui`.
- **Ohne Namenserkennung:** einfach `pip install -e .` – alles andere funktioniert unverändert.
- **Deinstallieren:** Projektordner löschen; deine Daten liegen in `~/.data_black/` (siehe [Speicherorte](#dateien-und-speicherorte)).

## Schnellstart

1. **`DiB.app`** öffnen.
2. Reiter **Begriffe**: deine Daten eintragen, z. B. `Erika Mustermann; Musterstraße 12; 14.03.1985` → Enter.
3. Reiter **Schwärzen**: Dokumente per **„Dateien hinzufügen …“** oder durch Ziehen aufs App-Symbol in die
   Inbox legen → **„Jetzt schwärzen“**.
4. Die Dateien aus **`output/`** an die KI geben – oder **„KI-Texte kopieren“** und in den Chat einfügen.
5. Die Antwort der KI im Reiter **Rückübersetzen** einfügen – fertig sind echte Namen statt Platzhaltern.

## Das Programmfenster

Starten: `DiB.app` doppelklicken (oder `Begriffe.command`, oder `.venv/bin/data-black gui`).

### Begriffe

| Funktion | So geht's |
|---|---|
| **Hinzufügen** | mehrere Begriffe mit `;` oder Zeilenumbruch trennen, Kategorie wählen, Enter |
| **Kategorie** | Klick auf den Auswahlknopf; ganz unten **„Neue Kategorie …“** legt eine eigene an |
| **Namen aufteilen** | Häkchen „Bei Kategorie NAME: Vor- und Nachname zusätzlich einzeln eintragen“ (standardmäßig an) |
| **Art** | automatisch, Text, Zahlenfolge oder Regex (siehe [Begriffe und Suche](#begriffe-und-suche)) |
| **Suchen** | Suchfeld über der Liste (Cmd+F) |
| **Sortieren** | Klick auf eine Spaltenüberschrift, erneuter Klick dreht die Reihenfolge um (▲/▼) |
| **Bearbeiten** | Doppelklick oder Enter auf einen Eintrag, oder „Bearbeiten …“ |
| **Löschen** | markieren (Cmd/Shift für mehrere) → Löschtaste oder „Ausgewählte löschen“ (mit Rückfrage) |
| **Sichern / Importieren** | Begriffe *und* Ausnahmen als CSV (`begriff;kategorie;art`) |

Aus „Erika Mustermann“ werden mit dem Häkchen drei Einträge: der ganze Name, „Erika“ und „Mustermann“.
So wird auch „Mustermann, Erika“ oder „Frau Mustermann“ gefunden. Teile unter 4 Buchstaben („Max“, „Dr“,
„von“) werden übersprungen – „Max“ träfe sonst auch „max. 500 €“. Einträge mit Ziffern (z. B. eine IBAN in
der Kategorie NAME) werden nie aufgeteilt.

### Ausnahmen

Wörter, die **nie** geschwärzt werden, auch wenn sie einem Begriff oder Muster entsprechen – z. B.
„Mustermann &amp; Söhne GmbH“, wenn der Firmenname stehen bleiben soll, oder „Maier“, wenn die tolerante
Scan-Suche es für „Meier“ hält. Ein Treffer bleibt nur stehen, wenn er *vollständig* in der Ausnahme liegt.
Ausnahmen sind bewusst **exakt** (keine Umlaut-Varianten, keine OCR-Toleranz) – eine zu großzügige Ausnahme
könnte sonst echte Namen verschonen.

### Testen

Text eintippen oder einfügen – sofort wird **markiert**, was geschwärzt würde, mit Kategorie und
Begründung („Begriff „Musterstraße 12““, „Muster: IBAN (mit Prüfsumme)“) und darunter, wie die KI den Text
sieht. **„wie in einem Scan (OCR-tolerant)“** zeigt die großzügigere Suche für Scans und Fotos.
Ideal, um neue Begriffe oder Ausnahmen auszuprobieren, ohne ein Dokument zu verarbeiten.

### Schwärzen

| Element | Funktion |
|---|---|
| **Ordner / Anderer Ordner …** | Ablage mit `inbox/`, `output/`, `originals/` – die Wahl wird gemerkt |
| **Inbox / Output / Originale öffnen** | öffnet den Ordner im Finder |
| **Dateien hinzufügen …** | *kopiert* PDFs, Bilder und Textdateien in die Inbox (das Original bleibt, wo es war) |
| **Automatisch** | schwärzt neue Dateien in der Inbox selbstständig (siehe unten) |
| **KI-Text (.txt) erzeugen** | legt zu jeder Datei eine `.txt` mit Platzhaltern an |
| **Vorschau …** | zeigt, was geschwärzt würde – ohne etwas zu schreiben (siehe unten) |
| **Jetzt schwärzen** | verarbeitet die Inbox, mit Fortschrittsanzeige |
| **Ergebnisliste** | ✓ fertig · ⚠ bitte selbst ansehen · ✗ fehlgeschlagen · – nicht unterstützt |
| Klick / Doppelklick | Klick zeigt das ganze Ergebnis, Doppelklick öffnet die Datei |
| **Im Finder zeigen** | markiert die ausgewählte Datei im Finder |
| **KI-Texte kopieren** | alle KI-Texte des letzten Durchlaufs in die Zwischenablage – zum Einfügen in den Chat |

**Vorschau:** liest alle Inbox-Dateien und listet jede Stelle, die geschwärzt würde – mit Datei, Seite,
Kategorie und Begründung. Nichts wird verändert. Einen Fehltreffer markieren und **„Nicht schwärzen (als
Ausnahme)“** wählen. Darunter stehen **mögliche weitere Namen**, die das Sprachmodell gefunden hat, die aber
nicht eindeutig genug zum automatischen Schwärzen sind (z. B. ein einzelner Vorname). Markieren und
**„Als Begriff übernehmen“** – ab dann werden sie geschwärzt.

**Dateien aufs App-Symbol ziehen:** PDFs, Bilder und Textdateien (z. B. CSV) auf `DiB.app` im Dock oder Finder ziehen
(oder Rechtsklick → „Öffnen mit“ → DiB) – sie werden in die Inbox kopiert, und das Programm springt
zum Reiter „Schwärzen“. DiB wird dadurch *nicht* zum Standardprogramm für PDFs.

**Automatisch:** Das Programm schaut alle 2 Sekunden in die Inbox und schwärzt, sobald sich dort nichts
mehr ändert (Dateien also fertig kopiert sind). Fehlgeschlagene oder nicht unterstützte Dateien werden nicht
endlos wiederholt – erst wieder, wenn sie sich ändern oder du „Jetzt schwärzen“ drückst.

### Rückübersetzen

Die Antwort der KI links oben einfügen – darunter steht sie mit den echten Werten. **„Ergebnis kopieren“**
legt sie in die Zwischenablage. Rechts zeigt die **Zuordnung**, welcher Platzhalter wofür steht (mit Suche).
**„Zuordnung zurücksetzen …“** löscht sie – die Nummerierung beginnt dann wieder bei 1, ältere KI-Antworten
lassen sich danach aber nicht mehr zurückübersetzen.

### Tastenkürzel

| Kürzel | Wirkung |
|---|---|
| Cmd+1 … Cmd+5 | Reiter wechseln (Begriffe, Ausnahmen, Testen, Schwärzen, Rückübersetzen) |
| Cmd+F | in den Begriffen suchen |
| Enter | Begriffe/Ausnahmen hinzufügen – auch aus dem Kategorie-Feld |
| Shift+Enter | neue Zeile im Eingabefeld |
| Tab / Shift+Tab | nächstes / vorheriges Feld |
| Escape | zurück ins Eingabefeld |
| Enter / Doppelklick in der Liste | Begriff bearbeiten |
| Löschtaste | markierte Begriffe bzw. Ausnahmen löschen |
| Cmd+W, Cmd+Q | Beenden (fragt nach, wenn noch etwas ungespeichert im Eingabefeld steht) |

**Darstellung** (unten im Fenster): *Automatisch* folgt macOS, *Hell* oder *Dunkel* legen sie fest.

Gemerkt werden: gewählter Ordner, Fenstergröße und -position, Darstellung, die Häkchen „Automatisch“ und „KI-Text“.

## Begriffe und Suche

| Art | Verhalten | Beispiel |
|---|---|---|
| **Text** (Standard bei Wörtern) | Groß-/Kleinschreibung egal, nur ganze Wörter, auch über Zeilenumbrüche | `Erika Mustermann` |
| **Zahlenfolge** (automatisch erkannt) | Trennzeichen egal: `DE89 3704…` = `DE893704…` = `DE89-3704…` | `4711-0815-42` |
| **Regex** | eigenes Muster für Sonderfälle | `Az\. \d+/\d+` |

Die **Kategorie** wird zum Platzhalter im KI-Text: `[NAME_1]`, `[ADRESSE_2]`, `[GEBURTSDATUM_1]` …
Vorschläge: NAME, ADRESSE, GEBURTSDATUM, KONTO, VERTRAG, ARBEITGEBER, KENNZEICHEN, PRIVAT – oder eigene.

**Automatisch mitgedacht:**

- **Umlaute:** „Müller“ = „Mueller“ = „Muller“, „ß“ = „ss“ – auch in der zerlegten Form, in der macOS
  Dateinamen speichert („u“ + Trema). Akzente ebenso: „René“ findet auch „Rene“.
- **Straßen:** „Musterstraße 12“ findet auch „Musterstrasse 12“ und „Musterstr. 12“ – und umgekehrt.
- **Datum:** „14.03.1985“ findet auch „14.3.1985“, „14.03.85“, „14. März 1985“, „14. Mär. 1985“,
  „14/03/1985“ und „1985-03-14“ – auch im Dateinamen (`Scan_1985-03-14.pdf`).
- **Genitiv:** „Mustermann“ findet auch „Mustermanns Antrag“, „Erikas Konto“ und „Mustermann's“.
- **Zeilenumbrüche:** „Becker-Wolff“ auch als „Becker-⏎Wolff“, „Mustermann“ auch mit Silbentrennung
  („Muster-⏎mann“) oder weichem Trennzeichen aus PDFs.
- **Kästchen und gesperrte Schrift:** Formulare mit einem Kästchen pro Zeichen (Steuerformulare,
  Überweisungsträger) und Sperrschrift („M U S T E R M A N N“) – für Begriffe *und* Muster (IBAN im
  Kästchenfeld).
- **Telefonnummern:** „+49 171 1234567“ findet auch „0171 1234567“, „0049 171 …“, „+49 (0)171 …“ und
  „(0171) 1234567“ – und umgekehrt.
- **Scans und Fotos** (OCR): typische Verwechslungen (`rn`↔`m`, `l`↔`I`↔`1`, `0`↔`O`, `ß`↔`B` …) und
  1 falsches Zeichen bei 5–8 Buchstaben, 2 ab 9. Wörter bis 4 Buchstaben bleiben exakt (sonst träfe „Kurt“
  auch „Kurs“).

| | Digitale PDFs | Scans und Fotos (OCR) |
|---|---|---|
| Umlaute, NFD, Akzente, Straßen-Abkürzungen, Datumsformate | ✅ | ✅ |
| OCR-Verwechslungen und falsche Zeichen | – (Text ist exakt) | ✅ |
| IBAN / Steuer-ID | nur mit gültiger Prüfziffer | auch verlesen, z. B. `DES9 3704 …` |

**IBANs** am besten mit der Kategorie **IBAN** eintragen – die Schreibweise ist egal: `DE89 3704 0044 0532 0130 00`,
`DE89370400440532013000` oder mit Bindestrichen finden jeweils **alle** Schreibweisen im Dokument (auch über einen
Zeilenumbruch und in Scans mit Lesefehlern wie `37O4`). Beim Eintragen prüft DiB die **Prüfsumme** und bei
deutschen IBANs die **Länge (22 Zeichen)** – ein Tippfehler wird nicht gespeichert, sonst bliebe die echte IBAN
ungeschwärzt.

## Eingebaute Muster

Alle Muster sind standardmäßig aktiv. Was sie finden, wird geschwärzt, bekommt aber einen Platzhalter
**ohne Nummer** (`[NAME]`, `[IBAN]`) und landet nicht in der Zuordnung – nummeriert und rückübersetzbar
ist nur, was in der Begriffs-Datenbank steht. Einen fremden Wert, den du brauchst, trägst du als Begriff
(geschwärzt, rückübersetzbar) oder als Ausnahme (bleibt lesbar) ein.
Anzeigen: `data-black patterns`. Auswahl beim Schwärzen: `--muster alle` (Standard), `--muster keine`
(nur Datenbank) oder z. B. `--muster iban,steuer_id,email`.

| Name | Platzhalter | Erkennt | Beispiel |
|---|---|---|---|
| `iban` | `[IBAN]` | IBAN mit gültiger Prüfsumme | `DE89 3704 0044 0532 0130 00` |
| `email` | `[EMAIL]` | E-Mail-Adressen | `erika@example.com` |
| `steuer_id` | `[STEUER_ID]` | Steuer-ID (11 Ziffern, Prüfziffer) | `86 095 742 719` |
| `steuernummer` | `[STEUERNUMMER]` | Steuernummer | `123/456/78901` |
| `svnr` | `[SV_NUMMER]` | Sozialversicherungs-/Rentenversicherungsnummer | `12 010185 M 123` |
| `telefon` | `[TELEFON]` | Telefonnummern | `030 1234567`, `+49 171 1234567` |
| `strasse` | `[ADRESSE]` | Straße mit Hausnummer (auch ohne Eintrag in der Datenbank) | `Lindenallee 15a`, `Karl-Marx-Straße 7`, `Lindenstr.5-7` |
| `kreditkarte` | `[KREDITKARTE]` | Kreditkartennummern (Luhn-Prüfung) | `4111 1111 1111 1111` |

**Kontext-Muster** – geschwärzt wird nur der *Wert* hinter der Beschriftung, die Beschriftung bleibt für die
KI lesbar. Der Wert muss mindestens 3 Ziffern enthalten („Nr. 1“ oder „siehe Anlage“ bleiben stehen):

| Name | Platzhalter | Beschriftungen | Beispiel |
|---|---|---|---|
| `name_kontext` | `[NAME]` | Name:, Vorname:, Arbeitnehmer:, Kontoinhaber:, Steuerpflichtiger: … (mit Doppelpunkt; Titel bleiben stehen) | `Name: Erika Mustermann` |
| `geburtsdatum` | `[GEBURTSDATUM]` | geb., geboren (am), Geburtsdatum, Geburtstag | `geb. am 14.03.1985` |
| `kundennummer` | `[KUNDENNUMMER]` | Kundennummer, Kunden-Nr., Kd.-Nr. | `Kd.-Nr.: 98765` |
| `vertragsnummer` | `[VERTRAGSNUMMER]` | Vertrags-, Versicherungsschein-, Policen-Nr. | `Policen-Nr. 55 123 456` |
| `personalnummer` | `[PERSONALNUMMER]` | Personalnummer, Pers.-Nr. | `Pers.-Nr.: PN-0815-4711` |
| `versichertennummer` | `[VERSICHERTENNUMMER]` | Versicherten-, Mitgliedsnummer, KVNR | `KVNR: A123456780` |
| `kontonummer` | `[KONTONUMMER]` | Konto-, Depotnummer, Kto.-Nr. | `Depotnummer 987 654 321` |
| `mandatsreferenz` | `[MANDATSREFERENZ]` | Mandatsreferenz (SEPA) | `Mandatsreferenz: MR-2025-004711` |
| `ausweisnummer` | `[AUSWEISNUMMER]` | Ausweisnummer, Personalausweis, Reisepass, Pass-Nr. – mit Prüfziffer (ICAO) | `Ausweisnummer: T220001293` |
| `kennzeichen` | `[KENNZEICHEN]` | Kennzeichen, amtl./Kfz-Kennzeichen | `amtl. Kennzeichen: M-AB 1234` |

**Namenserkennung per Sprachmodell** – `namen_ki`, Platzhalter `[NAME]`:

Ein lokales deutsches Sprachmodell ([spaCy](https://spacy.io) `de_core_news_md`) erkennt Personennamen im
Fließtext. Weil es sich auch irrt (es hält z. B. „Bruttoarbeitslohn“ für eine Person), wird nur automatisch
geschwärzt, was eindeutig ist:

| Fund | Behandlung |
|---|---|
| zwei oder mehr Namenswörter: „Thomas Becker“, „Sabine Becker-Wolff“ | wird geschwärzt |
| ein Namenswort nach Anrede/Titel: „Herr Becker“, „Frau Dr. Wolff“ | wird geschwärzt |
| ein einzelnes Wort ohne Anrede: „Lena“ | nur **Vorschlag** (Vorschau, `scan`) |
| Fachbegriffe (…lohn, …steuer, …nummer, …ung …) | wird ignoriert |
| Grußformeln („Freundliche Grüße“, „Mit freundlichen Grüßen“) | wird ignoriert |

Ist das Modell nicht installiert, fehlt nur diese Erkennung – `data-black patterns` zeigt dann
„nicht installiert“. Abschalten: `--muster` ohne `namen_ki` angeben.

**Unterschriften** – `unterschrift`, Platzhalter `[UNTERSCHRIFT]`:

Handschrift kann die Texterkennung nicht lesen – geschwärzt wird deshalb die *Tinte* im Feld über bzw. rechts
neben einer Beschriftung wie „Unterschrift“, „Datum, Unterschrift“, „Unterzeichner“, „Signatur“ oder
„Handzeichen“. Nur Beschriftungen in kurzen Zeilen zählen („Die Unterschrift des Notars …“ im Fließtext nicht),
durchgehende Linien und digitaler Text gelten nicht als Tinte, ein leeres Feld bleibt leer. Im PDF werden
gezeichnete Unterschriften (Vektorgrafik) und eingefügte Unterschrifts-Bilder entfernt, nicht nur überdeckt.
Unterschriften **ohne** Beschriftung (z. B. frei unter einem Brief) werden nicht erkannt – bitte selbst prüfen.

Findet ein Datenbank-Begriff und ein Muster dieselbe Stelle, gewinnt der Begriff – auch wenn das Muster
mehr Text erfasst („Herr Max Mustermann“ um den Begriff „Mustermann“). So bekommt ein Wert immer denselben
nummerierten Platzhalter und bleibt rückübersetzbar.

## Platzhalter und Rückübersetzung

- **Der Platzhalter steht auch im Balken** – weiß auf schwarz, z. B. `[NAME_1]`, im PDF und im Bild. So weiß
  die KI auch beim Hochladen des PDFs, welcher Balken was ist, und die Rückübersetzung funktioniert genauso.
  Die Balken behalten ihre Größe (das Layout bleibt unverändert); lange Platzhalter werden kleiner geschrieben.
  Im PDF ist der Platzhalter echter Text – die KI liest ihn auch bei sehr kleiner Schrift. Nur Balken ohne
  Beschriftung: Option `--nur-balken`.
- Jeder Begriff bekommt **einen festen Platzhalter über alle Dokumente**: `[NAME_1]` ist in der
  Lohnsteuerbescheinigung dieselbe Person wie im Steuerbescheid. Werte, die nur ein Muster findet, bekommen
  einen Platzhalter **ohne Nummer** (`[IBAN]`, `[NAME]`) und keinen Eintrag in der Zuordnung – sie bleiben
  bei der Rückübersetzung einfach stehen.
- Die Zuordnung liegt lokal in der Datenbank. Liest die OCR einen Namen falsch („Musterrnann“), wird
  bei der Rückübersetzung trotzdem der richtige Wert aus der Datenbank eingesetzt.
- Die Rückübersetzung versteht auch, was KIs aus Platzhaltern machen: `[Name_1]`, `[name_1]`, `[NAME 1]`,
  `[NAME-1]`, `[ NAME_1 ]`, `NAME_1` oder `**[NAME_1]**`.
- Unbekannte Platzhalter in eckigen Klammern (z. B. von der KI erfunden) bleiben stehen und werden gemeldet.

## Inbox-Workflow

```
data-black/
├── inbox/       ← Dokumente hineinlegen (Unterordner erlaubt)
├── output/      ← geschwärzte Dateien + .txt für die KI   → das hier an die KI geben
└── originals/   ← fertig verarbeitete Originale (bleiben lokal)
```

- Ein Original wandert **nur bei Erfolg** nach `originals/`. Was in `inbox/` liegen bleibt, ist nicht fertig.
- **Sicherheitsnetz:** Jede Datei wird nach dem Schwärzen **erneut durchsucht** – mit PyMuPDF *und* zur
  Gegenprobe mit der unabhängigen Bibliothek **pypdf**, die Text anders ausliest. Findet sich noch etwas an
  einer bekannten Stelle (z. B. weil die OCR es beim zweiten Lesen anders erkennt), wird dort
  **nachgeschwärzt** und erneut geprüft – bis zu zweimal, mit ⚠-Hinweis. Bleibt danach etwas übrig, nur pypdf
  findet es, oder steht verbliebener Text nicht mehr an seiner alten Position, wird die Ausgabe verworfen und
  das Original bleibt in der Inbox (Status ✗).
- **Bildverbesserung** bei OCR-Sicherheit unter 80 %: Zuerst wird geprüft, ob das Blatt **quer oder
  kopfüber** liegt (dann wird gedreht gelesen, geschwärzt wird an der richtigen Stelle im Original). Danach
  zusätzliche Durchgänge auf aufbereiteten Kopien (vergrößert, Kontrast ausgeglichen, Schwarz-Weiß ohne
  Hintergrundmuster und Rauschen). Sie dienen nur zum Lesen – geschwärzt wird im Original. Die Treffer aller
  Durchgänge zählen.
- **KI-Text passend zu den Balken:** Hat ein anderer OCR-Durchgang einen Namen gefunden, den der Text für
  die KI verlesen enthält („Enika Musternarm“), bekommt auch die verlesene Fassung den Platzhalter.
- **⚠-Hinweis**, wenn auch der beste Durchgang unter 80 % bleibt oder gar kein Text erkannt wurde.
- Es wird nie etwas überschrieben – bei gleichem Namen entsteht `bescheid (2).pdf`.
- **Datei- und Ordnernamen** in `output/` werden ebenfalls geschwärzt; die Originale behalten ihren Namen.
- **Textdateien** (`.txt`, `.csv`, `.tsv`, `.md`, z. B. Kontoumsätze): Treffer werden durch Platzhalter ersetzt,
  Zeichensatz und Zeilenenden bleiben – die Datei ist zugleich der KI-Text. Word, Excel & Co. bleiben mit
  dem Hinweis „bitte als PDF speichern“ in der Inbox.
- Versteckte Dateien und Office-Sperrdateien (`~$…`) werden ignoriert.
- **KI-Paket:** alle KI-Texte eines Durchlaufs in einer Datei – im Fenster „KI-Texte kopieren“, im Terminal
  `data-black inbox --paket` (schreibt `output/KI-Paket_JJJJ-MM-TT_HH-MM.md`).

Ohne Fenster: `Schwaerzen.command` doppelklicken oder `data-black inbox` – auch dauerhaft mit `--beobachten`.

## Claude-Code-Skill /schwaerzen

Für die Arbeit mit [Claude Code](https://claude.com/claude-code) direkt in einem Projektordner
(z. B. „Steuer 2025“): Der Skill sorgt dafür, dass Claude die Unterlagen **erst schwärzt und dann liest**.

```sh
./install_skill.sh      # einmalig: Skill global einrichten + Lesesperre für _originale/
```

Danach in Claude Code im Projektordner: **`/schwaerzen`** (oder `/schwaerzen ~/Steuer/2025`).
Der Skill startet nur auf diesen ausdrücklichen Aufruf – Claude löst ihn nie von selbst aus.

Was passiert:

1. Claude startet **nur das Programm** `data-black ordner <Projektordner>` – und tut sonst nichts: kein Öffnen,
   Lesen oder Auflisten von Dateien, weder vorher noch nachher.
2. Geschwärzt wird, was in deiner **Begriffs-Datenbank** steht – nummeriert und rückübersetzbar
   (`[NAME_1]`) –, dazu alles, was die **eingebauten Muster** finden, mit Platzhalter ohne Nummer (`[IBAN]`,
   `[NAME]`). Sollen fremde IBANs, Telefonnummern oder Adressen (z. B. des Handwerkers auf einer Rechnung)
   lesbar bleiben: `/schwaerzen --muster keine` (nur Datenbank). Bei leerer Datenbank schwärzen nur die Muster.
3. Jede PDF- und Bilddatei (auch in Unterordnern, auch Fotos von Belegen) wird geschwärzt und **ersetzt das
   Original an seinem Platz**; Dateinamen werden mitgeschwärzt (`Bescheid_[NAME_1].pdf`). Textdateien des
   Projekts (Notizen, README, Code) bleiben unberührt. Word-, Excel-, CSV- und ähnliche Dokumente meldet das
   Programm nur als Anzahl („⚠ Nicht geschwärzt (anderes Format): 2× .csv“) – sie können private Daten
   enthalten; als PDF speichern oder über die Inbox schwärzen.
4. Die Originale wandern nach **`_originale/`** im Projektordner – ebenso Dateien, die sich nicht sicher
   schwärzen ließen.
5. Claude meldet die Zusammenfassung des Programms (Anzahlen, nie Werte). Damit ist der Skill beendet –
   ob und womit weitergearbeitet wird, entscheidest du.

Rückgängig machen, z. B. um nach geänderten Begriffen neu zu schwärzen:
`data-black ordner <Projektordner> --wiederherstellen` (oder `/schwaerzen --wiederherstellen`) legt die
Originale zurück und entfernt die geschwärzten Fassungen – sofern du sie nicht verändert hast.

Absicherung in mehreren Schichten:

| Schicht | Wirkung |
|---|---|
| Skill-Regeln | Claude startet nur das Programm, öffnet keine Dateien und fasst `_originale/` nie an |
| Lesesperre | `install_skill.sh` trägt `Read(//**/_originale/**)` in `~/.claude/settings.json` ein – Claude Code verweigert das Lesen technisch |
| Ausgabe | `data-black ordner` gibt weder gefundene Werte noch ursprüngliche Dateinamen aus |
| Git | im Git-Projekt wird `_originale/` automatisch in die `.gitignore` eingetragen |
| Merkzettel | `_originale/.data-black.json` verhindert doppeltes Schwärzen |

Der Skill liegt im Repo unter [`skills/schwaerzen/`](skills/schwaerzen) und ist per Symlink eingebunden –
Änderungen im Repo gelten sofort. Antworten von Claude mit Platzhaltern übersetzt du wie gewohnt zurück
(Reiter „Rückübersetzen“ oder `data-black restore`). Originale zurückholen: Dateien selbst aus `_originale/`
zurückkopieren.

> Die Lesesperre blockiert Claudes Lese-Werkzeuge und Befehle wie `cat` oder `ls`. Ein eigenes Programm
> (z. B. ein Python-Einzeiler), das die Datei selbst öffnet, kann sie nicht technisch verhindern – das regeln
> die Skill-Regeln.

## Was alles geschwärzt wird

DiB schaut nicht nur auf den sichtbaren Text, sondern auf alles, was mit an die KI gehen würde:

| Stelle | Behandlung |
|---|---|
| Text im PDF | wird **entfernt** (nicht nur schwarz überdeckt); Beträge, Tabellenlinien und Layout bleiben |
| Ausgefüllte **Formularfelder**, Kommentare | werden in die Seite übernommen und dann geschwärzt |
| **Scans**, Seiten aus Bildern | OCR in drei Durchgängen (bei schlechter Qualität weitere auf aufbereiteten Bildern), Bildpixel werden überschrieben |
| **Quer oder kopfüber** eingescannte Seiten und Fotos | werden erkannt und gedreht gelesen – geschwärzt wird an der richtigen Stelle |
| **Kästchen-Formulare** (ein Zeichen pro Feld) | werden zusätzlich zusammengefasst gelesen („MUS T ERMANN“ → „MUSTERMANN“) |
| **Eingebettete Bilder** auf digitalen Seiten (z. B. eingefügter Scan) | werden per OCR gelesen und geschwärzt; ihr Text erscheint im KI-Text als `[Bild]` |
| In Streifen **gekachelte Scans** | werden als ganze Seite gelesen – kein Name wird an einer Grenze zerschnitten |
| Schrift als **Vektorgrafik**, Schriften ohne lesbare Kodierung | werden erkannt und per OCR gelesen |
| **Lesezeichen** (Inhaltsverzeichnis) | Treffer werden durch Platzhalter ersetzt |
| **Dateiname** und Ordnernamen | `Bescheid_Erika_Mustermann.pdf` → `Bescheid_[NAME_1].pdf` |
| **Metadaten** (Autor, Titel, XMP), Anhänge, Links, JavaScript, Vorschaubilder | werden entfernt |
| **Foto-Metadaten** (EXIF, GPS, Kamera) | werden nicht mitgeschrieben |
| Bilder mit **transparentem Hintergrund** | bekommen einen weißen Hintergrund, damit der Text lesbar ist |

**Formate:**

| Eingabe | Ausgabe |
|---|---|
| PDF | PDF |
| PNG, JPG/JPEG, BMP, WEBP, TIFF (einseitig) | gleiches Format |
| TIFF mehrseitig (Scanner) | PDF |
| HEIC/HEIF (iPhone, nur macOS) | JPG |
| TXT, CSV, TSV, MD | gleiches Format, Zeichensatz bleibt (nur Inbox, `redact`, `scan` – nicht im Skill) |
| Word, Excel, PowerPoint, Pages, Numbers, E-Mails | nicht unterstützt – bitte als PDF speichern |

## Kommandozeile – alle Befehle

```sh
alias data-black="$PWD/.venv/bin/data-black"     # einmal pro Terminal-Fenster, im Projektordner
data-black --help                                # Übersicht
data-black BEFEHL --help                         # Hilfe zu einem Befehl
```

**Globale Optionen** (vor dem Befehl): `--db DATEI` – andere Datenbank (Standard `~/.data_black/terms.db`,
alternativ Umgebungsvariable `DATA_BLACK_DB`) · `--version`

### Begriffe und Ausnahmen

| Befehl | Wirkung |
|---|---|
| `data-black add "Erika Mustermann" "Max Mustermann" -k NAME` | Begriffe hinzufügen (`-k/--kategorie`, Standard PRIVAT) |
| `data-black add "Az\. \d+/\d+" --art regex -k AKTENZEICHEN` | Art festlegen: `auto` (Standard), `text`, `number`, `regex` |
| `data-black list` | alle Begriffe mit ID |
| `data-black list -k NAME -s muster` | filtern nach Kategorie (`-k`) und/oder Text (`-s/--suche`) |
| `data-black remove 3 "Erika Mustermann"` | löschen per ID oder Wert (Groß-/Kleinschreibung egal) |
| `data-black import begriffe.csv -k NAME` | Datei einlesen; `-k` = Kategorie für Zeilen ohne Angabe |
| `data-black export sicherung.csv` | Begriffe + Ausnahmen sichern (Datei nur für dich lesbar) |
| `data-black ausnahme add "Mustermann & Söhne GmbH"` | Ausnahme hinzufügen |
| `data-black ausnahme list` | Ausnahmen anzeigen |
| `data-black ausnahme remove 2 "Maier"` | Ausnahme löschen per ID oder Wert |
| `data-black patterns` | alle eingebauten Muster |

**CSV-Format** für `import`/`export` (Semikolon, UTF-8, Zeilen mit `#` werden ignoriert):

```
# begriff;kategorie;art
Erika Mustermann;NAME
4711-0815-42;KUNDE;number
Az\. \d+/\d+;AKTENZEICHEN;regex
Mustermann & Söhne GmbH;;ausnahme
```

Nur der Begriff pro Zeile reicht auch – die Kategorie kommt dann aus `-k`, die Art wird automatisch erkannt.

### Dokumente

| Befehl | Wirkung |
|---|---|
| `data-black inbox` | alles aus `inbox/` des aktuellen Ordners schwärzen |
| `data-black inbox ~/Steuer` | anderen Ablageordner verwenden |
| `data-black inbox --paket` | zusätzlich `output/KI-Paket_….md` mit allen KI-Texten |
| `data-black inbox --ohne-text` | keine `.txt`-Dateien erzeugen |
| `data-black inbox --beobachten` | weiterlaufen und neue Dateien automatisch schwärzen (Ende mit Ctrl+C) |
| `data-black inbox --beobachten --intervall 10` | alle 10 statt 5 Sekunden nachsehen |
| `data-black ordner ~/Steuer/2025` | Projektordner **direkt** schwärzen (PDFs und Bilder): Dateien ersetzen, Originale → `_originale/` (das nutzt der [Skill](#claude-code-skill-schwaerzen)) |
| `data-black ordner ~/Steuer/2025 --wiederherstellen` | rückgängig: Originale zurück, geschwärzte Fassungen entfernen |
| `data-black scan datei.pdf ordner/` | nur anzeigen, was gefunden würde – schreibt nichts |
| `data-black redact datei.pdf --text` | einzelne Datei; Ergebnis daneben als `…_geschwaerzt.pdf` (+ `.txt`) |
| `data-black redact *.pdf -o geschwaerzt/` | mehrere Dateien in einen Zielordner |

Optionen für `inbox`, `ordner`, `scan` und `redact` (`--nur-balken` nur beim Schwärzen):

| Option | Wirkung |
|---|---|
| `--muster alle\|keine\|name1,name2` | welche [eingebauten Muster](#eingebaute-muster) aktiv sind (Standard: alle) |
| `--ocr auto` | Standard: OCR für Scans, Bildbereiche, Vektorschrift und unlesbare Schriften |
| `--ocr always` | OCR auf jeder PDF-Seite (gründlicher, langsamer) |
| `--ocr never` | nie OCR auf PDF-Seiten (Bilder werden weiterhin gelesen) |
| `--dpi 300` | Auflösung für die OCR von PDF-Seiten (72–1200, Standard 300) |
| `--nur-balken` | Balken ohne Platzhalter-Beschriftung (Standard: `[NAME_1]` usw. steht im Balken) |

`scan` eignet sich auch zum **Gegenprüfen** fremd geschwärzter Dateien: Exit-Code 3 heißt „private Daten gefunden“.
Zusätzlich listet `scan` **mögliche weitere Namen**, die das Sprachmodell gefunden hat, aber nicht schwärzen würde.
`redact` verwirft eine unvollständig geschwärzte Ausgabe genau wie die Inbox; eine vorhandene
`…_geschwaerzt`-Datei wird bei erneutem Aufruf überschrieben.

### KI-Antworten

| Befehl | Wirkung |
|---|---|
| `data-black restore antwort.txt` | Platzhalter durch echte Werte ersetzen und anzeigen |
| `data-black restore antwort.txt -o echt.txt` | Ergebnis in eine Datei schreiben |
| `pbpaste \| data-black restore \| pbcopy` | direkt aus der Zwischenablage zurück in die Zwischenablage (macOS) |
| `data-black platzhalter` | Zuordnung Platzhalter → echter Wert anzeigen |
| `data-black platzhalter -s erika` | Zuordnung durchsuchen |
| `data-black platzhalter --zuruecksetzen` | Zuordnung löschen (mit Rückfrage; `--ja` ohne Rückfrage) |
| `data-black passwort status\|setzen\|entfernen\|merken\|vergessen` | [Datenbank-Verschlüsselung](#datenbank-mit-passwort-verschlüsseln) verwalten (`setzen --merken` = gleich im Schlüsselbund) |
| `data-black gui [ORDNER]` | Programmfenster öffnen (ohne Ordner: zuletzt gewählter) |

### Exit-Codes

| Code | Bedeutung |
|---|---|
| 0 | alles in Ordnung |
| 1 | Fehler, z. B. Datei nicht gefunden oder ungültige Eingabe |
| 2 | Schwärzen fehlgeschlagen – die Ausgabe wurde verworfen |
| 3 | `scan` hat private Daten gefunden |
| 130 | mit Ctrl+C abgebrochen (z. B. `--beobachten`) |

### Doppelklick-Starter

| Datei | Wirkung |
|---|---|
| `DiB.app` | Programmfenster (ohne Terminal) – wird von `setup.sh` / `make_app.sh` gebaut |
| `Begriffe.command` | Programmfenster über das Terminal |
| `Schwaerzen.command` | `inbox/` des Projektordners schwärzen, Ergebnis im Terminal |
| `install_skill.sh` | Claude-Code-Skill `/schwaerzen` global einrichten |

## Dateien und Speicherorte

| Ort | Inhalt |
|---|---|
| `~/.data_black/terms.db` | Begriffe, Ausnahmen, Platzhalter-Zuordnung, Einstellungen (Ordner und Datei nur für dich lesbar) |
| `~/.data_black/app.log` | Fehlermeldungen der Mac-App |
| `inbox/`, `output/`, `originals/` | im Projektordner oder im gewählten Ablageordner |
| `DiB.app` | im Projektordner (nicht im Repo, wird gebaut) |

## Datenschutz

- Alles läuft lokal. Es gibt keine Netzwerkzugriffe.
- Die Datenbank ist nur für dich lesbar und kann **mit einem Passwort verschlüsselt** werden (siehe unten).

### Datenbank mit Passwort verschlüsseln

Die Datenbank enthält genau die Daten, die du schützen willst – deine Begriffe und die Zuordnung der
Platzhalter. Mit einem Passwort liegt auf der Festplatte nur noch unlesbarer Inhalt, auch in Backups und Kopien:

| | |
|---|---|
| Verfahren | AES-256-GCM, Schlüssel per scrypt aus dem Passwort; entschlüsselt nur im Arbeitsspeicher |
| Einschalten | App → **„Passwort …“** → zweimal eingeben → „Verschlüsseln“ · Terminal: `data-black passwort setzen` |
| Beim Start | die App fragt **immer** nach dem Passwort – auch wenn es im Schlüsselbund liegt (abschaltbar im Dialog: „Beim Start der App immer nach dem Passwort fragen“) |
| Schlüsselbund | Häkchen „Im macOS-Schlüsselbund merken“ · Terminal: `data-black passwort merken` / `vergessen` |
| Ändern / Entfernen | im selben Dialog · `data-black passwort setzen` bzw. `data-black passwort entfernen` |
| Status | `data-black passwort status` |

Der Schlüsselbund ist für Terminal und Skill gedacht; die App fragt trotzdem nach, damit niemand am entsperrten
Mac deine Begriffe sieht. **Für den Skill `/schwaerzen`** muss das Passwort im Schlüsselbund liegen – Claude bekommt es so nie zu sehen.
Ohne Schlüsselbund meldet der Skill „gesperrt“ und verändert nichts. Für Skripte geht auch die
Umgebungsvariable `DATA_BLACK_PASSWORT`.

Mehrere Programme gleichzeitig (App offen, `/schwaerzen` läuft) sind kein Problem: Vor jedem Speichern wird der
neueste Stand geladen, eine Dateisperre verhindert, dass sich Änderungen gegenseitig überschreiben.

Verschlüsselt wird ab dem Einschalten: Ältere, unverschlüsselte Stände in bereits vorhandenen Backups (z. B.
Time Machine) bleiben dort lesbar – dagegen helfen FileVault und verschlüsselte Backups.

> **Passwort vergessen = Daten weg.** Es gibt keine Hintertür. Sichere deine Begriffe zusätzlich als CSV
> (die Sicherung ist unverschlüsselt – gut aufbewahren) oder merke das Passwort im Schlüsselbund.

- CSV-Sicherungen und die Zuordnung enthalten deine privaten Daten – sicher aufbewahren, nie an eine KI geben.
- `inbox/`, `output/`, `originals/`, eigene PDFs/Bilder und die App sind per `.gitignore` vom Repo ausgeschlossen.

## Grenzen – bitte lesen

- Erkannt wird nur, was in der Datenbank steht oder einem Muster entspricht. **Ein Name, den du nicht
  eingetragen hast, bleibt stehen.** Prüfe neue Dokumentarten anfangs kurz – der Reiter „Testen“ hilft.
- **Bei Scans hängt alles an der OCR-Qualität.** Was nicht erkannt wird, kann nicht geschwärzt werden – das
  Bild zeigt es trotzdem. Bei einem ⚠ die Datei selbst ansehen. Am besten mit 300 dpi scannen.
  Handschrift wird nicht gelesen; Unterschriften werden nur neben einer Beschriftung wie „Unterschrift“
  geschwärzt (siehe [Muster](#eingebaute-muster)).
- Kontext-Muster erkennen nur Werte direkt hinter der Beschriftung auf derselben Zeile.
- Geburtsdaten ohne Beschriftung werden nicht automatisch erkannt – als Begriff eintragen.
- Die tolerante Scan-Suche schwärzt gelegentlich ein ähnliches Wort mit. Dafür gibt es die Ausnahmen.
- Word-, Excel- und ähnliche Dateien werden nicht geschwärzt – vorher als PDF speichern.
- **QR-Codes** (z. B. GiroCode auf Rechnungen) werden nicht ausgelesen – sie können eine IBAN oder einen Namen
  enthalten. Bei Bedarf als Ausschnitt selbst prüfen.
- PyMuPDF ist auf `<2` festgelegt: In 2.2 (MuPDF 1.28.6) verrutscht beim Schwärzen der Rest der Zeile. Die
  eingebaute Positionsprüfung würde das erkennen und die Datei zurückhalten.

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| App startet nicht oder „nicht verifizierter Entwickler“ | einmal Rechtsklick → „Öffnen“; danach geht der Doppelklick |
| App startet nach dem Verschieben des Projektordners nicht | `./make_app.sh` im Projektordner |
| Eingabefelder reagieren zögerlich, Klicks „hängen“ | `./setup.sh` erneut ausführen – stellt auf Python 3.13 mit aktuellem Tk um (alte Tk-Versionen wie 8.6.12 haben auf neuen macOS-Versionen Fokus-Fehler) |
| „Tesseract fehlt“ / OCR findet nichts | `./setup.sh` erneut ausführen (installiert Tesseract und Deutsch) |
| Ein Name wird nicht geschwärzt | im Reiter „Testen“ prüfen; bei Scans „wie in einem Scan“ anhaken; Vor- und Nachname einzeln eintragen; in der Vorschau unter „mögliche weitere Namen“ übernehmen |
| `namen_ki … nicht installiert` | `./setup.sh` erneut ausführen (lädt das Sprachmodell) |
| Es wird zu viel geschwärzt | Ausnahme anlegen |
| Datei bleibt mit ✗ in der Inbox | Grund steht in der Ergebnisliste; bei „noch private Daten gefunden“ ggf. `--ocr always` versuchen |
| ⚠ schlechte Scanqualität | Datei selbst ansehen, besser neu scannen (300 dpi, gerade, gut belichtet) |
| Platzhalter-Nummern sollen neu beginnen | Reiter „Rückübersetzen“ → „Zuordnung zurücksetzen …“ |
| Fehlermeldung der App | steht in `~/.data_black/app.log` |

## Vergleich mit ähnlichen Projekten

Stand Dezember 2026, nach den Projektseiten (nicht selbst getestet):

| Projekt | Ansatz | Gemeinsam bzw. von dort übernommen | Was DiB zusätzlich bietet |
|---|---|---|---|
| [Schwärzsiegel](https://github.com/schwaerzsiegel/schwaerzsiegel) | Windows-App, Regeln mit Prüfziffern + GLiNER + optional lokales LLM, echte Schwärzung, Prüfbericht, Pseudonymisierung mit Zuordnungstabelle (AGPL, Paket kostenpflichtig) | Unterschriften auf Scans, Vektorgrafik entfernen, Export nur nach bestandener Prüfung | macOS, Rückübersetzung von KI-Antworten, feste Platzhalter über alle Dokumente, Begriffs-Datenbank, Kästchen-Formulare, CSV, Claude-Code-Skill |
| [PDF-Anonymizer](https://github.com/Alex8791-cyber/PDF-Anonymizer) | Windows-GUI, spaCy + Regex mit IBAN-/Steuer-ID-Prüfung, Platzhalter `[PERSON A]` | (gleiche Idee: Prüfziffern, Warnung bei unlesbaren Scan-Seiten, Ausnahmen) | Rückübersetzung, Kontext-Muster, Bildverbesserung, gedrehte Scans, zweite Nachprüfung mit pypdf |
| [pdf-pii-redactor](https://github.com/mekanxy-art/pdf-pii-redactor) | Streamlit-Oberfläche + CLI, Regex mit Prüfziffern + spaCy, nur Balken | (gleiche Idee: eigene Begriffe, Nachprüfung) | Platzhalter mit Rückübersetzung, OCR-tolerante Suche, Mac-App, Inbox-Workflow |
| [Obscura](https://github.com/treygoff24/obscura) | macOS-App + CLI, nur Stichwörter, OCR Englisch/Spanisch, „Deep Verify“ | Nachschwärzen bei der Nachprüfung | deutsche Muster und Prüfziffern, Namenserkennung, Platzhalter, Formularfelder |
| [pdf-scan](https://github.com/kw39/pdf-scan) | Browser-Oberfläche, PaddleOCR, Seiten werden als Bild neu aufgebaut, erkennt QR-Codes und Wasserzeichen | gedrehte und kopfüber eingescannte Seiten lesen | deutsche Daten, durchsuchbarer Text bleibt erhalten, KI-Text, Rückübersetzung |
| [document-anonymizer](https://github.com/JuliusScheuerer/document-anonymizer) | deutsche Muster + Presidio/spaCy, Web-Oberfläche, echte PDF-Schwärzung | Namenserkennung per spaCy, Ausweisnummer mit Prüfziffer, Straßenmuster, Prüfschritt vor dem Schwärzen, Eigenschaftstests (Hypothesis) | OCR für Scans/Fotos, echte Steuer-ID-Prüfziffer, feste Platzhalter + Rückübersetzung, Begriffs-Datenbank, Nachprüfung |
| [GoCalma](https://github.com/kilchwein/GoCalma) | Muster + mehrsprachiges BERT + OCR, Web-App mit Prüfschritt | Prüfschritt (Vorschau) | Kontext-Muster, Mac-App, Inbox-Workflow |
| [LocalRedact](https://github.com/1aifanatic/localredact) | deterministische Regeln, Anweisungen auf Englisch, strenge Nachprüfung, keine umkehrbare Zuordnung (Alpha) | zweite Nachprüfung mit pypdf | Deutsch, OCR-Toleranz, Namenserkennung, Platzhalter |
| [scrubfile](https://pypi.org/project/scrubfile/) | Presidio + spaCy (Englisch), CLI, MCP-Server, Vorschau | – | deutsche Daten, Rückübersetzung |
| [prompt-anonymizer](https://pypi.org/project/prompt-anonymizer/), PrivAiTe | Proxy zwischen Chat und KI mit Rückübersetzung | – | Dokumente statt Chat-Text |

**Was DiB nach diesem Vergleich als einziges kombiniert:** Schwärzen von PDFs, Scans, Fotos und CSV-Dateien
**und** Rückübersetzen der KI-Antwort – mit festen Platzhaltern über alle Dokumente (`[NAME_1]` ist überall
dieselbe Person), einer eigenen Begriffs-Datenbank mit OCR-toleranter Suche, deutschen Kästchen-Formularen,
verschlüsselter Zuordnung und einem Claude-Code-Skill, der Projektordner schwärzt, bevor die KI sie liest.

Bewusst **nicht** übernommen: Ersatz durch erfundene Namen (erschwert die Rückübersetzung), automatisches
Schwärzen aller Modell-Treffer (zu viele Fehltreffer wie „Bruttoarbeitslohn“) und das Umwandeln ganzer Seiten
in Bilder (die KI bräuchte dann selbst wieder OCR). Noch offen: Inhalte von **QR-Codes** (z. B. GiroCode auf
Rechnungen) werden nicht ausgelesen – sie können eine IBAN enthalten.

## Entwicklung

```sh
.venv/bin/pytest                                       # Tests inkl. Eigenschaftstests (Hypothesis)
.venv/bin/python -m data_black.icon --assets assets    # Logo, Banner und SVG neu erzeugen
.venv/bin/python examples/make_examples.py             # Beispiele und Vorher-nachher-Bilder neu erzeugen
./make_app.sh                                          # Mac-App neu bauen
```

| Modul | Aufgabe |
|---|---|
| `matcher.py` | Suche: Begriffe, Umlaute, OCR-Toleranz, Ausnahmen, Platzhalter |
| `patterns.py` | eingebaute Muster und Kontext-Muster |
| `ner.py` | Namenserkennung per Sprachmodell (optional) |
| `signature.py` | Unterschriften über ihre Beschriftung finden (Tinte im Feld) |
| `redact.py` | PDF/Bild schwärzen, OCR, Nachprüfung, Dateinamen |
| `inbox.py` | Ordner-Workflow, KI-Paket |
| `inplace.py` | Projektordner direkt schwärzen (`ordner`, Skill) |
| `db.py` | Datenbank, Platzhalter-Zuordnung, Rückübersetzung, Einstellungen |
| `gui.py` | Programmfenster |
| `cli.py` | Kommandozeile |
| `icon.py` | Logo und App-Symbol |

Bitte nur **erfundene** Daten in Tests, Beispielen und Screenshots verwenden (Erika Mustermann & Co.).

## Lizenz

[MIT](LICENSE). Keine Rechts- oder Steuerberatung – prüfe Ergebnisse vor der Weitergabe.
