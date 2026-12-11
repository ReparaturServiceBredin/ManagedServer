# Server-Verwaltung – Einrichtung und Bedienung

Diese Anleitung führt Schritt für Schritt durch alles: Plattform-Server buchen, Plattform einrichten, Kundenserver
verbinden, Bedienung und Warnungen. Programmierkenntnisse sind nicht nötig. Sie brauchen nur ein Terminal
(Windows: „PowerShell“ oder „Windows-Terminal“, Mac: „Terminal“) und Befehle zum Einfügen.

> **Tipp:** Befehle in grauen Kästen markieren, kopieren und im Terminal mit Rechtsklick (Windows) bzw. ⌘V (Mac)
> einfügen, dann Enter drücken.

---

## Der einfache Weg: Einrichtungs-Assistent für Windows

Statt Befehle einzutippen, können Sie alles mit einem kleinen Programm auf Ihrem Windows-PC erledigen. Es
verbindet sich per SSH mit Ihren Servern (wie ein Terminal) und führt die Schritte dieser Anleitung für Sie aus.

**Herunterladen:**
[Server-Verwaltung-Assistent.exe](https://github.com/ReparaturServiceBredin/ManagedServer/releases/download/assistent/Server-Verwaltung-Assistent.exe)
(auf der Seite „Releases“ des Repositorys). Eine Installation ist nicht nötig: Doppelklick genügt.

> Beim ersten Start warnt Windows eventuell mit „Der Computer wurde durch Windows geschützt“. Das liegt daran,
> dass das Programm nicht mit einem gekauften Zertifikat signiert ist. Auf **„Weitere Informationen“** und dann auf
> **„Trotzdem ausführen“** klicken.

**Ablauf:** Das Programm sieht aus wie die Plattform. Beim allerersten Start zeigt es die Einrichtung mit drei
Schritten; ist die Plattform eingerichtet, öffnet es **gleich die Plattform selbst** (Übersicht aller Server mit
Auslastung, Verlauf, Warnungen und Aktionen). Zurück zur Einrichtung geht es dort oben links mit **„⚙ Einrichtung“**.

1. **Server für die Plattform wählen:** entweder ein eigener kleiner Server (Abschnitt
   [2](#2-plattform-server-buchen-ionos)) **oder ohne Mehrkosten einer Ihrer vorhandenen Kundenserver** (siehe
   [„Ohne zusätzlichen Server“](#ohne-zusätzlichen-server-plattform-neben-der-buchhaltung)). Aus dem
   IONOS-Kundenbereich brauchen Sie die **IP-Adresse** und das **Root-Passwort**.
2. Assistent starten. Oben IP-Adresse und Passwort des **Plattform-Servers** eintragen (Benutzer: `root`).
3. **„1 · Plattform“**: optional eine eigene Adresse (Abschnitt [3](#3-adresse-festlegen-dns-optional),
   leer lassen = kostenlose sslip.io-Adresse) und Ihre E-Mail für Warnungen eintragen → **„Plattform einrichten“**.
   Unten sehen Sie, was gerade passiert („Details anzeigen“ zeigt alles). Nach 5–10 Minuten erscheinen
   **Adresse, Benutzer, Erstpasswort, Beszel-Zugang und Hauptschlüssel**. Mit **„Als Datei speichern …“** oder
   „Kopieren“ sichern – das Erstpasswort wird nur dieses eine Mal angezeigt.
4. **„Zur Plattform →“**: Die Plattform erscheint im selben Fenster. Erste Anmeldung mit Zwei-Faktor:
   Abschnitt [5](#5-erste-anmeldung-mit-zwei-faktor). Mit „⚙ Einrichtung“ zurück zum Assistenten.
5. **„2 · E-Mail“**: Postfach für den Versand eintragen (bei IONOS: `smtp.ionos.de`, Port `587`, Ihre
   E-Mail-Adresse und deren Passwort) → **„Speichern“** → **„Test-E-Mail senden“**.
6. **„3 · Kundenserver“**: Name des Kunden, IP-Adresse und Root-Passwort des **Kundenservers** →
   **„Kundenserver verbinden“**. Für jeden Kunden wiederholen. Nach etwa einer Minute erscheint der Server in der
   Plattform – mit allen Messwerten und dem Verlauf. Erneut verbinden ist gefahrlos (aktualisiert den Agenten).
   In der Plattform führt auch „Server hinzufügen“ → „Im Assistenten verbinden“ hierher.

**Mehr ist nicht zu tun.** Auslastung (CPU, Arbeitsspeicher, Festplatte, Netzwerk) mit Verlauf, Buchhaltungs-Version,
Updates, Sicherungen, Zertifikat, Zugriffe und Warnungen funktionieren sofort, sobald ein Server verbunden ist.
Auch Beszel (zusätzliche Diagramme) richtet sich selbst ein.

**Gut zu wissen:**

* **Passwörter werden nicht gespeichert** – nur IP-Adressen und Namen, damit Sie sie nicht neu eintippen müssen
  (in `%APPDATA%\Server-Verwaltung`). Die Anmeldung an der Plattform im Fenster „Plattform öffnen“ bleibt wie im
  Browser bis zu 8 Stunden bestehen.
* Der Assistent merkt sich den „Fingerabdruck“ jedes Servers. Meldet sich ein Server später mit einem anderen
  Fingerabdruck, warnt der Assistent. Das ist normal, wenn Sie den Server neu installiert haben (dann „Ja“
  klicken) – sonst abbrechen.
* Das Fenster nutzt die Anzeige von Microsoft Edge (WebView2), die bei Windows 10 und 11 dabei ist. Fehlt sie,
  öffnet sich automatisch eine schlichtere Ansicht mit denselben Funktionen.
* Die Plattform aktualisieren: einfach erneut **„Plattform einrichten“** drücken.
* Unten im Fenster sehen Sie, was gerade auf dem Server passiert. Bei einem Fehler steht dort, was schiefging.
* Der Assistent wird bei jeder Änderung automatisch neu gebaut und auf einem frischen Windows geprüft.

Die folgenden Abschnitte erklären dieselben Schritte zum Selbermachen im Terminal und die Bedienung der Plattform.

---

## Inhalt

1. [Was ist was?](#1-was-ist-was)
2. [Plattform-Server buchen (IONOS)](#2-plattform-server-buchen-ionos)
3. [Adresse festlegen (DNS, optional)](#3-adresse-festlegen-dns-optional)
4. [Plattform einrichten](#4-plattform-einrichten)
5. [Erste Anmeldung mit Zwei-Faktor](#5-erste-anmeldung-mit-zwei-faktor)
6. [Warnungen einstellen (E-Mail)](#6-warnungen-einstellen-e-mail)
7. [Verlauf und Beszel (Diagramme)](#7-verlauf-und-beszel-diagramme)
8. [Kundenserver verbinden](#8-kundenserver-verbinden)
9. [Bedienung](#9-bedienung)
10. [Pflege: Updates, Sicherungen, Benutzer](#10-pflege-updates-sicherungen-benutzer)
11. [Wenn etwas nicht klappt](#11-wenn-etwas-nicht-klappt)
12. [Sicherheit – was die Plattform darf und was nicht](#12-sicherheit--was-die-plattform-darf-und-was-nicht)

---

## 1. Was ist was?

| Begriff | Bedeutung |
|---|---|
| **Kundenserver** | Je ein IONOS-Server pro Kunde, auf dem die Buchhaltung läuft (eingerichtet mit `server-einrichten.sh`). |
| **Plattform** | Diese Server-Verwaltung. Läuft am besten auf einem **eigenen, kleinen Server** – oder ohne Mehrkosten mit auf einem Kundenserver (siehe unten). |
| **Agent** | Kleines Programm auf jedem Kundenserver. Es meldet sich jede Minute bei der Plattform und fragt alle 15 Sekunden, ob Aufträge vorliegen. |
| **Beszel** | Fertiges Werkzeug für Diagramme (CPU, Arbeitsspeicher, Festplatte, Netzwerk über Tage und Wochen). Läuft mit auf dem Plattform-Server. |
| **Wächter** | Teil der Plattform, der jede Minute prüft, ob etwas nicht stimmt, und dann eine E-Mail schickt. |

Die Verbindung geht **immer vom Kundenserver zur Plattform** – auf den Kundenservern wird kein Port geöffnet und die
Plattform hat keinen Zugang zu ihnen. Sie kann nur sechs fest eingebaute Aktionen anstoßen (siehe Abschnitt 12).

**Kosten:** ein kleiner IONOS-VPS (z. B. „VPS XS“ oder „VPS S“, etwa 1–4 € im Monat). Alle Programme sind kostenlos.
Für 20 oder mehr Kundenserver reicht derselbe kleine Server.

### Ohne zusätzlichen Server: Plattform neben der Buchhaltung

Wer (vorerst) keinen Server buchen möchte, richtet die Plattform auf einem vorhandenen Kundenserver ein. Der
Assistent erkennt die Buchhaltung und fragt nach; per Befehl: `NEBEN_BUCHHALTUNG=1` vor das Einrichtungsskript.

- **Der Kunde merkt nichts:** Die Buchhaltung bleibt unter ihrer Adresse unverändert erreichbar. Die Plattform
  bekommt eine eigene Adresse (`verwaltung.<IP>.sslip.io` bzw. `verwaltung.<Ihre Domain>`), die der Kunde nicht kennt.
- Technisch: Der vorhandene Webserver (Caddy) der Buchhaltung bedient zusätzlich die Plattform-Adresse – über eine
  eigene Datei `/etc/caddy/verwaltung.caddy`, die mit einer einzigen `import`-Zeile eingebunden wird. Caddy prüft die
  Einstellung vorher; lehnt er sie ab, wird nichts geändert. Schreibt das Buchhaltungs-Skript sein Caddyfile neu,
  wird die Zeile automatisch wieder ergänzt.
- Zusätzlicher Bedarf: etwa 300–400 MB Arbeitsspeicher.
- **Nachteil:** Fällt genau dieser Server aus, kann die Plattform darüber keine Warnung schicken. Später lässt sich
  die Plattform jederzeit auf einen eigenen Server umziehen (Abschnitt 10, „Sicherung der Plattform“).

---

## 2. Plattform-Server buchen (IONOS)

1. Im IONOS-Kundenbereich unter **Server & Cloud** einen neuen **VPS** bestellen. Die kleinste Größe reicht
   (1 vCore, 1 GB RAM, 10 GB Speicher), komfortabler sind 2 GB RAM.
2. Als Betriebssystem **Ubuntu 24.04** (oder neuer) wählen.
3. Nach der Bereitstellung stehen im Kundenbereich die **IP-Adresse** und das **root-Passwort** (oder Sie hinterlegen
   einen SSH-Schlüssel).
4. In der IONOS-Firewall des Servers (Kundenbereich → Server → Netzwerk → Firewall-Richtlinien) müssen die Ports
   **22, 80 und 443** offen sein. Das ist meist schon voreingestellt.

---

## 3. Adresse festlegen (DNS, optional)

Sie haben zwei Möglichkeiten:

* **Ohne eigene Domain (am einfachsten):** Nichts tun. Die Plattform bekommt automatisch eine kostenlose Adresse
  aus der IP, z. B. `https://203-0-113-10.sslip.io`, und Beszel `https://beszel.203-0-113-10.sslip.io`.
* **Mit eigener Subdomain**, z. B. `verwaltung.omikronconsulting.de`: Im IONOS-Kundenbereich unter **Domains & SSL →
  DNS** zwei Einträge vom **Typ A** anlegen, die beide auf die IP-Adresse des Plattform-Servers zeigen:
  * `verwaltung` → IP-Adresse
  * `beszel.verwaltung` → IP-Adresse

  Es kann bis zu einer Stunde dauern, bis die Einträge wirken.

---

## 4. Plattform einrichten

1. Am Plattform-Server anmelden (IP-Adresse aus Schritt 2 einsetzen):

   ```bash
   ssh root@203.0.113.10
   ```

2. Einrichtungsskript herunterladen und starten:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/ReparaturServiceBredin/ManagedServer/main/skripte/plattform-einrichten.sh -o plattform-einrichten.sh
   ```

   ```bash
   bash plattform-einrichten.sh
   ```

3. Das Skript fragt nach:
   * **Adresse** – eigene Subdomain aus Schritt 3 eintippen oder **leer lassen** (dann sslip.io-Adresse).
   * **E-Mail-Adresse für Warnungen** – an diese Adresse gehen die Warnungen.
   * **E-Mail-Versand jetzt einrichten?** – mit `j` die Zugangsdaten eines Postfachs eingeben (siehe Abschnitt 6) oder
     `n` und später nachholen.

4. Nach einigen Minuten steht am Ende:

   ```
   Plattform:          https://verwaltung.omikronconsulting.de
     Benutzer: admin
     Passwort: Xy7…
   ```

   **Benutzer und Passwort notieren!** Das Passwort wird nur dieses eine Mal angezeigt.

Das Skript hat damit eingerichtet: automatische Sicherheitsupdates, Firewall (nur SSH, HTTP, HTTPS), Docker, die
Plattform mit HTTPS-Zertifikat, Beszel und eine tägliche Sicherung der Plattform-Datenbank.

> **Wichtig – Hauptschlüssel sichern:** In der Datei `/opt/verwaltung/.env` steht der Eintrag
> `PLATTFORM_SCHLUESSEL=…`. Diesen Wert zusätzlich sicher aufbewahren (z. B. im Passwortmanager). Ohne ihn müssen nach
> einer Wiederherstellung alle Kundenserver neu verbunden werden. Anzeigen mit:
> `grep PLATTFORM_SCHLUESSEL /opt/verwaltung/.env`

---

## 5. Erste Anmeldung mit Zwei-Faktor

1. Die Adresse der Plattform im Browser öffnen und mit `admin` und dem Passwort anmelden.
2. Beim ersten Mal erscheint **„Zwei-Faktor-Anmeldung einrichten“**:
   * Auf dem Handy eine Authenticator-App installieren (z. B. Google Authenticator, Microsoft Authenticator, 2FAS
     oder Aegis).
   * In der App „Konto hinzufügen“ → „QR-Code scannen“ und den QR-Code auf dem Bildschirm scannen.
   * Den 6-stelligen Code aus der App eingeben → **Bestätigen und anmelden**.
3. Ab jetzt fragt die Plattform bei jeder Anmeldung nach Passwort **und** Code.
4. Empfehlung: Oben rechts auf den Benutzernamen klicken und ein eigenes, langes Passwort setzen.

**Schutz gegen Erraten:** Nach 5 falschen Versuchen ist der Zugang 15 Minuten gesperrt, nach 20 falschen Versuchen von
derselben Internet-Adresse ebenfalls. Jede Anmeldung steht im Protokoll. Nach 8 Stunden wird man automatisch
abgemeldet.

---

## 6. Warnungen einstellen (E-Mail)

### Welche Warnungen gibt es?

| Warnung | Wann? (Standard) |
|---|---|
| Server nicht erreichbar | Agent hat sich 5 Minuten nicht gemeldet (Server aus, Netzwerkproblem) |
| Buchhaltung antwortet nicht | Server läuft, aber das Buchhaltungs-Programm antwortet nicht |
| Festplatte fast voll | mehr als 80 % belegt |
| Update fehlgeschlagen | das letzte Buchhaltungs-Update (nachts oder per Knopf) ist gescheitert – die alte Version läuft weiter |
| HTTPS-Zertifikat | läuft in weniger als 14 Tagen ab oder ist von außen nicht erreichbar/ungültig |
| Keine aktuelle Sicherung | letzte Sicherung älter als 48 Stunden |
| Viele fehlgeschlagene Anmeldungen | mehr als 25 in 24 Stunden (jemand versucht vielleicht, Passwörter zu erraten) |

Sie erhalten **eine Sammel-E-Mail** mit allen neuen Warnungen, eine **Erinnerung** nach 24 Stunden, falls die Warnung
noch besteht, und eine **Entwarnung**, sobald sie behoben ist.

### E-Mail-Versand einrichten

Die Zugangsdaten des Postfachs stehen (nicht in der Oberfläche, sondern aus Sicherheitsgründen) in der Datei
`/opt/verwaltung/.env` auf dem Plattform-Server. Für ein **IONOS-Postfach**:

1. Am Plattform-Server anmelden (`ssh root@…`) und die Datei öffnen:

   ```bash
   nano /opt/verwaltung/.env
   ```

2. Diese Zeilen ausfüllen (Beispiel):

   ```
   SMTP_HOST=smtp.ionos.de
   SMTP_PORT=587
   SMTP_VERSCHLUESSELUNG=starttls
   SMTP_BENUTZER=warnungen@omikronconsulting.de
   SMTP_PASSWORT=das-passwort-des-postfachs
   SMTP_ABSENDER=Server-Verwaltung <warnungen@omikronconsulting.de>
   WARN_EMPFAENGER=ich@omikronconsulting.de
   ```

   Speichern mit **Strg + O**, Enter, Beenden mit **Strg + X**.

3. Plattform neu starten, damit die Werte gelten:

   ```bash
   cd /opt/verwaltung && docker compose up -d
   ```

4. In der Plattform unter **Einstellungen → Test-E-Mail senden** prüfen, ob die E-Mail ankommt.

### Grenzwerte und Empfänger ändern

Unter **Einstellungen** lassen sich die Empfänger (mehrere mit Komma) und alle Grenzwerte ändern, z. B. „Festplatte
mehr als 85 %“. Gilt sofort.

### Server vorübergehend stumm schalten

Bei geplanten Arbeiten (z. B. Umzug eines Kunden) auf dem Server: **Server → „Name, Notiz, Stummschalten“ → Warn-E-Mails
stumm schalten** (2 Stunden, 1 Tag, 1 Woche). Die Warnungen erscheinen weiter in der Oberfläche, nur die E-Mails
entfallen.

### Push-Nachrichten aufs Handy (später)

Ist vorbereitet, aber noch nicht eingebaut (siehe Abschlussbericht in `PLAN.md`). Übergangsweise: E-Mail-Benachrichtigung
der Mail-App auf dem Handy für den Absender einschalten.

---

## 7. Verlauf und Beszel (Diagramme)

**Es ist nichts einzurichten.**

* **In der Plattform:** Auf einen Server klicken → Abschnitt **„Verlauf“** mit Diagrammen für CPU,
  Arbeitsspeicher, Festplatte und Netzwerk (6 Stunden, 24 Stunden, 7 Tage, 30 Tage). Ein Messpunkt pro Minute;
  mit der Maus über ein Diagramm fahren zeigt die Werte. In der Übersicht zeigt eine kleine Linie unter der CPU die
  letzten 6 Stunden.
* **Beszel** (zusätzliche, ausführlichere Diagramme) richtet sich beim Einrichten der Plattform selbst ein: Das
  Einrichtungsskript legt ein Beszel-Konto an (`BESZEL_BENUTZER`/`BESZEL_PASSWORT` in `/opt/verwaltung/.env`,
  auch im Fenster nach der Einrichtung angezeigt), die Plattform holt sich damit Schlüssel und Token, und jeder
  neu verbundene Kundenserver bekommt den Beszel-Agenten automatisch. Anmelden unter
  `https://beszel.<Ihre Plattform-Adresse>` (Link „Verlauf (Beszel)“ oben in der Plattform).

> **Ältere Installationen**, bei denen Beszel noch von Hand eingerichtet wurde: Schlüssel und Universal-Token
> weiter in `.env` als `BESZEL_SCHLUESSEL`/`BESZEL_TOKEN` eintragen (Beszel → Einstellungen → Tokens &
> Fingerprints, Token „dauerhaft“) und `cd /opt/verwaltung && docker compose up -d`. Schon verbundene Server holen
> Beszel nach, wenn man das Agent-Installationsskript ohne Code erneut ausführt (Abschnitt 10).

---

## 8. Kundenserver verbinden

Voraussetzung: Der Kundenserver ist mit dem Einrichtungsskript der Buchhaltung (`server-einrichten.sh`) eingerichtet.

1. In der Plattform **Server hinzufügen** öffnen, einen Namen eingeben (z. B. den Kundennamen) → **Einmal-Code
   erzeugen**.
2. Die Plattform zeigt einen fertigen Befehl, z. B.

   ```
   curl -fsSL https://verwaltung.omikronconsulting.de/agent/installieren.sh | sudo bash -s -- ABCD-EFGH-JKLM
   ```

   Mit **Befehl kopieren** in die Zwischenablage übernehmen.
3. Am **Kundenserver** anmelden (`ssh root@<IP des Kundenservers>`) und den Befehl einfügen.
4. Nach etwa einer Minute erscheint der Server in der Übersicht.

Der Einmal-Code gilt 24 Stunden und nur für einen Server. Nicht benutzte Codes lassen sich unter „Server hinzufügen“
ungültig machen.

Auf dem Kundenserver ändert sich dabei: ein Dienst `plattform-agent` (und ggf. `beszel-agent`) kommt dazu. Firewall,
Buchhaltung und Daten bleiben unverändert.

---

## 9. Bedienung

### Übersicht

Eine Zeile pro Server. Die Seite aktualisiert sich jede Minute.

| Spalte | Bedeutung |
|---|---|
| Status | **online** (grün), **offline** (rot, Zeile rot hinterlegt) oder **wartet** (noch keine Meldung) |
| Buchhaltung | laufende Version; rot „antwortet nicht“, wenn das Programm hängt |
| Letztes Update | Datum des letzten erfolgreichen Buchhaltungs-Updates; rot, wenn der letzte Versuch scheiterte |
| Letzte Sicherung | wann die letzte tägliche Sicherung entstand |
| CPU / Arbeitsspeicher / Festplatte | aktuelle Auslastung; Linie = CPU der letzten 6 Stunden (Verlauf: Server anklicken) |
| Netzwerk ↓ / ↑ | aktueller Datenverkehr (empfangen / gesendet) |
| Zertifikat | Tage bis zum Ablauf des HTTPS-Zertifikats (erneuert sich normalerweise selbst ~30 Tage vorher) |
| Anmeldungen 24 h | erfolgreiche / fehlgeschlagene Anmeldungen in der Buchhaltung |
| Zugriffe 24 h | echte Zugriffe (Browser und App) / Scanner und Bots aus dem Internet |
| Systemupdates | Anzahl ausstehender Ubuntu-Updates (Sicherheitsupdates spielt der Server nachts ohnehin selbst ein) |
| Neustart nötig | „ja“, wenn Ubuntu nach Updates einen Neustart braucht |
| Warnungen | Anzahl offener Warnungen |

**Scanner/Bots** sind automatische Abrufe, die das ganze Internet nach Schwachstellen absuchen (z. B. nach
`/wp-login.php`). Das ist normal und harmlos. Bedenklich sind nur viele **fehlgeschlagene Anmeldungen**.

### Serverdetails

Ein Klick auf den Servernamen zeigt alle Einzelheiten, offene Warnungen, die Aktionen und die Zugriffe der letzten
7 Tage (Diagramm und Tabelle).

### Aktionen

| Knopf | Was passiert |
|---|---|
| Buchhaltung jetzt aktualisieren | wie das nächtliche Update: Sicherung → neue Version → bei Fehler zurück zur alten |
| Buchhaltung neu starten | startet das Programm neu (≈ 30 Sekunden) |
| Sicherung erstellen | sofortige vollständige Sicherung auf dem Server |
| Inhaber-Passwort zurücksetzen | neues Passwort, wird **genau einmal** angezeigt (siehe unten) |
| Systemupdates einspielen | alle ausstehenden Ubuntu-Updates |
| Server neu starten | Neustart nach einer Minute, Buchhaltung startet danach selbst |

Jede Aktion zeigt erst eine Erklärung und fragt nach Bestätigung. Bei den roten Knöpfen muss zusätzlich der
Servername eingetippt werden. Danach öffnet sich eine Seite, die den Fortschritt zeigt (aktualisiert sich alle
5 Sekunden) und am Ende das Ergebnis und die Ausgabe. Pro Server läuft immer nur eine Aktion. Ist ein Server offline,
verfällt der Auftrag nach 10–15 Minuten von selbst.

**Neues Inhaber-Passwort:** Nach dem Zurücksetzen erscheint „Passwort jetzt anzeigen“. Ein Klick zeigt es **einmal**
an – danach ist es auf der Plattform gelöscht. Wird es nicht innerhalb von 30 Minuten abgerufen, verfällt es
ebenfalls. Dem Kunden am besten telefonisch mitteilen. Bei der Anmeldung in der Buchhaltung bleibt der Benutzername
leer.

### Protokoll

Unter **Protokoll** steht, wer wann was gemacht hat und mit welchem Ergebnis: Anmeldungen an der Plattform, jede
angeforderte Aktion, jedes Ergebnis, neue und entfernte Server, geänderte Einstellungen, nicht zustellbare Warnungen.
Filter nach Server ist möglich. Das neue Passwort steht nie im Protokoll.

### Server umbenennen, Notiz, entfernen

Auf der Serverseite **„Name, Notiz, Stummschalten, Entfernen“**. Beim Entfernen verliert der Agent sofort seinen
Zugang. Auf dem Kundenserver selbst den Agenten dann so entfernen (die Buchhaltung bleibt unberührt):

```bash
sudo plattform-agent-entfernen
```

---

## 10. Pflege: Updates, Sicherungen, Benutzer

### Plattform aktualisieren

Am Plattform-Server das Einrichtungsskript erneut ausführen – gefahrlos, Daten und Einstellungen bleiben:

```bash
bash plattform-einrichten.sh
```

### Agent auf einem Kundenserver aktualisieren (oder Beszel nachrüsten)

Am Kundenserver den Befehl aus Abschnitt 8 **ohne Code** ausführen:

```bash
curl -fsSL https://verwaltung.omikronconsulting.de/agent/installieren.sh | sudo bash
```

### Sicherung der Plattform

Jede Nacht um 2:15 Uhr sichert der Plattform-Server seine Datenbank nach `/opt/verwaltung/sicherungen` (die letzten
14 Tage). Sofort sichern: `verwaltung-sicherung`. Es lohnt sich, zusätzlich eine IONOS-Server-Sicherung (Snapshot)
einzuschalten.

**Wiederherstellen** auf einem neuen Plattform-Server: Plattform wie in Abschnitt 4 einrichten, die alte
`.env`-Datei (mit dem **alten Hauptschlüssel**) nach `/opt/verwaltung/.env` kopieren, dann:

```bash
cd /opt/verwaltung && docker compose down
gunzip -c sicherungen/plattform_DATUM.db.gz > daten/plattform/plattform.db
chown 1000:1000 daten/plattform/plattform.db
docker compose up -d
```

Ändert sich dabei die Adresse der Plattform, auf jedem Kundenserver in `/etc/plattform-agent/agent.conf` den Eintrag
`plattform_url` anpassen und `systemctl restart plattform-agent` ausführen.

### Weitere Benutzer, Zugang verloren

Am Plattform-Server im Ordner `/opt/verwaltung`:

| Aufgabe | Befehl |
|---|---|
| weiteren Benutzer anlegen (zeigt Passwort) | `docker compose exec plattform python -m plattform.cli benutzer-anlegen anna` |
| Handy verloren: Zwei-Faktor zurücksetzen | `docker compose exec plattform python -m plattform.cli zweifaktor-zuruecksetzen anna` |
| Passwort vergessen | `docker compose exec plattform python -m plattform.cli passwort-zuruecksetzen anna` |
| Sperre aufheben | `docker compose exec plattform python -m plattform.cli entsperren anna` |
| Benutzer auflisten | `docker compose exec plattform python -m plattform.cli benutzer` |

---

## 11. Wenn etwas nicht klappt

| Problem | Lösung |
|---|---|
| Plattform-Seite lädt nicht / Zertifikatsfehler | DNS-Einträge prüfen (Abschnitt 3); `cd /opt/verwaltung && docker compose logs caddy --tail 30` |
| Server bleibt „wartet“ oder „offline“ | Am Kundenserver: `systemctl status plattform-agent` und `journalctl -u plattform-agent -n 30`. „Signatur ungültig“ → Hauptschlüssel wurde geändert, Server neu verbinden. „Zeit … ungültig“ → Uhrzeit des Servers falsch (`timedatectl`). |
| Agent-Installation: „Anmeldung abgelehnt“ | Code abgelaufen oder schon benutzt – neuen Code erzeugen |
| Keine Warn-E-Mails | Einstellungen → Test-E-Mail senden; Fehlermeldung beachten; im Protokoll nach „Warnung nicht versendet“ suchen |
| Aktion bleibt „wartet auf den Server“ | Server offline? Der Auftrag verfällt nach 10–15 Minuten von selbst |
| Beszel zeigt keine Server | Protokoll der Plattform: Eintrag „Beszel automatisch verbunden“? Am Kundenserver `systemctl status beszel-agent`; Agent-Skript ohne Code erneut ausführen |
| Protokolle der Plattform | `cd /opt/verwaltung && docker compose logs --tail 100` |

---

## 12. Sicherheit – was die Plattform darf und was nicht

* **Keine eingehenden Verbindungen zu den Kundenservern.** Die Agenten melden sich selbst per HTTPS bei der
  Plattform; dort wird kein Port geöffnet, kein SSH-Schlüssel hinterlegt, kein Root-Zugang eingerichtet.
* **Feste Liste erlaubter Aktionen.** Der Agent führt nur die sechs Aktionen aus Abschnitt 9 aus. Diese Liste steht im
  Agenten selbst. Selbst wer die Plattform übernehmen würde, könnte keine beliebigen Befehle auf den Kundenservern
  ausführen.
* **Jeder Server hat ein eigenes Geheimnis.** Alle Nachrichten in beide Richtungen und jeder Auftrag sind damit
  signiert (HMAC-SHA256), mit Zeitstempel, Einmalwert und Ablaufzeit. Ein Auftrag für Server A wird von Server B
  abgelehnt, ein Auftrag wird nie zweimal ausgeführt. Die Geheimnisse stehen nicht in der Datenbank, sondern werden aus
  dem Hauptschlüssel berechnet.
* **Keine Kundendaten.** Übertragen werden nur Messwerte, Versionsnummern, Datum und Größe der Sicherungen und
  Zählerstände (Anzahl Anmeldungen, Fehlanmeldungen, Seitenaufrufe, Scanner je Stunde) – keine Namen, keine
  Benutzernamen, keine IP-Adressen, keine Buchhaltungsdaten. Die einzige Ausnahme ist das neue Inhaber-Passwort nach
  „Passwort zurücksetzen“: Es liegt höchstens 30 Minuten auf der Plattform und wird nach dem einmaligen Anzeigen
  gelöscht.
* **Anmeldung** nur mit Passwort und Zwei-Faktor-Code, Sperre nach Fehlversuchen, nur HTTPS, Schutz gegen
  untergeschobene Formulare (CSRF), Protokoll aller Anmeldungen.
* **Zugangsdaten** (Hauptschlüssel, Postfach-Passwort) stehen nur in `/opt/verwaltung/.env` auf dem Plattform-Server
  (nur für root lesbar), nie im Repository.
