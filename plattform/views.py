"""Weboberfläche: Übersicht, Serverdetails, Aktionen, Protokoll, Warnungen, Einstellungen, Server aufnehmen."""
import json
import secrets
from datetime import timedelta
from html import escape

from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request, url_for)

from . import agent_api, benachrichtigung, db, formate, konfig, warnungen
from . import verlauf as verlauf_modul
from .aktionen import AKTIONEN, STATUS_TEXT
from .auth import anmeldung_noetig, angemeldeter_benutzer

bp = Blueprint("web", __name__)

CODE_ZEICHEN = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_GUELTIG_STUNDEN = 24


def _benutzername():
    b = angemeldeter_benutzer()
    return b["name"] if b else "?"


# ------------------------------------------------------------------------------------------------- Aufbereitung
def zugriffe_summe(con, server_id, stunden=24):
    grenze = (db.jetzt() - timedelta(hours=stunden)).strftime("%Y-%m-%dT%H")
    r = con.execute("SELECT COALESCE(SUM(seitenaufrufe),0) s, COALESCE(SUM(app_zugriffe),0) a, "
                    "COALESCE(SUM(scanner),0) b, COALESCE(SUM(anmeldungen),0) an, "
                    "COALESCE(SUM(fehlanmeldungen),0) f, COALESCE(SUM(app_verbindungen),0) av "
                    "FROM zugriffe WHERE server_id=? AND stunde>=?", (server_id, grenze)).fetchone()
    return {"seitenaufrufe": r["s"], "app_zugriffe": r["a"], "scanner": r["b"], "anmeldungen": r["an"],
            "fehlanmeldungen": r["f"], "app_verbindungen": r["av"]}


def server_ansicht(con, s):
    """Alle Anzeigewerte eines Servers in einem Wörterbuch."""
    jetzt = db.jetzt()
    b = json.loads(s["bericht"]) if s["bericht"] else {}
    bh = b.get("buchhaltung") or {}
    sy = b.get("system") or {}
    offline_min = konfig.schwellwert(con, "offline_minuten")
    gesehen = db.zeit(s["zuletzt_gesehen"])
    online = bool(gesehen and jetzt - gesehen <= timedelta(minutes=offline_min))
    anteil = lambda a, g: (100.0 * a / g) if a is not None and g else None  # noqa: E731
    ablauf = db.zeit(s["zert_ablauf"])
    offene = con.execute("SELECT * FROM warnungen WHERE server_id=? AND behoben IS NULL ORDER BY seit",
                         (s["id"],)).fetchall()
    return {
        "s": s,
        "b": b,
        "online": online,
        "hat_bericht": bool(b),
        "cpu": b.get("cpu_prozent"),
        "ram": anteil(b.get("ram_belegt"), b.get("ram_gesamt")),
        "platte": anteil(b.get("platte_belegt"), b.get("platte_gesamt")),
        "platte_grenze": konfig.schwellwert(con, "platte_prozent"),
        "netz_rx": s["netz_rx_rate"],
        "netz_tx": s["netz_tx_rate"],
        "bh": bh,
        "version": bh.get("laeuft") or bh.get("installiert"),
        "update_dienst": bh.get("update_dienst") or {},
        "sy": sy,
        "zert_tage": (ablauf - jetzt).days if ablauf else None,
        "zugriffe": zugriffe_summe(con, s["id"]),
        "warnungen": offene,
        "sparkline": verlauf_modul.sparkline(con, s["id"], jetzt),
        "stumm": warnungen.stumm(s, jetzt),
    }


def tagesverlauf(con, server_id, tage=7):
    """Zugriffe je Tag (deutsche Zeit) für die letzten Tage – auch Tage ohne Zugriffe."""
    jetzt = db.jetzt()
    tage_werte = {}
    for i in range(tage - 1, -1, -1):
        tage_werte[formate.datum(jetzt - timedelta(days=i))] = {k: 0 for k in agent_api.ZUGRIFF_FELDER}
    grenze = (jetzt - timedelta(days=tage)).strftime("%Y-%m-%dT%H")
    for r in con.execute("SELECT * FROM zugriffe WHERE server_id=? AND stunde>=? ORDER BY stunde",
                         (server_id, grenze)):
        tag = formate.datum(r["stunde"] + ":00:00+00:00")
        if tag in tage_werte:
            for k in agent_api.ZUGRIFF_FELDER:
                tage_werte[tag][k] += r[k]
    return list(tage_werte.items())


