#!/bin/sh
# Richtet Visual Death Net für den eigenen Benutzer ein (ohne Root): Startbefehl `vdnet`, Menüeintrag, Symbol.
set -eu
ORT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/256x256/apps"
cat > "$HOME/.local/bin/vdnet" <<EOF
#!/bin/sh
cd "$ORT" && exec python3 -m vdnet "\$@"
EOF
chmod +x "$HOME/.local/bin/vdnet"
cp "$ORT/vdnet/icon.png" "$HOME/.local/share/icons/hicolor/256x256/apps/visual-death-net.png"
mkdir -p "$HOME/.local/share/icons/hicolor/scalable/apps"
cp "$ORT/vdnet/icon.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/visual-death-net.svg"
cat > "$HOME/.local/share/applications/visual-death-net.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Visual Death Net
GenericName=Webbrowser
Comment=Browser auf Chromium-Basis mit Erweiterungen aus dem Chrome Web Store
Exec=$HOME/.local/bin/vdnet %U
Icon=$HOME/.local/share/icons/hicolor/256x256/apps/visual-death-net.png
Terminal=false
Categories=Network;WebBrowser;
MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;
StartupWMClass=visual-death-net
StartupNotify=true
Actions=uebernehmen;abgleich;einrichten;

[Desktop Action uebernehmen]
Name=Aus anderem Browser übernehmen
Exec=$HOME/.local/bin/vdnet --uebernehmen

[Desktop Action abgleich]
Name=Jetzt abgleichen
Exec=$HOME/.local/bin/vdnet --abgleich

[Desktop Action einrichten]
Name=Abgleich einrichten
Exec=$HOME/.local/bin/vdnet --abgleich-einrichten
EOF
kbuildsycoca6 >/dev/null 2>&1 || true
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
echo "Fertig: vdnet starten oder im Menü „Visual Death Net“ wählen."
python3 -m vdnet --info 2>/dev/null || true
