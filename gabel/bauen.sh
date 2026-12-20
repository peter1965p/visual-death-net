#!/bin/sh
# Wendet den Umbau an und baut Visual Death Net. Aufruf: bauen.sh [src-Verzeichnis]
# Läuft mit niedriger Priorität und höchstens 4 Aufträgen (bei 6 lief der RAM voll), damit der Rechner nebenbei benutzbar bleibt.
set -eu
GABEL="$(cd "$(dirname "$0")" && pwd)"
SRC="${1:-$HOME/Dev/vdnet-chromium/src}"
export PATH="$(dirname "$SRC")/depot_tools:$PATH" DEPOT_TOOLS_UPDATE=0 SISO_LIMITS="${SISO_LIMITS:-local=4}"
cd "$SRC"
python3 "$GABEL/anwenden.py" .
mkdir -p out/vdn
cmp -s "$GABEL/args.gn" out/vdn/args.gn || cp "$GABEL/args.gn" out/vdn/args.gn
gn gen out/vdn
# Wird der Speicher knapp, soll es den Build treffen und nicht den Schreibtisch.
echo 500 > /proc/self/oom_score_adj 2>/dev/null || true
nice -n 19 ionice -c 2 -n 7 autoninja -C out/vdn chrome
echo "GEBAUT $(date)"
