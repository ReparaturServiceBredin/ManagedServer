import json

from conftest import bericht, csrf, server_aufnehmen


def test_uebersicht_und_details(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    sim.senden("/agent/api/bericht", bericht(zugriffe={"2026-12-11T10": {"anmeldungen": 3, "fehlanmeldungen": 2,
                                                                          "seitenaufrufe": 50, "scanner": 400}}))
    r = angemeldet.get("/")
    text = r.data.decode()
    assert "Kunde Müller" in text and "2.3.0" in text and "online" in text
    r = angemeldet.get(f"/server/{sim.server_id}")
    assert r.status_code == 200 and "Server neu starten" in r.data.decode()


def test_aktion_mit_bestaetigung_und_protokoll(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    pfad = f"/server/{sim.server_id}/aktion/container_neustart"
    assert "Ja, Neu starten" in angemeldet.get(pfad).data.decode()
    r = angemeldet.post(pfad, data={"csrf": csrf(angemeldet)})
    assert r.status_code == 302
    a = con.execute("SELECT * FROM auftraege").fetchone()
    assert a["aktion"] == "container_neustart" and a["benutzer"] == "anna" and a["status"] == "wartet"
    assert con.execute("SELECT COUNT(*) FROM protokoll WHERE aktion LIKE 'Aktion angefordert%'").fetchone()[0] == 1
    # Zweite Aktion, während die erste wartet → abgelehnt
    angemeldet.post(pfad, data={"csrf": csrf(angemeldet)})
    assert con.execute("SELECT COUNT(*) FROM auftraege").fetchone()[0] == 1


def test_gefaehrliche_aktion_braucht_namen(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    pfad = f"/server/{sim.server_id}/aktion/server_neustart"
    assert angemeldet.post(pfad, data={"csrf": csrf(angemeldet), "bestaetigung": "falsch"}).status_code == 400
    assert angemeldet.post(pfad, data={"csrf": csrf(angemeldet), "bestaetigung": "kunde müller"}).status_code == 302


def test_unbekannte_aktion(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    r = angemeldet.post(f"/server/{sim.server_id}/aktion/rm_rf", data={"csrf": csrf(angemeldet)})
    assert r.status_code == 404


def test_passwort_nur_einmal(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    pfad = f"/server/{sim.server_id}/aktion/passwort_zuruecksetzen"
    angemeldet.post(pfad, data={"csrf": csrf(angemeldet), "bestaetigung": "Kunde Müller"})
    a = sim.senden("/agent/api/auftraege", {}).get_json()["auftraege"][0]
    sim.senden("/agent/api/ergebnis", {"id": a["id"], "erfolgreich": True, "meldung": "ok", "geheim": "GeHeIm123456"})
    seite = angemeldet.get(f"/auftrag/{a['id']}").data.decode()
    assert "GeHeIm123456" not in seite and "Passwort jetzt anzeigen" in seite
    r = angemeldet.post(f"/auftrag/{a['id']}/passwort", data={"csrf": csrf(angemeldet)})
    assert "GeHeIm123456" in r.data.decode()
    r = angemeldet.post(f"/auftrag/{a['id']}/passwort", data={"csrf": csrf(angemeldet)})
    assert r.status_code == 302 and "GeHeIm123456" not in angemeldet.get(r.location).data.decode()
    assert con.execute("SELECT geheim FROM auftraege WHERE id=?", (a["id"],)).fetchone()[0] is None
    # Passwort nie im Protokoll
    for zeile in con.execute("SELECT * FROM protokoll"):
        assert "GeHeIm123456" not in json.dumps(dict(zeile))


def test_server_neu_zeigt_befehl(angemeldet, con):
    r = angemeldet.post("/server/neu", data={"csrf": csrf(angemeldet), "name": "Neukunde"})
    text = r.data.decode()
    assert "curl -fsSL https://verwaltung.test/agent/installieren.sh | sudo bash -s -- " in text
    assert con.execute("SELECT COUNT(*) FROM einmalcodes").fetchone()[0] == 1


def test_einstellungen_speichern(angemeldet, con):
    from plattform import konfig
    daten = {"csrf": csrf(angemeldet), "knopf": "speichern", "empfaenger": "a@example.de, b@example.de",
             "offline_minuten": "10", "platte_prozent": "85", "sicherung_stunden": "48", "zertifikat_tage": "14",
             "fehlanmeldungen": "25", "erinnerung_stunden": "24"}
    assert angemeldet.post("/einstellungen", data=daten).status_code == 302
    assert konfig.schwellwert(con, "platte_prozent") == 85
    assert konfig.empfaenger(con, {}) == ["a@example.de", "b@example.de"]


def test_server_entfernen(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    pfad = f"/server/{sim.server_id}/bearbeiten"
    angemeldet.post(pfad, data={"csrf": csrf(angemeldet), "knopf": "entfernen", "bestaetigung": "nein"})
    assert con.execute("SELECT aktiv FROM server").fetchone()[0] == 1
    angemeldet.post(pfad, data={"csrf": csrf(angemeldet), "knopf": "entfernen", "bestaetigung": "Kunde Müller"})
    assert con.execute("SELECT aktiv FROM server").fetchone()[0] == 0


def test_ansicht_im_assistenten(angemeldet):
    ua = {"User-Agent": "Mozilla/5.0 Edg/130 Server-Verwaltung-Assistent/1.0.0"}
    assert "⚙ Einrichtung" in angemeldet.get("/", headers=ua).data.decode()
    assert "⚙ Einrichtung" not in angemeldet.get("/").data.decode()
    assert "Im Assistenten verbinden" in angemeldet.get("/server/neu", headers=ua).data.decode()
    assert "wird geöffnet" in angemeldet.get("/assistent?seite=kunden", headers=ua).data.decode()
    assert "Im Browser gibt es hier nichts" in angemeldet.get("/assistent").data.decode()
