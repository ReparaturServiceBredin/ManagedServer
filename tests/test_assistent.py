"""Tests für den Einrichtungs-Assistenten (ohne echte SSH-Verbindung)."""
import json

import pytest

from assistent import __main__ as start
from assistent import kern


class FalscheVerbindung:
    """Spielt einen Server nach: merkt sich Befehle, liefert vorbereitete Antworten."""

    host = "1.2.3.4"

    def __init__(self, antworten=None, dateien=None):
        self.befehle, self.antworten, self.dateien = [], antworten or {}, dateien or {}

    def ausfuehren(self, befehl, ausgabe=None, eingabe=None, timeout=3600, pruefen=True):
        self.befehle.append(befehl)
        for teil, text in self.antworten.items():
            if teil in befehl:
                for z in text.splitlines():
                    if ausgabe:
                        ausgabe(z)
                return 0, text
        if befehl.startswith("cat "):
            pfad = befehl.split()[1]
            return (0, self.dateien[pfad]) if pfad in self.dateien else (1, "")
        return 0, ""

    def datei_lesen(self, pfad):
        return self.dateien.get(pfad, "")

    def datei_schreiben(self, pfad, inhalt, rechte="600"):
        self.dateien[pfad] = inhalt

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


ENV = "PLATTFORM_DOMAIN=verwaltung.example.de\nPLATTFORM_SCHLUESSEL=geheim123\nSMTP_HOST=\n# Kommentar\n"

AUSGABE = """=== Fertig ===

  Plattform:          https://verwaltung.example.de
  Benutzer: admin
  Passwort: Abc-123-xyz
  (Bitte notieren!)
"""


@pytest.fixture(autouse=True)
def eigener_ordner(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))


def test_env_setzen_ersetzt_und_ergaenzt():
    neu = kern.env_setzen(ENV, {"SMTP_HOST": "smtp.ionos.de", "BESZEL_TOKEN": "tok"})
    assert "SMTP_HOST=smtp.ionos.de" in neu
    assert "BESZEL_TOKEN=tok" in neu
    assert "# Kommentar" in neu
    assert neu.count("SMTP_HOST=") == 1
    assert kern.env_lesen(neu, "PLATTFORM_SCHLUESSEL") == "geheim123"


def test_zugang_auslesen():
    z = kern.zugang_auslesen(AUSGABE)
    assert z == {"url": "https://verwaltung.example.de", "benutzer": "admin", "passwort": "Abc-123-xyz"}
    assert kern.zugang_auslesen("Zugang: unverändert")["passwort"] is None


def test_plattform_einrichten_baut_befehl_und_liest_schluessel():
    v = FalscheVerbindung({"plattform-einrichten.sh": AUSGABE}, {"/opt/verwaltung/.env": ENV})
    zeilen = []
    z = kern.plattform_einrichten(v, " verwaltung.example.de ", "chef@example.de", ausgabe=zeilen.append)
    befehl = v.befehle[-1]
    assert befehl.startswith("curl -fsSL https://raw.githubusercontent.com/")
    assert "NICHT_INTERAKTIV=1" in befehl and "PLATTFORM_DOMAIN=verwaltung.example.de" in befehl
    assert "WARN_EMPFAENGER=chef@example.de" in befehl
    assert z["hauptschluessel"] == "geheim123" and z["passwort"] == "Abc-123-xyz"
    assert any("Passwort" in x for x in zeilen)


def test_plattform_einrichten_ohne_adresse_laesst_variable_weg():
    v = FalscheVerbindung({"bash": "  Plattform:  https://1-2-3-4.sslip.io\n"}, {"/opt/verwaltung/.env": ENV})
    z = kern.plattform_einrichten(v, "", "", skript_pfad="/opt/x/skript.sh", zusatz={"OHNE_FIREWALL": "1"})
    assert "PLATTFORM_DOMAIN" not in v.befehle[-1] and "curl" not in v.befehle[-1]
    assert "OHNE_FIREWALL=1" in v.befehle[-1] and "bash /opt/x/skript.sh" in v.befehle[-1]
    assert z["url"] == "https://1-2-3-4.sslip.io"


def test_werte_mit_sonderzeichen_werden_geschuetzt():
    v = FalscheVerbindung({}, {"/opt/verwaltung/.env": ENV})
    kern.plattform_einrichten(v, "x; rm -rf /", "")
    assert "'x; rm -rf /'" in v.befehle[-1]


