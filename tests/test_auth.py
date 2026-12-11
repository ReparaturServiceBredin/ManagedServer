import pyotp

from conftest import benutzer_mit_totp, csrf


def test_ohne_anmeldung_umleitung(client):
    for pfad in ("/", "/protokoll", "/warnungen", "/einstellungen", "/server/neu", "/server/1"):
        r = client.get(pfad)
        assert r.status_code == 302 and r.location.startswith("/anmelden")


def test_anmeldung_mit_totp(angemeldet):
    r = angemeldet.get("/")
    assert r.status_code == 200 and "Übersicht".encode() in r.data
    assert "Content-Security-Policy" in r.headers


def test_csrf_pflicht(client, con):
    passwort, _ = benutzer_mit_totp(con)
    r = client.post("/anmelden", data={"name": "anna", "passwort": passwort})
    assert r.status_code == 400


def test_passwort_allein_reicht_nicht(client, con):
    passwort, _ = benutzer_mit_totp(con)
    client.post("/anmelden", data={"name": "anna", "passwort": passwort, "csrf": csrf(client)})
    assert client.get("/").status_code == 302


def test_sperre_nach_fehlversuchen(client, con):
    passwort, _ = benutzer_mit_totp(con)
    for _ in range(5):
        r = client.post("/anmelden", data={"name": "anna", "passwort": "falsch", "csrf": csrf(client)})
        assert r.status_code == 401
    r = client.post("/anmelden", data={"name": "anna", "passwort": passwort, "csrf": csrf(client)})
    assert r.status_code == 429
    assert con.execute("SELECT COUNT(*) FROM protokoll WHERE aktion='Anmeldung gesperrt'").fetchone()[0] == 1


def test_falscher_code_zaehlt_und_code_nicht_zweimal(client, con):
    passwort, geheimnis = benutzer_mit_totp(con)
    client.post("/anmelden", data={"name": "anna", "passwort": passwort, "csrf": csrf(client)})
    r = client.post("/anmelden/code", data={"code": "000000", "csrf": csrf(client)})
    assert r.status_code == 200 and "falsch".encode() in r.data
    code = pyotp.TOTP(geheimnis).now()
    assert client.post("/anmelden/code", data={"code": code, "csrf": csrf(client)}).status_code == 302
    client.post("/abmelden", data={"csrf": csrf(client)})
    client.post("/anmelden", data={"name": "anna", "passwort": passwort, "csrf": csrf(client)})
    r = client.post("/anmelden/code", data={"code": code, "csrf": csrf(client)})   # derselbe Code erneut
    assert r.status_code == 200 and client.get("/").status_code == 302


def test_erste_anmeldung_richtet_totp_ein(client, con):
    from plattform import auth
    auth.benutzer_anlegen(con, "bernd", "ein-sehr-langes-passwort")
    r = client.post("/anmelden", data={"name": "bernd", "passwort": "ein-sehr-langes-passwort", "csrf": csrf(client)})
    assert r.location.endswith("/anmelden/zweifaktor-einrichten")
    r = client.get("/anmelden/zweifaktor-einrichten")
    assert b"<svg" in r.data
    with client.session_transaction() as s:
        geheimnis = s["totp_neu"]
    r = client.post("/anmelden/zweifaktor-einrichten",
                    data={"code": pyotp.TOTP(geheimnis).now(), "csrf": csrf(client)})
    assert r.status_code == 302
    assert con.execute("SELECT totp_aktiv FROM benutzer WHERE name='bernd'").fetchone()[0] == 1
    assert client.get("/").status_code == 200


def test_cli_benutzer(con, app, capsys):
    from plattform import cli
    assert cli.main(["benutzer-anlegen", "chef"]) == 0
    assert "Passwort:" in capsys.readouterr().out
    assert cli.main(["benutzer-anlegen", "chef", "--wenn-fehlt"]) == 0
    assert cli.main(["zweifaktor-zuruecksetzen", "chef"]) == 0


def test_cli_server_aktion_auftrag(client, con, capsys):
    import json
    from plattform import cli
    from conftest import server_aufnehmen
    sim, _ = server_aufnehmen(client, con)
    capsys.readouterr()
    assert cli.main(["aktion", str(sim.server_id), "sicherung_erstellen"]) == 0
    auftrag = json.loads(capsys.readouterr().out)["auftrag"]
    assert cli.main(["aktion", str(sim.server_id), "rm_rf"]) == 1
    capsys.readouterr()
    cli.main(["auftrag", str(auftrag)])
    assert json.loads(capsys.readouterr().out)["status"] == "wartet"
    cli.main(["server"])
    assert json.loads(capsys.readouterr().out)[0]["name"] == "Kunde Müller"
    assert cli.main(["pruefen"]) == 0
