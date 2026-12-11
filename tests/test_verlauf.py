"""Verlauf der Messwerte: speichern, zusammenfassen, Diagramme."""
from datetime import timedelta

from conftest import bericht, server_aufnehmen
from plattform import db, verlauf


def _punkte(con, server_id, start, minuten, **werte):
    with db.Transaktion(con):
        for i in range(minuten):
            b = dict(bericht(), **werte)
            b["cpu_prozent"] = (i % 10) * 10.0
            verlauf.speichern(con, server_id, start + timedelta(minutes=i), b, 1000.0 * i, 500.0)


def test_speichern_und_abfragen(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    jetzt = db.jetzt().replace(second=0, microsecond=0)
    _punkte(con, sim.server_id, jetzt - timedelta(hours=2), 120)
    assert con.execute("SELECT COUNT(*) FROM messwerte").fetchone()[0] >= 120
    stunden = con.execute("SELECT SUM(anzahl), MAX(cpu_max) FROM messwerte_stunde").fetchone()
    assert stunden[1] == 90.0 and stunden[0] >= 120
    punkte = verlauf.abfragen(con, sim.server_id, "6h", jetzt)
    gefuellt = [p for p in punkte if not p["leer"]]
    assert 55 <= len(gefuellt) <= 62 and all(0 <= p["cpu"] <= 90 for p in gefuellt)
    assert all(p["ram"] and p["platte"] for p in gefuellt)
    lang = verlauf.abfragen(con, sim.server_id, "7t", jetzt)
    assert any(not p["leer"] and p["cpu_max"] == 90.0 for p in lang)


def test_doppelte_minute_zaehlt_einmal(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    con.execute("DELETE FROM messwerte"); con.execute("DELETE FROM messwerte_stunde")
    jetzt = db.jetzt()
    with db.Transaktion(con):
        verlauf.speichern(con, sim.server_id, jetzt, bericht(), None, None)
        verlauf.speichern(con, sim.server_id, jetzt, bericht(), None, None)
    assert con.execute("SELECT anzahl FROM messwerte_stunde").fetchone()[0] == 1


def test_aufraeumen(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    jetzt = db.jetzt()
    _punkte(con, sim.server_id, jetzt - timedelta(days=5), 3)
    _punkte(con, sim.server_id, jetzt - timedelta(days=100), 3)
    with db.Transaktion(con):
        verlauf.aufraeumen(con, jetzt)
    assert con.execute("SELECT COUNT(*) FROM messwerte WHERE minute<?",
                       ((jetzt - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M"),)).fetchone()[0] == 0
    alt = (jetzt - timedelta(days=90)).strftime("%Y-%m-%dT%H")
    assert con.execute("SELECT COUNT(*) FROM messwerte_stunde WHERE stunde<?", (alt,)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM messwerte_stunde").fetchone()[0] >= 1


def test_bericht_legt_messpunkt_an_und_seite_zeigt_diagramme(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    sim.senden("/agent/api/bericht", bericht())
    assert con.execute("SELECT COUNT(*) FROM messwerte WHERE server_id=?", (sim.server_id,)).fetchone()[0] == 1
    _punkte(con, sim.server_id, db.jetzt() - timedelta(hours=3), 100)
    for zeitraum in ("6h", "24h", "7t", "30t", "unsinn"):
        text = angemeldet.get(f"/server/{sim.server_id}?zeitraum={zeitraum}").data.decode()
        assert text.count('<svg class="verlauf"') == 4, zeitraum
        assert "Arbeitsspeicher" in text and "Netzwerk" in text
    assert '<svg class="sparkline"' in angemeldet.get("/").data.decode()


def test_ohne_messwerte_hinweis(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    con.execute("DELETE FROM messwerte")
    assert "Noch keine Messwerte" in angemeldet.get(f"/server/{sim.server_id}").data.decode()


def test_svg_mit_luecken_und_netzwerk():
    jetzt = db.jetzt()
    punkte = [{"zeit": jetzt, "leer": False, "rx": 2_500_000.0, "tx": 1000.0},
              {"zeit": jetzt, "leer": True},
              {"zeit": jetzt, "leer": False, "rx": 10.0, "tx": 20.0},
              {"zeit": jetzt, "leer": False, "rx": 30.0, "tx": 40.0}]
    svg = verlauf.diagramm(punkte, [("rx", "gruen", "empfangen"), ("tx", "blau", "gesendet")], "Netz", prozent=False)
    assert svg.count(" M") + svg.count('"M') >= 2      # Lücke unterbricht die Linie
    assert "MB/s" in svg and "<title>" in svg


def test_server_ohne_bericht_seite_geht(angemeldet, con):
    sim, _ = server_aufnehmen(angemeldet, con)
    con.execute("UPDATE server SET bericht=NULL WHERE id=?", (sim.server_id,))
    assert angemeldet.get(f"/server/{sim.server_id}").status_code == 200
    assert angemeldet.get("/").status_code == 200
