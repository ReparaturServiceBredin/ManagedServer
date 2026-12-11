#!/usr/bin/env bash
# =====================================================================================================
#  Server-Verwaltung – Plattform auf einem eigenen, kleinen Linux-Server einrichten (Ubuntu 24.04/26.04)
# =====================================================================================================
#  Als root auf dem frisch gebuchten Plattform-Server ausführen (NICHT auf einem Kundenserver):
#
#    curl -fsSL https://raw.githubusercontent.com/ReparaturServiceBredin/ManagedServer/main/skripte/plattform-einrichten.sh -o plattform-einrichten.sh
#    bash plattform-einrichten.sh
#
#  Richtet ein: Systemupdates (automatisch), Firewall (nur SSH, HTTP, HTTPS), Docker, die Plattform mit HTTPS
#  (Caddy), Beszel für Diagramme, tägliche Sicherung der Plattform-Datenbank. Am Ende stehen Link, Benutzername und
#  Erstpasswort auf dem Bildschirm. Erneut ausführen ist gefahrlos (aktualisiert, Daten und .env bleiben).
#
#  Ohne Rückfragen (z. B. für automatische Tests): alle Angaben als Umgebungsvariablen und NICHT_INTERAKTIV=1, etwa
#    PLATTFORM_DOMAIN=verwaltung.example.de WARN_EMPFAENGER=ich@example.de NICHT_INTERAKTIV=1 bash plattform-einrichten.sh
#  NEBEN_BUCHHALTUNG=1: Plattform zusätzlich auf einem Kundenserver betreiben (kein zweiter Server nötig). Sie benutzt
#  dann dessen Caddy mit einer eigenen Adresse (verwaltung.<…>); die Buchhaltung bleibt unverändert.
#  Weitere Schalter: OHNE_SYSTEMUPDATE=1, OHNE_FIREWALL=1, REPO_URL=…, BRANCH=…, STAND=<Commit>, ZIEL=/opt/verwaltung,
#  TROTZ_BUCHHALTUNG=1 (nur für Tests: Plattform und Kundenserver-Attrappe auf derselben Maschine)
# =====================================================================================================
# shellcheck disable=SC1111  # deutsche Anführungszeichen in Texten sind gewollt
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/ReparaturServiceBredin/ManagedServer.git}"
BRANCH="${BRANCH:-main}"
# STAND: genauer Programmstand (Commit). Setzt der Windows-Assistent, damit Skript und Programm zusammenpassen.
REF="${STAND:-$BRANCH}"
ZIEL="${ZIEL:-/opt/verwaltung}"
export DEBIAN_FRONTEND=noninteractive

gruen() { printf '\033[32m%s\033[0m\n' "$*"; }
gelb()  { printf '\033[33m%s\033[0m\n' "$*"; }
rot()   { printf '\033[31m%s\033[0m\n' "$*"; }
titel() { printf '\n\033[1;36m== %s ==\033[0m\n' "$*"; }
frage() {
  local text="$1" standard="${2:-}" antwort
  if [ -n "${NICHT_INTERAKTIV:-}" ]; then echo "$standard"; return; fi
  read -r -p "$text${standard:+ [$standard]}: " antwort </dev/tty
  echo "${antwort:-$standard}"
}
env_setzen() {   # env_setzen NAME WERT – setzt/ersetzt eine Zeile in .env
  local name="$1" wert="$2"
  python3 - "$ZIEL/.env" "$name" "$wert" <<'PY'
import sys, re
pfad, name, wert = sys.argv[1:4]
zeilen = open(pfad).read().splitlines()
neu = f"{name}={wert}"
for i, z in enumerate(zeilen):
    if re.match(rf"^{re.escape(name)}=", z):
        zeilen[i] = neu
        break
else:
    zeilen.append(neu)
open(pfad, "w").write("\n".join(zeilen) + "\n")
PY
}
env_lesen() { grep -E "^$1=" "$ZIEL/.env" 2>/dev/null | head -1 | cut -d= -f2- || true; }

