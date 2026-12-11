"""Wächter: läuft dauerhaft im Hintergrund (eigener Container) und
* prüft von außen HTTPS-Zertifikat und Erreichbarkeit jedes Servers (alle 6 Stunden, bei Fehlern stündlich),
* wertet die Warnregeln aus und verschickt E-Mails (jede Minute),
* räumt auf (abgelaufene Aufträge, nicht abgeholte Passwörter, alte Daten).

Start: python -m plattform.waechter
"""
import sys
import time
import traceback
from datetime import timedelta

from . import beszel, db, konfig, verlauf, warnungen, zertifikat

INTERVALL_S = 60


def zertifikate_pruefen(con, jetzt=None, pruefer=None, erreichbar=None):
    jetzt = jetzt or db.jetzt()
    pruefer = pruefer or zertifikat.zertifikat_ablauf
    erreichbar = erreichbar or zertifikat.extern_erreichbar
    for s in con.execute("SELECT * FROM server WHERE aktiv=1 AND adresse IS NOT NULL AND adresse<>''").fetchall():
        zuletzt = db.zeit(s["zert_geprueft"])
        abstand = timedelta(hours=1 if s["zert_fehler"] else 6)
        if zuletzt and jetzt - zuletzt < abstand:
            continue
        ablauf, fehler = pruefer(s["adresse"])
        ok = erreichbar(s["adresse"]) if not fehler else False
        con.execute("UPDATE server SET zert_ablauf=COALESCE(?, zert_ablauf), zert_fehler=?, zert_geprueft=?, "
                    "extern_ok=?, extern_geprueft=? WHERE id=?",
                    (ablauf.isoformat(timespec="seconds") if ablauf else None, fehler,
                     jetzt.isoformat(timespec="seconds"), 1 if ok else 0, jetzt.isoformat(timespec="seconds"), s["id"]))


def aufraeumen(con, jetzt=None):
    jetzt = jetzt or db.jetzt()
    t = lambda **k: (jetzt - timedelta(**k)).isoformat(timespec="seconds")  # noqa: E731
    jetzt_text = jetzt.isoformat(timespec="seconds")
    with db.Transaktion(con):
        for a in con.execute("SELECT * FROM auftraege WHERE status='wartet' AND gueltig_bis<?", (jetzt_text,)):
            db.protokollieren(con, a["benutzer"], "Auftrag abgelaufen", a["server_id"], {"auftrag": a["id"],
                              "aktion": a["aktion"]}, "abgelaufen")
        con.execute("UPDATE auftraege SET status='abgelaufen', beendet=? WHERE status='wartet' AND gueltig_bis<?",
                    (jetzt_text, jetzt_text))
        # Laufende Aufträge ohne Rückmeldung nach 2 Stunden als fehlgeschlagen markieren
        con.execute("UPDATE auftraege SET status='fehlgeschlagen', beendet=?, meldung=COALESCE(meldung,'') || "
                    "'Keine Rückmeldung vom Server innerhalb von 2 Stunden.' WHERE status='laeuft' AND gestartet<?",
                    (jetzt_text, t(hours=2)))
        # Nicht angesehene Passwörter nach 30 Minuten löschen
        con.execute("UPDATE auftraege SET geheim=NULL, geheim_angezeigt='verfallen (nicht abgerufen)' "
                    "WHERE geheim IS NOT NULL AND beendet<?", (t(minutes=30),))
        con.execute("DELETE FROM nonces WHERE zeit<?", (t(minutes=15),))
        con.execute("DELETE FROM anmeldeversuche WHERE zeit<?", (t(days=90),))
        con.execute("DELETE FROM zugriffe WHERE stunde<?", ((jetzt - timedelta(days=90)).strftime("%Y-%m-%dT%H"),))
        con.execute("DELETE FROM einmalcodes WHERE benutzt IS NULL AND gueltig_bis<?", (t(days=7),))
        verlauf.aufraeumen(con, jetzt)


def durchlauf(con, cfg):
    aufraeumen(con)
    beszel.einstellungen(con, cfg)
    zertifikate_pruefen(con)
    warnungen.auswerten(con, cfg)


def main():
    cfg = konfig.laden()
    pfad = f"{cfg['DATEN']}/plattform.db"
    db.initialisieren(pfad)
    print("Wächter gestartet.", flush=True)
    while True:
        con = db.verbinden(pfad)
        try:
            durchlauf(con, cfg)
        except Exception:  # noqa: BLE001 – Wächter darf nie stehen bleiben
            traceback.print_exc()
        finally:
            con.close()
        time.sleep(INTERVALL_S)


if __name__ == "__main__":
    sys.exit(main())
