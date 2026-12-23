#!/usr/bin/env bash
# Installe (ou met à jour) W.Alter.app sur le Mac par SSH (alias « mac ») : /Applications, signature locale (ad hoc),
# puis relance. Les réglages et la connexion de l'app (~/Library/Application Support/W.Alter) sont conservés.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
arch="${ARCH:-x64}"; tgz="$here/dist/W.Alter-darwin-$arch.tar.gz"
[ -f "$tgz" ] || { echo "construire d'abord : scripts/build.sh" >&2; exit 1; }
host="${MAC_HOST:-mac}"
ssh -o BatchMode=yes -o ConnectTimeout=10 "$host" 'set -e
  osascript -e "tell application id \"ai.walter.desktop\" to quit" >/dev/null 2>&1 || true
  for i in 1 2 3 4 5 6 7 8 9 10; do pgrep -f "/Applications/W.Alter.app/" >/dev/null || break; sleep 0.5; done
  pkill -f "/Applications/W.Alter.app/" 2>/dev/null || true
  tmp=$(mktemp -d); tar -xzf - -C "$tmp"
  rm -rf "/Applications/W.Alter.app"; mv "$tmp/W.Alter.app" /Applications/; rmdir "$tmp"
  xattr -cr "/Applications/W.Alter.app"
  codesign --force --deep --sign - "/Applications/W.Alter.app" 2>&1 | grep -v "replacing existing signature" || true
  codesign --verify --deep "/Applications/W.Alter.app" && echo "signature ok"
  open "/Applications/W.Alter.app"' < "$tgz"
