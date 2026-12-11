#!/usr/bin/env bash
# Richtet die Kundenserver-Attrappe ein (als root). Nur für automatische Tests!
set -euo pipefail
QUELLE=$(cd "$(dirname "$0")" && pwd)
install -d /opt/buchhaltung/daten/backups /opt/buchhaltung-sicherungen /var/log/caddy /etc/caddy
cp "$QUELLE/docker-compose.yml" "$QUELLE/app.py" /opt/buchhaltung/
cp -r "$QUELLE/rsb" /opt/buchhaltung/
echo "v1.0.0" > /opt/buchhaltung/.installierte_version
printf 'kunde-test.example.de {\n\tencode gzip\n\treverse_proxy 127.0.0.1:5000\n}\n' > /etc/caddy/Caddyfile
install -m 755 "$QUELLE/buchhaltung-update" "$QUELLE/buchhaltung-passwort" /usr/local/bin/
python3 - <<'PY'
import json, sqlite3, time
from datetime import datetime
con = sqlite3.connect("/opt/buchhaltung/daten/buchhaltung.db")
con.execute("CREATE TABLE IF NOT EXISTS protokoll (id INTEGER PRIMARY KEY, zeitpunkt TEXT NOT NULL, benutzer TEXT, "
            "aktion TEXT NOT NULL, objekt TEXT, objekt_id INTEGER, details TEXT, hash_vorher TEXT NOT NULL, hash TEXT NOT NULL)")
jetzt = datetime.now().isoformat(timespec="seconds")
for aktion in ["anmeldung"] * 3 + ["anmeldung_fehlgeschlagen"] * 30 + ["app_verbindung"]:
    con.execute("INSERT INTO protokoll (zeitpunkt, benutzer, aktion, details, hash_vorher, hash) VALUES (?,?,?,?,?,?)",
                (jetzt, "inhaber", aktion, json.dumps({"adresse": "203.0.113.5"}), "0", "0"))
con.commit()
with open("/var/log/caddy/zugriffe.log", "w") as f:
    for uri, ua, status in [("/", "Mozilla/5.0 (Windows NT 10.0)", 200), ("/kunden", "Mozilla/5.0 (iPhone)", 200),
                            ("/wp-login.php", "Mozilla/5.0", 404), ("/.env", "zgrab/0.x", 404),
                            ("/kunden", "Buchhaltung-App/2.0 (Windows)", 200)]:
        f.write(json.dumps({"ts": time.time(), "status": status,
                            "request": {"uri": uri, "remote_ip": "203.0.113.5", "headers": {"User-Agent": [ua]}}}) + "\n")
PY
cat > /etc/systemd/system/buchhaltung-update.service <<'UNIT'
[Unit]
Description=Attrappe: Programm-Update
[Service]
Type=oneshot
ExecStart=/usr/local/bin/buchhaltung-update
UNIT
systemctl daemon-reload 2>/dev/null || true
cd /opt/buchhaltung && docker compose up -d
for _ in $(seq 1 60); do curl -fsS http://127.0.0.1:5000/version && break; sleep 2; done
echo
echo "Kundenserver-Attrappe läuft."
