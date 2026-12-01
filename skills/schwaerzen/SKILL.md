---
name: schwaerzen
description: Startet das Programm DiB (Data in Black, Befehl data-black), das alle PDFs und Bilder eines Projektordners anhand der Begriffs-Datenbank des Nutzers schwärzt (Originale → _originale/). Nur auf ausdrücklichen Aufruf /schwaerzen.
disable-model-invocation: true
---

# /schwaerzen – nur das Programm DiB (data-black) ausführen

Deine einzige Aufgabe: **das Programm starten und sein Ergebnis melden.** Das Programm erledigt alles –
du verarbeitest dabei keinerlei Daten aus den Dokumenten.

## Erlaubt

Genau ein Befehl (Bash, Zeitlimit 600000 ms – Scans brauchen Texterkennung):

```sh
"<Basisordner dieses Skills>/run.sh" "<Projektordner>"
```

- `<Basisordner dieses Skills>` steht oben beim Laden dieses Skills („Base directory for this skill“).
- `<Projektordner>`: das Argument des Aufrufs, sonst das aktuelle Arbeitsverzeichnis.
- Weitere Optionen nur, wenn der Nutzer sie ausdrücklich nennt (z. B. `--ocr always`, `--wiederherstellen`).

Danach die Ausgabe des Programms in eigenen Worten zusammenfassen – sie enthält nur Dateinamen (bereits
geschwärzt) und Anzahlen, nie gefundene Werte. **Dann ist der Skill beendet.**

## Verboten – auch „nur kurz“

- PDFs, Bilder oder andere Dateien im Projektordner öffnen, lesen, rendern, durchsuchen oder auflisten
  (Read, Glob, Grep, `ls`, `cat`, `pdftotext`, Python, …) – vor **und** nach dem Programmlauf.
- Den Ordner `_originale/` in irgendeiner Form anfassen.
- Selbst schwärzen, prüfen, nacharbeiten oder einen anderen Weg versuchen, wenn das Programm scheitert.
  Dann nur den Fehler melden (z. B. „DiB ist nicht eingerichtet“ → Nutzer soll `./setup.sh` ausführen).
- Platzhalter wie `[NAME_1]` deuten oder echte Werte erraten.

## Ausgabe richtig melden

| Ausgabe | Melden |
|---|---|
| `✓ datei` | geschwärzt, liegt wieder an ihrem Platz |
| `⚠ …` | geschwärzt, aber bitte selbst ansehen (z. B. schlechte Scanqualität) |
| `✗ datei` | nicht sicher schwärzbar – Original liegt nur in `_originale/` |
| „… mit einem Passwort geschützt und gesperrt“ | Datenbank ist verschlüsselt, Passwort nicht im Schlüsselbund – **nichts** wurde verändert. Der Nutzer soll im Terminal `data-black passwort merken` ausführen oder in der App „Passwort …“ → „Im Schlüsselbund merken“. **Nie** nach dem Passwort fragen. |
| „Keine Begriffe und keine Muster aktiv“ | Datenbank leer, **nichts** wurde verändert – erst Begriffe eintragen (App → Reiter „Begriffe“) |
| „… waren schon geschwärzt“ | wurden übersprungen |
| „⚠ Nicht geschwärzt (anderes Format): …“ | Word-, Excel-, CSV- o. ä. Dateien wurden **nicht** geschwärzt und können private Daten enthalten – dem Nutzer melden, diese Dateien **nicht** öffnen |

Ob und womit danach weitergearbeitet wird, entscheidet der Nutzer in einer eigenen Anweisung.
