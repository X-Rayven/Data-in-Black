<p align="center">
  <img src="assets/banner.png" alt="data-black – Private Daten schwärzen, lokal, bevor die KI sie sieht" width="800">
</p>

<p align="center">
  <b>Schwärzt private Daten in PDFs, Scans und Fotos – automatisch und komplett lokal.</b><br>
  Damit Steuerunterlagen, Verträge &amp; Co. gefahrlos an ChatGPT, Claude &amp; Co. gehen können.<br>
  <sub>Local, automatic redaction of personal data in PDFs and images before sharing them with AI tools (German UI).</sub>
</p>

---

<p align="center">
  <img src="assets/vorher-nachher-pdf.png" alt="Lohnsteuerbescheinigung vorher und nachher" width="900">
</p>

## Warum?

KI-Assistenten sind großartig für Steuererklärung, Nebenkostenabrechnung oder Vertragsfragen – aber die
Dokumente dafür strotzen vor Namen, Adressen, IBANs und Steuer-IDs. **data-black** entfernt diese Daten
*bevor* irgendetwas deinen Rechner verlässt:

- 🗂️ **Eigene Begriffs-Datenbank** – Namen, Adresse, Vertrags- und Kundennummern, Geburtsdatum …
- 🔎 **Erkennt typische Daten automatisch**: IBAN, Steuer-ID, Steuernummer, Sozialversicherungsnummer,
  E-Mail, Telefon, Kreditkarte – mit **Prüfziffern**, damit **Beträge und Datumsangaben stehen bleiben**.
- ⬛ **Echte Schwärzung**: Im PDF wird der Text *entfernt*, nicht nur überdeckt. Bildpixel werden überschrieben.
- 📷 **Scans und Handyfotos** (auch iPhone-HEIC) per OCR – mit toleranter Suche für Lesefehler.
- 🧾 **KI-Text mit Platzhaltern**: `Herrn [NAME_1], IBAN [IBAN_1]` – gleich über alle Dokumente.
- ↩️ **Rückübersetzung**: Die Antwort der KI bekommt mit einem Klick wieder die echten Namen.
- 🔒 **100 % lokal** – kein Netzwerk, keine Cloud, keine Telemetrie.

## Programm

Ein Fenster mit fünf Reitern – als Mac-App ohne Terminal startbar.

| Begriffe | Testen |
|---|---|
| ![Begriffe](assets/screenshots/1-begriffe.png) | ![Testen](assets/screenshots/2-testen.png) |
| **Schwärzen** | **Rückübersetzen** |
| ![Schwärzen](assets/screenshots/3-schwaerzen.png) | ![Rückübersetzen](assets/screenshots/4-rueckuebersetzen.png) |

## Beispiele

Im Ordner [`examples/`](examples) liegen zwei **erfundene** Dokumente – jeweils vorher und nachher:

| Original | Geschwärzt | KI-Text |
|---|---|---|
| [Lohnsteuerbescheinigung (PDF)](examples/vorher/Lohnsteuerbescheinigung_Erika_Mustermann_2025.pdf) | [PDF](examples/nachher/Lohnsteuerbescheinigung_%5BNAME_1%5D_2025.pdf) | [.txt](examples/nachher/Lohnsteuerbescheinigung_%5BNAME_1%5D_2025.txt) |
| [Steuerbescheid (Scan)](examples/vorher/Steuerbescheid_Scan.png) | [PNG](examples/nachher/Steuerbescheid_Scan.png) | [.txt](examples/nachher/Steuerbescheid_Scan.txt) |

Achte auf die Details: Der **Dateiname** verliert den Namen, „Musterstr. 12“ wird über den Begriff
„Musterstraße 12“ gefunden, „14. März 1985“ über „14.03.1985“, der Arbeitgeber „Mustermann &amp; Söhne GmbH“
bleibt dank **Ausnahme** stehen – und `[NAME_1]` ist in beiden Dokumenten dieselbe Person.

<p align="center">
  <img src="assets/vorher-nachher-scan.png" alt="Gescannter Steuerbescheid vorher und nachher" width="760">
</p>

