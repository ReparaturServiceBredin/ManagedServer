"""Warnregeln und Ablauf: neue Warnung → E-Mail; besteht weiter → Erinnerung; behoben → Entwarnung."""
import json
from datetime import timedelta

from . import benachrichtigung, db, konfig
from .formate import datum_zeit, prozent

TYPEN = {
    "offline": "Server nicht erreichbar",
    "buchhaltung": "Buchhaltung antwortet nicht",
    "platte": "Festplatte fast voll",
    "update": "Update fehlgeschlagen",
    "zertifikat": "HTTPS-Zertifikat",
    "sicherung": "Keine aktuelle Sicherung",
    "anmeldungen": "Viele fehlgeschlagene Anmeldungen",
}


def server_pruefen(con, server, jetzt=None):
    """Gibt die aktuell zutreffenden Warnungen eines Servers zurück: {typ: (text, schlüssel)}.

    Ist der Server nicht erreichbar, wird nur das gemeldet – die übrigen Werte wären veraltet.
    """
    jetzt = jetzt or db.jetzt()
    s = lambda name: konfig.schwellwert(con, name)  # noqa: E731
    gefunden = {}
    gesehen = db.zeit(server["zuletzt_gesehen"])
    if not gesehen or jetzt - gesehen > timedelta(minutes=s("offline_minuten")):
        gefunden["offline"] = (f"Keine Meldung seit {datum_zeit(server['zuletzt_gesehen']) or 'nie'} – Server aus, "
                               f"Netzwerkproblem oder Agent gestoppt.", None)
        return gefunden
    b = json.loads(server["bericht"]) if server["bericht"] else {}
    bh = b.get("buchhaltung") or {}

    if bh and not bh.get("erreichbar"):
        gefunden["buchhaltung"] = (f"Die Buchhaltung antwortet auf dem Server nicht (Container: "
                                   f"{bh.get('container') or 'unbekannt'}).", None)

    if b.get("platte_gesamt"):
        anteil = 100.0 * b["platte_belegt"] / b["platte_gesamt"]
        if anteil > s("platte_prozent"):
            gefunden["platte"] = (f"Festplatte zu {prozent(anteil)} belegt (Grenze {s('platte_prozent')} %).", None)

    dienst = bh.get("update_dienst") or {}
    if dienst.get("ergebnis") == "fehlgeschlagen":
        gefunden["update"] = (f"Das Buchhaltungs-Update vom {datum_zeit(dienst.get('zeit'))} ist fehlgeschlagen. "
                              f"Die bisherige Version läuft weiter.\n\n{dienst.get('meldung') or ''}".strip(),
                              dienst.get("zeit"))

    ablauf = db.zeit(server["zert_ablauf"])
    if server["zert_fehler"]:
        gefunden["zertifikat"] = (f"HTTPS-Prüfung von außen fehlgeschlagen: {server['zert_fehler']}", None)
    elif ablauf and ablauf - jetzt < timedelta(days=s("zertifikat_tage")):
        tage = max(0, (ablauf - jetzt).days)
        gefunden["zertifikat"] = (f"Das HTTPS-Zertifikat läuft in {tage} Tagen ab ({datum_zeit(server['zert_ablauf'])}). "
                                  f"Normalerweise erneuert Caddy es automatisch – bitte prüfen.", None)

    if bh:
        letzte = db.zeit(bh.get("letzte_sicherung"))
        if not letzte or jetzt - letzte > timedelta(hours=s("sicherung_stunden")):
            gefunden["sicherung"] = (f"Letzte Sicherung: {datum_zeit(bh.get('letzte_sicherung')) or 'keine gefunden'}"
                                     f" (Grenze {s('sicherung_stunden')} Stunden).", None)

    grenze = (jetzt - timedelta(hours=24)).strftime("%Y-%m-%dT%H")
    fehl = con.execute("SELECT COALESCE(SUM(fehlanmeldungen), 0) FROM zugriffe WHERE server_id=? AND stunde>=?",
                       (server["id"], grenze)).fetchone()[0]
    if fehl > s("fehlanmeldungen"):
        gefunden["anmeldungen"] = (f"{fehl} fehlgeschlagene Anmeldungen in den letzten 24 Stunden "
                                   f"(Grenze {s('fehlanmeldungen')}). Möglicherweise versucht jemand, Passwörter zu "
                                   f"erraten.", None)
    return gefunden


def stumm(server, jetzt):
    bis = db.zeit(server["stumm_bis"])
    return bool(bis and bis > jetzt)


