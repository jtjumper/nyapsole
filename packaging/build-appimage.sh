#!/bin/bash
# Build dist/Nyapsole-x86_64.AppImage from the current tree.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"

if ! command -v pyinstaller >/dev/null 2>&1; then
  echo "pyinstaller is not on PATH. pip install pyinstaller" >&2
  exit 1
fi
if ! command -v file >/dev/null 2>&1; then
  echo "The 'file' command is required to build an AppImage (apt install file)." >&2
  exit 1
fi

rm -rf build/pyi-dist build/pyi-work build/AppDir
mkdir -p build dist

pyinstaller --noconfirm --clean --windowed --name nyapsole \
  --distpath "$ROOT/build/pyi-dist" \
  --workpath "$ROOT/build/pyi-work" \
  --add-data "nyapsole/assets:nyapsole/assets" \
  --add-data "nyapsole/shell:nyapsole/shell" \
  --collect-all llama_cpp \
  --exclude-module PySide6.QtQml \
  --exclude-module PySide6.QtQuick \
  --exclude-module PySide6.QtQuickWidgets \
  --exclude-module PySide6.QtMultimedia \
  --exclude-module PySide6.QtMultimediaWidgets \
  --exclude-module PySide6.QtPdf \
  --exclude-module PySide6.QtPdfWidgets \
  --exclude-module PySide6.QtWebEngineCore \
  --exclude-module PySide6.QtWebEngineWidgets \
  --exclude-module PySide6.QtWebEngineQuick \
  --exclude-module PySide6.Qt3DCore \
  --exclude-module PySide6.Qt3DRender \
  --exclude-module PySide6.QtCharts \
  --exclude-module PySide6.QtDataVisualization \
  --exclude-module PySide6.QtBluetooth \
  --exclude-module PySide6.QtRemoteObjects \
  --exclude-module PySide6.QtPositioning \
  --exclude-module PySide6.QtSensors \
  --exclude-module PySide6.QtSerialPort \
  --exclude-module PySide6.QtSql \
  --exclude-module PySide6.QtTest \
  --exclude-module PySide6.QtXml \
  --exclude-module PySide6.QtWebChannel \
  --exclude-module PySide6.QtWebSockets \
  --exclude-module PySide6.QtHttpServer \
  --exclude-module PySide6.QtGraphs \
  run.py

APPDIR="$ROOT/build/AppDir"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/lib"
cp -a "$ROOT/build/pyi-dist/nyapsole" "$APPDIR/usr/bin/nyapsole"
cp "$ROOT/packaging/nyapsole.desktop" "$APPDIR/nyapsole.desktop"
cp "$ROOT/nyapsole/assets/icon.png" "$APPDIR/nyapsole.png"
cp "$ROOT/nyapsole/assets/icon.png" "$APPDIR/.DirIcon"

copy_lib() {
  local name="$1"
  local found=""
  found="$(ldconfig -p 2>/dev/null | awk -v n="$name" '$1==n {print $NF; exit}')"
  if [ -z "$found" ] && [ -e "/opt/nyalibs/$name" ]; then
    found="/opt/nyalibs/$name"
  fi
  if [ -z "$found" ]; then
    echo "warning: $name not found; the AppImage expects it on the desktop" >&2
    return 0
  fi
  local real
  real="$(readlink -f "$found")"
  cp -a "$real" "$APPDIR/usr/lib/$(basename "$real")"
  ln -sfn "$(basename "$real")" "$APPDIR/usr/lib/$name"
  # Also drop the soname next to the Qt xcb plugin, which does not always
  # honor AppRun's library path on older loaders.
  local plugindir
  plugindir="$(find "$APPDIR/usr/bin/nyapsole" -type d -name platforms | head -n 1 || true)"
  if [ -n "$plugindir" ]; then
    cp -a "$real" "$plugindir/$(basename "$real")"
    ln -sfn "$(basename "$real")" "$plugindir/$name"
  fi
}

for lib in \
  libEGL.so.1 \
  libGLESv2.so.2 \
  libGLdispatch.so.0 \
  libxcb-cursor.so.0 \
  libxcb-icccm.so.4 \
  libxcb-image.so.0 \
  libxcb-keysyms.so.1 \
  libxcb-render-util.so.0 \
  libxcb-shape.so.0 \
  libxcb-xkb.so.1 \
  libxcb-util.so.1 \
  libxkbcommon-x11.so.0 \
  libX11-xcb.so.1
do
  copy_lib "$lib"
done

cat > "$APPDIR/AppRun" << 'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
# Remember the desktop library path. PyInstaller prepends the bundle, and
# that libreadline breaks /bin/bash (missing rl_full_quoting_desired).
if [ -z "${NYAPSOLE_ORIG_LD_LIBRARY_PATH+x}" ]; then
  export NYAPSOLE_ORIG_LD_LIBRARY_PATH="${LD_LIBRARY_PATH-}"
fi
export LD_LIBRARY_PATH="${HERE}/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "${HERE}/usr/bin/nyapsole/nyapsole" "$@"
EOF
chmod +x "$APPDIR/AppRun"

TOOLDIR="$ROOT/build/appimage-tool"
mkdir -p "$TOOLDIR"
if [ ! -x "$TOOLDIR/squashfs-root/AppRun" ]; then
  curl -fsSL -o "$TOOLDIR/appimagetool.AppImage" \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
  chmod +x "$TOOLDIR/appimagetool.AppImage"
  (cd "$TOOLDIR" && ./appimagetool.AppImage --appimage-extract)
fi

OUT="$ROOT/dist/Nyapsole-x86_64.AppImage"
rm -f "$OUT"
ARCH=x86_64 "$TOOLDIR/squashfs-root/AppRun" "$APPDIR" "$OUT"
chmod +x "$OUT"
echo "wrote $OUT"
ls -lh "$OUT"
