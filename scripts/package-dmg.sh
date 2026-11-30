#!/bin/bash
# Reproducible app + DMG packaging. Requires only the build machine to have
# swiftc; the produced app carries its own relocatable Python runtime, so
# consumers need neither Xcode, CLT, nor system Python.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"

APP_NAME="OpenBotAvatar"
VERSION="1.0.0"
BUNDLE_ID="dev.openbotavatar.desktop"
OUT="$ROOT/build/out"
APP="$OUT/$APP_NAME.app"
DMG_ROOT="$ROOT/build/dmg-root"
PBS_TARBALL="$ROOT/vendor/downloads/cpython-3.12.12+20251031-aarch64-apple-darwin-install_only_stripped.tar.gz"
PBS_SHA256="2539a9105e47237aa8caabeed20587778f4acf9c6c4b3fe77f9bc2fd320720d2"

echo "== 1/6 frontend bundle =="
node scripts/build-frontend.mjs

echo "== 2/6 verify + stage bundled runtime =="
echo "$PBS_SHA256  $PBS_TARBALL" | shasum -a 256 -c -
STAGE="$ROOT/build/runtime-stage"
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
       "$STAGE/python/lib/itcl4.2.4" "$STAGE/python/lib/pkgconfig" 2>/dev/null || true
rm -f "$STAGE/python/lib/python3.12/lib-dynload/_tkinter.cpython-312-darwin.so" 2>/dev/null || true
rm -f "$STAGE/python/bin/pip3" "$STAGE/python/bin/pip3.12" "$STAGE/python/bin/idle3" "$STAGE/python/bin/idle3.12" \
      "$STAGE/python/bin/2to3" "$STAGE/python/bin/2to3-3.12" "$STAGE/python/bin/python3-config" "$STAGE/python/bin/python3.12-config" 2>/dev/null || true
find "$STAGE/python" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

echo "== 3/6 assemble app bundle =="
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -target arm64-apple-macos13.0 -O "$ROOT/app/Companion.swift" -o "$APP/Contents/MacOS/$APP_NAME"
cp -R "$STAGE/python" "$APP/Contents/Resources/runtime"
mkdir -p "$APP/Contents/Resources/hookcore" "$APP/Contents/Resources/bridge" "$APP/Contents/Resources/web" "$APP/Contents/Resources/licenses"
cp "$ROOT/app/hookcore/"*.py "$APP/Contents/Resources/hookcore/"
cp "$ROOT/app/bridge/"*.py "$APP/Contents/Resources/bridge/"
cp "$ROOT/app/web/"* "$APP/Contents/Resources/web/"
cp "$ROOT/licenses/"* "$APP/Contents/Resources/licenses/"
cp "$ROOT/upstream/packages/core/LICENSE" "$APP/Contents/Resources/licenses/UPSTREAM-CORE-MIT-LICENSE" 2>/dev/null || true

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
rm -rf "$DMG_ROOT"
mkdir -p "$DMG_ROOT"
cp -R "$APP" "$DMG_ROOT/"
ln -s /Applications "$DMG_ROOT/Applications"
cat > "$DMG_ROOT/安装说明.txt" <<'NOTE'
桌宠小聚落（Open Bot Avatar Desktop）· 私有测试包

1. 把 OpenBotAvatar.app 拖到 Applications（或任意文件夹，路径含空格也可以）。
2. 首次打开：右键 → 打开（本包为 ad-hoc 签名、未公证，Gatekeeper 会提示）。
3. 桌面出现四只桌宠后，鼠标悬停出现控制条：「⚡ 接入」面板可逐个连接/断开
   WorkBuddy、Claude Code、Codex、Antigravity 的监听 Hook。
   - Hook 只观察生命周期并上报脱敏状态；不会替你批准任何命令。
   - 写入前自动备份原配置（*.bak-avatar-日期），只增改自己的条目。
   - Codex 首次连接后需在其 CLI 里用 /hooks 完成官方审核。
4. 「全部卸载」移除本应用全部 Hook 与稳定入口，第三方 Hook 原样保留。
5. 退出：控制条 × 。退出时自动清理端口占用与子进程。

许可：上游渲染器 MIT（Dominik Scholz）；捆绑 CPython 运行时 PSF 许可。
许可全文见 App 内 Contents/Resources/licenses/。
NOTE
DMG="$OUT/$APP_NAME-$VERSION-arm64-private.dmg"
rm -f "$DMG"
hdiutil create -volname "$APP_NAME" -srcfolder "$DMG_ROOT" -ov -format UDZO "$DMG" >/dev/null
hdiutil verify "$DMG" >/dev/null

echo "== 6/6 done =="
shasum -a 256 "$DMG"
echo "$DMG"