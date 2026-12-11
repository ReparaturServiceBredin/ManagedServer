# Plan: Verwaltungsplattform für Kundenserver

Stand: 11.12.2026 · Zielgruppe: Betreiber der Buchhaltungs-Server (keine Programmierkenntnisse nötig)

## 1. Prüfung fertiger Werkzeuge

| Werkzeug | Was es gut kann | Was fehlt / passt nicht | Entscheidung |
|---|---|---|---|
| **Beszel** (Hub + Agent, MIT-Lizenz) | CPU, RAM, Festplatte, Netzwerk, Docker-Container **mit Verlauf und Diagrammen**; Warnungen (offline, Platte, CPU …) per E-Mail; sehr sparsam (Hub ≈ 30 MB RAM, Agent ≈ 10 MB); Agent kann sich **ausgehend per WebSocket** beim Hub melden (kein offener Port) | Weiß nichts über die Buchhaltung (Version, Sicherungen, Anmeldungen), keine Aktionen | **Verwenden** für Auslastung und Verlauf |
| Netdata | Sehr detaillierte Messwerte | Schwer (RAM, viele Daten), auf Netdata-Cloud ausgerichtet, für 5–20 kleine Server überdimensioniert | nicht verwenden |
| Uptime Kuma | Erreichbarkeit von außen, Zertifikatsablauf | Zertifikat und Erreichbarkeit erledigt die Plattform mit wenigen Zeilen mit; ein drittes Programm mit eigener Anmeldung lohnt sich nicht | optional, nicht nötig |
| Ansible/Rundeck/SaltStack | Befehle auf vielen Servern | Brauchen eingehenden SSH-/Root-Zugang der Zentrale – widerspricht der Vorgabe | nicht verwenden |

**Empfehlung: Beszel + eigener, kleiner Teil.**

* **Beszel** liefert Auslastung, Netzwerkverkehr und den Verlauf (Diagramme über Stunden/Tage/Wochen). Das
  selbst nachzubauen wäre Aufwand ohne Mehrwert.
* **Eigener Teil („Plattform“)** erledigt nur, was kein Werkzeug kann: Buchhaltungs-Version, Updates, Sicherungen,
  Zertifikat, Zugriffsstatistik (echte Anmeldungen vs. Scanner), Systemupdates, Neustart nötig, die
  **Aktionen** (mit fester Befehlsliste, Bestätigung und Protokoll), **Warnungen** und das **Aufnehmen neuer
  Server per Einmal-Code**. Die Übersicht zeigt zusätzlich die aktuellen Werte für CPU/RAM/Platte (kommen ohnehin
  mit) und verlinkt für den Verlauf auf Beszel.
* **Warnungen kommen aus einer Stelle (Plattform)** – alle sechs geforderten Warnungen mit deutschen Texten,
  Entwarnung und Erinnerung; eine E-Mail-Einstellung. Beszel-Warnungen (z. B. CPU dauerhaft hoch) können
  zusätzlich in Beszel eingeschaltet werden, sind aber nicht nötig.

## 2. Architektur

```
            Plattform-VPS (klein, z. B. IONOS VPS XS)                       Kundenserver (je 1 VPS)
 ┌───────────────────────────────────────────────────────┐        ┌──────────────────────────────────────┐
 │ Caddy (HTTPS, Let's Encrypt)                          │        │ Buchhaltung (Docker), Caddy, ufw …   │
 │   verwaltung.example.de  → Plattform (Flask)          │◄───────┤ plattform-agent (Python, systemd)    │
 │   beszel.verwaltung…     → Beszel-Hub                 │ HTTPS  │   meldet sich alle 15–60 s AUSGEHEND │
 │ Plattform: Web + Agent-Schnittstelle (gunicorn)       │ ausge- │   führt nur erlaubte Aktionen aus    │
 │ Wächter: Warnungen, Zertifikat-/Erreichbarkeitsprüfung│ hend   │ beszel-agent (WebSocket, ausgehend)  │
 │ SQLite-Datenbank (Volume)                             │◄───────┤                                      │
 └───────────────────────────────────────────────────────┘        └──────────────────────────────────────┘
```

