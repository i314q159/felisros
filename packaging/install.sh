#!/bin/sh
set -e
BASE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PREFIX="${HOME}/.local"
APP_DIR="${PREFIX}/share/felisros/app"
ICON_THEME="${PREFIX}/share/icons/hicolor"
ICON_DIR="${ICON_THEME}/scalable/apps"
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR" "${PREFIX}/bin" "${PREFIX}/share/applications" "$ICON_DIR"
cp -R "$BASE/app/." "$APP_DIR/"
cp "$BASE/bin/felisros" "${PREFIX}/bin/felisros"
chmod 755 "${PREFIX}/bin/felisros"
cp "$APP_DIR/web/felis.svg" "$ICON_DIR/felisros.svg"
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$ICON_THEME" >/dev/null 2>&1 || true
fi
sed "s|@PREFIX@|${PREFIX}|g" "$BASE/felisros.desktop" > "${PREFIX}/share/applications/felisros.desktop"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${PREFIX}/share/applications" >/dev/null 2>&1 || true
fi
echo "felisros 已安装到 ${PREFIX}"
case ":${PATH}:" in
  *":${PREFIX}/bin:"*) ;;
  *) echo "请把 ${PREFIX}/bin 加入 PATH: export PATH=\"${PREFIX}/bin:\$PATH\"" ;;
esac
