#!/bin/zsh
# Einmalige Einrichtung auf macOS: Tesseract (OCR, inkl. Deutsch) + Python-Umgebung.
set -e
cd "$(dirname "$0")"

if ! command -v tesseract >/dev/null; then
  brew install tesseract
fi
if ! tesseract --list-langs 2>/dev/null | grep -qx deu; then
  brew install tesseract-lang
fi

python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -e '.[dev]'
mkdir -p inbox output originals
./make_app.sh

echo "Fertig. Programm starten: data-black.app im Finder doppelklicken."
