#!/usr/bin/env bash
# One-command installer for macOS. Double-click this file in Finder.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/flightgear-live-traffic"

echo "========================================================="
echo " FlightGear Live ADS-B Traffic - macOS installer"
echo "========================================================="
echo

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: Python 3 is required but was not found."
  echo "Install it from https://www.python.org/downloads/ (or: brew install python3),"
  echo "then double-click this installer again."
  echo
  read -r -p "Press Enter to close..." || true
  exit 1
fi

# 1) Install the in-sim addon into FlightGear's addons folder.
ADDON_DIR=""
for candidate in \
  "${FG_HOME:+$FG_HOME/Addons}" \
  "$HOME/Library/Application Support/flightgear.org/Addons" \
  "$HOME/.flightgear/Addons"; do
  if [ -n "$candidate" ] && [ -d "$candidate" ]; then
    ADDON_DIR="$candidate"
    break
  fi
done
if [ -z "$ADDON_DIR" ]; then
  ADDON_DIR="$HOME/Library/Application Support/flightgear.org/Addons"
fi
mkdir -p "$ADDON_DIR/flightgear-live-traffic"
cp -R "$HERE/addon/." "$ADDON_DIR/flightgear-live-traffic/"
echo "[1/3] In-sim addon installed to:"
echo "      $ADDON_DIR/flightgear-live-traffic"

# 2) Install the bridge and config in a visible folder.
mkdir -p "$APP_DIR/bridge"
cp -R "$HERE/bridge/." "$APP_DIR/bridge/"
for f in config.json models.json run_bridge.sh README.md LICENSE; do
  if [ -f "$HERE/$f" ]; then
    cp "$HERE/$f" "$APP_DIR/"
  fi
done
chmod +x "$APP_DIR/run_bridge.sh"
echo "[2/3] Bridge installed to:"
echo "      $APP_DIR"

# 3) Create a double-clickable launcher.
LAUNCHER_NAME="Start FlightGear Live Traffic.command"
mkdir -p "$HOME/Applications"
cat > "$APP_DIR/$LAUNCHER_NAME" <<EOF
#!/usr/bin/env bash
set -euo pipefail
FG_BIN="\$(command -v fgfs || true)"
if [ -z "\$FG_BIN" ] && [ -x "/Applications/FlightGear.app/Contents/MacOS/fgfs" ]; then
  FG_BIN="/Applications/FlightGear.app/Contents/MacOS/fgfs"
fi
if [ -z "\$FG_BIN" ]; then
  echo "ERROR: FlightGear was not found. Install FlightGear in /Applications first." >&2
  read -r -p "Press Enter to close..." || true
  exit 1
fi
"$APP_DIR/run_bridge.sh" --no-log-file >> "$APP_DIR/bridge.log" 2>&1 &
BRIDGE_PID=\$!
trap 'kill "\$BRIDGE_PID" 2>/dev/null || true' EXIT
exec "\$FG_BIN" --multiplay=in,10,127.0.0.1,5000 --telnet=socket,bi,60,127.0.0.1,5503,tcp "\$@"
EOF
chmod +x "$APP_DIR/$LAUNCHER_NAME"
cp "$APP_DIR/$LAUNCHER_NAME" "$HOME/Applications/$LAUNCHER_NAME"
chmod +x "$HOME/Applications/$LAUNCHER_NAME"
echo "[3/3] Launcher created:"
echo "      $HOME/Applications/$LAUNCHER_NAME"
echo

echo "DONE. How to fly with live traffic:"
echo "  1. Double-click: $HOME/Applications/$LAUNCHER_NAME"
echo "     (macOS may ask to allow it: right-click -> Open, once)"
echo "  2. Wait for your aircraft to load, then in FlightGear open:"
echo "     Live Traffic -> ADS-B Traffic Status"
echo
echo "Config (radius / max aircraft): $APP_DIR/config.json"
echo "Log file:                       $APP_DIR/bridge.log"
echo "To stop: quit FlightGear (the bridge stops with it)."
echo
read -r -p "Press Enter to close..." || true
