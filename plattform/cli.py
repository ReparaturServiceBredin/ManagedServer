"""Verwaltungsbefehle auf dem Plattform-Server, z. B.:

    docker compose exec plattform python -m plattform.cli benutzer-anlegen anna
    docker compose exec plattform python -m plattform.cli zweifaktor-zuruecksetzen anna
    docker compose exec plattform python -m plattform.cli passwort-zuruecksetzen anna
    docker compose exec plattform python -m plattform.cli entsperren anna
    docker compose exec plattform python -m plattform.cli benutzer
    docker compose exec plattform python -m plattform.cli code "Kunde Müller"     (Einmal-Code ohne Oberfläche)

Für Automatisierung und Tests (Ausgabe als JSON):
    … plattform.cli server                              alle Server mit Kurzstatus
    … plattform.cli aktion <Server-Nr> <Aktion>         Aktion anfordern (steht im Protokoll als „konsole“)
    … plattform.cli auftrag <Auftrags-Nr>               Status eines Auftrags
    … plattform.cli pruefen                             Warnungen sofort auswerten (sonst jede Minute)
    … plattform.cli test-email                          Test-E-Mail an die Warn-Empfänger senden
"""
import json
import sys
from datetime import timedelta

from . import agent_api, auth, db, konfig, views


def _con():
    cfg = konfig.laden()
    pfad = f"{cfg['DATEN']}/plattform.db"
    db.initialisieren(pfad)
    return db.verbinden(pfad)