def test_kunde_verbinden_mit_code():
    p = FalscheVerbindung({"plattform.cli code": "ABCD-EFGH-JK23\n"}, {"/opt/verwaltung/.env": ENV})
    k = FalscheVerbindung({"/opt/buchhaltung": "ja", "agent.conf": "nein"})
    url = kern.kunde_verbinden(p, k, "Müller GmbH")
    assert url == "https://verwaltung.example.de"
    assert "code 'Müller GmbH'" in p.befehle[-1]
    assert k.befehle[-1] == "curl -fsSL https://verwaltung.example.de/agent/installieren.sh |  bash -s -- ABCD-EFGH-JK23"


def test_kunde_schon_verbunden_kein_neuer_code():
    p = FalscheVerbindung({}, {"/opt/verwaltung/.env": ENV})
    k = FalscheVerbindung({"/opt/buchhaltung": "ja", "agent.conf": "ja"})
    kern.kunde_verbinden(p, k, "A")
    assert not any("code" in b for b in p.befehle)
    assert k.befehle[-1].endswith("bash -s --")


def test_kunde_ohne_plattform_klare_meldung():
    with pytest.raises(kern.Fehler, match="noch nicht eingerichtet"):
        kern.kunde_verbinden(FalscheVerbindung(), FalscheVerbindung(), "A")
    with pytest.raises(kern.Fehler, match="noch nicht eingerichtet"):
        kern.einstellungen_eintragen(FalscheVerbindung(), {"A": "1"})


def test_ungueltiger_code_wird_erkannt():
    p = FalscheVerbindung({"plattform.cli code": "Traceback: kaputt"}, {"/opt/verwaltung/.env": ENV})
    with pytest.raises(kern.Fehler, match="Einmal-Code"):
        kern.kunde_verbinden(p, FalscheVerbindung({"agent.conf": "nein"}), "A")


def test_einstellungen_eintragen_ignoriert_leere_werte():
    v = FalscheVerbindung({}, {"/opt/verwaltung/.env": ENV})
    kern.einstellungen_eintragen(v, {"SMTP_HOST": "smtp.ionos.de", "SMTP_PASSWORT": ""})
    assert "SMTP_HOST=smtp.ionos.de" in v.dateien["/opt/verwaltung/.env"]
    assert "docker compose up -d" in v.befehle[-1]
    v2 = FalscheVerbindung()
    kern.einstellungen_eintragen(v2, {"A": ""})
    assert v2.befehle == []


def test_merkliste_speichert_keine_passwoerter():
    kern.merkliste_speichern({"plattform_ip": "1.2.3.4", "passwort": "geheim", "kunden": [{"name": "A", "ip": "5"}]})
    gespeichert = (kern.daten_ordner() / "einstellungen.json").read_text(encoding="utf-8")
    assert "geheim" not in gespeichert
    assert kern.merkliste_laden()["plattform_ip"] == "1.2.3.4"
    assert json.loads(gespeichert)["kunden"][0]["name"] == "A"


def test_verbindung_unerreichbar_klare_meldung():
    pytest.importorskip("paramiko")
    with pytest.raises(kern.Fehler, match="Keine Verbindung"):
        with kern.Verbindung("127.0.0.1", "x", port=1):
            pass


def test_selbsttest_schreibt_ergebnis(tmp_path):
    pytest.importorskip("paramiko")
    pytest.importorskip("tkinter")
    pytest.importorskip("webview")
    datei = tmp_path / "ergebnis.txt"
    assert start.main(["--selbsttest", "--ergebnis", str(datei)]) == 0
    assert datei.read_text(encoding="utf-8").startswith("OK")


def test_cli_test_email_ohne_versand(app, capsys):
    from plattform import cli
    assert cli.main(["test-email"]) == 1
    assert "Kein E-Mail-Versand" in capsys.readouterr().out


def test_fingerabdruck_vergessen(tmp_path):
    datei = tmp_path / "known_hosts"
    datei.write_text("1.2.3.4 ssh-ed25519 AAA\n[1.2.3.4]:2222 ssh-ed25519 BBB\n5.6.7.8 ssh-ed25519 CCC\n"
                     "11.2.3.4 ssh-ed25519 DDD\n", encoding="utf-8")
    kern.fingerabdruck_vergessen("1.2.3.4", datei)
    assert datei.read_text(encoding="utf-8") == "5.6.7.8 ssh-ed25519 CCC\n11.2.3.4 ssh-ed25519 DDD\n"


# ------------------------------------------------------------------------------------------ Fenster (Api)
from assistent import fenster  # noqa: E402

ZUGANG = {"plattform_ip": "1.2.3.4", "plattform_benutzer": "root", "plattform_passwort": "pw"}


def api_mit(server):
    """Api, deren SSH-Verbindungen je IP aus `server` kommen; merkt sich die benutzten Zugangsdaten."""
    benutzt = []

    def verbindung(host, passwort=None, benutzer="root"):
        benutzt.append((host, passwort, benutzer))
        return server[host]
    api = fenster.Api(verbindung)
    api.benutzt = benutzt
    return api


