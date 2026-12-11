import json
import time

from conftest import agent, bericht, server_aufnehmen


def test_aufnahme_mit_einmalcode(client, con):
    sim, d = server_aufnehmen(client, con)
    assert d["plattform_url"] == "https://verwaltung.test"
    assert len(d["geheimnis"]) == 64
    s = con.execute("SELECT * FROM server WHERE id=?", (d["server_id"],)).fetchone()
    assert s["name"] == "Kunde Müller" and s["adresse"] == "kunde1.example.de"
    # Das Geheimnis steht NICHT in der Datenbank
    for zeile in con.execute("SELECT * FROM server"):
        assert d["geheimnis"] not in json.dumps(dict(zeile))


def test_einmalcode_nur_einmal_und_falsche_codes(client, con):
    from plattform import cli
    import io, contextlib
    puffer = io.StringIO()
    with contextlib.redirect_stdout(puffer):
        cli.main(["code", "A"])
    code = puffer.getvalue().strip()
    assert client.post("/agent/api/anmelden", json={"code": code.lower()}).status_code == 200  # Groß/klein egal
    assert client.post("/agent/api/anmelden", json={"code": code}).status_code == 403
    for _ in range(9):
        assert client.post("/agent/api/anmelden", json={"code": "FALSCH"}).status_code == 403
    assert client.post("/agent/api/anmelden", json={"code": "FALSCH"}).status_code == 429


def test_bericht_wird_gespeichert(client, con):
    sim, _ = server_aufnehmen(client, con)
    r = sim.senden("/agent/api/bericht", bericht(zugriffe={"2026-12-11T10": {"anmeldungen": 3, "scanner": 40}}))
    assert r.status_code == 200
    s = con.execute("SELECT * FROM server WHERE id=?", (sim.server_id,)).fetchone()
    assert json.loads(s["bericht"])["buchhaltung"]["laeuft"] == "2.3.0"
    # Wiederholung desselben Stands zählt nicht doppelt (Gesamtstand je Stunde wird ersetzt)
    sim.senden("/agent/api/bericht", bericht(zugriffe={"2026-12-11T10": {"anmeldungen": 3, "scanner": 40}}))
    z = con.execute("SELECT * FROM zugriffe WHERE server_id=?", (sim.server_id,)).fetchone()
    assert z["anmeldungen"] == 3 and z["scanner"] == 40


def test_netzwerkrate(client, con):
    from plattform import agent_api, db
    from datetime import timedelta
    sim, _ = server_aufnehmen(client, con)
    s = con.execute("SELECT * FROM server WHERE id=?", (sim.server_id,)).fetchone()
    t0 = db.jetzt().replace(microsecond=0)
    agent_api.bericht_speichern(con, s, bericht(netz_rx=1000, netz_tx=0), t0)
    s = con.execute("SELECT * FROM server WHERE id=?", (sim.server_id,)).fetchone()
    agent_api.bericht_speichern(con, s, bericht(netz_rx=61000, netz_tx=6000), t0 + timedelta(seconds=60))
    s = con.execute("SELECT * FROM server WHERE id=?", (sim.server_id,)).fetchone()
    assert s["netz_rx_rate"] == 1000 and s["netz_tx_rate"] == 100


def test_falsche_signatur_alte_zeit_und_wiederholung(client, con):
    sim, _ = server_aufnehmen(client, con)
    assert sim.senden("/agent/api/bericht", bericht(), signatur="0" * 64).status_code == 401
    assert sim.senden("/agent/api/bericht", bericht(), zeit=int(time.time()) - 3600).status_code == 401
    assert sim.senden("/agent/api/bericht", bericht(), nonce="abcdef0123456789abcd").status_code == 200
    assert sim.senden("/agent/api/bericht", bericht(), nonce="abcdef0123456789abcd").status_code == 401
    # Fremder Server mit fremdem Geheimnis
    sim2, _ = server_aufnehmen(client, con, "Zweiter")
    sim2.geheimnis = sim.geheimnis
    assert sim2.senden("/agent/api/bericht", bericht()).status_code == 401


def test_entfernter_server_verliert_zugang(client, con):
    sim, _ = server_aufnehmen(client, con)
    con.execute("UPDATE server SET aktiv=0 WHERE id=?", (sim.server_id,))
    assert sim.senden("/agent/api/bericht", bericht()).status_code == 401


def test_auftraege_signiert_und_agent_prueft(client, con):
    from plattform import db
    sim, _ = server_aufnehmen(client, con)
    jetzt = db.jetzt()
    from datetime import timedelta
    con.execute("INSERT INTO auftraege (server_id, aktion, benutzer, erstellt, gueltig_bis) VALUES (?,?,?,?,?)",
                (sim.server_id, "container_neustart", "anna", jetzt.isoformat(timespec="seconds"),
                 (jetzt + timedelta(minutes=10)).isoformat(timespec="seconds")))
    r = sim.senden("/agent/api/auftraege", {})
    auftraege = r.get_json()["auftraege"]
    assert len(auftraege) == 1
    a = auftraege[0]
    assert agent.auftrag_pruefen(sim.geheimnis, sim.server_id, a, []) == (True, "")
    # Manipulierte Aufträge lehnt der Agent ab
    assert agent.auftrag_pruefen(sim.geheimnis, sim.server_id, {**a, "aktion": "server_neustart"}, [])[0] is False
    assert agent.auftrag_pruefen(sim.geheimnis, sim.server_id + 1, a, [])[0] is False
    assert agent.auftrag_pruefen(sim.geheimnis, sim.server_id, a, [a["id"]])[1] == "Auftrag wurde schon ausgeführt"
    assert agent.auftrag_pruefen("anderes", sim.server_id, a, [])[1] == "Signatur ungültig"
    # Start und Ergebnis
    sim.senden("/agent/api/auftrag_start", {"id": a["id"]})
    assert con.execute("SELECT status FROM auftraege WHERE id=?", (a["id"],)).fetchone()[0] == "laeuft"
    assert sim.senden("/agent/api/auftraege", {}).get_json()["auftraege"] == []
    sim.senden("/agent/api/ergebnis", {"id": a["id"], "erfolgreich": True, "meldung": "ok"})
    zeile = con.execute("SELECT * FROM auftraege WHERE id=?", (a["id"],)).fetchone()
    assert zeile["status"] == "erfolgreich" and zeile["meldung"] == "ok"
    assert con.execute("SELECT COUNT(*) FROM protokoll WHERE aktion LIKE 'Ergebnis:%'").fetchone()[0] == 1


def test_installationsdateien(client):
    r = client.get("/agent/installieren.sh")
    assert r.status_code == 200 and b"https://verwaltung.test" in r.data and b"__PLATTFORM_URL__" not in r.data
    assert b"ERLAUBTE_AKTIONEN" in client.get("/agent/plattform_agent.py").data


def test_beszel_einstellungen(client, con, app):
    sim, d = server_aufnehmen(client, con)
    assert "beszel" not in d
    assert sim.senden("/agent/api/beszel", {}).get_json() == {}
    app.config.update(BESZEL_URL="https://beszel.v", BESZEL_SCHLUESSEL="ssh-ed25519 AAA", BESZEL_TOKEN="tok")
    assert sim.senden("/agent/api/beszel", {}).get_json()["beszel"]["token"] == "tok"
    _, d2 = server_aufnehmen(client, con, "Zweiter")
    assert d2["beszel"]["hub_url"] == "https://beszel.v"
