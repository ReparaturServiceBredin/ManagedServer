#!/usr/bin/env bash
# =====================================================================================================
#  Kundenserver mit der Server-Verwaltung verbinden (Plattform-Agent installieren)
# =====================================================================================================
#  Als root auf dem Kundenserver ausführen – den fertigen Befehl mit Einmal-Code zeigt die Plattform unter
#  „Server hinzufügen“ an:
#
#    curl -fsSL https://<plattform>/agent/installieren.sh | sudo bash -s -- ABCD-EFGH-JKLM
#
#  Ohne Code (nur Agent aktualisieren, Verbindung bleibt):
#    curl -fsSL https://<plattform>/agent/installieren.sh | sudo bash
#
#  Was passiert:
#   * Der Agent (ein Python-Skript, nur Standardbibliothek) wird nach /usr/local/lib/plattform-agent kopiert.
#   * Mit dem Einmal-Code meldet sich der Server bei der Plattform an und erhält seine Kennung und sein
#     Geheimnis (gespeichert in /etc/plattform-agent/agent.conf, nur für root lesbar).
#   * Der Dienst „plattform-agent“ startet und meldet sich ab jetzt AUSGEHEND bei der Plattform.
#     Es wird KEIN Port geöffnet, die Firewall bleibt unverändert, die Plattform bekommt keinen Zugang zum Server.
#   * Falls auf der Plattform eingerichtet: zusätzlich der Beszel-Agent für Diagramme (ebenfalls nur ausgehend).
#
#  Optionen (Umgebungsvariablen): OHNE_BESZEL=1, PLATTFORM_CA=/pfad/zur/ca.crt (nur für Tests mit eigener CA),
#  NEU_VERBINDEN=1 (Server trotz vorhandener Verbindung neu anmelden).
# =====================================================================================================
# shellcheck disable=SC1111  # deutsche Anführungszeichen in Texten sind gewollt
set -euo pipefail

PLATTFORM_URL="${PLATTFORM_URL:-__PLATTFORM_URL__}"
CODE="${1:-}"
LIB=/usr/local/lib/plattform-agent
ETC=/etc/plattform-agent
KONF="$ETC/agent.conf"
export DEBIAN_FRONTEND=noninteractive

gruen() { printf '\033[32m%s\033[0m\n' "$*"; }
gelb()  { printf '\033[33m%s\033[0m\n' "$*"; }
rot()   { printf '\033[31m%s\033[0m\n' "$*"; }

[ "$(id -u)" = 0 ] || { rot "Bitte als root ausführen (mit „sudo“)."; exit 1; }
case "$PLATTFORM_URL" in https://*) ;; *) rot "Ungültige Plattform-Adresse: $PLATTFORM_URL"; exit 1 ;; esac

CURL=(curl -fsS --max-time 30 --retry 3)
if [ -n "${PLATTFORM_CA:-}" ]; then CURL+=(--cacert "$PLATTFORM_CA"); fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 fehlt – wird installiert …"
  apt-get update -q && apt-get -yq install python3
fi

[ -d /opt/buchhaltung ] || gelb "Hinweis: /opt/buchhaltung fehlt – ist die Buchhaltung auf diesem Server eingerichtet?"

# ------------------------------------------------------------------------------------------ Agent holen
echo "Agent herunterladen von $PLATTFORM_URL …"
install -d -m 755 "$LIB"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
"${CURL[@]}" "$PLATTFORM_URL/agent/plattform_agent.py" -o "$TMP/plattform_agent.py"
python3 -m py_compile "$TMP/plattform_agent.py"
install -m 755 "$TMP/plattform_agent.py" "$LIB/plattform_agent.py"
gruen "Agent $(python3 "$LIB/plattform_agent.py" --version) installiert."

# ------------------------------------------------------------------------------------------ Anmelden
if [ -f "$KONF" ] && [ -z "${NEU_VERBINDEN:-}" ]; then
  if [ -n "$CODE" ]; then
    gelb "Dieser Server ist schon verbunden ($KONF). Der Code wird nicht verwendet."
    gelb "Zum Neu-Verbinden: NEU_VERBINDEN=1 voranstellen (der alte Eintrag in der Plattform bleibt dann stehen)."
  fi
else
  [ -n "$CODE" ] || { rot "Einmal-Code fehlt. Den Befehl mit Code zeigt die Plattform unter „Server hinzufügen“."; exit 1; }
  ADRESSE=$(python3 -c "import sys; sys.path.insert(0, '$LIB'); import plattform_agent as a; print(a.adresse_aus_caddyfile('/etc/caddy/Caddyfile') or '')")
  ANFRAGE=$(CODE="$CODE" ADRESSE="$ADRESSE" python3 -c 'import json, os, socket; print(json.dumps({"code": os.environ["CODE"], "hostname": socket.gethostname(), "adresse": os.environ["ADRESSE"]}))')
  echo "Bei der Plattform anmelden …"
  if ! "${CURL[@]}" -X POST -H "Content-Type: application/json" -d "$ANFRAGE" \
       "$PLATTFORM_URL/agent/api/anmelden" -o "$TMP/antwort.json"; then
    rot "Anmeldung abgelehnt: Code falsch, abgelaufen oder schon benutzt? Bitte in der Plattform einen neuen Code erzeugen."
    exit 1
  fi
  install -d -m 700 "$ETC"
  ( umask 077
    PLATTFORM_CA="${PLATTFORM_CA:-}" python3 - "$TMP/antwort.json" "$KONF" <<'PY'
import json, os, sys
antwort = json.load(open(sys.argv[1]))
konfig = {"plattform_url": antwort["plattform_url"], "server_id": antwort["server_id"],
          "geheimnis": antwort["geheimnis"], "intervall": 15, "bericht_alle": 60}
if os.environ.get("PLATTFORM_CA"):
    konfig["ca_datei"] = os.environ["PLATTFORM_CA"]
with open(sys.argv[2], "w") as f:
    json.dump(konfig, f, indent=2)
if antwort.get("beszel"):
    with open(os.path.join(os.path.dirname(sys.argv[2]), "beszel.env"), "w") as f:
        b = antwort["beszel"]
        f.write(f"HUB_URL={b['hub_url']}\nTOKEN={b['token']}\nKEY=\"{b['schluessel']}\"\n")
print(f"Verbunden als „{antwort['name']}“ (Server-Nr. {antwort['server_id']}).")
PY
  )
  chmod 600 "$KONF"
