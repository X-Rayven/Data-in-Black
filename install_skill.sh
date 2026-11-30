#!/bin/zsh
# Richtet den Skill "schwaerzen" global für Claude Code ein (Symlink → bleibt mit dem Repo aktuell)
# und sperrt den Lesezugriff auf _originale/-Ordner per Berechtigungsregel.
set -e
cd "$(dirname "$0")"
TARGET="$HOME/.claude/skills/schwaerzen"
mkdir -p "$HOME/.claude/skills"
if [[ -e "$TARGET" && ! -L "$TARGET" ]]; then
  echo "$TARGET existiert bereits und ist kein Symlink – bitte prüfen." >&2
  exit 1
fi
ln -sfn "$PWD/skills/schwaerzen" "$TARGET"
echo "Skill eingerichtet: $TARGET → $PWD/skills/schwaerzen"

# Zusätzliche Sicherung: Claude Code darf _originale/ nicht lesen (unabhängig vom Skill).
.venv/bin/python - <<'PY'
import json
from pathlib import Path
path = Path.home() / ".claude" / "settings.json"
settings = json.loads(path.read_text()) if path.exists() else {}
deny = settings.setdefault("permissions", {}).setdefault("deny", [])
rule = "Read(//**/_originale/**)"  # "//" = absoluter Pfad → gilt in jedem Ordner
deny[:] = [r for r in deny if r != "Read(**/_originale/**)"]  # ältere, nur relativ wirkende Form
if rule not in deny:
    deny.append(rule)
    print(f"Lesesperre ergänzt in {path}: {rule}")
else:
    print("Lesesperre für _originale/ ist schon eingerichtet.")
path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
PY
