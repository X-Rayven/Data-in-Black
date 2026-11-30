#!/bin/zsh
# Startet "data-black ordner" aus dem Repo, in dem dieser Skill liegt (auch über einen Symlink).
# Standard: Begriffe aus der Datenbank mit Nummer ([NAME_1], rückübersetzbar), alle eingebauten
# Muster ohne Nummer ([NAME], [IBAN]).
SKILL_DIR="${0:A:h}"
REPO="${SKILL_DIR:h:h}"
if [[ ! -x "$REPO/.venv/bin/data-black" ]]; then
  echo "DiB (data-black) ist nicht eingerichtet – bitte im Repo ./setup.sh ausführen." >&2
  exit 1
fi
if [[ $# -lt 1 ]]; then
  echo "Aufruf: run.sh PROJEKTORDNER [Optionen]" >&2
  exit 1
fi
exec "$REPO/.venv/bin/data-black" ordner "$@"
