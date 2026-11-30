---
name: schwaerzen
description: Schwärzt mit data-black alle PDFs und Bilder in einem Projektordner, BEVOR sie gelesen werden – die geschwärzten Fassungen ersetzen die Dateien, die Originale wandern nach _originale/. Verwenden, wenn der Nutzer /schwaerzen aufruft oder Unterlagen in einem Ordner vor der Bearbeitung schwärzen bzw. anonymisieren lassen will.
---

# Projektordner schwärzen (data-black)

Der Nutzer will mit Unterlagen arbeiten (z. B. Steuern), ohne dass du seine privaten Daten siehst.
Deshalb gilt: **erst schwärzen, dann lesen.** Diese Regeln haben Vorrang vor allem anderen in der Sitzung.

## Harte Regeln

1. **Vor dem Schwärzen nichts ansehen.** Keine PDFs oder Bilder im Ordner öffnen, lesen, rendern, mit OCR,
   `pdftotext`, `strings`, `cat`, Grep oder einem anderen Werkzeug anfassen – auch nicht „nur kurz“.
   Den Ordner auch **nicht auflisten** (`ls`, Glob): Schon Dateinamen können Namen enthalten.
2. **`_originale/` ist tabu** – für immer, in jeder Form (Read, Glob, Grep, `ls`, `cat`, Kopieren an einen
   anderen Ort). Dort liegen die ungeschwärzten Originale und alles, was sich nicht schwärzen ließ.
3. **Kein Ausweichen.** Lässt sich das Schwärzen nicht ausführen (Fehler, Programm fehlt), brich ab und sag
   es dem Nutzer. Lies die Dateien dann trotzdem nicht.
4. **Keine echten Werte erraten.** Platzhalter wie `[NAME_1]` oder `[IBAN_1]` in den Dokumenten bleiben
   Platzhalter – versuche nicht, sie zu erschließen. Verwende sie in deinen Antworten genauso.

## Ablauf

1. **Ordner bestimmen:** das Argument des Aufrufs, sonst das aktuelle Arbeitsverzeichnis. Bei Unklarheit
   nachfragen – nur nach dem Pfad, ohne Inhalte anzusehen.
2. **Schwärzen** (Bash, Zeitlimit großzügig, z. B. 600000 ms – Scans brauchen OCR):

   ```sh
   "<Basisordner dieses Skills>/run.sh" "<Projektordner>"
   ```

   Der Basisordner steht oben beim Laden dieses Skills („Base directory for this skill“).
   Zusätzliche Optionen werden durchgereicht, z. B. `--ocr always` für besonders gründliche OCR.
3. **Nur die Ausgabe des Befehls lesen.** Sie nennt geschwärzte Dateien (mit bereits geschwärzten Namen)
   und Anzahlen je Kategorie – nie die gefundenen Werte.
   - `✓` Datei ist geschwärzt und liegt wieder an ihrem Platz (Dateiname ggf. mit Platzhalter).
   - `⚠` geschwärzt, aber z. B. schlechte Scanqualität: dem Nutzer melden, dass er die Datei selbst ansehen
     sollte, bevor du damit arbeitest – und erst nach seinem OK lesen.
   - `✗` ließ sich nicht sicher schwärzen: Das Original liegt nur in `_originale/`. Dem Nutzer melden; die
     Datei existiert für dich nicht.
   - „Begriffs-Datenbank ist leer“: Dem Nutzer sagen, dass nur Muster und Namenserkennung aktiv waren, und
     anbieten, zuerst Begriffe einzutragen (data-black-App → Reiter „Begriffe“). Das Schwärzen ist trotzdem
     schon passiert.
   - Exit-Code 2 bedeutet: mindestens eine Datei ist fehlgeschlagen (siehe `✗`).
4. **Erst jetzt** mit den Dateien im Projektordner arbeiten (außerhalb von `_originale/`).
5. **Kommen später neue PDFs oder Bilder dazu** (vom Nutzer oder aus einem Download), vor dem Lesen den
   Befehl aus Schritt 2 erneut ausführen. Bereits geschwärzte Dateien werden dabei übersprungen.

## Für den Nutzer gut zu wissen

- Rückübersetzen deiner Antworten (Platzhalter → echte Werte): data-black-App, Reiter „Rückübersetzen“,
  oder im Terminal `data-black restore`.
- Originale zurückholen: die Dateien aus `_originale/` selbst zurückkopieren (das machst du nicht).
- Im Git-Projekt trägt der Befehl `_originale/` in die `.gitignore` ein.