def _benutzer(con, name):
    b = con.execute("SELECT * FROM benutzer WHERE name=?", (name.strip().lower(),)).fetchone()
    if not b:
        print(f"Benutzer „{name}“ gibt es nicht.")
        sys.exit(1)
    return b


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "hilfe"):
        print(__doc__)
        return 0
    befehl, rest = argv[0], argv[1:]
    con = _con()
    if befehl == "benutzer-anlegen":
        name = (rest[0] if rest else "admin").strip().lower()
        if con.execute("SELECT 1 FROM benutzer WHERE name=?", (name,)).fetchone():
            print(f"Benutzer „{name}“ gibt es schon.")
            return 0 if "--wenn-fehlt" in rest else 1
        pw = auth.neues_passwort()
        with db.Transaktion(con):
            auth.benutzer_anlegen(con, name, pw)
            db.protokollieren(con, "system", "Benutzer angelegt", None, {"name": name}, "erfolgreich")
        print(f"Benutzer: {name}\nPasswort: {pw}\nBeim ersten Anmelden wird die Zwei-Faktor-Anmeldung eingerichtet.")
    elif befehl == "passwort-zuruecksetzen":
        b = _benutzer(con, rest[0] if rest else "")
        pw = auth.neues_passwort()
        with db.Transaktion(con):
            con.execute("UPDATE benutzer SET passwort_hash=?, fehlversuche=0, gesperrt_bis=NULL WHERE id=?",
                        (auth.passwort_hash(pw), b["id"]))
            db.protokollieren(con, "system", "Passwort zurückgesetzt (Konsole)", None, {"name": b["name"]}, "erfolgreich")
        print(f"Neues Passwort für {b['name']}: {pw}")
    elif befehl == "zweifaktor-zuruecksetzen":
        b = _benutzer(con, rest[0] if rest else "")
        with db.Transaktion(con):
            con.execute("UPDATE benutzer SET totp_aktiv=0, totp_geheimnis=NULL, totp_letzter=0 WHERE id=?", (b["id"],))
            db.protokollieren(con, "system", "Zwei-Faktor zurückgesetzt (Konsole)", None, {"name": b["name"]},
                              "erfolgreich")
        print(f"Zwei-Faktor für {b['name']} zurückgesetzt – beim nächsten Anmelden neu einrichten.")
    elif befehl == "entsperren":
        b = _benutzer(con, rest[0] if rest else "")
        con.execute("UPDATE benutzer SET fehlversuche=0, gesperrt_bis=NULL WHERE id=?", (b["id"],))
        con.execute("DELETE FROM anmeldeversuche WHERE erfolgreich=0")
        print(f"{b['name']} entsperrt.")
    elif befehl == "benutzer":
        for b in con.execute("SELECT * FROM benutzer ORDER BY name"):
            print(f"{b['name']:<20} Zwei-Faktor: {'ja' if b['totp_aktiv'] else 'nein':<5} "
                  f"letzte Anmeldung: {b['letzte_anmeldung'] or '–'}")
    elif befehl == "code":
        name = rest[0] if rest else "Neuer Server"
        code = views.code_erzeugen()
        jetzt = db.jetzt()
        with db.Transaktion(con):
            con.execute("INSERT INTO einmalcodes (code_hash, name, benutzer, erstellt, gueltig_bis) VALUES (?,?,?,?,?)",
                        (agent_api.code_hash(code), name, "konsole", jetzt.isoformat(timespec="seconds"),
                         (jetzt + timedelta(hours=views.CODE_GUELTIG_STUNDEN)).isoformat(timespec="seconds")))
            db.protokollieren(con, "konsole", "Einmal-Code erstellt", None, {"name": name}, "erstellt")
        print(code)
    elif befehl == "server":
        liste = []
        for s in con.execute("SELECT * FROM server WHERE aktiv=1 ORDER BY id"):
            liste.append({"id": s["id"], "name": s["name"], "zuletzt_gesehen": s["zuletzt_gesehen"],
                          "bericht": json.loads(s["bericht"]) if s["bericht"] else None,
                          "warnungen": [w["typ"] for w in con.execute(
                              "SELECT typ FROM warnungen WHERE server_id=? AND behoben IS NULL", (s["id"],))]})
        print(json.dumps(liste, ensure_ascii=False, indent=2))
    elif befehl == "aktion":
        from .aktionen import AKTIONEN
        server_id, aktion = int(rest[0]), rest[1]
        if aktion not in AKTIONEN:
            print(f"Unbekannte Aktion. Erlaubt: {', '.join(AKTIONEN)}")
            return 1
        jetzt = db.jetzt()
        with db.Transaktion(con):
            cur = con.execute("INSERT INTO auftraege (server_id, aktion, benutzer, erstellt, gueltig_bis) "
                              "VALUES (?,?,?,?,?)",
                              (server_id, aktion, "konsole", jetzt.isoformat(timespec="seconds"),
                               (jetzt + timedelta(minutes=AKTIONEN[aktion]["gueltig_minuten"])).isoformat(
                                   timespec="seconds")))
            db.protokollieren(con, "konsole", f"Aktion angefordert: {AKTIONEN[aktion]['titel']}", server_id,
                              {"auftrag": cur.lastrowid}, "angefordert")
        print(json.dumps({"auftrag": cur.lastrowid}))
    elif befehl == "auftrag":
        a = con.execute("SELECT * FROM auftraege WHERE id=?", (int(rest[0]),)).fetchone()
        daten = dict(a) if a else {}
        if daten.get("geheim"):
            daten["geheim"] = "(vorhanden – nur in der Oberfläche einmalig sichtbar)"
        print(json.dumps(daten, ensure_ascii=False))
    elif befehl == "test-email":
        from . import benachrichtigung
        ergebnisse = benachrichtigung.senden(con, konfig.laden(), "[Server-Verwaltung] Test-Nachricht",
                                             "Diese Test-Nachricht bestätigt, dass Warnungen ankommen.\n")
        if not ergebnisse:
            print("Kein E-Mail-Versand eingerichtet (SMTP-Angaben und Empfänger fehlen).")
            return 1
        for kanal, fehler in ergebnisse:
            print(f"{kanal}: {'gesendet' if not fehler else 'FEHLER – ' + fehler}")
        return 0 if all(not f for _, f in ergebnisse) else 1
    elif befehl == "pruefen":
        from . import waechter
        waechter.durchlauf(con, konfig.laden())
        print("Geprüft.")
    else:
        print(f"Unbekannter Befehl „{befehl}“.\n{__doc__}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