[ "$(id -u)" = 0 ] || { rot "Bitte als root ausführen (z. B. „sudo bash plattform-einrichten.sh“)."; exit 1; }
# shellcheck source=/dev/null
. /etc/os-release
[ "${ID:-}" = ubuntu ] || gelb "Hinweis: gebaut für Ubuntu 24.04/26.04, gefunden: ${PRETTY_NAME:-unbekannt}. Es wird trotzdem versucht."
NEBEN="${NEBEN_BUCHHALTUNG:-}"
CADDYFILE=/etc/caddy/Caddyfile
if [ -n "$NEBEN" ]; then
  if [ ! -f "$CADDYFILE" ] || ! command -v caddy >/dev/null 2>&1; then
    rot "NEBEN_BUCHHALTUNG: Auf diesem Server fehlt der Webserver Caddy der Buchhaltung ($CADDYFILE)."; exit 1
  fi
elif [ -d /opt/buchhaltung ] && [ -z "${TROTZ_BUCHHALTUNG:-}" ]; then
  gelb "ACHTUNG: Auf diesem Server liegt eine Buchhaltung (/opt/buchhaltung). Die Plattform gehört auf einen EIGENEN Server."
  [ "$(frage 'Trotzdem fortfahren? (j/n)' n)" = j ] || exit 1
fi

# ------------------------------------------------------------------------------------------ System
titel "1/5 System aktualisieren und absichern"
# Frisch gebuchte Server spielen in den ersten Minuten selbst Updates ein: dann bis zu 10 Minuten warten statt abbrechen
APT="apt-get -o DPkg::Lock::Timeout=600"
$APT update -q
if [ -z "${OHNE_SYSTEMUPDATE:-}" ]; then
  $APT -yq -o Dpkg::Options::=--force-confold upgrade
fi
PAKETE="git ufw unattended-upgrades curl python3 sqlite3"
command -v docker >/dev/null 2>&1 || PAKETE="docker.io $PAKETE"
docker compose version >/dev/null 2>&1 || PAKETE="docker-compose-v2 $PAKETE"
# shellcheck disable=SC2086  # Paketliste bewusst als einzelne Wörter
$APT -yq install $PAKETE
dpkg-reconfigure -f noninteractive unattended-upgrades
systemctl enable --now docker
if [ -z "${OHNE_FIREWALL:-}" ]; then
  ufw allow OpenSSH >/dev/null
  ufw allow 80/tcp >/dev/null
  ufw allow 443/tcp >/dev/null
  ufw allow 443/udp >/dev/null
  ufw --force enable >/dev/null
  gruen "Firewall: nur SSH, HTTP, HTTPS."
fi
gruen "System aktuell, automatische Sicherheitsupdates an."

# ------------------------------------------------------------------------------------------ Programm
titel "2/5 Programm holen"
if [ -d "$ZIEL/.git" ]; then
  git -C "$ZIEL" remote set-url origin "$REPO_URL"
  git -C "$ZIEL" fetch -q --depth 1 origin "$REF"
  git -C "$ZIEL" checkout -q -B verwaltung FETCH_HEAD
  gruen "Programm aktualisiert ($(git -C "$ZIEL" rev-parse --short HEAD))."
elif [ -f "$ZIEL/docker-compose.yml" ]; then
  gelb "$ZIEL enthält schon die Plattform (ohne git) – wird so verwendet."
else
  install -d "$ZIEL"
  git -C "$ZIEL" init -q
  git -C "$ZIEL" remote add origin "$REPO_URL"
  git -C "$ZIEL" fetch -q --depth 1 origin "$REF"
  git -C "$ZIEL" checkout -q -B verwaltung FETCH_HEAD
  gruen "Programm geholt nach $ZIEL ($(git -C "$ZIEL" rev-parse --short HEAD))."
fi
cd "$ZIEL"
install -d -o 1000 -g 1000 -m 750 daten/plattform
install -d -m 700 daten/beszel sicherungen

# ------------------------------------------------------------------------------------------ Einstellungen
titel "3/5 Einstellungen"
NEU_ENV=""
if [ ! -f .env ]; then
  cp .env.example .env
  NEU_ENV=1
fi
chmod 600 .env
if [ -z "$(env_lesen PLATTFORM_SCHLUESSEL)" ]; then
  env_setzen PLATTFORM_SCHLUESSEL "$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  gruen "Hauptschlüssel erzeugt (in $ZIEL/.env – bitte zusätzlich sicher aufbewahren)."
