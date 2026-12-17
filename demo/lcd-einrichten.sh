#!/usr/bin/env bash
# Stellt die Demo-Website „Lier Car Detail“ vorübergehend auf diesem Server bereit (als root ausführen).
# Nutzt den vorhandenen Webserver Caddy der Buchhaltung: eigene Datei /etc/caddy/lcd-demo.caddy, eingebunden mit
# einer einzigen import-Zeile. Caddy prüft die Einstellung vorher – lehnt er sie ab, wird alles zurückgenommen.
# Entfernen: demo/lcd-entfernen.sh
set -euo pipefail
STAND="${STAND:?STAND (Commit) fehlt}"
REPO="ReparaturServiceBredin/ManagedServer"
ZIEL=/var/www/lcd-demo
C=/etc/caddy/Caddyfile
DATEI=/etc/caddy/lcd-demo.caddy
ZEILE="import $DATEI"

[ "$(id -u)" = 0 ] || { echo "Bitte als root ausführen."; exit 1; }
# Kein Webserver vorhanden (leerer Server)? Dann Caddy installieren – lcd-entfernen.sh nimmt ihn wieder mit.
if ! command -v caddy >/dev/null || [ ! -f "$C" ]; then
  if command -v ss >/dev/null && ss -ltn | grep -qE ':(80|443) '; then
    echo "Port 80/443 ist von einem anderen Programm belegt – abgebrochen, nichts geändert."; ss -ltnp | grep -E ':(80|443) '; exit 1
  fi
  echo "Installiere den Webserver Caddy …"
  apt-get -o DPkg::Lock::Timeout=600 update -qq
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 install -y -qq caddy >/dev/null
  install -d /etc/caddy
  printf '# Webserver (von lcd-einrichten.sh installiert)\n' > "$C"
  echo "caddy" > /etc/caddy/.von-lcd-demo
  if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
    ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; echo "ufw" >> /etc/caddy/.von-lcd-demo
  fi
  systemctl enable --now caddy >/dev/null 2>&1 || true
fi

IP=$(curl -4 -fsS --max-time 10 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')
ADRESSE="${ADRESSE:-lcd-demo.$(echo "$IP" | tr . -).sslip.io}"

# Dateien holen (genau dieser Stand); eigene Logos und Fotos bleiben bei erneutem Ausführen erhalten
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
curl -fsSL "https://codeload.github.com/$REPO/tar.gz/$STAND" | tar -xz -C "$TMP" --strip-components=2 --wildcards '*/demo/lcd-demo'
install -d -m 755 "$ZIEL" "$ZIEL/assets" "$ZIEL/images"
cp -r "$TMP/lcd-demo/." "$ZIEL/"
chmod -R a+rX "$ZIEL"

cat > "$DATEI" <<CADDY
# Demo-Website Lier Car Detail (vorübergehend). Entfernen: lcd-entfernen.sh
$ADRESSE {
	root * $ZIEL
	encode gzip
	header X-Robots-Tag "noindex, nofollow"
	file_server
}
CADDY

cp -p "$C" "$C.vor-lcd-demo"
grep -qxF "$ZEILE" "$C" || printf '\n%s\n' "$ZEILE" >> "$C"
if ! caddy validate --config "$C" --adapter caddyfile >/dev/null 2>&1; then
  cp -p "$C.vor-lcd-demo" "$C"
  rm -f "$DATEI"
  echo "Caddy lehnt die Einstellung ab – alles zurückgenommen. Die Buchhaltung läuft unverändert."
  caddy validate --config "$C" --adapter caddyfile 2>&1 | tail -3 || true
  exit 1
fi
systemctl reload caddy || systemctl restart caddy

printf 'Warte auf das HTTPS-Zertifikat '
for _ in $(seq 1 30); do
  if curl -fsS --max-time 5 -o /dev/null "https://$ADRESSE/"; then echo; echo; echo "  Fertig. Link für deinen Kunden:"; echo; echo "  https://$ADRESSE/"; echo; exit 0; fi
  printf '.'; sleep 3
done
echo
echo "Eingerichtet, aber HTTPS antwortet noch nicht (meist in ein paar Minuten). Link: https://$ADRESSE/"
echo "Klappt es auch nach 10 Minuten nicht: In der IONOS-Firewall des Servers Port 80 und 443 freigeben."
