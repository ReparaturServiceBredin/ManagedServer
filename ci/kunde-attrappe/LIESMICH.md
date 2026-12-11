# Kundenserver-Attrappe (nur für automatische Tests)

Bildet die Teile eines Buchhaltungs-Kundenservers nach, die der Agent benutzt – ohne die echte Buchhaltung:

* `docker-compose.yml`: Container „buchhaltung“ (Dienst `rsb`) mit `GET /version` auf 127.0.0.1:5000
* `rsb/`: winzige Ersatz-Module, damit die Aktion „Sicherung erstellen“ wie auf dem echten Server läuft
* `buchhaltung-update`, `buchhaltung-passwort`: Ersatz-Befehle mit derselben Ausgabe wie die echten
* `einrichten.sh`: legt alles unter /opt/buchhaltung usw. an (wie `server-einrichten.sh` der Buchhaltung)

Wird von `.github/workflows/ende-zu-ende.yml` auf einem frischen Ubuntu verwendet.
