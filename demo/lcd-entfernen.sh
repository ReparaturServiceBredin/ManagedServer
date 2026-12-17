#!/usr/bin/env bash
# Entfernt die Demo-Website wieder vollständig (als root ausführen). Die Buchhaltung bleibt unverändert.
set -uo pipefail
C=/etc/caddy/Caddyfile
DATEI=/etc/caddy/lcd-demo.caddy
[ "$(id -u)" = 0 ] || { echo "Bitte als root ausführen."; exit 1; }
if [ -f "$C" ]; then
  cp -p "$C" "$C.vor-lcd-entfernen"
  sed -i '\#^import /etc/caddy/lcd-demo.caddy$#d' "$C"
fi
rm -f "$DATEI" "$C.vor-lcd-demo"
if caddy validate --config "$C" --adapter caddyfile >/dev/null 2>&1; then
  systemctl reload caddy
  rm -f "$C.vor-lcd-entfernen"
else
  echo "Caddy meldet einen Fehler – vorherigen Zustand wiederhergestellt."; cp -p "$C.vor-lcd-entfernen" "$C"; exit 1
fi
rm -rf /var/www/lcd-demo
rm -f /root/lcd-einrichten.sh /root/lcd-entfernen.sh
echo "Demo-Website entfernt. Die Buchhaltung läuft unverändert weiter."
