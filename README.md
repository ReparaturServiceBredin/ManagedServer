# Server-Verwaltung für die Buchhaltungs-Kundenserver

Zentrale Weboberfläche, um alle Kundenserver der Buchhaltung zu überwachen und zu steuern:
online/offline, Auslastung, Buchhaltungs-Version, Updates, Sicherungen, HTTPS-Zertifikat, Anmeldungen und Zugriffe,
Systemupdates – mit Warnungen per E-Mail und Aktionen per Knopfdruck (Update, Neustart, Sicherung, Passwort
zurücksetzen, Systemupdates, Server-Neustart).

* **Einrichtung und Bedienung:** [EINRICHTUNG.md](EINRICHTUNG.md)
* **Einrichtungs-Assistent für Windows** (Plattform einrichten und Kundenserver verbinden per Mausklick):
  [Server-Verwaltung-Assistent.exe](https://github.com/ReparaturServiceBredin/ManagedServer/releases/download/assistent/Server-Verwaltung-Assistent.exe)
* **Architektur, Werkzeugwahl, Entscheidungen:** [PLAN.md](PLAN.md)

## Aufbau

| Ordner/Datei | Inhalt |
|---|---|
| `plattform/` | Plattform (Python/Flask, SQLite): Weboberfläche, Agent-Schnittstelle, Wächter für Warnungen |
| `agent/plattform_agent.py` | Agent für die Kundenserver (nur Python-Standardbibliothek) |
| `agent/installieren.sh` | Installationsskript für den Agenten (wird von der Plattform mit Einmal-Code ausgeliefert) |
| `skripte/plattform-einrichten.sh` | Einrichtung des Plattform-Servers (Ubuntu) |
| `docker-compose.yml`, `Dockerfile`, `Caddyfile` | Bereitstellung: Caddy (HTTPS), Plattform, Wächter, Beszel |
| `.env.example` | alle Einstellungen mit Erklärungen (Vorlage für `.env`) |
| `assistent/` | Einrichtungs-Assistent für Windows (SSH vom PC aus, tkinter-Fenster, wird zur EXE gebaut) |
| `tests/` | automatische Tests (`pip install -r requirements-dev.txt && pytest`) |
| `ci/` | Kundenserver-Attrappe und Oberflächen-Prüfung für den Ende-zu-Ende-Test |
| `.github/workflows/` | Tests bei jedem Push; Ende-zu-Ende-Test auf frischem Ubuntu; Bau und Prüfung der Windows-EXE |
