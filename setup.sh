#!/bin/zsh
# Einmalige Einrichtung auf macOS: Tesseract (OCR, inkl. Deutsch) + Python-Umgebung + Mac-App.
# Kann jederzeit erneut ausgeführt werden (z. B. nach einem Update).
set -e
cd "$(dirname "$0")"

if ! command -v brew >/dev/null; then
  echo "Homebrew fehlt. Bitte zuerst installieren: https://brew.sh – dann ./setup.sh erneut starten."
  exit 1
fi
# Python mit aktuellem Tk (Fensterbibliothek): Ältere Tk-Versionen (z. B. 8.6.12 aus Miniconda)
# haben auf neuen macOS-Versionen Fokus-Fehler – Eingabefelder reagieren dann nur zögerlich.
PYTHON=/opt/homebrew/opt/python@3.13/bin/python3.13
brew list python-tk@3.13 >/dev/null 2>&1 || brew install python-tk@3.13

if ! command -v tesseract >/dev/null; then
  brew install tesseract
fi
if ! tesseract --list-langs 2>/dev/null | grep -qx deu; then
  brew install tesseract-lang
fi

if [[ -x .venv/bin/python ]] && ! .venv/bin/python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 13))'; then
  echo "Alte Python-Umgebung wird durch Python 3.13 ersetzt …"
  rm -rf .venv
fi
"$PYTHON" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -e '.[dev,ki]'
# Deutsches Sprachmodell für die Namenserkennung (~60 MB, einmalig)
.venv/bin/python -c 'import de_core_news_md' 2>/dev/null || .venv/bin/python -m spacy download de_core_news_md
mkdir -p inbox output originals
./make_app.sh

echo "Fertig. Programm starten: data-black.app im Finder doppelklicken."