def balken_svg(verlauf):
    """Kleines Balkendiagramm: echte Zugriffe (Seiten + App) und Scanner/Bots je Tag."""
    if not verlauf:
        return ""
    breite, hoehe, rand = 640, 160, 22
    hoechster = max(max(t["seitenaufrufe"] + t["app_zugriffe"], t["scanner"]) for _, t in verlauf) or 1
    spalte = (breite - 10) / len(verlauf)
    teile = [f'<svg class="diagramm" viewBox="0 0 {breite} {hoehe + rand}" role="img" '
             f'aria-label="Zugriffe je Tag" xmlns="http://www.w3.org/2000/svg">']
    for i, (tag, t) in enumerate(verlauf):
        x = 5 + i * spalte
        for j, (wert, klasse) in enumerate(((t["seitenaufrufe"] + t["app_zugriffe"], "echt"), (t["scanner"], "bot"))):
            h = (hoehe - 16) * wert / hoechster
            teile.append(f'<rect class="{klasse}" x="{x + 6 + j * (spalte / 2 - 6):.1f}" y="{hoehe - h:.1f}" '
                         f'width="{spalte / 2 - 8:.1f}" height="{h:.1f}"><title>{escape(tag)}: {wert}</title></rect>')
        teile.append(f'<text x="{x + spalte / 2:.1f}" y="{hoehe + 15}" text-anchor="middle">{escape(tag[:6])}</text>')
    teile.append("</svg>")
    return "".join(teile)


def im_assistent():
    """Wird die Plattform im Fenster des Einrichtungs-Assistenten (Windows-EXE) angezeigt?"""
    return "Server-Verwaltung-Assistent" in request.headers.get("User-Agent", "")


@bp.get("/assistent")
def assistent():
    """Sprungmarke: Das Fenster des Assistenten erkennt diese Adresse und zeigt seine Einrichtungsseiten."""
    return render_template("assistent.html")


def _server_oder_404(con, server_id):
    s = con.execute("SELECT * FROM server WHERE id=? AND aktiv=1", (server_id,)).fetchone()
    if not s:
        abort(404)
    return s


# ------------------------------------------------------------------------------------------------- Seiten
@bp.get("/")
@anmeldung_noetig
def uebersicht():
    con = db.get_db()
    server = [server_ansicht(con, s) for s in con.execute("SELECT * FROM server WHERE aktiv=1 ORDER BY name")]
    offene = con.execute("SELECT COUNT(*) FROM warnungen w JOIN server s ON s.id=w.server_id "
                         "WHERE w.behoben IS NULL AND s.aktiv=1").fetchone()[0]
    return render_template("uebersicht.html", server=server, offene=offene,
                           online=sum(1 for x in server if x["online"]))


@bp.get("/server/<int:server_id>")
@anmeldung_noetig
def server_detail(server_id):
    con = db.get_db()
    s = _server_oder_404(con, server_id)
    zugriffe_verlauf = tagesverlauf(con, server_id)
    if not any(sum(t.values()) for _, t in zugriffe_verlauf):
        zugriffe_verlauf = []
    auftraege = con.execute("SELECT * FROM auftraege WHERE server_id=? ORDER BY id DESC LIMIT 15",
                            (server_id,)).fetchall()
    zeitraum = request.args.get("zeitraum", "24h")
    if zeitraum not in verlauf_modul.ZEITRAEUME:
        zeitraum = "24h"
    x = server_ansicht(con, s)
    return render_template("server.html", x=x, verlauf=zugriffe_verlauf, diagramm=balken_svg(zugriffe_verlauf),
                           auftraege=auftraege, aktionen=AKTIONEN, status_text=STATUS_TEXT,
                           warn_typen=warnungen.TYPEN, zeitraum=zeitraum, zeitraeume=verlauf_modul.ZEITRAEUME,
                           messung=verlauf_modul.diagramme(con, server_id, zeitraum, x["platte_grenze"]))


