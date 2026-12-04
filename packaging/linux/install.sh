#!/bin/sh
# Install the Madhura Linux build for the current user (no root needed).
#
#   tar -xzf Madhura-<version>-linux-x64.tar.gz
#   ./Madhura/install.sh             # install or update
#   ./Madhura/install.sh --uninstall # remove the app (your data stays in ~/.local/share/madhura)
#
# The app goes to ~/.local/opt/Madhura, a `madhura` command to ~/.local/bin and a menu entry to
# ~/.local/share/applications. Launch at login is set from Madhura itself (Settings > System).
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA_HOME=${XDG_DATA_HOME:-"$HOME/.local/share"}
DEST="$HOME/.local/opt/Madhura"
BIN="$HOME/.local/bin"
DESKTOP="$DATA_HOME/applications/madhura.desktop"

if [ "${1:-}" = "--uninstall" ]; then
    rm -rf "$DEST"
    rm -f "$BIN/madhura" "$DESKTOP"
    echo "Madhura removed. Your data is still in $DATA_HOME/madhura."
    exit 0
fi

if [ ! -x "$HERE/Madhura" ]; then
    echo "install.sh must sit next to the Madhura executable (in the unpacked Madhura folder)." >&2
    exit 1
fi

if [ "$HERE" != "$DEST" ]; then
    mkdir -p "$(dirname "$DEST")"
    rm -rf "$DEST.new"
    cp -R "$HERE" "$DEST.new"
    rm -rf "$DEST"
    mv "$DEST.new" "$DEST"
fi

mkdir -p "$BIN" "$(dirname "$DESKTOP")"
ln -sf "$DEST/Madhura" "$BIN/madhura"

ICON="$DEST/_internal/madhura/assets/icon.png"
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Madhura
GenericName=Focus timer
Comment=Plan the hour. Stay with it.
Exec="$DEST/Madhura"
Icon=$ICON
Terminal=false
Categories=Utility;Office;
StartupWMClass=Madhura
EOF

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$(dirname "$DESKTOP")" >/dev/null 2>&1 || true
echo "Madhura installed to $DEST. Start it from your app menu or run: madhura"
case ":$PATH:" in
    *":$BIN:"*) ;;
    *) echo "Note: $BIN is not on your PATH; the menu entry works either way." ;;
esac
