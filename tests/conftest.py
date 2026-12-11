import json
import secrets
import sys
import time
from pathlib import Path

import pyotp
import pytest

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "agent"))

import plattform_agent as agent  # noqa: E402
from plattform import create_app, db  # noqa: E402
from plattform import auth  # noqa: E402

SCHLUESSEL = "t" * 48


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in ("SMTP_HOST", "WARN_EMPFAENGER", "BESZEL_SCHLUESSEL", "BESZEL_TOKEN", "BESZEL_BENUTZER",
                 "BESZEL_PASSWORT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PLATTFORM_DATEN", str(tmp_path / "daten"))
    app = create_app({"TESTING": True, "HAUPTSCHLUESSEL": SCHLUESSEL, "DATEN": str(tmp_path / "daten"),
                      "PLATTFORM_URL": "https://verwaltung.test", "SMTP_HOST": "", "WARN_EMPFAENGER": ""})
    return app


@pytest.fixture
def con(app):
    c = db.verbinden(app.config["DB_PFAD"])
    yield c
    c.close()


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client):
    with client.session_transaction() as s:
        s.setdefault("csrf", secrets.token_urlsafe(16))
        return s["csrf"]


def benutzer_mit_totp(con, name="anna", passwort="ein-sehr-langes-passwort"):
    geheimnis = pyotp.random_base32()
    auth.benutzer_anlegen(con, name, passwort)
    con.execute("UPDATE benutzer SET totp_geheimnis=?, totp_aktiv=1 WHERE name=?", (geheimnis, name))
    return passwort, geheimnis


@pytest.fixture
def angemeldet(client, con):
    passwort, geheimnis = benutzer_mit_totp(con)
    r = client.post("/anmelden", data={"name": "anna", "passwort": passwort, "csrf": csrf(client)})
    assert r.status_code == 302, r.data
    r = client.post("/anmelden/code", data={"code": pyotp.TOTP(geheimnis).now(), "csrf": csrf(client)})
    assert r.status_code == 302 and r.location == "/", r.data
    return client


class AgentSimulator:
    """Spricht wie der echte Agent mit der Plattform – über den Flask-Testclient und die Signaturfunktionen des
    Agenten (prüft damit auch, dass beide Seiten dieselben Signaturen berechnen)."""

    def __init__(self, client, server_id, geheimnis):
        self.client, self.server_id, self.geheimnis = client, server_id, geheimnis

    def senden(self, pfad, daten, zeit=None, nonce=None, signatur=None):
        koerper = json.dumps(daten, separators=(",", ":")).encode()
        zeit = str(zeit or int(time.time()))
        nonce = nonce or secrets.token_hex(16)
        sig = signatur or agent.anfrage_signieren(self.geheimnis, "POST", pfad, zeit, nonce, koerper)
        r = self.client.post(pfad, data=koerper, content_type="application/json",
                             headers={"X-Server-Id": str(self.server_id), "X-Zeit": zeit, "X-Nonce": nonce,
                                      "X-Signatur": sig})
        if r.status_code == 200:
            assert agent.antwort_signatur(self.geheimnis, nonce, r.data) == r.headers["X-Signatur"]
        return r


def server_aufnehmen(client, con, name="Kunde Müller"):
    from plattform import cli
    import io, contextlib
    puffer = io.StringIO()
    with contextlib.redirect_stdout(puffer):
        cli.main(["code", name])
    code = puffer.getvalue().strip()
    r = client.post("/agent/api/anmelden", json={"code": code, "hostname": "kunde1", "adresse": "kunde1.example.de"})
    assert r.status_code == 200, r.data
    d = r.get_json()
    return AgentSimulator(client, d["server_id"], d["geheimnis"]), d


def bericht(**aenderungen):
    jetzt = time.time()
    b = {
        "bericht_nr": 1, "agent_version": "1.0.0", "hostname": "kunde1", "adresse": "kunde1.example.de",
        "betriebssystem": "Ubuntu 24.04", "kernel": "6.8", "laufzeit_s": 3600, "cpu_prozent": 12.5, "cpu_kerne": 2,
        "last": [0.1, 0.2, 0.3], "ram_gesamt": 4 * 2**30, "ram_belegt": 2**30, "platte_gesamt": 100 * 2**30,
        "platte_belegt": 30 * 2**30, "netz_rx": 1000, "netz_tx": 2000,
        "buchhaltung": {"installiert": "v2.3.0", "laeuft": "2.3.0", "gestartet": "2026-12-10T08:00:00",
                        "erreichbar": True, "container": "running", "gesundheit": "healthy",
                        "letztes_update": agent.aus_zeitstempel(jetzt - 86400),
                        "update_dienst": {"zeit": agent.aus_zeitstempel(jetzt - 3600), "ergebnis": "erfolgreich",
                                          "meldung": ""},
                        "letzte_sicherung": agent.aus_zeitstempel(jetzt - 3600), "sicherung_groesse": 12345,
                        "anzahl_sicherungen": 5, "letzte_update_sicherung": None},
        "system": {"updates_ausstehend": 3, "sicherheitsupdates": 1, "neustart_noetig": False,
                   "updates_geprueft": agent.aus_zeitstempel(jetzt)},
        "zugriffe": {}, "laufende_aktion": None,
    }
    b.update(aenderungen)
    return b