fi
IP=$(curl -4 -fsS --max-time 10 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')
DOMAIN_ALT="$(env_lesen PLATTFORM_DOMAIN)"
[ "$DOMAIN_ALT" = "verwaltung.example.de" ] && DOMAIN_ALT=""
if [ -n "${PLATTFORM_DOMAIN:-}" ]; then
  DOMAIN="$PLATTFORM_DOMAIN"
elif [ -n "$DOMAIN_ALT" ] && [ -z "$NEU_ENV" ]; then
  DOMAIN="$DOMAIN_ALT"
  echo "Adresse: $DOMAIN (aus .env)"
else
  echo "Öffentliche IP-Adresse dieses Servers: $IP"
  echo "Adresse der Plattform: eigene Subdomain (z. B. verwaltung.example.de – DNS-Einträge Typ A für diese UND für"
  echo "beszel.verwaltung.example.de müssen auf $IP zeigen) oder leer lassen für eine kostenlose Adresse aus der IP."
  DOMAIN=$(frage "Adresse" "")
fi
DOMAIN="${DOMAIN#https://}"; DOMAIN="${DOMAIN#http://}"; DOMAIN="${DOMAIN%%/*}"
if [ -z "$DOMAIN" ]; then
  if [ -n "$NEBEN" ]; then DOMAIN="verwaltung.$(echo "$IP" | tr . -).sslip.io"; else DOMAIN="$(echo "$IP" | tr . -).sslip.io"; fi
fi
if [ -n "$NEBEN" ]; then
  # Die Adresse darf nicht schon der Buchhaltung gehören (sonst würde Caddy die Konfiguration ablehnen)
  if grep -v '^[[:space:]]*#' "$CADDYFILE" | grep -qE "(^|[[:space:],])$(printf '%s' "$DOMAIN" | sed 's/\./\\./g')([[:space:],{]|$)"; then
    gelb "Die Adresse $DOMAIN gehört schon der Buchhaltung – verwende verwaltung.$DOMAIN."
    DOMAIN="verwaltung.$DOMAIN"
  fi
fi
env_setzen PLATTFORM_DOMAIN "$DOMAIN"
echo "Verwende: https://$DOMAIN"
# Webserver: eigener Caddy-Container – oder der vorhandene Caddy der Buchhaltung
PROFILE="$(env_lesen COMPOSE_PROFILES)"
PROFILE="$(echo ",$PROFILE," | sed 's/,caddy,/,/g; s/^,*//; s/,*$//')"
if [ -z "$NEBEN" ]; then PROFILE="caddy${PROFILE:+,$PROFILE}"; fi
env_setzen COMPOSE_PROFILES "$PROFILE"

# Beszel (Diagramme) richtet sich selbst ein: Konto beim ersten Start, Schlüssel und Token holt die Plattform.
if [ -z "$(env_lesen BESZEL_PASSWORT)" ] && [ ! -f daten/beszel/data.db ]; then
  env_setzen BESZEL_BENUTZER "admin@verwaltung.local"
  env_setzen BESZEL_PASSWORT "$(python3 -c 'import secrets; print(secrets.token_urlsafe(18))')"
  gruen "Zugang für Beszel erzeugt (wird automatisch eingerichtet)."
fi

if [ -n "$NEU_ENV" ] || [ -n "${WARN_EMPFAENGER:-}" ]; then
  EMPF="${WARN_EMPFAENGER:-$(frage 'E-Mail-Adresse für Warnungen (optional, später änderbar)' '')}"
  [ -n "$EMPF" ] && env_setzen WARN_EMPFAENGER "$EMPF"
  if [ -z "${NICHT_INTERAKTIV:-}" ] && [ "$(frage 'E-Mail-Versand (SMTP) jetzt einrichten? (j/n)' n)" = j ]; then
    env_setzen SMTP_HOST "$(frage 'SMTP-Server (z. B. smtp.ionos.de)' smtp.ionos.de)"
    env_setzen SMTP_PORT "$(frage 'Port (587 = STARTTLS, 465 = SSL)' 587)"
    [ "$(env_lesen SMTP_PORT)" = 465 ] && env_setzen SMTP_VERSCHLUESSELUNG ssl
    env_setzen SMTP_BENUTZER "$(frage 'Benutzername (meist die E-Mail-Adresse)' "$EMPF")"
    read -r -s -p "Passwort des Postfachs: " SMTP_PW </dev/tty; echo
    env_setzen SMTP_PASSWORT "$SMTP_PW"
    env_setzen SMTP_ABSENDER "$(frage 'Absender' "Server-Verwaltung <$(env_lesen SMTP_BENUTZER)>")"
  fi
fi

# ------------------------------------------------------------------------------------------ Start
titel "4/5 Plattform starten"
docker compose up -d --build --remove-orphans 2>&1 | tail -5
printf 'Warte auf den Start '
for _ in $(seq 1 60); do
  docker compose exec -T plattform python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/gesund', timeout=3)" >/dev/null 2>&1 && break
  printf '.'; sleep 2
done
echo
docker compose exec -T plattform python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/gesund', timeout=3)" >/dev/null \
  || { rot "Plattform startet nicht. Protokoll: cd $ZIEL && docker compose logs --tail 50 plattform"; exit 1; }
ZUGANG=$(docker compose exec -T plattform python -m plattform.cli benutzer-anlegen admin --wenn-fehlt)
gruen "Plattform läuft."

# Tägliche Sicherung der Plattform-Datenbank (14 Tage aufbewahren)
cat > /usr/local/bin/verwaltung-sicherung <<SKRIPT
#!/usr/bin/env bash
# Sichert die Datenbank der Server-Verwaltung nach $ZIEL/sicherungen (die letzten 14 behalten).
set -euo pipefail
cd "$ZIEL"
STAND=\$(date +%Y-%m-%d_%H%M%S)
sqlite3 daten/plattform/plattform.db ".backup 'sicherungen/plattform_\$STAND.db'"
gzip -f "sicherungen/plattform_\$STAND.db"
ls -1t sicherungen/plattform_*.db.gz | tail -n +15 | xargs -r rm -f
echo "Gesichert: sicherungen/plattform_\$STAND.db.gz"
SKRIPT
chmod 755 /usr/local/bin/verwaltung-sicherung
cat > /etc/systemd/system/verwaltung-sicherung.service <<'EOF'
[Unit]
Description=Server-Verwaltung: Datenbank sichern

[Service]
Type=oneshot
ExecStart=/usr/local/bin/verwaltung-sicherung
EOF
cat > /etc/systemd/system/verwaltung-sicherung.timer <<'EOF'
[Unit]
Description=Server-Verwaltung: täglich sichern

[Timer]
OnCalendar=*-*-* 02:15:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now verwaltung-sicherung.timer >/dev/null 2>&1
gruen "Tägliche Sicherung der Plattform-Datenbank nach $ZIEL/sicherungen."

# Neben der Buchhaltung: eigene Adresse im vorhandenen Caddy (eigene Datei, per „import“ eingebunden)
if [ -n "$NEBEN" ]; then
  PORT_P="$(env_lesen PLATTFORM_PORT)"; PORT_B="$(env_lesen BESZEL_PORT)"
  cat > /etc/caddy/verwaltung.caddy <<EOF
# Server-Verwaltung (von plattform-einrichten.sh angelegt). Die Buchhaltung steht in /etc/caddy/Caddyfile.
$DOMAIN {
	encode gzip
	header {
		Strict-Transport-Security "max-age=31536000"
		-Server
	}
	reverse_proxy 127.0.0.1:${PORT_P:-8100}
}

beszel.$DOMAIN {
	encode gzip
	reverse_proxy 127.0.0.1:${PORT_B:-8190}
}
EOF
  # Sorgt dafür, dass die Einbindung erhalten bleibt, auch wenn die Buchhaltung ihr Caddyfile neu schreibt.
  cat > /usr/local/bin/verwaltung-caddy-einbinden <<'SKRIPT'
#!/usr/bin/env bash
# Bindet /etc/caddy/verwaltung.caddy in den Caddy der Buchhaltung ein – nur wenn die Prüfung klappt.
set -uo pipefail
C=/etc/caddy/Caddyfile
ZEILE="import /etc/caddy/verwaltung.caddy"
[ -f /etc/caddy/verwaltung.caddy ] || exit 0
grep -qxF "$ZEILE" "$C" && exit 0
cp -p "$C" "$C.vor-verwaltung"
printf '
%s
' "$ZEILE" >> "$C"
if caddy validate --config "$C" --adapter caddyfile >/dev/null 2>&1; then
  systemctl reload caddy || systemctl restart caddy
  echo "Server-Verwaltung in Caddy eingebunden."
else
  cp -p "$C.vor-verwaltung" "$C"
  echo "Caddy lehnt die Einbindung ab – zurückgenommen, die Buchhaltung bleibt unverändert." >&2
  exit 1
fi
SKRIPT
  chmod 755 /usr/local/bin/verwaltung-caddy-einbinden
  cat > /etc/systemd/system/verwaltung-caddy.service <<'EOF'
[Unit]
Description=Server-Verwaltung: Adresse im Caddy der Buchhaltung einbinden

[Service]
Type=oneshot
ExecStart=/usr/local/bin/verwaltung-caddy-einbinden
EOF
  cat > /etc/systemd/system/verwaltung-caddy.path <<'EOF'
[Unit]
Description=Server-Verwaltung: Caddyfile der Buchhaltung beobachten

[Path]
PathChanged=/etc/caddy/Caddyfile

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  if ! /usr/local/bin/verwaltung-caddy-einbinden; then
    rot "Die Adresse konnte nicht im Webserver eingetragen werden. Die Buchhaltung läuft unverändert weiter."
    exit 1
  fi
  # Adresse geändert? Neu laden, damit Caddy die aktuelle verwaltung.caddy liest
  caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1 && systemctl reload caddy
  systemctl enable --now verwaltung-caddy.path >/dev/null 2>&1
  gruen "Plattform im Webserver der Buchhaltung eingebunden (eigene Adresse, Buchhaltung unverändert)."
fi

# ------------------------------------------------------------------------------------------ HTTPS
titel "5/5 HTTPS prüfen"
printf 'Warte auf das Zertifikat '
OK=""
for _ in $(seq 1 40); do
  if curl -fsS --max-time 5 "https://$DOMAIN/gesund" >/dev/null 2>&1; then OK=1; break; fi
  printf '.'; sleep 3
done
echo
if [ -n "$OK" ]; then gruen "HTTPS aktiv: https://$DOMAIN"; else
  if [ -n "$NEBEN" ]; then
    gelb "HTTPS antwortet noch nicht. Häufig nur eine Frage von Minuten (DNS). Prüfen: journalctl -u caddy -n 30"
  else
    gelb "HTTPS antwortet noch nicht. Häufig nur eine Frage von Minuten (DNS). Prüfen: cd $ZIEL && docker compose logs caddy --tail 30"
  fi
fi

# ------------------------------------------------------------------------------------------ Ergebnis
titel "Fertig"
cat <<EOF

  Plattform:          https://$DOMAIN
EOF
if echo "$ZUGANG" | grep -q "Passwort:"; then
  while IFS= read -r zeile; do echo "  $zeile"; done <<< "$ZUGANG"
  echo "  (Bitte notieren! Beim ersten Anmelden wird die Zwei-Faktor-Anmeldung mit dem Handy eingerichtet.)"
else
  echo "  Zugang:             unverändert (Benutzer admin gibt es schon)."
fi
cat <<EOF

  Verlauf/Diagramme:  direkt in der Plattform (Server anklicken). Zusätzlich Beszel: https://beszel.$DOMAIN
  Beszel-Anmeldung:   $(env_lesen BESZEL_BENUTZER)  Passwort: $(env_lesen BESZEL_PASSWORT)

  Nützlich:           Einstellungen:  nano $ZIEL/.env   danach: cd $ZIEL && docker compose up -d
                      Protokoll:      cd $ZIEL && docker compose logs --tail 50
                      Aktualisieren:  bash plattform-einrichten.sh   (erneut ausführen)
                      Sicherung:      verwaltung-sicherung   (läuft täglich automatisch)
EOF
