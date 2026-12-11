from datetime import timedelta

import pytest

from conftest import agent, bericht, server_aufnehmen
from plattform import agent_api, db, warnungen


@pytest.fixture
def gesendet(monkeypatch):
    mails = []
    monkeypatch.setattr(warnungen.benachrichtigung, "senden",
                        lambda con, cfg, betreff, text: mails.append((betreff, text)) or [("E-Mail", None)])
    return mails


def melden(con, server_id, b, jetzt=None):
    s = con.execute("SELECT * FROM server WHERE id=?", (server_id,)).fetchone()
    agent_api.bericht_speichern(con, s, b, jetzt)


def typen(con, server_id):
    return {w["typ"] for w in con.execute("SELECT typ FROM warnungen WHERE server_id=? AND behoben IS NULL",
                                           (server_id,))}


def test_alles_in_ordnung(client, con, app, gesendet):
    sim, _ = server_aufnehmen(client, con)
    melden(con, sim.server_id, bericht())
    warnungen.auswerten(con, app.config)
    assert typen(con, sim.server_id) == set() and gesendet == []


def test_alle_regeln(client, con, app, gesendet):
    sim, _ = server_aufnehmen(client, con)
    jetzt = db.jetzt()
    b = bericht(platte_belegt=90 * 2**30)
    b["buchhaltung"]["erreichbar"] = False
    b["buchhaltung"]["letzte_sicherung"] = (jetzt - timedelta(days=3)).isoformat()
    b["buchhaltung"]["update_dienst"] = {"zeit": jetzt.isoformat(), "ergebnis": "fehlgeschlagen", "meldung": "x"}
    b["zugriffe"] = {jetzt.strftime("%Y-%m-%dT%H"): {"fehlanmeldungen": 40}}
    melden(con, sim.server_id, b)
    con.execute("UPDATE server SET zert_ablauf=? WHERE id=?", ((jetzt + timedelta(days=5)).isoformat(), sim.server_id))
    warnungen.auswerten(con, app.config)
    assert typen(con, sim.server_id) == {"buchhaltung", "platte", "update", "zertifikat", "sicherung", "anmeldungen"}
    assert len(gesendet) == 1 and "(+5 weitere)" in gesendet[0][0]
    # Zweiter Durchlauf: keine neue E-Mail
    warnungen.auswerten(con, app.config)
    assert len(gesendet) == 1


def test_offline_erinnerung_und_entwarnung(client, con, app, gesendet):
    sim, _ = server_aufnehmen(client, con)
    melden(con, sim.server_id, bericht())
    spaeter = db.jetzt() + timedelta(minutes=10)
    warnungen.auswerten(con, app.config, jetzt=spaeter)
    assert typen(con, sim.server_id) == {"offline"} and "nicht erreichbar" in gesendet[-1][0]
    warnungen.auswerten(con, app.config, jetzt=spaeter + timedelta(hours=25))
    assert gesendet[-1][0].startswith("[Server-Verwaltung] Erinnerung")
    melden(con, sim.server_id, bericht(), jetzt=spaeter + timedelta(hours=25))
    warnungen.auswerten(con, app.config, jetzt=spaeter + timedelta(hours=25))
    assert typen(con, sim.server_id) == set() and "Entwarnung" in gesendet[-1][0]
    assert len(gesendet) == 3


def test_neues_fehlgeschlagenes_update_neue_warnung(client, con, app, gesendet):
    sim, _ = server_aufnehmen(client, con)
    for tag in (2, 1):
        b = bericht()
        b["buchhaltung"]["update_dienst"] = {"zeit": (db.jetzt() - timedelta(days=tag)).isoformat(),
                                             "ergebnis": "fehlgeschlagen", "meldung": ""}
        melden(con, sim.server_id, b)
        warnungen.auswerten(con, app.config)
    assert len(gesendet) == 2
    assert con.execute("SELECT COUNT(*) FROM warnungen WHERE typ='update'").fetchone()[0] == 2


def test_stumm_geschaltet(client, con, app, gesendet):
    sim, _ = server_aufnehmen(client, con)
    melden(con, sim.server_id, bericht(platte_belegt=95 * 2**30))
    con.execute("UPDATE server SET stumm_bis=? WHERE id=?",
                ((db.jetzt() + timedelta(hours=2)).isoformat(), sim.server_id))
    warnungen.auswerten(con, app.config)
    assert typen(con, sim.server_id) == {"platte"} and gesendet == []


def test_schwellwert_aus_einstellungen(client, con, app, gesendet):
    sim, _ = server_aufnehmen(client, con)
    melden(con, sim.server_id, bericht(platte_belegt=85 * 2**30))
    db.einstellung_setzen(con, "schwelle_platte_prozent", "90")
    warnungen.auswerten(con, app.config)
    assert typen(con, sim.server_id) == set()


def test_ohne_smtp_wird_protokolliert(client, con, app):
    sim, _ = server_aufnehmen(client, con)
    warnungen.auswerten(con, app.config, jetzt=db.jetzt() + timedelta(hours=1))
    assert con.execute("SELECT COUNT(*) FROM protokoll WHERE aktion='Warnung nicht versendet'").fetchone()[0] == 1


def test_waechter_raeumt_auf(client, con, app):
    from plattform import waechter
    sim, _ = server_aufnehmen(client, con)
    alt = (db.jetzt() - timedelta(hours=1)).isoformat(timespec="seconds")
    con.execute("INSERT INTO auftraege (server_id, aktion, erstellt, gueltig_bis) VALUES (?,?,?,?)",
                (sim.server_id, "container_neustart", alt, alt))
    con.execute("INSERT INTO auftraege (server_id, aktion, erstellt, gueltig_bis, status, beendet, geheim) "
                "VALUES (?,?,?,?,?,?,?)", (sim.server_id, "passwort_zuruecksetzen", alt, alt, "erfolgreich", alt, "pw"))
    waechter.aufraeumen(con)
    status = [r[0] for r in con.execute("SELECT status FROM auftraege ORDER BY id")]
    assert status == ["abgelaufen", "erfolgreich"]
    assert con.execute("SELECT geheim FROM auftraege WHERE id=2").fetchone()[0] is None


def test_zertifikatspruefung(client, con):
    from plattform import waechter
    sim, _ = server_aufnehmen(client, con)
    ablauf = db.jetzt() + timedelta(days=60)
    waechter.zertifikate_pruefen(con, pruefer=lambda a: (ablauf, None), erreichbar=lambda a: True)
    s = con.execute("SELECT * FROM server").fetchone()
    assert s["zert_ablauf"].startswith(ablauf.isoformat()[:16]) and s["extern_ok"] == 1


def test_mail_text_ohne_kundendaten():
    betreff, text = warnungen.mail_text({"PLATTFORM_URL": "https://v"}, [({"name": "A"}, "platte", "voll")], [], [])
    assert betreff == "[Server-Verwaltung] Warnung: A – Festplatte fast voll" and "voll" in text
