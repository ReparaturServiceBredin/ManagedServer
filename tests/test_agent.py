import json
import sqlite3
import time
from pathlib import Path

import pytest

from conftest import agent
from plattform import signatur


def test_signaturen_gleich_auf_beiden_seiten():
    k = b'{"a":1}'
    assert agent.anfrage_signieren("g", "POST", "/p", "1", "n", k) == signatur.anfrage_signieren("g", "POST", "/p", "1", "n", k)
    assert agent.antwort_signatur("g", "n", k) == signatur.antwort_signatur("g", "n", k)
    a = {"id": 1, "server_id": 2, "aktion": "x", "erstellt": "e", "gueltig_bis": "g"}
    assert agent.auftrag_signatur("g", a) == signatur.auftrag_signatur("g", a)


def test_aktionsliste_identisch():
    from plattform.aktionen import AKTIONEN
    assert set(AKTIONEN) == set(agent.ERLAUBTE_AKTIONEN)


def test_unerlaubte_aktion_wird_nie_ausgefuehrt(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(agent, "befehl", lambda *a, **k: aufrufe.append(a) or (0, ""))
    assert agent.aktion_ausfuehren("rm -rf /", agent.STANDARD_PFADE)[0] is False
    assert aufrufe == []


def test_auftrag_mit_fremder_aktion_trotz_gueltiger_signatur():
    a = {"id": 5, "server_id": 1, "aktion": "beliebiger_befehl", "erstellt": "x",
         "gueltig_bis": "2999-01-01T00:00:00+00:00"}
    a["sig"] = agent.auftrag_signatur("g", a)
    ok, grund = agent.auftrag_pruefen("g", 1, a, [])
    assert not ok and "nicht erlaubt" in grund


def test_abgelaufener_auftrag():
    a = {"id": 5, "server_id": 1, "aktion": "container_neustart", "erstellt": "x",
         "gueltig_bis": "2000-01-01T00:00:00+00:00"}
    a["sig"] = agent.auftrag_signatur("g", a)
    assert agent.auftrag_pruefen("g", 1, a, []) == (False, "Auftrag ist abgelaufen")


def test_passwort_wird_aus_ausgabe_gelesen(monkeypatch):
    ausgabe = ("\nNeues Passwort für die Anmeldung (Benutzername leer lassen):\n\n    Ab3dEf7hJk9mNp2q\n\n"
               "Bitte dem Kunden sicher mitteilen (z. B. per Telefon) und nach der Anmeldung unter\n")
    monkeypatch.setattr(agent, "befehl", lambda *a, **k: (0, ausgabe))
    ok, meldung, geheim = agent.aktion_ausfuehren("passwort_zuruecksetzen", agent.STANDARD_PFADE)
    assert ok and geheim == "Ab3dEf7hJk9mNp2q" and "Ab3d" not in meldung
    monkeypatch.setattr(agent, "befehl", lambda *a, **k: (1, "Fehler mit    Ab3dEf7hJk9mNp2q"))
    ok, meldung, geheim = agent.aktion_ausfuehren("passwort_zuruecksetzen", agent.STANDARD_PFADE)
    assert not ok and geheim is None and "Ab3d" not in meldung


@pytest.mark.parametrize("uri, ua, status, erwartet", [
    ("/", "Mozilla/5.0 (Windows NT 10.0)", 200, "echt"),
    ("/kunden", "Mozilla/5.0 (iPhone)", 302, "echt"),
    ("/static/app.css", "Mozilla/5.0", 200, None),
    ("/version", "Mozilla/5.0", 200, None),
    ("/", "Mozilla/5.0", 304, None),
    ("/kunden", "Buchhaltung-App/2.0 (Windows)", 200, "app"),
    ("/wp-login.php", "Mozilla/5.0", 404, "bot"),
    ("/.env", "Mozilla/5.0", 404, "bot"),
    ("/", "", 200, "bot"),
    ("/", "Mozilla/5.0 (compatible; Googlebot/2.1)", 200, "bot"),
    ("/", "zgrab/0.x", 400, "bot"),
    ("/gibtsnicht", "Mozilla/5.0", 404, "bot"),
])
def test_zugriffe_einordnen(uri, ua, status, erwartet):
    eintrag = {"status": status, "request": {"uri": uri, "headers": {"User-Agent": [ua]} if ua else {}}}
    assert agent.zugriff_einordnen(eintrag) == erwartet


def _zeile(ts, uri="/", ua="Mozilla/5.0", status=200):
    return json.dumps({"ts": ts, "status": status, "request": {"uri": uri, "remote_ip": "1.2.3.4",
                                                               "headers": {"User-Agent": [ua]}}}) + "\n"


def test_caddy_log_inkrementell_und_rotation(tmp_path):
    log = tmp_path / "zugriffe.log"
    jetzt = time.time()
    log.write_text(_zeile(jetzt) + _zeile(jetzt, "/wp-admin") + '{"unvollst')
    zustand = {}
    agent.caddy_log_lesen(log, zustand, jetzt)
    stunde = agent.stunde_utc(jetzt)
    assert zustand["stunden"][stunde] == {"seitenaufrufe": 1, "scanner": 1}
    with log.open("a") as f:
        f.write('ändig"}\n' + _zeile(jetzt))
    agent.caddy_log_lesen(log, zustand, jetzt)
    assert zustand["stunden"][stunde]["seitenaufrufe"] == 2
    # Rotation: neue, kleinere Datei → von vorn lesen
    log.unlink()
    log.write_text(_zeile(jetzt, "/.git/config"))
    agent.caddy_log_lesen(log, zustand, jetzt)
    assert zustand["stunden"][stunde]["scanner"] == 2
    # Sehr alte Einträge werden ignoriert
    log.write_text(log.read_text() + _zeile(jetzt - 30 * 86400))
    agent.caddy_log_lesen(log, zustand, jetzt)
    assert len(zustand["stunden"]) == 1


def test_protokoll_der_buchhaltung_zaehlen(tmp_path):
    pfad = tmp_path / "buchhaltung.db"
    con = sqlite3.connect(pfad)
    con.execute("CREATE TABLE protokoll (id INTEGER PRIMARY KEY, zeitpunkt TEXT, benutzer TEXT, aktion TEXT, "
                "objekt TEXT, objekt_id INTEGER, details TEXT, hash_vorher TEXT, hash TEXT)")
    from datetime import datetime
    jetzt = datetime.now().isoformat(timespec="seconds")
    for aktion in ("anmeldung", "anmeldung", "anmeldung_fehlgeschlagen", "app_verbindung", "kunde_angelegt"):
        con.execute("INSERT INTO protokoll (zeitpunkt, benutzer, aktion, details, hash_vorher, hash) "
                    "VALUES (?,?,?,?,?,?)", (jetzt, "inhaber", aktion, '{"adresse": "1.2.3.4"}', "0", "0"))
    con.commit()
    zustand = {}
    agent.protokoll_lesen(str(pfad), zustand)
    werte = list(zustand["stunden"].values())[0]
    assert werte == {"anmeldungen": 2, "fehlanmeldungen": 1, "app_verbindungen": 1}
    # Nur neue Einträge beim nächsten Mal
    con.execute("INSERT INTO protokoll (zeitpunkt, benutzer, aktion, hash_vorher, hash) VALUES (?,?,?,?,?)",
                (jetzt, "x", "anmeldung_fehlgeschlagen", "0", "0"))
    con.commit()
    agent.protokoll_lesen(str(pfad), zustand)
    assert list(zustand["stunden"].values())[0]["fehlanmeldungen"] == 2
    # Weder Benutzernamen noch Adressen landen im Zustand
    assert "inhaber" not in json.dumps(zustand) and "1.2.3.4" not in json.dumps(zustand)


def test_messwerte_aus_proc(tmp_path):
    proc = tmp_path / "proc"
    (proc / "net").mkdir(parents=True)
    (proc / "stat").write_text("cpu  100 0 100 800 0 0 0 0 0 0\n")
    (proc / "meminfo").write_text("MemTotal:  1000 kB\nMemFree: 100 kB\nMemAvailable:  400 kB\n")
    (proc / "uptime").write_text("12345.6 999\n")
    (proc / "net" / "dev").write_text("Inter-|\n face |\n    lo: 999 0 0 0 0 0 0 0 999 0\n"
                                     "  eth0: 1000 5 0 0 0 0 0 0 2000 5 0 0 0 0 0 0\n"
                                     "docker0: 50 0 0 0 0 0 0 0 50 0\n")
    vorher = agent.cpu_zeiten(proc)
    (proc / "stat").write_text("cpu  150 0 150 900 0 0 0 0 0 0\n")
    assert agent.cpu_prozent(proc, vorher, agent.cpu_zeiten(proc)) == 50.0
    assert agent.arbeitsspeicher(proc) == (1024000, 614400)
    assert agent.netzwerk_zaehler(proc) == (1000, 2000)
    assert agent.laufzeit(proc) == 12345


def test_adresse_aus_caddyfile(tmp_path):
    datei = tmp_path / "Caddyfile"
    datei.write_text("{\n\temail a@b.de\n}\n\nbuchhaltung.kunde.de {\n\tencode gzip\n\treverse_proxy 127.0.0.1:5000\n}\n")
    assert agent.adresse_aus_caddyfile(datei) == "buchhaltung.kunde.de"
    datei.write_text("1-2-3-4.sslip.io {\n\tencode gzip\n\tlog {\n\t\toutput file x\n\t}\n}\n")
    assert agent.adresse_aus_caddyfile(datei) == "1-2-3-4.sslip.io"


def test_buchhaltung_status_aus_dateien(tmp_path, monkeypatch):
    bh = tmp_path / "buchhaltung"
    (bh / "daten" / "backups").mkdir(parents=True)
    (bh / ".installierte_version").write_text("v2.3.0\n")
    (bh / "daten" / "backups" / "backup_2026-12-10_020000.zip").write_bytes(b"x" * 10)
    monkeypatch.setattr(agent, "buchhaltung_version_abfragen", lambda url=None: (True, "2.3.0", "heute"))
    monkeypatch.setattr(agent, "container_status", lambda: ("running", "healthy"))
    monkeypatch.setattr(agent, "update_dienst_status", lambda: None)
    s = agent.buchhaltung_status({**agent.STANDARD_PFADE, "buchhaltung": str(bh),
                                  "sicherungen_update": str(tmp_path / "fehlt")})
    assert s["installiert"] == "v2.3.0" and s["laeuft"] == "2.3.0" and s["anzahl_sicherungen"] == 1
    assert s["sicherung_groesse"] == 10 and s["letzte_sicherung"]


def test_zustand_bestaetigung(tmp_path):
    """Nur bestätigte und seitdem unveränderte Stunden werden abgehakt."""
    z = agent.Zustand(tmp_path / "z.json")
    agent._zaehlen(z.daten, "2026-12-11T10", "scanner")
    gesendet = {h: dict(z.daten["stunden"][h]) for h in z.daten["geaendert"]}
    agent._zaehlen(z.daten, "2026-12-11T10", "scanner")       # neue Zählung während des Sendens
    z.daten["geaendert"] = [h for h in z.daten["geaendert"] if z.daten["stunden"].get(h) != gesendet.get(h)]
    assert z.daten["geaendert"] == ["2026-12-11T10"]


def test_systemupdates_in_eigener_einheit(tmp_path, monkeypatch):
    """apt läuft über systemd-run; das Ergebnis kommt aus Dateien (übersteht einen Neustart des Agenten)."""
    pfade = {**agent.STANDARD_PFADE, "zustand": str(tmp_path / "zustand.json"),
             "neustart_noetig": str(tmp_path / "rr")}
    aufrufe = []

    def befehl(args, timeout=60, env=None):
        aufrufe.append(args)
        if args[0] == "systemd-run":
            (tmp_path / "systemupdates-7.log").write_text("3 aktualisiert\n")
            (tmp_path / "systemupdates-7.rc").write_text("0\n")
            return 0, ""
        return 3, "inactive"
    monkeypatch.setattr(agent, "befehl", befehl)
    ok, meldung, _ = agent.aktion_ausfuehren("systemupdates", pfade, 7)
    assert ok and "3 aktualisiert" in meldung
    assert aufrufe[1][0] == "systemd-run" and "--unit=plattform-systemupdates-7" in aufrufe[1]
    assert not (tmp_path / "systemupdates-7.rc").exists()


def test_unterbrochener_auftrag_wird_nachgemeldet(tmp_path, monkeypatch):
    z = tmp_path / "zustand.json"
    z.write_text(json.dumps({"laufend": {"id": 9, "aktion": "container_neustart"}}))
    a = agent.Agent({"plattform_url": "https://x", "server_id": 1, "geheimnis": "g",
                     "pfade": {"zustand": str(z), "proc": str(tmp_path)}})
    gemeldet = []
    monkeypatch.setattr(a, "ergebnis_melden", lambda auftrag, ok, meldung, geheim: gemeldet.append((auftrag["id"], ok)))
    a.unterbrochenen_auftrag_melden()
    assert gemeldet == [(9, False)] and "laufend" not in a.zustand.daten and a.laufende_aktion is None