* Alles läuft per **Docker Compose** auf einem eigenen kleinen VPS (≈ 1–2 €/Monat bei IONOS).
* **Keine eingehenden Ports** auf den Kundenservern: der Agent fragt die Plattform regelmäßig, ob Aufträge
  vorliegen (Polling, alle 15 s), Beszel nutzt eine ausgehende WebSocket-Verbindung.
* **Keine Root-Zugänge der Plattform**: Die Plattform kann keine beliebigen Befehle schicken. Der Agent kennt nur
  eine fest eingebaute Liste (`buchhaltung_update`, `container_neustart`, `sicherung_erstellen`,
  `passwort_zuruecksetzen`, `systemupdates`, `server_neustart`). Alles andere lehnt er ab.
* **Authentifizierung pro Server**: Jeder Server hat ein eigenes Geheimnis (aus einem Hauptschlüssel der Plattform
  abgeleitet, steht nicht in der Datenbank). Jede Anfrage des Agents und jede Antwort/jeder Auftrag der Plattform
  ist mit HMAC-SHA256 signiert, mit Zeitstempel, Einmalwert (gegen Wiederholung) und Ablaufzeit.
* **Keine Kundendaten**: Übertragen werden nur Messwerte, Versionsnummern, Datum/Größe von Sicherungen und
  **Zählerstände** (Anzahl Anmeldungen, Fehlanmeldungen, App-Verbindungen, Seitenaufrufe, Scanner-Zugriffe je
  Stunde). Keine Namen, keine Benutzernamen, keine IP-Adressen, keine Buchhaltungsdaten.
* **Anmeldung an der Plattform**: Passwort + TOTP (Authenticator-App), Sperre nach 5 Fehlversuchen (15 Minuten),
  nur HTTPS, sichere Cookies, CSRF-Schutz, Sitzung läuft nach 8 h ab.
* **Erweiterbar**: Feld „Anbieter“ je Server und Modul `plattform/anbieter/` als Schnittstelle (z. B. später
  Terraform für das Anlegen neuer Server). Warnkanäle als Schnittstelle (E-Mail umgesetzt, Push vorbereitet).
* **20+ Server**: Pro Server ~4 kleine Anfragen pro Minute; SQLite im WAL-Modus und ein gunicorn-Prozess mit
  Threads schaffen das weit über 100 Server.

## 3. Bausteine und Aufwand

| Baustein | Inhalt | Aufwand (geschätzt) |
|---|---|---|
| Agent (`agent/plattform_agent.py`) | Messwerte, Buchhaltungs-Status, Zugriffszählung, Aufträge, Signaturen; nur Python-Standardbibliothek | 1,5 Tage |
| Plattform-Kern | Datenbank, Agent-Schnittstelle, Signaturen | 1 Tag |
| Weboberfläche | Anmeldung mit TOTP, Übersicht, Serverdetails, Aktionen, Protokoll, Warnungen | 1,5 Tage |
| Wächter + Warnungen | Regeln, E-Mail, Entwarnung/Erinnerung, Zertifikatsprüfung | 1 Tag |
| Aufnahme neuer Server | Einmal-Codes, Installationsskript, Beszel-Agent optional | 0,5 Tage |
| Bereitstellung | Docker Compose, Caddy, Einrichtungsskript Plattform | 0,5 Tage |
| Tests + GitHub Actions | Unit-Tests, End-to-End-Test auf frischem Ubuntu | 1 Tag |
| Dokumentation | EINRICHTUNG.md | 0,5 Tage |

## 4. Reihenfolge (Ausbaustufen)

1. **Überwachen und Warnungen** – Agent meldet Werte, Übersicht + Details, Wächter mit E-Mail-Warnungen, Beszel.
2. **Aktionen** – feste Befehlsliste, Bestätigungsdialog, Auftragswarteschlange, Protokoll, Passwort einmalig anzeigen.
3. **Neue Server aufnehmen** – Einmal-Code in der Oberfläche, ein Befehl auf dem Server installiert und verbindet.

Danach: Einrichtungsskript, GitHub Actions, EINRICHTUNG.md.

---

## 5. Umsetzung und Entscheidungen (Abschlussbericht)

Alle drei Ausbaustufen sind umgesetzt, getestet (99 automatische Tests + Ende-zu-Ende-Test in GitHub Actions auf
frischem Ubuntu 24.04 + Bau und Prüfung der Windows-EXE auf frischem Windows) und in [EINRICHTUNG.md](EINRICHTUNG.md) beschrieben.

