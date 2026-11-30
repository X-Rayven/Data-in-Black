#!/bin/zsh
# Einmalige Einrichtung auf macOS: Tesseract (OCR, inkl. Deutsch) + Python-Umgebung + Mac-App.
# Kann jederzeit erneut ausgeführt werden (z. B. nach einem Update).
set -e
cd "$(dirname "$0")"

if ! command -v brew >/dev/null; then
  echo "Homebrew fehlt. Bitte zuerst installieren: https://brew.sh – dann ./setup.sh erneut starten."
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
  echo "Python 3.10 oder neuer wird benötigt (gefunden: $(python3 --version 2>&1))."
  echo "Installieren z. B. mit: brew install python"
  exit 1
fi

if ! command -v tesseract >/dev/null; then
  brew install tesseract
fi
if ! tesseract --list-langs 2>/dev/null | grep -qx deu; then
  brew install tesseract-lang
fi

python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -e '.[dev,ki]'
# Deutsches Sprachmodell für die Namenserkennung (~60 MB, einmalig)
.venv/bin/python -c 'import de_core_news_md' 2>/dev/null || .venv/bin/python -m spacy download de_core_news_md
mkdir -p inbox output originals
./make_app.sh

echo "Fertig. Programm starten: data-black.app im Finder doppelklicken."