def auswerten(con, cfg, jetzt=None, senden=True):
    """Prüft alle Server, aktualisiert die Warnungstabelle und verschickt eine Sammel-E-Mail."""
    jetzt = jetzt or db.jetzt()
    jetzt_text = jetzt.isoformat(timespec="seconds")
    erinnern = konfig.schwellwert(con, "erinnerung_stunden")
    neu, erinnerung, behoben = [], [], []
    server_liste = con.execute("SELECT * FROM server WHERE aktiv=1 ORDER BY name").fetchall()
    with db.Transaktion(con):
        for server in server_liste:
            aktuell = server_pruefen(con, server, jetzt)
            offen = {w["typ"]: w for w in con.execute(
                "SELECT * FROM warnungen WHERE server_id=? AND behoben IS NULL", (server["id"],))}
            leise = stumm(server, jetzt)
            for typ, (text, schluessel) in aktuell.items():
                w = offen.get(typ)
                if w and (w["schluessel"] or None) != (schluessel or None):
                    # z. B. neues fehlgeschlagenes Update: alte Warnung schließen, neue öffnen
                    con.execute("UPDATE warnungen SET behoben=? WHERE id=?", (jetzt_text, w["id"]))
                    w = None
                if not w:
                    con.execute("INSERT INTO warnungen (server_id, typ, schluessel, text, seit, letzte_mail) "
                                "VALUES (?,?,?,?,?,?)",
                                (server["id"], typ, schluessel, text, jetzt_text, None if leise else jetzt_text))
                    if not leise:
                        neu.append((server, typ, text))
                else:
                    con.execute("UPDATE warnungen SET text=? WHERE id=?", (text, w["id"]))
                    letzte = db.zeit(w["letzte_mail"]) or db.zeit(w["seit"])
                    if erinnern and not leise and jetzt - letzte >= timedelta(hours=erinnern):
                        con.execute("UPDATE warnungen SET letzte_mail=? WHERE id=?", (jetzt_text, w["id"]))
                        erinnerung.append((server, typ, text, w["seit"]))
            # Offline: die anderen Warnungen bleiben unverändert stehen (Werte unbekannt)
            if "offline" in aktuell:
                continue
            for typ, w in offen.items():
                if typ not in aktuell:
                    con.execute("UPDATE warnungen SET behoben=? WHERE id=?", (jetzt_text, w["id"]))
                    if w["letzte_mail"] and not leise:
                        behoben.append((server, typ, w["seit"]))
        # Warnungen gelöschter Server schließen
        con.execute("UPDATE warnungen SET behoben=? WHERE behoben IS NULL AND server_id NOT IN "
                    "(SELECT id FROM server WHERE aktiv=1)", (jetzt_text,))
    if senden and (neu or erinnerung or behoben):
        betreff, text = mail_text(cfg, neu, erinnerung, behoben)
        ergebnisse = benachrichtigung.senden(con, cfg, betreff, text)
        for kanal, fehler in ergebnisse:
            if fehler:
                db.protokollieren(con, "system", "Warnung nicht versendet", None, {"kanal": kanal}, fehler[:300])
        if not ergebnisse:
            db.protokollieren(con, "system", "Warnung nicht versendet", None, None,
                              "Kein E-Mail-Versand eingerichtet (SMTP_* und Empfänger prüfen).")
    return neu, erinnerung, behoben


def mail_text(cfg, neu, erinnerung, behoben):
    teile = []
    if neu:
        teile.append("NEUE WARNUNGEN\n" + "\n".join(
            f"\n• {s['name']} – {TYPEN[t]}\n  {text.replace(chr(10), chr(10) + '  ')}" for s, t, text in neu))
    if erinnerung:
        teile.append("WEITERHIN OFFEN\n" + "\n".join(
            f"\n• {s['name']} – {TYPEN[t]} (seit {datum_zeit(seit)})\n  {text.splitlines()[0]}"
            for s, t, text, seit in erinnerung))
    if behoben:
        teile.append("BEHOBEN (Entwarnung)\n" + "\n".join(
            f"\n• {s['name']} – {TYPEN[t]} (bestand seit {datum_zeit(seit)})" for s, t, seit in behoben))
    if neu:
        betreff = f"Warnung: {neu[0][0]['name']} – {TYPEN[neu[0][1]]}"
        if len(neu) > 1:
            betreff += f" (+{len(neu) - 1} weitere)"
    elif erinnerung:
        betreff = f"Erinnerung: {len(erinnerung)} Warnung(en) weiterhin offen"
    else:
        betreff = f"Entwarnung: {behoben[0][0]['name']} – {TYPEN[behoben[0][1]]}" + \
                  (f" (+{len(behoben) - 1} weitere)" if len(behoben) > 1 else "")
    text = "\n\n".join(teile) + f"\n\n--\nServer-Verwaltung: {cfg.get('PLATTFORM_URL', '')}\n"
    return "[Server-Verwaltung] " + betreff, text