@bp.route("/server/<int:server_id>/aktion/<aktion>", methods=["GET", "POST"])
@anmeldung_noetig
def aktion(server_id, aktion):
    con = db.get_db()
    s = _server_oder_404(con, server_id)
    if aktion not in AKTIONEN:
        abort(404)
    a = AKTIONEN[aktion]
    if request.method == "POST":
        if a.get("gefaehrlich") and request.form.get("bestaetigung", "").strip().lower() != s["name"].strip().lower():
            flash("Zur Bestätigung bitte den Servernamen genau eintippen.", "fehler")
            return render_template("aktion.html", s=s, aktion=aktion, a=a), 400
        laufend = con.execute("SELECT id FROM auftraege WHERE server_id=? AND status IN ('wartet','laeuft')",
                              (server_id,)).fetchone()
        if laufend:
            flash("Für diesen Server läuft bereits eine Aktion. Bitte warten, bis sie fertig ist.", "fehler")
            return redirect(url_for("web.auftrag", auftrag_id=laufend["id"]))
        jetzt = db.jetzt()
        with db.Transaktion(con):
            cur = con.execute("INSERT INTO auftraege (server_id, aktion, benutzer, erstellt, gueltig_bis) "
                              "VALUES (?,?,?,?,?)",
                              (server_id, aktion, _benutzername(), jetzt.isoformat(timespec="seconds"),
                               (jetzt + timedelta(minutes=a["gueltig_minuten"])).isoformat(timespec="seconds")))
            db.protokollieren(con, _benutzername(), f"Aktion angefordert: {a['titel']}", server_id,
                              {"auftrag": cur.lastrowid}, "angefordert")
        return redirect(url_for("web.auftrag", auftrag_id=cur.lastrowid))
    return render_template("aktion.html", s=s, aktion=aktion, a=a)


@bp.get("/auftrag/<int:auftrag_id>")
@anmeldung_noetig
def auftrag(auftrag_id):
    con = db.get_db()
    a = con.execute("SELECT a.*, s.name AS server_name FROM auftraege a JOIN server s ON s.id=a.server_id "
                    "WHERE a.id=?", (auftrag_id,)).fetchone()
    if not a:
        abort(404)
    return render_template("auftrag.html", a=a, info=AKTIONEN[a["aktion"]], status_text=STATUS_TEXT)


@bp.post("/auftrag/<int:auftrag_id>/passwort")
@anmeldung_noetig
def passwort_anzeigen(auftrag_id):
    """Zeigt das neue Passwort genau einmal an und löscht es danach aus der Datenbank."""
    con = db.get_db()
    with db.Transaktion(con):
        a = con.execute("SELECT a.*, s.name AS server_name FROM auftraege a JOIN server s ON s.id=a.server_id "
                        "WHERE a.id=? AND a.aktion='passwort_zuruecksetzen'", (auftrag_id,)).fetchone()
        if not a:
            abort(404)
        passwort = a["geheim"]
        if passwort:
            con.execute("UPDATE auftraege SET geheim=NULL, geheim_angezeigt=? WHERE id=?",
                        (f"angezeigt am {formate.datum_zeit(db.jetzt())} für {_benutzername()}", auftrag_id))
            db.protokollieren(con, _benutzername(), "Neues Inhaber-Passwort angezeigt", a["server_id"],
                              {"auftrag": auftrag_id}, "einmalig angezeigt")
    if not passwort:
        flash("Das Passwort wurde bereits angezeigt oder ist verfallen. Bei Bedarf erneut zurücksetzen.", "fehler")
        return redirect(url_for("web.auftrag", auftrag_id=auftrag_id))
    return render_template("passwort.html", a=a, passwort=passwort)