Selbst getroffene Entscheidungen (wo die Vorgabe offen war):

| Thema | Entscheidung | Grund |
|---|---|---|
| Werkzeug für Auslastung/Verlauf | Verlauf (CPU, RAM, Platte, Netzwerk; Minute 3 Tage, Stunde 90 Tage) direkt in der Plattform aus den Berichten des Agenten; Beszel zusätzlich für ausführlichere Diagramme, **richtet sich selbst ein** (Konto per `USER_EMAIL`/`USER_PASSWORD`, Schlüssel und dauerhafter Universal-Token über die Beszel-API) | Wunsch: alles an einem Ort und sofort nach dem Verbinden sichtbar, ohne Handgriff in Beszel; die Daten liefert der Agent ohnehin |
| Ohne zweiten Server | Modus „neben der Buchhaltung“ (`NEBEN_BUCHHALTUNG=1`, im Assistenten per Rückfrage): Plattform und Beszel nur auf 127.0.0.1, der vorhandene Caddy der Buchhaltung bedient eine eigene Adresse über `/etc/caddy/verwaltung.caddy` (per `import`, vorher `caddy validate`, sonst Rücknahme; systemd-Path-Unit ergänzt die Zeile nach einem Neuschreiben des Caddyfiles) | Wunsch des Betreibers, vorerst keinen Server zu mieten; Kunde merkt nichts. Abweichung von der Vorgabe „eigener VPS“: Ausfall dieses einen Servers wird nicht gemeldet – Umzug auf eigenen Server jederzeit möglich |
| Warnungen | alle sechs geforderten Warnungen (plus „Buchhaltung antwortet nicht“) kommen aus der Plattform, nicht aus Beszel | eine Stelle, eine E-Mail-Einstellung, deutsche Texte, Sammel-E-Mail, Entwarnung, Erinnerung, Stummschalten |
| Grenzwerte | Platte 80 %, offline nach 5 Min., Sicherung 48 h, Zertifikat 14 Tage, > 25 Fehlanmeldungen in 24 h, Erinnerung alle 24 h | in der Oberfläche änderbar |
| Verbindung Agent → Plattform | HTTPS-Abfrage alle 15 s (Aufträge) bzw. 60 s (Bericht) statt Dauerverbindung | einfach, robust, keine Zusatzbibliothek auf den Kundenservern |
| Signaturen | HMAC-SHA256 je Server (Anfragen, Antworten, Aufträge), Zeitfenster 5 Min., Einmalwerte, Auftrags-Ablauf 10–15 Min., erledigte Aufträge merkt sich der Agent | gegenseitige Prüfung ohne Zusatzbibliotheken; Server-Geheimnisse aus Hauptschlüssel + Salz abgeleitet, nicht in der Datenbank |
| Rechte des Agenten | läuft als root (nötig für apt, Neustart, Docker), führt aber nur die fest eingebauten sechs Aktionen aus | Vorgabe „feste Liste“; die Plattform selbst hat keinen Zugang |
| Passwort zurücksetzen | Passwort liegt nach dem Zurücksetzen höchstens 30 Min. in der Plattform-Datenbank, wird beim ersten Anzeigen gelöscht, nie protokolliert | „nur einmal anzeigen“ |
| Zugriffsstatistik | Agent zählt je Stunde: Seitenaufrufe, App-Zugriffe, Scanner/Bots (aus dem Caddy-Protokoll, Einordnung nach Pfad, Kennung, Status), Anmeldungen, Fehlanmeldungen, App-Verbindungen (aus der Tabelle `protokoll`, nur Spalten id/zeitpunkt/aktion, nur lesend); übertragen werden nur Zahlen, keine IP-Adressen | keine Kundendaten |
| „Letztes Update“ | Änderungsdatum von `.installierte_version`; Ergebnis des letzten Laufs von `buchhaltung-update.service` (systemd) für „Update fehlgeschlagen“ | ohne Änderung am Kundenserver ermittelbar |
| Aktion „Update jetzt“ | startet `buchhaltung-update.service` (statt das Skript direkt) | derselbe Weg wie nachts, nie zwei Updates gleichzeitig, Ergebnis im Journal |
| Aktion „Sicherung erstellen“ | ruft im Container die Sicherungsfunktion der Buchhaltung auf (`rsb.backup.backup_erstellen`) und protokolliert dort `backup_manuell` | gleiche Sicherung wie die tägliche |
| Aktion „Systemupdates“ | `apt update && apt upgrade` in einer eigenen systemd-Einheit (`systemd-run`), höchstens 10 Min. Warten auf die apt-Sperre; wird der Agent dabei neu gestartet (needrestart), meldet er das Ergebnis danach nach | Ubuntu 24.04 startet nach Updates Dienste automatisch neu – ohne Trennung würde apt mitten im Lauf beendet |
| Aktion „Server neu starten“ | `shutdown -r +1` | Agent kann das Ergebnis vorher noch melden |
| Zertifikat | Prüfung von außen durch die Plattform (alle 6 h, bei Fehlern stündlich), inkl. Erreichbarkeit von `/version` | sieht, was Kunden sehen |
| Benutzer der Plattform | Anlegen per Konsolenbefehl; Zwei-Faktor beim ersten Anmelden Pflicht | wenige Benutzer, kein Selbstregistrieren |
| Bestätigung von Aktionen | Bestätigungsseite für jede Aktion; bei „Passwort zurücksetzen“ und „Server neu starten“ zusätzlich Servername eintippen | Schutz vor Fehlklicks |
| Datenbank | SQLite (WAL) im Docker-Volume, tägliche Sicherung per systemd-Timer | genügt weit über 20 Server, keine Extra-Kosten |
| Zugriffs-/Messdaten | Zugriffszähler 90 Tage, Messwerte nur aktueller Stand (Verlauf in Beszel) | schlank |
| Push-Nachrichten | nicht umgesetzt, Schnittstelle vorbereitet (`plattform/benachrichtigung.py`, z. B. ntfy) | Vorgabe „später evtl.“ |
| Weitere Anbieter/Terraform | nicht umgesetzt; Spalte `anbieter` je Server und Schnittstelle `plattform/anbieter/` | Vorgabe „vorsehen, nicht umsetzen“ |
| Einrichtung vom PC aus | Windows-EXE „Einrichtungs-Assistent“ (Python; Oberfläche in HTML im Design der Plattform über WebView2/pywebview, tkinter als Ersatz; mit PyInstaller in GitHub Actions gebaut, Download unter Releases). Sie meldet sich per SSH mit dem Root-Passwort aus dem IONOS-Kundenbereich an und führt dieselben Skripte aus wie die Anleitung | nur der Betreiber-PC hat (vorübergehend) SSH-Zugang; die Plattform selbst bekommt keinen Zugang zu den Kundenservern. Passwörter werden nicht gespeichert, SSH-Fingerabdrücke schon (Warnung bei Änderung) |
| Kundenserver-Test in CI | Attrappe (`ci/kunde-attrappe/`) statt der echten Buchhaltung | das Buchhaltungs-Repository wird nur gelesen, nicht verändert; Attrappe bildet Befehle, Dateien und Ausgaben nach |

Offene Punkte / Grenzen:

* Beszel richtet sich nur bei neuen Installationen selbst ein (das Konto legt Beszel beim allerersten Start an).
  Bei einer schon von Hand eingerichteten Beszel-Installation gelten weiter `BESZEL_SCHLUESSEL`/`BESZEL_TOKEN`.
* Die Aktion „Systemupdates“ spielt alle Updates ein (`apt upgrade`); einen Neustart löst sie nicht aus – „Neustart
  nötig“ zeigt die Übersicht.
* Die EXE ist nicht mit einem gekauften Zertifikat signiert; Windows SmartScreen fragt beim ersten Start nach
  („Weitere Informationen → Trotzdem ausführen“).
* Der Download-Link der EXE und das Einrichtungsskript zeigen auf den Branch `main`; das Repository braucht daher
  einen Haupt-Branch `main` (siehe Abschlussbericht im Chat).
* Der Ende-zu-Ende-Test bricht den eingeleiteten Server-Neustart sofort wieder ab (`shutdown -c`), um die
  Test-Maschine nicht neu zu starten.
