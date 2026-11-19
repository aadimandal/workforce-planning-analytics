#!/bin/bash
# Build "Sogility Staffing Planner.app" and a .dmg for this Mac's CPU
# (arm64 on Apple Silicon, x86_64 on Intel).
#
#   bash desktop/build_macos.sh
#
# Output: dist/desktop/Sogility-Staffing-Planner-<VERSION>-macOS-<arch>.dmg
#
# Optional signing + notarization (removes the Gatekeeper warning):
#   export CODESIGN_IDENTITY="Developer ID Application: Your Org (TEAMID)"
#   export NOTARY_PROFILE="sogility-notary"   # once: xcrun notarytool store-credentials
set -euo pipefail
DESKTOP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$DESKTOP_DIR/.." && pwd)"
cd -- "$ROOT"

PY="${PYTHON:-python3.12}"
VENV="$ROOT/.venv"
APP_NAME="Sogility Staffing Planner"
VERSION="$(tr -d '[:space:]' < VERSION)"
ARCH="$(uname -m)"

if [[ ! -x "$VENV/bin/python" ]]; then
  echo "==> Creating $VENV with $PY"
  "$PY" -m venv "$VENV"
fi
echo "==> Installing dependencies"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet -r requirements.txt -r desktop/requirements-desktop.txt

echo "==> Building $APP_NAME $VERSION ($ARCH)"
"$VENV/bin/python" desktop/make_icons.py
export PYTHONDONTWRITEBYTECODE=1
"$VENV/bin/python" -m PyInstaller --noconfirm --clean --log-level WARN \
  --distpath "$ROOT/dist/desktop" --workpath "$ROOT/build/desktop" desktop/sogility_desktop.spec

APP="$ROOT/dist/desktop/$APP_NAME.app"
if [[ -n "${CODESIGN_IDENTITY:-}" ]]; then
  echo "==> Signing with $CODESIGN_IDENTITY"
  codesign --force --deep --timestamp --options runtime \
    --entitlements "$DESKTOP_DIR/macos_entitlements.plist" --sign "$CODESIGN_IDENTITY" "$APP"
else
  # Ad-hoc signature so the bundle runs on Apple Silicon.
  codesign --force --deep --sign - "$APP"
fi

echo "==> Creating DMG"
DMG="$ROOT/dist/desktop/Sogility-Staffing-Planner-$VERSION-macOS-$ARCH.dmg"
STAGE="$ROOT/build/desktop/dmg"
rm -rf "$STAGE" "$DMG" && mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "$APP_NAME" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null

if [[ -n "${CODESIGN_IDENTITY:-}" && -n "${NOTARY_PROFILE:-}" ]]; then
  echo "==> Notarizing"
  codesign --sign "$CODESIGN_IDENTITY" --timestamp "$DMG"
  xcrun notarytool submit "$DMG" --keychain-profile "$NOTARY_PROFILE" --wait
  xcrun stapler staple "$DMG"
fi

echo
echo "App: $APP"
echo "DMG: $DMG"
