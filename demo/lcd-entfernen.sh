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
# Caddy hatte das Einrichten selbst installiert? Dann wieder entfernen.
if [ -f /etc/caddy/.von-lcd-demo ]; then
  if grep -qx ufw /etc/caddy/.von-lcd-demo; then ufw delete allow 80/tcp >/dev/null; ufw delete allow 443/tcp >/dev/null; fi
  systemctl stop caddy 2>/dev/null
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 purge -y -qq caddy >/dev/null
  rm -rf /etc/caddy /var/lib/caddy
  echo "Webserver Caddy wieder deinstalliert."
fi
rm -f /root/lcd-einrichten.sh /root/lcd-entfernen.sh
echo "Demo-Website entfernt. Die Buchhaltung läuft unverändert weiter."