@bp.get("/protokoll")
@anmeldung_noetig
def protokoll():
    con = db.get_db()
    server_id = request.args.get("server", type=int)
    seite = max(1, request.args.get("seite", 1, type=int))
    bedingung, werte = ("WHERE p.server_id=?", [server_id]) if server_id else ("", [])
    eintraege = con.execute(f"SELECT p.*, s.name AS server_name FROM protokoll p LEFT JOIN server s "
                            f"ON s.id=p.server_id {bedingung} ORDER BY p.id DESC LIMIT 101 OFFSET ?",
                            (*werte, (seite - 1) * 100)).fetchall()
    server = con.execute("SELECT id, name FROM server ORDER BY name").fetchall()
    return render_template("protokoll.html", eintraege=eintraege[:100], weitere=len(eintraege) > 100, seite=seite,
                           server=server, server_id=server_id)


@bp.get("/warnungen")
@anmeldung_noetig
def warnungen_seite():
    con = db.get_db()
    offen = con.execute("SELECT w.*, s.name AS server_name FROM warnungen w LEFT JOIN server s ON s.id=w.server_id "
                        "WHERE w.behoben IS NULL ORDER BY w.seit DESC").fetchall()
    erledigt = con.execute("SELECT w.*, s.name AS server_name FROM warnungen w LEFT JOIN server s "
                           "ON s.id=w.server_id WHERE w.behoben IS NOT NULL ORDER BY w.behoben DESC LIMIT 50").fetchall()
    return render_template("warnungen.html", offen=offen, erledigt=erledigt, typen=warnungen.TYPEN)


@bp.route("/einstellungen", methods=["GET", "POST"])
@anmeldung_noetig
def einstellungen():
    con = db.get_db()
    cfg = current_app.config
    if request.method == "POST":
        if request.form.get("knopf") == "test":
            ergebnisse = benachrichtigung.senden(con, cfg, "[Server-Verwaltung] Test-Nachricht",
                                                 "Diese Test-Nachricht bestätigt, dass Warnungen ankommen.\n")
            if not ergebnisse:
                flash("Kein E-Mail-Versand eingerichtet: SMTP-Angaben in der .env-Datei und Empfänger prüfen.", "fehler")
            for kanal, fehler in ergebnisse:
                flash(f"{kanal}: {'gesendet' if not fehler else 'FEHLER – ' + fehler}", "fehler" if fehler else "ok")
            db.protokollieren(con, _benutzername(), "Test-Warnung gesendet", None, None,
                              "; ".join(f"{k}: {f or 'ok'}" for k, f in ergebnisse) or "kein Kanal")
            return redirect(url_for("web.einstellungen"))
        neu = {}
        for name in konfig.SCHWELLWERTE:
            wert = request.form.get(name, "").strip()
            if not wert.isdigit():
                flash("Bitte nur ganze Zahlen eintragen.", "fehler")
                return redirect(url_for("web.einstellungen"))
            neu[name] = int(wert)
        empfaenger = request.form.get("empfaenger", "").strip()
        with db.Transaktion(con):
            for name, wert in neu.items():
                db.einstellung_setzen(con, f"schwelle_{name}", str(wert))
            db.einstellung_setzen(con, "warn_empfaenger", empfaenger)
            db.protokollieren(con, _benutzername(), "Warn-Einstellungen geändert", None,
                              {**neu, "empfaenger": empfaenger}, "gespeichert")
        flash("Einstellungen gespeichert.", "ok")
        return redirect(url_for("web.einstellungen"))
    werte = {n: konfig.schwellwert(con, n) for n in konfig.SCHWELLWERTE}
    return render_template("einstellungen.html", werte=werte, schwellwerte=konfig.SCHWELLWERTE,
                           empfaenger=", ".join(konfig.empfaenger(con, cfg)),
                           smtp_bereit=bool(cfg.get("SMTP_HOST") and cfg.get("SMTP_ABSENDER")),
                           smtp_host=cfg.get("SMTP_HOST"))