def test_seite_ist_vollstaendig():
    html = fenster.seite()
    assert "/*STIL*/" not in html and "/*SKRIPT*/" not in html and "{{VERSION}}" not in html
    assert "--blau" in html          # Stil der Plattform eingebettet
    assert "pywebviewready" in html


def test_api_plattform_einrichten_merkt_ohne_passwort():
    v = FalscheVerbindung({"plattform-einrichten.sh": AUSGABE}, {"/opt/verwaltung/.env": ENV})
    api = api_mit({"1.2.3.4": v})
    r = api.plattform_einrichten(dict(ZUGANG, adresse="verwaltung.example.de", warn_email="a@b.de"))
    assert r["ok"] and r["zugang"]["passwort"] == "Abc-123-xyz"
    assert r["merk"]["plattform_url"] == "https://verwaltung.example.de"
    gespeichert = (kern.daten_ordner() / "einstellungen.json").read_text(encoding="utf-8")
    assert "pw" not in json.loads(gespeichert).values() and "Abc-123-xyz" not in gespeichert
    assert "geheim123" not in gespeichert        # Hauptschlüssel wird nicht gespeichert


def test_api_fehlender_zugang_und_fehler():
    api = api_mit({})
    r = api.plattform_einrichten({"plattform_ip": "", "plattform_passwort": ""})
    assert not r["ok"] and "IP-Adresse und Passwort" in r["fehler"]
    r = api.kunde_verbinden(dict(ZUGANG, name="A", ip="", passwort=""))
    assert not r["ok"] and "Name, IP-Adresse und Passwort" in r["fehler"]


def test_api_kunde_verbinden_und_liste():
    p = FalscheVerbindung({"plattform.cli code": "ABCD-EFGH-JK23\n"}, {"/opt/verwaltung/.env": ENV})
    k = FalscheVerbindung({"/opt/buchhaltung": "ja", "agent.conf": "nein"})
    api = api_mit({"1.2.3.4": p, "5.6.7.8": k})
    r = api.kunde_verbinden(dict(ZUGANG, name="Müller GmbH", ip="5.6.7.8", passwort="kpw"))
    assert r["ok"] and r["merk"]["kunden"][0]["name"] == "Müller GmbH"
    assert ("5.6.7.8", "kpw", "root") in api.benutzt
    r = api.kunde_verbinden(dict(ZUGANG, name="Müller GmbH (neu)", ip="5.6.7.8", passwort="kpw"))
    assert [x["name"] for x in r["merk"]["kunden"]] == ["Müller GmbH (neu)"]   # gleiche IP ersetzt


def test_api_einstellungen():
    v = FalscheVerbindung({}, {"/opt/verwaltung/.env": ENV})
    api = api_mit({"1.2.3.4": v})
    r = api.einstellungen_speichern(dict(ZUGANG, SMTP_HOST="smtp.ionos.de", SMTP_PORT="465",
                                         SMTP_BENUTZER="w@firma.de", SMTP_PASSWORT="mailpw"))
    env = v.dateien["/opt/verwaltung/.env"]
    assert r["ok"] and r["merk"]["email_eingerichtet"] == "w@firma.de"
    assert "SMTP_VERSCHLUESSELUNG=ssl" in env and "SMTP_ABSENDER=Server-Verwaltung <w@firma.de>" in env
    # ohne Postfach-Passwort bleibt das Postfach unverändert, Beszel wird eingetragen
    v2 = FalscheVerbindung({}, {"/opt/verwaltung/.env": ENV})
    r = api_mit({"1.2.3.4": v2}).einstellungen_speichern(dict(ZUGANG, SMTP_HOST="anders", BESZEL_TOKEN="tok"))
    assert r["ok"] and "SMTP_HOST=\n" in v2.dateien["/opt/verwaltung/.env"] and "BESZEL_TOKEN=tok" in v2.dateien[
        "/opt/verwaltung/.env"]
    assert not api.einstellungen_speichern(dict(ZUGANG))["ok"]


def test_api_fingerabdruck_und_sperre():
    class Wechsel(FalscheVerbindung):
        def __enter__(self):
            raise kern.FingerabdruckFehler("anders", "1.2.3.4", None)
    api = api_mit({"1.2.3.4": Wechsel()})
    r = api.test_email(ZUGANG)
    assert not r["ok"] and r["fingerabdruck"] == "1.2.3.4"
    api._sperre.acquire()
    assert "läuft schon" in api.test_email(ZUGANG)["fehler"]
    api._sperre.release()


