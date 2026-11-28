#!/bin/zsh
# Doppelklick im Finder: Fenster zum Pflegen der Begriffs-Datenbank öffnen
cd "$(dirname "$0")"

if [[ ! -x .venv/bin/data-black ]]; then
  echo "Noch nicht eingerichtet. Bitte einmalig im Terminal ausführen: ./setup.sh"
  read "?Enter zum Schließen …"
  exit 1
fi

.venv/bin/data-black gui
