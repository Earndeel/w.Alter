#!/usr/bin/env bash
# Construit W.Alter.app pour Mac Intel (darwin-x64) depuis la VM : dist/W.Alter-darwin-x64.tar.gz.
# L'adresse du Portal et les raccourcis par défaut viennent de l'instance (@instance/config/interfaces/desktop-mac.json).
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"; cd "$here"
arch="${ARCH:-x64}"
inst="$(walter instance path)"
cfg="$inst/config/interfaces/desktop-mac.json"
[ -f "$cfg" ] || { echo "réglages absents : $cfg" >&2; exit 1; }
cp "$cfg" src/config.json
[ -d node_modules/@electron/packager ] || ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm install --no-audit --no-fund --loglevel=error
python3 -I scripts/icons.py "$here/assets"
rm -rf dist && mkdir -p dist
npx --no-install electron-packager . "W.Alter" --platform=darwin --arch="$arch" --out=dist --overwrite \
  --icon=assets/icon.icns --app-bundle-id=ai.walter.desktop --app-category-type=public.app-category.productivity \
  --app-version="$(node -p 'require("./package.json").version')" \
  --extend-info=scripts/Info.extra.plist \
  --ignore='^/(dist|scripts|node_modules|\.gitignore|README\.md)($|/)' --prune=true --quiet
tar -C "dist/W.Alter-darwin-$arch" -czf "dist/W.Alter-darwin-$arch.tar.gz" "W.Alter.app"
rm -rf "dist/W.Alter-darwin-$arch"          # le paquet suffit (place disque)
echo "dist/W.Alter-darwin-$arch.tar.gz"
