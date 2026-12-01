#!/bin/zsh
# Baut DiB.app (Data in Black) im Projektordner – Start per Doppelklick ohne Terminal-Fenster.
# Die App startet das Programm aus diesem Ordner; wird der Ordner verschoben, einfach neu bauen.
set -e
cd "$(dirname "$0")"
APP="DiB.app"
rm -rf "data-black.app"  # früherer App-Name

if [[ ! -x .venv/bin/python ]]; then
  echo "Bitte zuerst ./setup.sh ausführen."
  exit 1
fi

VERSION=$(.venv/bin/python -c "import data_black; print(data_black.__version__)")
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>DiB</string>
  <key>CFBundleDisplayName</key><string>DiB – Data in Black</string>
  <key>CFBundleIdentifier</key><string>local.data-black</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>data-black</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <!-- PDFs, Bilder und Textdateien (CSV) aufs App-Symbol ziehen → werden in die Inbox kopiert.
       Rang "Alternate": DiB wird dadurch nicht zum Standardprogramm für diese Dateien. -->
  <key>CFBundleDocumentTypes</key>
  <array>
    <dict>
      <key>CFBundleTypeName</key><string>PDF, Bild oder Text</string>
      <key>CFBundleTypeRole</key><string>Viewer</string>
      <key>LSHandlerRank</key><string>Alternate</string>
      <key>LSItemContentTypes</key>
      <array>
        <string>com.adobe.pdf</string>
        <string>public.image</string>
        <string>public.plain-text</string>
        <string>public.comma-separated-values-text</string>
        <string>public.tab-separated-values-text</string>
        <string>net.daringfireball.markdown</string>
      </array>
    </dict>
  </array>
</dict>
</plist>
EOF

cat > "$APP/Contents/MacOS/data-black" <<'EOF'
#!/bin/zsh
# Projektordner = Ordner, in dem die App liegt. Ohne Ordner-Angabe merkt sich das
# Programm den zuletzt gewählten Ablageordner (beim ersten Start: der Projektordner).
DIR="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$DIR"
mkdir -p "$HOME/.data_black"
exec "$DIR/.venv/bin/python" -m data_black.cli gui 2>>"$HOME/.data_black/app.log"
EOF
chmod +x "$APP/Contents/MacOS/data-black"

.venv/bin/python -m data_black.icon "$APP/Contents/Resources/AppIcon.icns"
touch "$APP"  # Finder zeigt das neue Symbol sofort

echo "Fertig: $PWD/$APP – per Doppelklick starten oder ins Dock ziehen."