@bp.route("/server/<int:server_id>/bearbeiten", methods=["GET", "POST"])
@anmeldung_noetig
def server_bearbeiten(server_id):
    con = db.get_db()
    s = _server_oder_404(con, server_id)
    if request.method == "POST":
        knopf = request.form.get("knopf")
        with db.Transaktion(con):
            if knopf == "entfernen":
                if request.form.get("bestaetigung", "").strip().lower() != s["name"].strip().lower():
                    flash("Zum Entfernen bitte den Servernamen genau eintippen.", "fehler")
                    return redirect(url_for("web.server_bearbeiten", server_id=server_id))
                # Agent verliert damit seinen Zugang (aktiv=0 → Signatur wird abgelehnt)
                con.execute("UPDATE server SET aktiv=0 WHERE id=?", (server_id,))
                con.execute("UPDATE auftraege SET status='abgebrochen' WHERE server_id=? AND status='wartet'",
                            (server_id,))
                db.protokollieren(con, _benutzername(), "Server entfernt", server_id, {"name": s["name"]}, "entfernt")
                flash(f"{s['name']} wurde entfernt. Auf dem Server selbst den Agenten deinstallieren (siehe Anleitung).",
                      "ok")
                return redirect(url_for("web.uebersicht"))
            name = request.form.get("name", "").strip()[:80] or s["name"]
            notiz = request.form.get("notiz", "").strip()[:2000]
            stunden = request.form.get("stumm_stunden", "").strip()
            stumm_bis = s["stumm_bis"]
            if stunden == "0":
                stumm_bis = None
            elif stunden.isdigit():
                stumm_bis = (db.jetzt() + timedelta(hours=int(stunden))).isoformat(timespec="seconds")
            con.execute("UPDATE server SET name=?, notiz=?, stumm_bis=? WHERE id=?", (name, notiz, stumm_bis, server_id))
            db.protokollieren(con, _benutzername(), "Server-Angaben geändert", server_id,
                              {"name": name, "stumm_bis": stumm_bis}, "gespeichert")
        flash("Gespeichert.", "ok")
        return redirect(url_for("web.server_detail", server_id=server_id))
    return render_template("server_bearbeiten.html", s=s)


# ------------------------------------------------------------------------------------------------- Aufnahme
def code_erzeugen():
    roh = "".join(secrets.choice(CODE_ZEICHEN) for _ in range(12))
    return f"{roh[:4]}-{roh[4:8]}-{roh[8:]}"


@bp.route("/server/neu", methods=["GET", "POST"])
@anmeldung_noetig
def server_neu():
    con = db.get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:80]
        if not name:
            flash("Bitte einen Namen angeben (z. B. den Kundennamen).", "fehler")
            return render_template("server_neu.html"), 400
        code = code_erzeugen()
        jetzt = db.jetzt()
        with db.Transaktion(con):
            con.execute("INSERT INTO einmalcodes (code_hash, name, benutzer, erstellt, gueltig_bis) VALUES (?,?,?,?,?)",
                        (agent_api.code_hash(code), name, _benutzername(), jetzt.isoformat(timespec="seconds"),
                         (jetzt + timedelta(hours=CODE_GUELTIG_STUNDEN)).isoformat(timespec="seconds")))
            db.protokollieren(con, _benutzername(), "Einmal-Code erstellt", None, {"name": name}, "erstellt")
        url = current_app.config["PLATTFORM_URL"]
        befehl = f"curl -fsSL {url}/agent/installieren.sh | sudo bash -s -- {code}"
        return render_template("server_neu_code.html", name=name, code=code, befehl=befehl,
                               stunden=CODE_GUELTIG_STUNDEN)
    offene = con.execute("SELECT * FROM einmalcodes WHERE benutzt IS NULL AND gueltig_bis>? ORDER BY erstellt DESC",
                         (db.jetzt_iso(),)).fetchall()
    return render_template("server_neu.html", offene=offene)


@bp.post("/server/code/<int:code_id>/zurueckziehen")
@anmeldung_noetig
def code_zurueckziehen(code_id):
    con = db.get_db()
    with db.Transaktion(con):
        con.execute("UPDATE einmalcodes SET gueltig_bis=? WHERE id=? AND benutzt IS NULL", (db.jetzt_iso(), code_id))
        db.protokollieren(con, _benutzername(), "Einmal-Code zurückgezogen", None, {"code_id": code_id}, "ungültig")
    flash("Code ist ungültig.", "ok")
    return redirect(url_for("web.server_neu"))