Selbst ausprobieren: `examples/beispiel-begriffe.csv` im Reiter „Begriffe“ importieren, die Dateien aus
`examples/vorher/` in die Inbox legen und schwärzen. Neu erzeugen lassen sich die Beispiele mit
`.venv/bin/python examples/make_examples.py`.

## Installation (macOS)

```sh
git clone <repo-url> data-black
cd data-black
./setup.sh
```

`setup.sh` installiert per Homebrew **Tesseract** (OCR) inkl. Deutsch, legt die Python-Umgebung `.venv` an
und baut **`data-black.app`** im Projektordner. Die App einfach ins Dock ziehen.
Voraussetzungen: macOS 11+, [Homebrew](https://brew.sh), Python 3.10+.

> Wird der Projektordner verschoben, die App mit `./make_app.sh` neu bauen.
> Unter Linux funktioniert alles außer App und HEIC: `pip install -e .` und `data-black gui`.

## So funktioniert's

```
data-black/
├── inbox/       ← Dokumente hineinlegen (Unterordner erlaubt)
├── output/      ← geschwärzte Dateien + .txt für die KI   → das hier an die KI geben
└── originals/   ← fertig verarbeitete Originale (bleiben lokal)
```

1. **Begriffe** eintragen – einmalig, z. B. `Erika Mustermann; Musterstraße 12; 14.03.1985`
2. Dokumente in die **Inbox** legen („Dateien hinzufügen …“ oder per Finder)
3. **Jetzt schwärzen**
4. Dateien aus **output/** an die KI geben
5. Die Antwort der KI im Reiter **Rückübersetzen** einfügen

### 1 · Begriffe

- **Hinzufügen:** mehrere Begriffe mit `;` getrennt, Kategorie wählen oder frei eintippen, Enter.
- **Namen werden aufgeteilt** (Häkchen, standardmäßig an): Aus „Erika Mustermann“ werden drei Einträge –
  der ganze Name, „Erika“ und „Mustermann“. So wird auch „Mustermann, Erika“ oder „Frau Mustermann“ gefunden.
  Teile unter 4 Buchstaben („Max“, „Dr“, „von“) werden übersprungen, sonst träfe „Max“ auch „max. 500 €“.
- **Bearbeiten** per Doppelklick, **Löschen** mit der Löschtaste, **Suchen** über das Suchfeld.
- **Sichern / Importieren** als CSV (`begriff;kategorie;art`) – auch die Ausnahmen.

| Art | Verhalten |
|---|---|
| **Text** | Groß-/Kleinschreibung egal, ganze Wörter, auch über Zeilenumbrüche, Umlaute in allen Schreibweisen |
| **Zahlenfolge** (automatisch erkannt) | Trennzeichen egal: `DE89 3704…` = `DE893704…` = `DE89-3704…` |
| **Regex** | eigenes Muster für Sonderfälle, z. B. `Az\. \d+/\d+` |

Die **Kategorie** wird zum Platzhalter im KI-Text: `[NAME_1]`, `[ADRESSE_2]`, `[GEBURTSDATUM_1]` …

**Automatisch mitgedacht:**

- **Straßen:** „Musterstraße 12“ findet auch „Musterstrasse 12“ und „Musterstr. 12“ – und umgekehrt.
- **Datum:** „14.03.1985“ findet auch „14.3.1985“, „14.03.85“, „14. März 1985“, „14. Mär. 1985“,
  „14/03/1985“ und „1985-03-14“.
- **Umlaute:** „Müller“ = „Mueller“ = „Muller“, „ß“ = „ss“.

**Tipp:** Trag auch deine **eigene IBAN** ein – dann wird sie in Scans selbst mit mehreren Lesefehlern gefunden.

### 2 · Ausnahmen

Wörter, die **nie** geschwärzt werden, auch wenn sie einem Begriff oder Muster entsprechen – z. B. der
Firmenname „Mustermann &amp; Söhne GmbH“, wenn „Mustermann“ geschwärzt wird, oder „Maier“, wenn die tolerante
Scan-Suche es für „Meier“ hält. Ein Treffer bleibt nur stehen, wenn er *vollständig* in der Ausnahme liegt.

### 3 · Testen

Text eintippen oder einfügen – sofort wird **markiert**, was geschwärzt würde, mit Begründung
(„Begriff „Musterstraße 12““, „Muster: IBAN“) und der Ansicht, wie die KI den Text sieht.
„Wie in einem Scan“ zeigt die tolerante OCR-Suche.

### 4 · Schwärzen

Fortschritt und Ergebnis pro Datei:

| | |
|---|---|
| ✓ | fertig – liegt in `output/`, Original in `originals/` |
| ⚠ | fertig, aber bitte selbst ansehen (z. B. schlechte Scanqualität) |
| ✗ | fehlgeschlagen – bleibt in `inbox/`, Grund steht daneben |
| – | Format nicht unterstützt – bleibt in `inbox/` |

Sicherheitsnetz: Jede Datei wird nach dem Schwärzen **erneut durchsucht**. Findet sich noch etwas, oder steht
verbliebener Text nicht mehr an seiner alten Position, wird die Ausgabe verworfen und das Original bleibt in
der Inbox. Es wird nie etwas überschrieben (`bescheid (2).pdf`).

Ohne Fenster: `Schwaerzen.command` doppelklicken oder `data-black inbox`.

### 5 · Rückübersetzen

> „Für **[NAME_1]** ergibt sich eine Erstattung auf **[IBAN_1]**“ →
> „Für **Erika Mustermann** ergibt sich eine Erstattung auf **DE89 3704 …**“

Jeder Begriff bekommt **einen festen Platzhalter über alle Dokumente**. Die KI erkennt so Zusammenhänge
zwischen Lohnsteuerbescheinigung und Steuerbescheid, und die Rückübersetzung braucht keine Dokumentauswahl.
Liest die OCR einen Namen falsch („Musterrnann“), wird trotzdem der richtige Wert aus der Datenbank eingesetzt.
Unbekannte Platzhalter (von der KI erfunden) bleiben stehen und werden angezeigt.

## Was alles geschwärzt wird

data-black schaut nicht nur auf den sichtbaren Text, sondern auf alles, was mit an die KI gehen würde:

| Stelle | Behandlung |
|---|---|
| Text im PDF | wird **entfernt** (nicht nur schwarz überdeckt) |
| Ausgefüllte **Formularfelder** | werden in die Seite übernommen und dann geschwärzt |
| **Scans**, Seiten aus Bildern | OCR in drei Durchgängen, Bildpixel werden überschrieben |
| **Eingebettete Bilder** auf digitalen Seiten (z. B. eingefügter Scan) | werden per OCR gelesen und geschwärzt |
| Schrift als **Vektorgrafik**, Schriften ohne lesbare Kodierung | werden erkannt und per OCR gelesen |
| **Lesezeichen** (Inhaltsverzeichnis) | Treffer werden durch Platzhalter ersetzt |
| **Dateiname** und Ordnernamen | `Bescheid_Erika_Mustermann.pdf` → `Bescheid_[NAME_1].pdf` |
| **Metadaten** (Autor, Titel, XMP), Anhänge, Links, JavaScript, Vorschaubilder | werden entfernt |
| **Foto-Metadaten** (EXIF, GPS, Kamera) | werden nicht mitgeschrieben |

**Formate:** PDF, PNG, JPG, TIFF (auch mehrseitig → PDF), HEIC/HEIF (iPhone → JPG), BMP, WEBP.

## Wie gesucht wird

| | Digitale PDFs | Scans und Fotos (OCR) |
|---|---|---|
| Umlaute, Straßen-Abkürzungen, Datumsformate | ✅ | ✅ |
| OCR-Verwechslungen (`rn`↔`m`, `l`↔`I`↔`1`, `0`↔`O`, `ß`↔`B` …) | – | ✅ |
| Falsche Zeichen: 1 bei 5–8 Buchstaben, 2 ab 9 | – | ✅ |
| Wörter mit bis zu 4 Buchstaben | exakt | exakt (sonst träfe „Kurt“ auch „Kurs“) |
| IBAN / Steuer-ID | nur mit gültiger Prüfziffer | auch verlesen, z. B. `DES9 3704 …` |

Digitale PDFs enthalten den Text exakt – dort bleibt die Suche streng. Scans werden in **drei OCR-Durchgängen**
gelesen (normal, „verstreuter Text“ und „Textblock“ auf einer geschärften Kopie), weil ein einzelner Durchgang
bei schlechter Qualität ganze Zeilen übersieht. Tabellen bleiben im KI-Text Zeile für Zeile lesbar.

## Datenschutz

- Alles läuft lokal. Es gibt keine Netzwerkzugriffe.
- Die Datenbank liegt unter `~/.data_black/terms.db` (Ordner und Datei nur für dich lesbar, aber
  **unverschlüsselt**). Sie enthält Begriffe, Ausnahmen und die Zuordnung der Platzhalter.
- CSV-Sicherungen enthalten deine privaten Daten – sicher aufbewahren, nie an eine KI geben.
- `inbox/`, `output/`, `originals/`, eigene PDFs/Bilder und die App sind per `.gitignore` ausgeschlossen.

## Grenzen – bitte lesen

- Erkannt wird nur, was in der Datenbank steht oder einem Muster entspricht. **Ein Name, den du nicht
  eingetragen hast, bleibt stehen.** Prüfe neue Dokumentarten anfangs kurz – der Reiter „Testen“ hilft.
- **Bei Scans hängt alles an der OCR-Qualität.** Was nicht erkannt wird, kann nicht geschwärzt werden – das
  Bild zeigt es trotzdem. Bei einer OCR-Sicherheit unter 80 % erscheint ein ⚠. Am besten mit 300 dpi scannen.
  Handschrift und Unterschriften werden praktisch nicht erkannt.
- Geburtsdaten werden nicht automatisch geschwärzt (nicht von anderen Daten unterscheidbar) – als Begriff eintragen.
- Die tolerante Scan-Suche schwärzt gelegentlich ein ähnliches Wort mit. Dafür gibt es die Ausnahmen.
- Über einen Zeilenumbruch **getrennte** Wörter („Muster-⏎mann“) werden nicht gefunden.
- PyMuPDF ist auf `<2` festgelegt: In 2.2 (MuPDF 1.28.6) verrutscht beim Schwärzen der Rest der Zeile. Die
  eingebaute Positionsprüfung würde das erkennen und die Datei zurückhalten.

## Terminal

```sh
alias data-black="$PWD/.venv/bin/data-black"

data-black gui                                   # Programmfenster
data-black add "Erika Mustermann" -k NAME        # Begriff hinzufügen
data-black list                                  # Begriffe anzeigen
data-black remove 3                              # Begriff mit ID 3 löschen
data-black ausnahme add "Mustermann & Söhne GmbH"   # Ausnahmen (auch: list, remove)
data-black export sicherung.csv                  # Begriffe + Ausnahmen sichern
data-black import sicherung.csv                  # … wieder einlesen
data-black inbox                                 # inbox/ schwärzen
data-black scan datei.pdf                        # nur anzeigen, was gefunden würde
data-black redact datei.pdf --text               # einzelne Datei, Ergebnis daneben
data-black restore antwort.txt                   # KI-Antwort zurückübersetzen (oder per Eingabe)
data-black patterns                              # eingebaute Muster
data-black inbox --muster iban,steuer_id         # nur bestimmte Muster
data-black inbox --ocr always                    # OCR auf jeder Seite
data-black --version
```

## Entwicklung

```sh
.venv/bin/pytest                                  # Tests
.venv/bin/python -m data_black.icon --assets assets   # Logo, Banner, SVG neu erzeugen
.venv/bin/python examples/make_examples.py        # Beispiele neu erzeugen
```

Aufbau: `matcher.py` (Suche), `patterns.py` (IBAN, Steuer-ID …), `redact.py` (PDF/Bild schwärzen, OCR),
`inbox.py` (Ordner-Workflow), `db.py` (Datenbank, Platzhalter), `gui.py` (Fenster), `cli.py` (Terminal).

## Lizenz

[MIT](LICENSE). Keine Rechts- oder Steuerberatung – prüfe Ergebnisse vor der Weitergabe.
