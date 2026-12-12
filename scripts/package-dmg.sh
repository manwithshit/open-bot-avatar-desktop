#!/bin/bash
# Reproducible app + DMG packaging. Requires only the build machine to have
# swiftc; the produced app carries its own relocatable Python runtime, so
# consumers need neither Xcode, CLT, nor system Python.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"

APP_NAME="OpenBotAvatar"
VERSION="1.0.5"
BUNDLE_ID="dev.openbotavatar.desktop"
OUT="$ROOT/build/out"
STAGE="$ROOT/build/runtime-stage"
LABEL="$VERSION"
if [[ "$#" == 2 && "$1" == "--candidate" && "$2" =~ ^rc-[A-Za-z0-9._-]+$ ]]; then
  OUT="$ROOT/build/candidates/$2"
  mkdir -p "$ROOT/build/candidates"
  mkdir "$OUT"  # Refuse to overwrite a previous candidate.
  STAGE="$OUT/runtime-stage"
  LABEL="$VERSION-rc.1"
  trap 'rm -rf "$OUT/OpenBotAvatar.app" "$STAGE"' EXIT
elif [[ "$#" != 0 ]]; then
  echo "Usage: bash scripts/package-dmg.sh [--candidate rc-<unique-id>]" >&2
  exit 2
fi
APP="$OUT/$APP_NAME.app"
mkdir -p "$ROOT/build"
touch "$ROOT/build/.metadata_never_index"

PBS_TARBALL="$ROOT/vendor/downloads/cpython-3.12.12+20251031-aarch64-apple-darwin-install_only_stripped.tar.gz"
PBS_SHA256="2539a9105e47237aa8caabeed20587778f4acf9c6c4b3fe77f9bc2fd320720d2"

echo "== 1/6 frontend bundle =="
node scripts/build-frontend.mjs

echo "== 2/6 verify + stage bundled runtime =="
echo "$PBS_SHA256  $PBS_TARBALL" | shasum -a 256 -c -
rm -rf "$STAGE"
mkdir -p "$STAGE"
tar xzf "$PBS_TARBALL" -C "$STAGE"
# Trim developer-only pieces; keep all license texts.
rm -rf "$STAGE/python/include" "$STAGE/python/share" \
       "$STAGE/python/lib/python3.12/test" \
       "$STAGE/python/lib/python3.12/idlelib" \
       "$STAGE/python/lib/python3.12/tkinter" \
       "$STAGE/python/lib/python3.12/turtledemo" \
       "$STAGE/python/lib/python3.12/ensurepip" \
       "$STAGE/python/lib/python3.12/site-packages" \
       "$STAGE/python/lib/python3.12/config-3.12-darwin" \
       "$STAGE/python/lib/libtcl8.6.dylib" "$STAGE/python/lib/libtk8.6.dylib" \
       "$STAGE/python/lib/tcl8" "$STAGE/python/lib/tcl8.6" "$STAGE/python/lib/tk8.6" \
       "$STAGE/python/lib/itcl4.2.4" "$STAGE/python/lib/thread2.8.9" "$STAGE/python/lib/pkgconfig" 2>/dev/null || true
rm -f "$STAGE/python/lib/python3.12/lib-dynload/_tkinter.cpython-312-darwin.so" 2>/dev/null || true
rm -f "$STAGE/python/bin/pip3" "$STAGE/python/bin/pip3.12" "$STAGE/python/bin/idle3" "$STAGE/python/bin/idle3.12" \
      "$STAGE/python/bin/2to3" "$STAGE/python/bin/2to3-3.12" "$STAGE/python/bin/python3-config" "$STAGE/python/bin/python3.12-config" 2>/dev/null || true
find "$STAGE/python" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

echo "== 3/6 assemble app bundle =="
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -target arm64-apple-macos13.0 -O -warnings-as-errors "$ROOT/app/Companion.swift" -o "$APP/Contents/MacOS/$APP_NAME"
cp -R "$STAGE/python" "$APP/Contents/Resources/runtime"
mkdir -p "$APP/Contents/Resources/hookcore" "$APP/Contents/Resources/bridge" "$APP/Contents/Resources/web" "$APP/Contents/Resources/licenses"
cp "$ROOT/app/hookcore/"*.py "$APP/Contents/Resources/hookcore/"
cp "$ROOT/app/bridge/"*.py "$APP/Contents/Resources/bridge/"
cp "$ROOT/app/web/"* "$APP/Contents/Resources/web/"
cp "$ROOT/licenses/"* "$APP/Contents/Resources/licenses/"
cp "$ROOT/LICENSE" "$APP/Contents/Resources/licenses/LICENSE"
cp "$ROOT/upstream/packages/core/LICENSE" "$APP/Contents/Resources/licenses/UPSTREAM-CORE-MIT-LICENSE"

ART="$STAGE/installer"
ICONSET="$ART/AppIcon.iconset"
mkdir -p "$ICONSET"
for points in 16 32 128 256 512; do
  for scale in 1 2; do
    pixels=$((points * scale))
    suffix=""
    if [[ "$scale" = 2 ]]; then suffix="@2x"; fi
    sips -z "$pixels" "$pixels" "$ROOT/assets/installer/AppIcon.png" \
      --out "$ICONSET/icon_${points}x${points}${suffix}.png" >/dev/null
  done
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>$APP_NAME</string>
  <key>CFBundleDisplayName</key><string>桌宠小聚落</string>
  <key>CFBundleIdentifier</key><string>$BUNDLE_ID</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleExecutable</key><string>$APP_NAME</string>
  <key>CFBundleIconFile</key><string>AppIcon.icns</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSSupportsAutomaticGraphicsSwitching</key><true/>
</dict>
</plist>
PLIST

echo "== 4/6 ad-hoc codesign (inside-out) =="
# Sign nested Mach-O files first, then the bundle. Ad-hoc only: NOT notarized.
find "$APP/Contents/Resources/runtime" \( -name '*.dylib' -o -name '*.so' \) -print0 |
  while IFS= read -r -d '' f; do codesign --force --sign - "$f"; done
codesign --force --sign - "$APP/Contents/Resources/runtime/bin/python3.12"
codesign --force --sign - "$APP/Contents/MacOS/$APP_NAME"
codesign --force --sign - "$APP"
codesign --verify --deep --strict "$APP"

echo "== 5/6 DMG =="
swift "$ROOT/scripts/installer-background.swift" "$ART/background.tiff"
DMG="$OUT/$APP_NAME-$LABEL-arm64.dmg"
rm -f "$DMG"
uvx --python 3.12 --from dmgbuild==1.6.7 dmgbuild -s "$ROOT/scripts/dmg-settings.py" \
  -D "app=$APP" -D "assets=$ART" "桌宠小聚落 · 安装" "$DMG"
hdiutil verify "$DMG" >/dev/null

echo "== 6/6 done =="
shasum -a 256 "$DMG"
echo "$DMG"
