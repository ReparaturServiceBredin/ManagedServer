"""Tests für den Einrichtungs-Assistenten (ohne echte SSH-Verbindung)."""
import json

import pytest

from assistent import __main__ as start
from assistent import kern


class FalscheVerbindung:
    """Spielt einen Server nach: merkt sich Befehle, liefert vorbereitete Antworten."""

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
    befehl = v.befehle[0]
    assert befehl.startswith("curl -fsSL https://raw.githubusercontent.com/")
    assert "NICHT_INTERAKTIV=1" in befehl and "PLATTFORM_DOMAIN=verwaltung.example.de" in befehl
    assert "WARN_EMPFAENGER=chef@example.de" in befehl
    assert z["hauptschluessel"] == "geheim123" and z["passwort"] == "Abc-123-xyz"
    assert any("Passwort" in x for x in zeilen)


def test_plattform_einrichten_ohne_adresse_laesst_variable_weg():
    v = FalscheVerbindung({"bash": "  Plattform:  https://1-2-3-4.sslip.io\n"}, {"/opt/verwaltung/.env": ENV})
    z = kern.plattform_einrichten(v, "", "", skript_pfad="/opt/x/skript.sh", zusatz={"OHNE_FIREWALL": "1"})
    assert "PLATTFORM_DOMAIN" not in v.befehle[0] and "curl" not in v.befehle[0]
    assert "OHNE_FIREWALL=1" in v.befehle[0] and "bash /opt/x/skript.sh" in v.befehle[0]
    assert z["url"] == "https://1-2-3-4.sslip.io"


def test_werte_mit_sonderzeichen_werden_geschuetzt():
    v = FalscheVerbindung({}, {"/opt/verwaltung/.env": ENV})
    kern.plattform_einrichten(v, "x; rm -rf /", "")
    assert "'x; rm -rf /'" in v.befehle[0]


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
