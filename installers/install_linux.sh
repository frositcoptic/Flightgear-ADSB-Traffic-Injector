#!/usr/bin/env bash
# One-command installer for Linux.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/flightgear-live-traffic"

echo "========================================================="
echo " FlightGear Live ADS-B Traffic - Linux installer"
echo "========================================================="
echo

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: Python 3 is required but was not found."
  echo "Install it, for example:"
  echo "  sudo apt install python3      # Debian / Ubuntu"
  echo "  sudo dnf install python3      # Fedora"
  echo "  sudo pacman -S python         # Arch"
  exit 1
fi

# 1) Install the in-sim addon into FlightGear's addons folder.
ADDON_DIR=""
for candidate in \
  "${FG_HOME:+$FG_HOME/Addons}" \
  "$HOME/.flightgear/Addons" \
  "${XDG_CONFIG_HOME:+$XDG_CONFIG_HOME/flightgear.org/Addons}" \
  "$HOME/.config/flightgear.org/Addons"; do
  if [ -n "$candidate" ] && [ -d "$candidate" ]; then
    ADDON_DIR="$candidate"
    break
  fi
done
if [ -z "$ADDON_DIR" ]; then
  ADDON_DIR="$HOME/.flightgear/Addons"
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

# 3) Create a one-click launcher (starts both FlightGear and the bridge).
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/flightgear-live-traffic" <<EOF
#!/usr/bin/env bash
set -euo pipefail
FG_BIN="\$(command -v fgfs || true)"
if [ -z "\$FG_BIN" ]; then
  echo "ERROR: FlightGear (fgfs) was not found on your PATH." >&2
  echo "Start FlightGear manually, or add its bin folder to PATH." >&2
  exit 1
fi
"$APP_DIR/run_bridge.sh" --no-log-file >> "$APP_DIR/bridge.log" 2>&1 &
BRIDGE_PID=\$!
trap 'kill "\$BRIDGE_PID" 2>/dev/null || true' EXIT
exec "\$FG_BIN" --multiplay=in,10,127.0.0.1,5000 --telnet=socket,bi,60,127.0.0.1,5503,tcp "\$@"
EOF
chmod +x "$BIN_DIR/flightgear-live-traffic"

DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
if mkdir -p "$DESKTOP_DIR" 2>/dev/null; then
  cat > "$DESKTOP_DIR/flightgear-live-traffic.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=FlightGear (Live ADS-B Traffic)
Comment=Start FlightGear with real-world ADS-B air traffic
Exec=$BIN_DIR/flightgear-live-traffic
Terminal=false
Categories=Game;Simulation;
EOF
  chmod +x "$DESKTOP_DIR/flightgear-live-traffic.desktop"
fi
echo "[3/3] Launcher created:"
echo "      $BIN_DIR/flightgear-live-traffic"
echo

echo "DONE. How to fly with live traffic:"
echo "  1. Run:  $BIN_DIR/flightgear-live-traffic"
echo "     (or open 'FlightGear (Live ADS-B Traffic)' in your app menu)"
echo "     Tip: if the command isn't found, run its full path above, or add"
echo "          \$HOME/.local/bin to your PATH."
echo "  2. Wait for your aircraft to load, then in FlightGear open:"
echo "     Live Traffic -> ADS-B Traffic Status"
echo
echo "Config (radius / max aircraft): $APP_DIR/config.json"
echo "Log file:                       $APP_DIR/bridge.log"
echo "To change settings, edit config.json and run the launcher again."