def test_api_ausgabe_kommt_im_fenster_an():
    class FensterAttrappe:
        def __init__(self):
            self.js = []

        def evaluate_js(self, js):
            self.js.append(js)
    v = FalscheVerbindung({"plattform-einrichten.sh": AUSGABE}, {"/opt/verwaltung/.env": ENV})
    api = api_mit({"1.2.3.4": v})
    api._fenster = FensterAttrappe()
    api.plattform_einrichten(dict(ZUGANG))
    alles = "".join(api._fenster.js)
    assert alles.startswith("ablaufZeilen(") and "https://verwaltung.example.de" in alles


def test_sprungziel_und_startseite():
    assert fenster.sprungziel("https://v.example.de/assistent?seite=kunden") == "kunden"
    assert fenster.sprungziel("https://v.example.de/assistent") == "start"
    assert fenster.sprungziel("https://v.example.de/assistent?seite=<script>") == "start"
    assert fenster.sprungziel("https://v.example.de/server/1") is None
    assert fenster.sprungziel("about:blank") is None
    assert 'window.STARTSEITE = "kunden"' in fenster.seite("kunden")
    assert 'window.STARTSEITE = "start"' in fenster.seite("unsinn")
    assert "Server-Verwaltung-Assistent/" in fenster.BROWSER_KENNUNG


def test_fremde_seite_darf_nichts_ausloesen():
    v = FalscheVerbindung({"plattform-einrichten.sh": AUSGABE}, {"/opt/verwaltung/.env": ENV})
    api = api_mit({"1.2.3.4": v})
    api._lokal = False          # z. B. Plattform-Seite im selben Fenster
    assert api.plattform_einrichten(dict(ZUGANG))["fehler"] == "Nicht erlaubt."
    assert v.befehle == []
    assert api.zugang_speichern({}) == {"ok": False}


def test_beszel_zugang_im_ergebnis():
    env = ENV + "BESZEL_BENUTZER=admin@verwaltung.local\nBESZEL_PASSWORT=bpw\n"
    v = FalscheVerbindung({"plattform-einrichten.sh": AUSGABE}, {"/opt/verwaltung/.env": env})
    z = kern.plattform_einrichten(v)
    assert z["beszel_benutzer"] == "admin@verwaltung.local" and z["beszel_passwort"] == "bpw"


def test_stand_wird_mitgegeben(monkeypatch):
    monkeypatch.setattr(kern, "STAND", "abc123")
    monkeypatch.setattr(kern, "REPO_ROH", "https://raw.githubusercontent.com/x/y/abc123")
    v = FalscheVerbindung({"plattform-einrichten.sh": AUSGABE}, {"/opt/verwaltung/.env": ENV})
    kern.plattform_einrichten(v)
    assert "/abc123/skripte/plattform-einrichten.sh" in v.befehle[-1] and "STAND=abc123" in v.befehle[-1]


def test_plattform_auf_kundenserver_fragt_nach():
    v = FalscheVerbindung({"/opt/buchhaltung": "ja"}, {"/opt/verwaltung/.env": ENV})
    with pytest.raises(kern.BuchhaltungGefunden, match="mitlaufen"):
        kern.plattform_einrichten(v)
    assert not any("plattform-einrichten" in b for b in v.befehle)
    kern.plattform_einrichten(v, zusatz={"TROTZ_BUCHHALTUNG": "1"})     # nur für Tests/Sonderfälle
    assert "plattform-einrichten" in v.befehle[-1]


def test_plattform_neben_buchhaltung():
    v = FalscheVerbindung({"/opt/buchhaltung": "ja", "plattform-einrichten.sh": AUSGABE}, {"/opt/verwaltung/.env": ENV})
    kern.plattform_einrichten(v, zusatz={"NEBEN_BUCHHALTUNG": "1"})
    assert "NEBEN_BUCHHALTUNG=1" in v.befehle[-1]


def test_plattform_neben_buchhaltung_aktualisieren_ohne_rueckfrage():
    env = ENV + "COMPOSE_PROFILES=beszel\n"
    v = FalscheVerbindung({"test -d /opt/buchhaltung": "ja", "plattform-einrichten.sh": AUSGABE},
                          {"/opt/verwaltung/.env": env})
    kern.plattform_einrichten(v)
    assert "NEBEN_BUCHHALTUNG=1" in v.befehle[-1]


def test_fenster_meldet_buchhaltung(monkeypatch):
    from assistent import fenster
    v = FalscheVerbindung({"/opt/buchhaltung": "ja"}, {"/opt/verwaltung/.env": ENV})
    api = fenster.Api(verbindung=lambda *a, **k: v)
    r = api.plattform_einrichten({"plattform_ip": "1.2.3.4", "plattform_passwort": "x"})
    assert r["ok"] is False and r["buchhaltung"] is True