fi

# Schon verbundener Server: Beszel-Einstellungen nachträglich holen (falls inzwischen auf der Plattform eingerichtet)
if [ -f "$KONF" ] && [ ! -f "$ETC/beszel.env" ] && [ -z "${OHNE_BESZEL:-}" ]; then
  python3 "$LIB/plattform_agent.py" --beszel-holen || true
fi

# ------------------------------------------------------------------------------------------ Dienst
cat > /etc/systemd/system/plattform-agent.service <<'EOF'
[Unit]
Description=Plattform-Agent (meldet diesen Server an die Server-Verwaltung)
After=network-online.target docker.service
Wants=network-online.target

[Service]
ExecStart=/usr/bin/python3 /usr/local/lib/plattform-agent/plattform_agent.py
Restart=always
RestartSec=10
PrivateTmp=true
ProtectHome=read-only

[Install]
WantedBy=multi-user.target
EOF

cat > /usr/local/bin/plattform-agent-entfernen <<'EOF'
#!/usr/bin/env bash
# Entfernt den Plattform-Agenten (und den Beszel-Agenten) von diesem Server. Die Buchhaltung bleibt unberührt.
set -e
[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo ausführen."; exit 1; }
for dienst in plattform-agent beszel-agent; do
  systemctl disable --now "$dienst.service" 2>/dev/null || systemctl stop "$dienst.service" 2>/dev/null || true
done
rm -f /etc/systemd/system/plattform-agent.service /etc/systemd/system/beszel-agent.service
rm -rf /usr/local/lib/plattform-agent /etc/plattform-agent /var/lib/plattform-agent /opt/beszel-agent
systemctl daemon-reload
rm -f /usr/local/bin/plattform-agent-entfernen
echo "Agent entfernt. Den Server bitte auch in der Plattform entfernen (falls noch nicht geschehen)."
EOF
chmod 755 /usr/local/bin/plattform-agent-entfernen

systemctl daemon-reload
systemctl enable plattform-agent.service >/dev/null 2>&1
systemctl restart plattform-agent.service

# ------------------------------------------------------------------------------------------ Beszel (optional)
if [ -f "$ETC/beszel.env" ] && [ -z "${OHNE_BESZEL:-}" ]; then
  echo "Beszel-Agent (Diagramme für CPU, Speicher, Netzwerk) installieren …"
  case "$(dpkg --print-architecture 2>/dev/null || uname -m)" in
    amd64|x86_64) ARCH=amd64 ;; arm64|aarch64) ARCH=arm64 ;; *) ARCH="" ;;
  esac
  if [ -n "$ARCH" ] && curl -fsSL --max-time 120 \
      "https://github.com/henrygd/beszel/releases/latest/download/beszel-agent_linux_${ARCH}.tar.gz" -o "$TMP/beszel.tgz"; then
    install -d -m 755 /opt/beszel-agent
    tar -xzf "$TMP/beszel.tgz" -C /opt/beszel-agent beszel-agent
    id beszel >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin beszel
    cat > /etc/systemd/system/beszel-agent.service <<'EOF'
[Unit]
Description=Beszel-Agent (Messwerte für die Diagramme, Verbindung ausgehend)
After=network-online.target
Wants=network-online.target

[Service]
EnvironmentFile=/etc/plattform-agent/beszel.env
ExecStart=/opt/beszel-agent/beszel-agent
User=beszel
Restart=always
RestartSec=10
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=read-only
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
    chmod 640 "$ETC/beszel.env"; chgrp beszel "$ETC/beszel.env"; chmod 711 "$ETC"
    systemctl daemon-reload
    systemctl enable --now beszel-agent.service >/dev/null 2>&1 && systemctl restart beszel-agent.service
    gruen "Beszel-Agent läuft."
  else
    gelb "Beszel-Agent konnte nicht geladen werden – Diagramme fehlen, alles andere funktioniert."
  fi
fi

# ------------------------------------------------------------------------------------------ Prüfen
echo "Verbindung prüfen …"
if python3 "$LIB/plattform_agent.py" --test >/dev/null 2>"$TMP/fehler.txt"; then
  gruen "Fertig: Der Server meldet sich bei $PLATTFORM_URL. Er erscheint in etwa einer Minute in der Übersicht."
else
  rot "Der Agent erreicht die Plattform nicht:"; tail -n 5 "$TMP/fehler.txt"
  echo "Protokoll ansehen: journalctl -u plattform-agent -n 30"
  exit 1
fi
